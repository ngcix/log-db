import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import duckdb

from logdb import __version__
from logdb.config import DEFAULT_TABLE, config_path, load_config, write_default_config
from logdb.importer import make_database
from logdb.query import (
    QueryResult,
    format_json,
    get_tables,
    run_next,
    run_previous,
    run_query,
    run_search,
)

ERRORS = (duckdb.Error, OSError, ValueError)


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _fail(error: Exception) -> int:
    print(f"error: {error}", file=sys.stderr)
    return 1


def _print_result(handler: Callable[[], QueryResult]) -> int:
    """Print a read command's result as JSON on stdout."""
    try:
        result = handler()
    except ERRORS as error:
        return _fail(error)
    print(format_json(result))
    if result.truncated:
        print("output truncated; increase --rows to see more", file=sys.stderr)
    return 0


def cmd_make(args: argparse.Namespace) -> int:
    if not Path(args.input).is_file():
        return _fail(FileNotFoundError(f"Input file not found: {args.input}"))
    start = time.time()
    try:
        make_database(load_config(), args.input, args.output, force=args.force)
    except ERRORS as error:  # FileExistsError is an OSError
        return _fail(error)
    print(f"Execution time: {timedelta(seconds=time.time() - start)}", file=sys.stderr)
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    return _print_result(lambda: run_search(
        args.database, args.table, args.column,
        max_rows=args.rows, from_line=args.from_line, to_line=args.to_line,
    ))


def cmd_next(args: argparse.Namespace) -> int:
    return _print_result(lambda: run_next(args.database, args.table, args.line, args.column, max_rows=args.rows))


def cmd_previous(args: argparse.Namespace) -> int:
    return _print_result(lambda: run_previous(args.database, args.table, args.line, args.column, max_rows=args.rows))


def cmd_query(args: argparse.Namespace) -> int:
    return _print_result(lambda: run_query(args.database, args.sql, max_rows=args.rows))


def cmd_inspect(args: argparse.Namespace) -> int:
    try:
        tables = get_tables(args.database)
    except ERRORS as error:
        return _fail(error)
    print(json.dumps({"tables": tables, "count": len(tables)}, ensure_ascii=False))
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    path = config_path()
    if args.action == "path":
        print(path)
        return 0
    if args.action == "init":
        try:
            print(f"Generated: {write_default_config()}")
        except OSError as error:
            return _fail(error)
        return 0

    if not path.exists():
        write_default_config()
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(path)], check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        return _fail(OSError(f"Failed to open {path}: {error}"))
    return 0


def cmd_version(args: argparse.Namespace) -> int:
    print(f"logdb {__version__}")
    return 0


def parser_builder() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="logdb")
    commands = parser.add_subparsers(dest="cmd", required=True)

    def command(name: str, handler: Callable[[argparse.Namespace], int], help_text: str) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help_text)
        sub.set_defaults(func=handler)
        return sub

    def reader(name: str, handler: Callable[[argparse.Namespace], int], help_text: str) -> argparse.ArgumentParser:
        sub = command(name, handler, help_text)
        sub.add_argument("database", help="Path to the DuckDB database")
        sub.add_argument("--table", default=DEFAULT_TABLE, help=f"Table to read (default: {DEFAULT_TABLE})")
        sub.add_argument(
            "-c", "--column", action="append", nargs=2, metavar=("COLUMN", "REGEX"), default=[],
            help="Case-insensitive regex filter on a column; repeat to AND filters",
        )
        sub.add_argument("-r", "--rows", type=_positive_int, default=100, help="Maximum rows (default: 100)")
        return sub

    make = command("make", cmd_make, "Import a text log into a DuckDB database")
    make.add_argument("-i", "--input", required=True, help="Path to the input log file")
    make.add_argument("-o", "--output", required=True, help="Path to the output DuckDB database")
    make.add_argument("-f", "--force", action="store_true", help="Rebuild the table if it already exists")

    search = reader("search", cmd_search, "Search records in line order")
    search.add_argument("--from", dest="from_line", type=int, help="Start line number (inclusive)")
    search.add_argument("--to", dest="to_line", type=int, help="End line number (inclusive)")

    for name, handler, help_text in (
        ("next", cmd_next, "Records after a line, nearest first"),
        ("previous", cmd_previous, "Records before a line, nearest first"),
    ):
        reader(name, handler, help_text).add_argument(
            "-l", "--line", required=True, type=int, help="Reference line number"
        )

    query = command("query", cmd_query, "Run one read-only SQL statement")
    query.add_argument("database", help="Path to the DuckDB database")
    query.add_argument("sql", help="One read-only SQL statement")
    query.add_argument("-r", "--rows", type=_positive_int, default=100, help="Maximum rows (default: 100)")

    inspect = command("inspect", cmd_inspect, "List tables, columns and row counts")
    inspect.add_argument("database", help="Path to the DuckDB database")

    config = command("config", cmd_config, "Show, reset or edit the parsing config")
    config.add_argument("action", choices=("path", "init", "open"),
                        help="path: print its location; init: reset to defaults; open: edit it")

    command("version", cmd_version, "Show version information")
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = parser_builder().parse_args(argv)
    except SystemExit as error:
        return int(error.code) if error.code is not None else 1
    return int(args.func(args))
