import pytest


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Keep every test away from the real ~/.logdb/config.toml."""
    path = tmp_path / "config.toml"
    monkeypatch.setenv("LOGDB_CONFIG", str(path))
    return path


SAMPLE_LINES = [
    "12-14 10:00:00.123  1000  200  300 E ActivityManager: ANR in com.example, \"quoted\"",
    "",
    "12-14 10:00:01.000  1000  200  301 I WifiService: connected\tssid=lab",
    "[  12.345678] kernel: usb 1-1: new device",
    "this line matches nothing",
    "12-14 10:00:02.500  1000  201  302 W ActivityManager: slow operation",
]


@pytest.fixture
def sample_log(tmp_path):
    path = tmp_path / "sample.log"
    path.write_text("\n".join(SAMPLE_LINES) + "\n", encoding="utf-8")
    return path
