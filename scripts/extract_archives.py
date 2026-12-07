#!/usr/bin/env python3
"""Archive aus einem Pod-Log zusammensetzen (ARENA-ARCHIVE / ARENA-CHUNK / ARENA-ARCHIVE-END, siehe pod.sh).

Usage: scripts/extract_archives.py <log> [<zielordner>]

Doppelte Zeilen (z. B. nach erneutem Verbinden) sind egal. Schreibt nur vollständige Archive mit passender
SHA-256 und legt daneben <archiv>.sha256 ab. Vorhandene Dateien werden nie überschrieben.
Exit 0, wenn alle gefundenen Archive vollständig und korrekt sind, sonst 1.
"""
import base64
import hashlib
import re
import sys
from pathlib import Path

CHUNK = re.compile(r"ARENA-CHUNK (\S+) (\d+)/(\d+) (\S+)$")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    log = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(".")
    out.mkdir(parents=True, exist_ok=True)
    heads: dict[str, tuple[str, int]] = {}
    chunks: dict[str, dict[int, str]] = {}
    with log.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if line.startswith("ARENA-ARCHIVE "):
                parts = line.split()
                if len(parts) == 5:
                    heads[parts[1]] = (parts[2], int(parts[4]))
            elif m := CHUNK.search(line):
                chunks.setdefault(m.group(1), {})[int(m.group(2))] = m.group(4)
    ok = True
    for name, (sha, n) in sorted(heads.items()):
        target = out / name
        if target.exists():
            print(f"{name}: schon vorhanden")
            continue
        have = chunks.get(name, {})
        missing = [i for i in range(1, n + 1) if i not in have]
        if missing:
            print(f"{name}: unvollständig ({n - len(missing)}/{n} Stücke)")
            ok = False
            continue
        data = base64.b64decode("".join(have[i] for i in range(1, n + 1)))
        if hashlib.sha256(data).hexdigest() != sha:
            print(f"{name}: SHA-256 FALSCH")
            ok = False
            continue
        target.write_bytes(data)
        (out / f"{name}.sha256").write_text(f"{sha}  {name}\n", encoding="utf-8")
        print(f"{name}: OK ({len(data)} Bytes)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
