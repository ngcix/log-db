# Querying a database

All read commands open the database read-only and print JSON on stdout:

```json
{"columns": ["line_no", "..."], "rows": [{"line_no": 1, "...": "..."}], "row_count": 1, "truncated": false}
```

`truncated: true` means more rows matched than `--rows` allowed.

## Commands

`search`, `next` and `previous` read table `text` unless `--table NAME` is given.

| Command | Purpose | Key options |
|---|---|---|
| `inspect DB` | Tables, columns (name, type) and row counts | |
| `search DB` | Filtered rows in line order | `-c COL REGEX` (repeatable, AND), `--from N`, `--to N`, `-r N` |
| `next DB -l N` | Rows after line N, nearest first | `-c COL REGEX`, `-r N` |
| `previous DB -l N` | Rows before line N, nearest first (descending) | `-c COL REGEX`, `-r N` |
| `query DB "SQL"` | One read-only SQL statement | `-r N` |

- `-c` filters are case-insensitive regular expressions (RE2 syntax) applied to
  the column cast to text. Use `^...$` for an exact match: `-c level "^E$"`.
- `next`/`previous` accept the same `-c` filters, e.g. the next error after a
  line: `next DB -l 2523 -c level "^E$" -r 1`.

## Useful SQL patterns

```sql
-- Which tags produce the most errors
SELECT tag, count(*) AS n FROM text WHERE level IN ('E','F')
GROUP BY tag ORDER BY n DESC LIMIT 20;

-- First and last occurrence of a message
SELECT min(line_no), max(line_no), count(*) FROM text
WHERE regexp_matches(message, 'FATAL EXCEPTION', 'i');

-- Crash blocks: the error line plus the following lines of the same pid
SELECT line_no, pid, tag, message FROM text
WHERE line_no BETWEEN 2523 AND 2560 AND pid = '1234' ORDER BY line_no;

-- Activity of one process over time
SELECT log_time, level, tag, message FROM text
WHERE pid = '1234' ORDER BY line_no LIMIT 100;

-- Log volume per minute (log_time is text such as 10:00:01.123)
SELECT substr(log_time, 1, 5) AS minute, count(*) FROM text
WHERE log_time IS NOT NULL GROUP BY minute ORDER BY minute;
```

Only one statement per call; statements that modify the database fail because
the connection is read-only.
