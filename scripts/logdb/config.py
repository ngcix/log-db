"""Configuration: table schema and parsing regexes, in one TOML file.

Default location ~/.logdb/config.toml; the LOGDB_CONFIG environment variable
points elsewhere. The file is written with defaults on first use.
"""
from pathlib import Path
from typing import Any
import os
import re
import tomllib

DEFAULT_TABLE = "text"

COLUMNS = """
    log_date      VARCHAR,
    log_time      VARCHAR,
    ts_order      BIGINT NOT NULL,
    level         VARCHAR(1),
    uid           VARCHAR,
    pid           VARCHAR,
    tid           VARCHAR,
    tag           VARCHAR NOT NULL,
    message       TEXT NOT NULL,
"""

REGEX = [
    r"^(?P<log_date>\d{2}-\d{2})\s+(?P<log_time>\d{2}:\d{2}:\d{2}\.\d+)--(?P<tag>\S+)(?:\s+(?:--|:)\s*)?(?P<message>.*)$",

    # kernel / dmesg: "<6>[  12.345678] tag: msg", optional "[T1234]" thread or "[C3]" cpu
    r"^(?:<\d+>)?\[(?P<log_time>\s*\d+\.\d+)\](?:\[\s*(?:T(?P<tid>\d+)|C\d+)\])?\s+"
    r"(?:(?P<tag>[^:\[][^:]*):\s+)?(?P<message>.*)$",

    r"^(?P<log_date>[A-Z][a-z]{2} \S+)\s+(?P<log_time>\S+)\s+\S+\s+"
    r"(?P<tag>[^\s\[]+)(?:\[(?P<pid>\d+)\])?:\s*(?P<message>.*)$",

    r"^\[(?P<log_date>\S+)\s+(?P<log_time>\S+)\]\s+\[[^\]]*\]\s+"
    r"\[(?P<tag>[^\]]*)\]\s+(?P<message>.*)$",

    r"^\s*(?P<pid>\d+)/\s*(?P<tid>\d+)/(?P<tag>[A-Z]+)/"
    r"(?P<level>[A-Z])/\s*[^/]+/\s*(?P<message>.*)$",

    r"^(?P<log_date>\S+)\s+(?P<log_time>\S+)\s+(?P<level>[A-Z])/"
    r"(?P<tag>[^(:\s]+)(?:\(\s*(?P<pid>\d+)\))?:\s*(?P<message>.*)$",

    r"^(?P<log_date>\S+)\s+(?P<log_time>\S+)\s+(?P<uid>\S+)\s+"
    r"(?P<pid>\S+)\s+(?P<tid>\S+)\s+(?P<level>[A-Z])\s+"
    r"(?P<tag>[^:]*?)\s*:\s*(?P<message>.*)$",

    r"^(?P<log_date>\S+)\s+(?P<log_time>\S+)\s+(?P<pid>\S+)\s+"
    r"(?P<tid>\S+)\s+(?P<level>[A-Z])\s+(?P<tag>[^:]*?)\s*:\s*"
    r"(?P<message>.*)$",
]


def config_path() -> Path:
    override = os.environ.get("LOGDB_CONFIG")
    return Path(override).expanduser() if override else Path.home() / ".logdb" / "config.toml"


def default_config() -> str:
    regex_lines = [f"  '''{pattern}'''," for pattern in REGEX]
    return "\n".join([
        "# LogDB parsing config. Regexes must be valid in both Python and RE2:",
        "# named groups (?P<column>...), no lookaround, no backreferences.",
        "",
        "[table]",
        f'name = "{DEFAULT_TABLE}"',
        'columns_sql = """',
        COLUMNS.strip(),
        '"""',
        "",
        "[parse]",
        "regex = [",
        *regex_lines,
        "]",
        "",
    ])


def write_default_config() -> Path:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(default_config(), encoding="utf-8")
    return path


def column_names(columns_sql: str) -> list[str]:
    """Ordered column names from a SQL column list."""
    names = []
    for definition in columns_sql.split(","):
        match = re.match(r'\s*(?:"([^"]+)"|(\w+))', definition)
        if match:
            names.append(match.group(1) or match.group(2))
    return [name for name in names if name not in ("line_no", "raw_line")]


def load_config() -> dict[str, Any]:
    """Load and validate the config, creating the default one when absent."""
    path = config_path()
    if not path.exists():
        write_default_config()

    with path.open("rb") as config_file:
        config = tomllib.load(config_file)

    table = config.get("table", {})
    if not table.get("name") or not table.get("columns_sql"):
        raise ValueError(f"{path}: [table] needs name and columns_sql")
    patterns = config.get("parse", {}).get("regex")
    if not patterns:
        raise ValueError(f"{path}: [parse] needs a regex list")

    columns = set(column_names(table["columns_sql"]))
    for pattern in patterns:
        try:
            groups = set(re.compile(pattern).groupindex)
        except re.error as error:
            raise ValueError(f"{path}: invalid regex {pattern!r}: {error}") from error
        if unknown := groups - columns:
            raise ValueError(f"{path}: regex groups {sorted(unknown)} are not table columns: {pattern}")
    return config
