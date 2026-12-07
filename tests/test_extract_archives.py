import base64
import hashlib
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "extract_archives.py"


def _log_lines(name: str, data: bytes, n: int) -> list[str]:
    b64 = base64.b64encode(data).decode()
    size = -(-len(b64) // n)
    parts = [b64[i * size:(i + 1) * size] for i in range(n)]
    sha = hashlib.sha256(data).hexdigest()
    return ([f"ARENA-ARCHIVE {name} {sha} {len(data)} {n}"]
            + [f"ARENA-CHUNK {name} {i}/{n} {p}" for i, p in enumerate(parts, 1)]
            + [f"ARENA-ARCHIVE-END {name}"])


def _run(log: Path, out: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), str(log), str(out)], capture_output=True, text=True)


def test_extract_with_duplicates_and_noise(tmp_path):
    data = bytes(range(256)) * 50
    lines = _log_lines("a.tar.gz", data, 3)
    # Neuverbinden: Überlappung doppelt, dazwischen andere Ausgaben
    log = tmp_path / "pod.log"
    log.write_text("\n".join(["noise"] + lines[:3] + ["##### [capture] verbunden"] + lines[1:] + ["x"]) + "\n")
    r = _run(log, tmp_path / "out")
    assert r.returncode == 0, r.stdout
    assert (tmp_path / "out" / "a.tar.gz").read_bytes() == data
    assert (tmp_path / "out" / "a.tar.gz.sha256").exists()


def test_extract_incomplete_fails(tmp_path):
    lines = _log_lines("b.tar.gz", b"hello world" * 100, 3)
    log = tmp_path / "pod.log"
    log.write_text("\n".join(lines[:2] + lines[3:]) + "\n")   # Stück 2 fehlt
    r = _run(log, tmp_path / "out")
    assert r.returncode == 1 and "unvollständig" in r.stdout
    assert not (tmp_path / "out" / "b.tar.gz").exists()
