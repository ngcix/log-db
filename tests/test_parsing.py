"""Line splitting and field extraction on awkward input."""
import duckdb

from logdb.cli import main
from logdb.importer import iter_lines

LINES = [
    b"12-14 10:00:00.123--BtGatt -- connect start",
    b"12-14 10:00:00.124--Tag",
    b"<6>[   12.345678] usb 1-1: new high-speed USB device",
    b"[   13.000001] no tag here",
    b"<6>[17909.982334][ T1426] Task-Turbo: kernel line with thread id",
    b"[13.5] [cpu0]: bracket tag rejected",
    b"Dec 14 10:00:01 host sshd[123]: Accepted key",
    b"Dec 14 10:00:01 host cron: job done",
    b"[2026-12-14 10:00:02.000] [info] [Network] link up",
    b" 1234/ 5678/BINDER/E/ proc   / transaction failed",
    b"12-14 10:00:03.000 W/ActivityManager( 1000): Slow operation",
    b"12-14 10:00:03.001 E/Tag: no pid",
    b"12-14 10:00:04.000  1000  200  300 E ActivityManager: ANR in com.example, \"quoted\"",
    b"12-14 10:00:04.001  1000  200  300 I    : empty tag",
    b"12-14 10:00:04.002  1000  200  300 D Tag:",
    b"12-14 10:00:05.000   200   300 I WifiService: connected\tssid=lab",
    b"12-14 10:00:05.001   200   300 I Spaced Tag Name  :   padded message   ",
    b"",
    b"   ",
    b"\t\tindented continuation",
    b"bad utf8 \xff\xfe here",
    b"nul\x00byte",
    b"unicode \xe2\x80\x94 dash \xe3\x80\x80 ideographic space",
    b"12-14 10:00:06.000  1000  200  300 E Big: " + b"x" * 3_000_000,
    b"no line ending at end",
]
# CRLF after line 6, a lone CR inside line 9 (splits it), no final newline.
RAW = b"\n".join(LINES[:6]) + b"\r\n" + b"\n".join(LINES[6:9]) + b"\rlone-cr split\n" + b"\n".join(LINES[9:])

COLUMNS = "line_no, log_date, log_time, level, uid, pid, tid, tag, message"
EXPECTED = {
    1: (1, "12-14", "10:00:00.123", None, None, None, None, "BtGatt", "connect start"),
    2: (2, "12-14", "10:00:00.124", None, None, None, None, "Tag", ""),
    3: (3, None, "12.345678", None, None, None, None, "usb 1-1", "new high-speed USB device"),
    4: (4, None, "13.000001", None, None, None, None, "stdout", "no tag here"),
    5: (5, None, "17909.982334", None, None, None, "1426", "Task-Turbo", "kernel line with thread id"),
    6: (6, None, "13.5", None, None, None, None, "stdout", "[cpu0]: bracket tag rejected"),
    7: (7, "Dec 14", "10:00:01", None, None, "123", None, "sshd", "Accepted key"),
    9: (9, "2026-12-14", "10:00:02.000", None, None, None, None, "Network", "link up"),
    10: (10, None, None, None, None, None, None, "stdout", "lone-cr split"),
    11: (11, None, None, "E", None, "1234", "5678", "BINDER", "transaction failed"),
    12: (12, "12-14", "10:00:03.000", "W", None, "1000", None, "ActivityManager", "Slow operation"),
    14: (14, "12-14", "10:00:04.000", "E", "1000", "200", "300", "ActivityManager", 'ANR in com.example, "quoted"'),
    15: (15, "12-14", "10:00:04.001", "I", "1000", "200", "300", "stdout", "empty tag"),
    16: (16, "12-14", "10:00:04.002", "D", "1000", "200", "300", "Tag", ""),
    17: (17, "12-14", "10:00:05.000", "I", None, "200", "300", "WifiService", "connected\tssid=lab"),
    18: (18, "12-14", "10:00:05.001", "I", None, "200", "300", "Spaced Tag Name", "padded message"),
    19: (19, None, None, None, None, None, None, "stdout", ""),
    20: (20, None, None, None, None, None, None, "stdout", "   "),
    23: (23, None, None, None, None, None, None, "stdout", "nul\x00byte"),
}


def build(tmp_path, raw):
    log = tmp_path / "mixed.log"
    log.write_bytes(raw)
    db = tmp_path / "case.duckdb"
    assert main(["make", "-i", str(log), "-o", str(db)]) == 0
    with duckdb.connect(str(db), read_only=True) as connection:
        rows = connection.execute(f"SELECT {COLUMNS}, raw_line FROM text ORDER BY line_no").fetchall()
    return log, rows


def test_every_line_is_kept_verbatim(tmp_path):
    log, rows = build(tmp_path, RAW)
    assert [row[-1] for row in rows] == list(iter_lines(str(log)))
    assert [row[0] for row in rows] == list(range(1, len(rows) + 1))
    assert len(rows) == len(LINES) + 1  # the lone CR adds one line
    assert len(rows[24][-1]) > 3_000_000
    assert "�" in rows[21][-1]


def test_fields(tmp_path):
    _, rows = build(tmp_path, RAW)
    for line_no, expected in EXPECTED.items():
        assert rows[line_no - 1][:-1] == expected


def test_empty_and_blank_files(tmp_path):
    (tmp_path / "empty").mkdir()
    (tmp_path / "blank").mkdir()
    assert build(tmp_path / "empty", b"")[1] == []
    assert [row[-1] for row in build(tmp_path / "blank", b"\n")[1]] == [""]
