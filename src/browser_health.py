"""Browser resilience watchdog for long-running Chromium sessions (especially Raspberry Pi / Docker).

Monitors Chromium uptime, consecutive recoverable Selenium errors, and resident
memory (via ``/proc/<pid>/status`` on Linux with graceful fallback on Windows).
Recommends a clean browser recycle between cycles before renderer timeouts or
OOM kills occur.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

DEFAULT_MAX_UPTIME_HOURS = 12.0
DEFAULT_MAX_SOFT_ERRORS = 6
DEFAULT_MAX_RSS_MB = 1200.0


def read_process_rss_mb(pid: int | None) -> float | None:
    """Read resident set size (MB) on Linux via /proc without third-party dependencies."""
    if type(pid) is not int or pid <= 0 or os.name != "posix":
        return None
    status_path = Path(f"/proc/{pid}/status")
    try:
        for line in status_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("VmRSS:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    return round(int(parts[1]) / 1024.0, 1)
    except OSError:
        return None
    return None


def driver_pid(driver: Any) -> int | None:
    """Best-effort extraction of ChromeDriver service PID."""
    try:
        proc = getattr(getattr(driver, "service", None), "process", None)
        pid = getattr(proc, "pid", None)
        return pid if type(pid) is int and pid > 0 else None
    except Exception:  # noqa: BLE001
        return None


def evaluate_browser_health(
    *,
    uptime_seconds: float | None,
    consecutive_soft_errors: int = 0,
    rss_mb: float | None = None,
    max_uptime_hours: float = DEFAULT_MAX_UPTIME_HOURS,
    max_soft_errors: int = DEFAULT_MAX_SOFT_ERRORS,
    max_rss_mb: float = DEFAULT_MAX_RSS_MB,
) -> dict[str, Any]:
    """Decide whether the Chromium session is healthy or due for a clean between-cycle recycle."""
    reasons: list[str] = []
    if isinstance(uptime_seconds, (int, float)) and uptime_seconds >= max_uptime_hours * 3600.0:
        reasons.append("uptime_excedido")
    if int(consecutive_soft_errors) >= max(1, int(max_soft_errors)):
        reasons.append("erros_suaves_consecutivos")
    if isinstance(rss_mb, (int, float)) and rss_mb >= max_rss_mb:
        reasons.append("memoria_alta")
    return {
        "healthy": not reasons,
        "recycle_recommended": bool(reasons),
        "reasons": reasons,
        "uptime_seconds": int(uptime_seconds) if isinstance(uptime_seconds, (int, float)) else None,
        "consecutive_soft_errors": int(consecutive_soft_errors),
        "rss_mb": round(float(rss_mb), 1) if isinstance(rss_mb, (int, float)) else None,
        "limits": {
            "max_uptime_hours": max_uptime_hours,
            "max_soft_errors": max_soft_errors,
            "max_rss_mb": max_rss_mb,
        },
    }
