"""Import a text log into a DuckDB table, one row per line.

Python only splits the file into lines: any line length, invalid UTF-8
replaced by U+FFFD, and \\n, \\r\\n or a lone \\r all end a line. The lines are
staged through a temporary UTF-8 file into a TEMP table, then the configured
regexes run inside DuckDB (RE2, multi-threaded):

- every regex is tried as a full match; the one filling the most named groups
  wins, earlier regexes win ties;
- captured values are trimmed; empty values become NULL, except message,
  which is never NULL;
- unmatched lines get tag 'stdout' and the whole line as message.
"""
from collections.abc import Iterator, Sequence
from pathlib import Path
import re
import sys
import tempfile

import duckdb

from logdb.config import column_names
from logdb.query import connect, quote_identifier

STRIP_CHARS = " \t\n\r\x0b\x0c"
LINES_TABLE = "_logdb_lines"
CHUNK_LINES = 65_536

_TRIM_SET = " || ".join(f"chr({ord(char)})" for char in STRIP_CHARS)


def iter_lines(log_path: str) -> Iterator[str]:
    with open(log_path, encoding="utf-8", errors="replace") as log_file:
        for raw_line in log_file:
            yield raw_line.rstrip("\r\n")


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _trim(expression: str) -> str:
    return f"trim({expression}, {_TRIM_SET})"


def unsupported_patterns(connection: duckdb.DuckDBPyConnection, patterns: Sequence[str]) -> list[str]:
    """Describe every regex DuckDB's RE2 engine rejects."""
    rejected = []
    for pattern in patterns:
        try:
            connection.execute(f"SELECT regexp_full_match('', {_literal(pattern)})").fetchone()
        except duckdb.Error as error:
            rejected.append(f"  {pattern}\n    {str(error).splitlines()[0]}")
    return rejected


def build_select(patterns: Sequence[str], columns: Sequence[str], source: str) -> str:
    """SELECT producing (line_no, *columns, raw_line) from source(line_no, raw_line)."""
    extracts: list[str] = []
    scores: list[str] = []
    picks: dict[str, list[str]] = {column: [] for column in columns}

    for index, pattern in enumerate(patterns, start=1):
        compiled = re.compile(pattern)
        names: list[str | None] = [None] * compiled.groups
        for name, group in compiled.groupindex.items():
            names[group - 1] = name
        slots = [name or f"_group{number}" for number, name in enumerate(names, start=1)]
        named = [name for name in names if name]

        anchored = _literal(rf"\A(?:{pattern})\z")
        alias = f"m{index}"
        if slots:
            slot_list = ", ".join(_literal(slot) for slot in slots)
            value = f"regexp_extract(raw_line, {anchored}, [{slot_list}])"
        else:
            value = "{'_matched': TRUE}"
        # The full-match test is a cheap DFA pass; extraction only runs on a hit.
        extracts.append(
            f"CASE WHEN regexp_full_match(raw_line, {anchored}) THEN {value} END AS {alias}"
        )

        filled = " + ".join(
            f"({_trim(f'{alias}.{quote_identifier(name)}')} <> '')::INTEGER" for name in named
        ) or "0"
        scores.append(f"CASE WHEN {alias} IS NOT NULL THEN {filled} ELSE -1 END")

        for name in named:
            if name in picks:
                picks[name].append(f"WHEN {index} THEN {_trim(f'{alias}.{quote_identifier(name)}')}")

    outputs = []
    for column in columns:
        quoted = quote_identifier(column)
        chosen = f"CASE best {' '.join(picks[column])} END" if picks[column] else "NULL"
        if column == "ts_order":
            expression = "line_no"
        elif column == "tag":
            expression = f"CASE WHEN top < 0 THEN 'stdout' ELSE COALESCE(NULLIF({chosen}, ''), 'stdout') END"
        elif column == "message":
            expression = f"CASE WHEN top < 0 THEN raw_line ELSE COALESCE({chosen}, '') END"
        else:
            expression = f"CASE WHEN top < 0 THEN NULL ELSE NULLIF({chosen}, '') END"
        outputs.append(f"{expression} AS {quoted}")

    matched = f"SELECT line_no, raw_line, {', '.join(extracts)} FROM {source}"
    scored = (
        f"SELECT *, list_max(scores) AS top, list_position(scores, list_max(scores)) AS best "
        f"FROM (SELECT *, [{', '.join(scores)}] AS scores FROM ({matched}))"
    )
    return f"SELECT line_no, {', '.join(outputs)}, raw_line FROM ({scored})"


def _progress(count: int) -> None:
    print(f"\rRead {count:,} lines", end="", file=sys.stderr, flush=True)


def stage_lines(connection: duckdb.DuckDBPyConnection, log_path: str) -> int:
    """Load every line of the file into the TEMP table LINES_TABLE(line_no, raw_line)."""
    connection.execute(f"CREATE OR REPLACE TEMP TABLE {LINES_TABLE} (line_no BIGINT, raw_line VARCHAR)")
    insert = (
        f"INSERT INTO {LINES_TABLE} "
        "SELECT ?::BIGINT + generate_subscripts(l, 1) - 1, unnest(l) "
        "FROM (SELECT string_split(content, chr(10)) AS l FROM read_text(?))"
    )
    count = 0

    with tempfile.TemporaryDirectory(prefix="logdb-") as directory:
        chunk_path = str(Path(directory) / "chunk.txt")

        def flush(lines: list[str]) -> None:
            # Lines never contain \n or \r here, so \n-joining is lossless.
            with open(chunk_path, "w", encoding="utf-8", newline="\n") as chunk:
                chunk.write("\n".join(lines))
            connection.execute(insert, [count - len(lines) + 1, chunk_path])
            _progress(count)

        lines: list[str] = []
        for line in iter_lines(log_path):
            lines.append(line)
            count += 1
            if len(lines) == CHUNK_LINES:
                flush(lines)
                lines = []
        if lines:
            flush(lines)

    print(file=sys.stderr)
    return count


def make_database(config: dict, input_path: str, output_path: str, force: bool = False) -> int:
    table = config["table"]
    patterns = config["parse"]["regex"]
    columns = column_names(table["columns_sql"])
    name = quote_identifier(table["name"])
    target = ", ".join(quote_identifier(column) for column in ["line_no", *columns, "raw_line"])

    connection = connect(output_path)
    try:
        if rejected := unsupported_patterns(connection, patterns):
            raise ValueError("DuckDB (RE2) cannot run these regexes:\n" + "\n".join(rejected))

        exists = connection.execute(
            "SELECT 1 FROM information_schema.tables WHERE table_schema = 'main' AND table_name = ?",
            [table["name"]],
        ).fetchone()
        if exists and not force:
            raise FileExistsError(f"Table already exists: {table['name']} (pass --force to rebuild it)")

        count = stage_lines(connection, input_path)
        print("Parsing...", file=sys.stderr, flush=True)

        connection.execute("BEGIN TRANSACTION")
        connection.execute(f"DROP TABLE IF EXISTS {name}")
        connection.execute(
            f"CREATE TABLE {name} (line_no BIGINT PRIMARY KEY, "
            f"{table['columns_sql'].strip().rstrip(',')}, raw_line TEXT NOT NULL)"
        )
        connection.execute(f"INSERT INTO {name} ({target}) {build_select(patterns, columns, LINES_TABLE)}")
        connection.execute("COMMIT")
    finally:
        connection.close()

    print(f"Imported {count:,} lines into table {table['name']!r}", file=sys.stderr)
    return count
