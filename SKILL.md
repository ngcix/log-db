---
name: log-db
description: Import large line-based text logs (Android dumpstate / bugreport, logcat, kernel dmesg, syslog, or any format described by regexes) into a DuckDB database, then search, page around a line, and run SQL over them with bounded JSON output. Use when a log is too big to read directly, or when analyzing errors, crashes, ANRs, timelines or root causes in a log file.
version: 1.0.0
---

# LogDB

Turns a log file into a DuckDB table (one row per input line) so you can pull
out only the evidence you need instead of reading the whole file.

```text
log file → make → case.duckdb → inspect / search / next / previous / query → JSON
```

## Running the tool

The code ships inside this skill. Run it with Python 3.11+, no install of LogDB
itself is needed. `<skill_dir>` below is the directory containing this file.

```bash
python <skill_dir>/scripts/run.py version
```

- If it prints `missing Python packages`, run the `pip install -r ...` command it
  prints (it targets the same interpreter), then retry. If pip has no network
  access, report that to the user and stop.
- On Windows, use `py` if `python` is not found.
- Below, `logdb` is short for `python <skill_dir>/scripts/run.py`.

## Workflow

1. **Build the database** (once per log; takes seconds to minutes for large files):
   ```bash
   logdb make -i path/to/dumpstate.log -o case.duckdb
   ```
   If the table already exists, the command fails; add `--force` only to rebuild it.
2. **Inspect** the tables, columns and row counts:
   ```bash
   logdb inspect case.duckdb
   ```
3. **Search** with case-insensitive regex filters per column (repeat `-c` to AND them):
   ```bash
   logdb search case.duckdb -c level E -c tag ActivityManager -r 50
   logdb search case.duckdb -c message "ANR in" --from 1000 --to 5000
   ```
4. **Read context** around a line found by search:
   ```bash
   logdb previous case.duckdb -l 2523 -r 20   # nearest first
   logdb next     case.duckdb -l 2523 -r 20
   ```
5. **Aggregate with SQL** (one read-only statement):
   ```bash
   logdb query case.duckdb "SELECT tag, count(*) n FROM text WHERE level='E' GROUP BY tag ORDER BY n DESC" -r 30
   ```

## Output

Read commands print one JSON object on stdout:
`{"columns": [...], "rows": [{...}], "row_count": N, "truncated": bool}`.
Messages, progress and errors go to stderr; a non-zero exit code means failure.

## Rules

- Read commands use table `text` by default; pass `--table NAME` for another.
- Always bound output with `-r/--rows` (default 100). Start small (20–50) and
  narrow filters rather than raising `--rows` when `truncated` is true.
- `line_no` is the 1-based line number in the original file; cite it as
  evidence and use it to navigate.
- Prefer selecting the columns you need in `query` (`raw_line` duplicates the
  parsed columns).
- Lines that match no pattern are kept with `tag = 'stdout'` and the whole line
  in `message`.

## References

- [references/make.md](references/make.md): table schema, parsing regexes,
  editing the config, rebuilding.
- [references/query.md](references/query.md): all query options and useful SQL
  patterns for log analysis.
- Update the skill: `git -C <skill_dir> pull`.
