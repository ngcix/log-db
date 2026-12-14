# Building a database

```bash
logdb make -i <log file> -o <case.duckdb> [--force]
```

- Every line of the file becomes one row; lines are parsed by the regexes in the
  config. The defaults cover Android dumpstate / bugreport, logcat (threadtime,
  brief, events), kernel (dmesg) and syslog lines. Lines in other formats are
  still imported, unparsed.
- The table is named after the config's `table.name` (default `text`).
- An existing table is never overwritten unless `--force` is given, which
  rebuilds it in one transaction (the old table stays if the import fails).
  Other tables in the same database are untouched.
- Any line length is accepted; invalid UTF-8 becomes U+FFFD; `\n`, `\r\n` and a
  lone `\r` all end a line.
- Progress and timing are printed on stderr.

## Table schema

Every table has these columns, in order:

| Column | Meaning |
|---|---|
| `line_no` | 1-based line number in the input file (primary key) |
| `log_date`, `log_time` | Date / time text as written in the log (not normalized) |
| `ts_order` | Ordering key; currently equals `line_no` |
| `level` | Priority letter: V D I W E F |
| `uid`, `pid`, `tid` | Process / thread identifiers when present |
| `tag` | Log tag; `stdout` when the line matched no regex or had no tag |
| `message` | Message text (the whole line when unmatched) |
| `raw_line` | The original line, untouched |

## Configuration

One file, `~/.logdb/config.toml` (the `LOGDB_CONFIG` environment variable points
elsewhere), created with defaults on first use.

```bash
logdb config path   # print where it is
logdb config open   # open in the default editor
logdb config init   # reset to defaults (overwrites edits)
```

```toml
[table]
name = "text"
columns_sql = """
log_date VARCHAR,
...
message  TEXT NOT NULL,
"""

[parse]
regex = [
  '''^(?P<log_date>\S+)\s+(?P<log_time>\S+)\s+(?P<level>[A-Z])/(?P<tag>[^(:\s]+)...$''',
  # ...
]
```

- `columns_sql` is a DuckDB column list. `line_no` and `raw_line` are added
  automatically; do not list them.
- Each regex uses named groups `(?P<column>...)`, and every group name must be a
  column. A line is matched against every regex as a full match; the one that
  fills the most groups wins, earlier regexes win ties.
- Regexes run in DuckDB's RE2 engine: no lookaround and no backreferences;
  `\d`, `\s` and `\w` match ASCII only. `make` rejects a regex RE2 cannot run.
- Captured values are trimmed; empty values are stored as NULL (except
  `message`, which is never NULL).
- Write regexes inside `'''...'''` (TOML literal strings) so backslashes need no
  escaping.

## Adapting to an unusual log format

1. Look at lines that fell through:
   `logdb search case.duckdb -c tag "^stdout$" -r 20`
2. Add a regex for that format to `parse.regex` (add columns to `columns_sql` if
   needed).
3. Rebuild with `--force` and check again.
