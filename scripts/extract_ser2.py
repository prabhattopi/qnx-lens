"""Extract framed Base64 artifacts captured from QNX 8.0 QEMU COM2 (/dev/ser2)."""

from __future__ import annotations

import base64
import re
import sys
from pathlib import Path

BLOCK_RE = re.compile(
    r"===QNX_LENS_BEGIN:([^\r\n=]+)===\s*(.*?)\s*===QNX_LENS_END:\1===",
    re.DOTALL,
)


def extract_artifacts(ser2_log: Path, out_dir: Path) -> list[Path]:
    raw_text = ser2_log.read_text(encoding="utf-8", errors="ignore")
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for match in BLOCK_RE.finditer(raw_text):
        filename = Path(match.group(1).strip()).name
        b64_payload = re.sub(r"\s+", "", match.group(2))
        decoded = base64.b64decode(b64_payload)
        dest = out_dir / filename
        dest.write_bytes(decoded)
        written.append(dest)
        print(f"[extract_ser2] Extracted {dest} ({len(decoded):,} bytes)")

    return written


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: python extract_ser2.py <ser2_log_path> <output_dir>")
        return 1

    ser2_log = Path(sys.argv[1])
    out_dir = Path(sys.argv[2])
    if not ser2_log.exists():
        print(f"[extract_ser2] Error: {ser2_log} not found")
        return 1

    written = extract_artifacts(ser2_log, out_dir)
    if not written:
        print("[extract_ser2] Warning: no framed QNX-LENS artifacts found in ser2 log.")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
