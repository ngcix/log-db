"""Entry point for running LogDB straight from the skill folder.

    python <skill_dir>/scripts/run.py <command> ...

No install of LogDB itself is needed; only DuckDB (requirements.txt).
"""
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
REQUIREMENTS = SCRIPTS_DIR.parent / "requirements.txt"


def _check_dependencies() -> None:
    if sys.version_info < (3, 11):
        sys.exit(f"error: Python 3.11 or newer is required (found {sys.version.split()[0]})")

    try:
        import duckdb  # noqa: F401
    except ImportError:
        print(
            "error: missing Python package: duckdb\n"
            "Install it into this interpreter with:\n"
            f'  "{sys.executable}" -m pip install -r "{REQUIREMENTS}"',
            file=sys.stderr,
        )
        sys.exit(3)


if __name__ == "__main__":
    _check_dependencies()
    sys.path.insert(0, str(SCRIPTS_DIR))
    from logdb.cli import main

    raise SystemExit(main())
