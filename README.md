# LogDB

LogDB imports large diagnostic logs into DuckDB and returns structured, bounded
JSON evidence for people and AI agents to analyze.

```text
input log → type-specific parser → DuckDB table → generic query commands
```

The repository **is** an agent skill: `SKILL.md` tells the agent how to use it,
and the Python code under `scripts/` runs straight from the skill folder. There
is no package to install, so the instructions and the code always share one
version.

Supported log types: `text`: any line-based text log, parsed by an ordered list of
regexes. The default regexes cover Android dumpstate / bugreport, logcat, kernel
(dmesg) and syslog lines; edit the config for other formats.

## Install

Requirements: Python 3.11+, `git`, and `pip` access to `duckdb` (the only dependency).

```bash
git clone https://github.com/ngcix/log-db.git ~/.agents/skills/log-db
python -m pip install -r ~/.agents/skills/log-db/requirements.txt
```

Clone into whichever skills directory your agent reads (for example
`~/.claude/skills/log-db` for Claude Code). On Windows, use `py` if `python` is
not found.

Update:

```bash
git -C ~/.agents/skills/log-db pull
```

If the dependencies are missing, `scripts/run.py` prints the exact
`pip install` command for the interpreter you ran it with.

## Usage

```bash
LOGDB="python ~/.agents/skills/log-db/scripts/run.py"

$LOGDB make -i dumpstate.log -o case.duckdb
$LOGDB inspect case.duckdb
$LOGDB search case.duckdb -c level E -c tag ActivityManager -r 50
$LOGDB next case.duckdb -l 2523 -r 20
$LOGDB previous case.duckdb -l 2523 -r 20
$LOGDB query case.duckdb "SELECT tag, count(*) n FROM text GROUP BY tag ORDER BY n DESC" -r 20
```

- Read commands open the database read-only and print one JSON object on
  stdout: `columns`, `rows`, `row_count`, `truncated`. Bound output with `-r`.
- Progress, timing and errors go to stderr.
- `make` refuses to overwrite an existing table unless `--force` is given.
- `make` runs the parsing regexes inside DuckDB (RE2, multi-threaded), so they
  must be RE2-compatible: no lookaround, no backreferences.

Parsing is configured in `~/.logdb/config.toml` (table schema and ordered
regexes), created with defaults on first use. See
[references/make.md](references/make.md) and
[references/query.md](references/query.md).

## Development

```bash
python -m pip install -r requirements.txt pytest
python -m pytest
```

`pip install -e .` also works and adds a `logdb` command, but it is not needed
to use the skill.

When releasing, bump `__version__` in `scripts/logdb/__init__.py` and `version`
in `SKILL.md` together (a test checks they agree), then tag `vX.Y.Z`.

## Layout

```text
SKILL.md                  Agent entry point
references/               Detailed docs the agent reads on demand
scripts/run.py            Launcher: dependency check, then CLI
scripts/logdb/
  cli.py                  Commands and arguments
  config.py               Default schema and regexes; TOML loading and validation
  importer.py             Line staging and regex parsing inside DuckDB
  query.py                Read-only queries and JSON output
tests/
```

## License

Apache License 2.0. See [LICENSE](LICENSE).
