import json
import re
import subprocess
import sys
from pathlib import Path

import logdb
from logdb.cli import main

ROOT = Path(__file__).resolve().parent.parent


def make_db(sample_log, tmp_path, *extra):
    db = tmp_path / "case.duckdb"
    return main(["make", "-i", str(sample_log), "-o", str(db), *extra]), db


def read_json(capsys, argv):
    assert main(argv) == 0
    return json.loads(capsys.readouterr().out)


def test_make_creates_config_and_table(sample_log, tmp_path, capsys, isolated_config):
    code, db = make_db(sample_log, tmp_path)
    assert code == 0
    assert isolated_config.exists()

    table = read_json(capsys, ["inspect", str(db)])["tables"][0]
    assert (table["name"], table["row_count"]) == ("text", 6)
    names = [c["name"] for c in table["columns"]]
    assert names[0] == "line_no" and names[-1] == "raw_line"


def test_make_refuses_existing_table_without_force(sample_log, tmp_path, capsys):
    make_db(sample_log, tmp_path)
    code, db = make_db(sample_log, tmp_path)
    assert code == 1
    assert "--force" in capsys.readouterr().err
    assert make_db(sample_log, tmp_path, "--force")[0] == 0
    assert read_json(capsys, ["inspect", str(db)])["tables"][0]["row_count"] == 6


def test_search_next_previous(sample_log, tmp_path, capsys):
    _, db = make_db(sample_log, tmp_path)
    capsys.readouterr()

    found = read_json(capsys, ["search", str(db), "-c", "tag", "activitymanager"])
    assert [r["line_no"] for r in found["rows"]] == [1, 6]
    assert found["rows"][0]["level"] == "E"

    ranged = read_json(capsys, ["search", str(db), "--table", "text", "--from", "2", "--to", "4"])
    assert [r["line_no"] for r in ranged["rows"]] == [2, 3, 4]

    after = read_json(capsys, ["next", str(db), "-l", "3", "-r", "2"])
    assert [r["line_no"] for r in after["rows"]] == [4, 5]
    assert after["truncated"] is True

    before = read_json(capsys, ["previous", str(db), "-l", "3"])
    assert [r["line_no"] for r in before["rows"]] == [2, 1]


def test_unknown_column_is_an_error(sample_log, tmp_path, capsys):
    _, db = make_db(sample_log, tmp_path)
    assert main(["search", str(db), "-c", "nope", "x"]) == 1
    assert "Unknown column" in capsys.readouterr().err


def test_query_is_read_only_and_single_statement(sample_log, tmp_path, capsys):
    _, db = make_db(sample_log, tmp_path)
    capsys.readouterr()

    result = read_json(capsys, ["query", str(db), "SELECT level, count(*) AS n FROM text GROUP BY level ORDER BY level"])
    assert result["columns"] == ["level", "n"]

    assert main(["query", str(db), "DELETE FROM text"]) == 1
    assert main(["query", str(db), "SELECT 1; SELECT 2"]) == 1


def test_stdout_is_pure_json_for_read_commands(sample_log, tmp_path):
    """Agents parse stdout; progress and timing must stay on stderr."""
    db = tmp_path / "case.duckdb"
    run = [sys.executable, str(ROOT / "scripts" / "run.py")]
    made = subprocess.run([*run, "make", "-i", str(sample_log), "-o", str(db)],
                          capture_output=True, text=True, check=True)
    assert made.stdout == ""
    out = subprocess.run([*run, "query", str(db), "SELECT now() AS t, 1.5::DECIMAL(4,2) AS d"],
                         capture_output=True, text=True, check=True)
    json.loads(out.stdout)


def write_regex(config_path, regex):
    assert main(["config", "init"]) == 0
    text = config_path.read_text(encoding="utf-8")
    config_path.write_text(text.replace("regex = [", f"regex = [\n  '''{regex}''',"), encoding="utf-8")


def test_regex_group_must_be_a_column(sample_log, tmp_path, capsys, isolated_config):
    write_regex(isolated_config, r"^(?P<bogus>.*)$")
    assert make_db(sample_log, tmp_path)[0] == 1
    assert "bogus" in capsys.readouterr().err


def test_non_re2_regex_is_rejected(sample_log, tmp_path, capsys, isolated_config):
    write_regex(isolated_config, r"^(?P<tag>\w+)(?<=X):(?P<message>.*)$")
    assert make_db(sample_log, tmp_path)[0] == 1
    assert "RE2" in capsys.readouterr().err


def test_versions_agree():
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    match = re.search(r"^version:\s*(\S+)", skill, re.M)
    assert match and match.group(1) == logdb.__version__
