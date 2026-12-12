"""In-memory and disk-backed store for analyzed QNX 8.0 kernel traces."""

from __future__ import annotations

import subprocess
from pathlib import Path
from threading import RLock

from .analyzer import analyze_trace_file, compare_reports
from .config import Settings, get_settings
from .models import TraceAnalysisReport, TraceComparison


class TraceNotFoundError(KeyError):
    """Raised when a requested trace ID is not available."""


class TraceStore:
    """Loads, caches, and indexes `.kev.txt` QNX kernel trace analyses."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._lock = RLock()
        self._cache: dict[str, TraceAnalysisReport] = {}
        self._paths: dict[str, Path] = {}
        self.refresh_index()

    @staticmethod
    def _trace_id_from_path(path: Path) -> str:
        name = path.name
        if name.endswith(".kev.txt"):
            return name[: -len(".kev.txt")]
        if name.endswith(".txt"):
            return name[: -len(".txt")]
        return path.stem

    def refresh_index(self) -> None:
        with self._lock:
            self._paths.clear()
            for folder in (self.settings.sample_traces_dir, self.settings.uploads_dir):
                if not folder.exists():
                    continue
                for p in sorted(folder.glob("*.kev.txt")):
                    tid = self._trace_id_from_path(p)
                    self._paths[tid] = p

    def list_trace_ids(self) -> list[str]:
        self.refresh_index()
        with self._lock:
            return sorted(self._paths.keys())

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()
        self.refresh_index()

    def get_report(self, trace_id: str) -> TraceAnalysisReport:
        with self._lock:
            if trace_id in self._cache:
                return self._cache[trace_id]
            if trace_id not in self._paths:
                self.refresh_index()
            path = self._paths.get(trace_id)
            if path is None or not path.exists():
                raise TraceNotFoundError(f"Trace '{trace_id}' not found")

            pidin_candidate = path.parent / "pidin_snapshot.txt"
            if not pidin_candidate.exists():
                pidin_candidate = self.settings.sample_traces_dir / "pidin_snapshot.txt"
            report = analyze_trace_file(
                path,
                pidin_path=pidin_candidate if pidin_candidate.exists() else None,
            )
            self._cache[trace_id] = report
            return report

    def compare(self, baseline_id: str, candidate_id: str) -> TraceComparison:
        base = self.get_report(baseline_id)
        cand = self.get_report(candidate_id)
        return compare_reports(base, cand)

    def ingest_uploaded_file(self, filename: str, data: bytes) -> tuple[str, TraceAnalysisReport]:
        """Store an uploaded `.kev.txt` or `.kev` trace file and return its analysis."""
        self.settings.uploads_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(filename).name
        if not safe_name:
            raise ValueError("Invalid filename")

        if safe_name.endswith(".kev"):
            kev_path = self.settings.uploads_dir / safe_name
            kev_path.write_bytes(data)
            txt_path = self.settings.uploads_dir / f"{safe_name}.txt"
            self._decode_kev_with_traceprinter(kev_path, txt_path)
        elif safe_name.endswith((".kev.txt", ".txt")):
            norm_name = safe_name if safe_name.endswith(".kev.txt") else f"{Path(safe_name).stem}.kev.txt"
            txt_path = self.settings.uploads_dir / norm_name
            txt_path.write_bytes(data)
        else:
            raise ValueError("Unsupported file extension. Upload a .kev or .kev.txt file.")

        trace_id = self._trace_id_from_path(txt_path)
        with self._lock:
            self._cache.pop(trace_id, None)
            self._paths[trace_id] = txt_path
        return trace_id, self.get_report(trace_id)

    def _decode_kev_with_traceprinter(self, kev_path: Path, out_txt_path: Path) -> None:
        sdp_bat = self.settings.qnx_sdp_dir / "qnxsdp-env.bat"
        if sdp_bat.exists():
            cmd = f'call "{sdp_bat}" >nul && traceprinter -f "{kev_path}" -o "{out_txt_path}"'
            proc = subprocess.run(["cmd.exe", "/c", cmd], capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                raise RuntimeError(f"traceprinter failed: {proc.stderr or proc.stdout}")
            return

        proc = subprocess.run(
            ["traceprinter", "-f", str(kev_path), "-o", str(out_txt_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                "QNX traceprinter is not available on PATH and QNX_SDP_DIR was not found. "
                "Upload a decoded .kev.txt file or set QNX_SDP_DIR."
            )


_DEFAULT_STORE: TraceStore | None = None


def get_trace_store() -> TraceStore:
    global _DEFAULT_STORE
    if _DEFAULT_STORE is None:
        _DEFAULT_STORE = TraceStore()
    return _DEFAULT_STORE
