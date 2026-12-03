"""A9 Empirical calibration of fuel and CO2 factors from observed flight history.

Real AM4 flights (e.g., PP-254 on LAX-TUN) showed observed CO2 quotas ~12% above
the theoretical formula baseline. This module aggregates observed flight-history
samples per aircraft model/engine, computes conservative bounded correction
factors once enough samples exist, and never mutates settings silently.
"""
from __future__ import annotations

import json
import math
import statistics
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import paths
from route_optimizer import CO2_PER_PAX_KM

FILENAME = "flight_history_calibration.json"
MIN_SAMPLES_FOR_CALIBRATION = 3
MIN_FACTOR = 0.70
MAX_FACTOR = 1.50
MAX_SAMPLES_STORED = 500
_LOCK = threading.RLock()


def _valid_positive(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    val = float(value)
    return val if math.isfinite(val) and val > 0 else None


class FlightHistoryCalibrator:
    """Persist observed vs. predicted consumption ratios per profile and model."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else paths.current().data / FILENAME

    def _load(self) -> list[dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(raw, dict) or raw.get("schema_version") != 1:
            return []
        rows = raw.get("samples")
        return [dict(item) for item in rows if isinstance(item, dict)] if isinstance(rows, list) else []

    def _save(self, samples: list[dict[str, Any]]) -> None:
        payload = {
            "schema_version": 1,
            "profile_id": paths.current().label,
            "updated_at": time.time(),
            "samples": samples[-MAX_SAMPLES_STORED:],
        }
        paths.write_atomic(
            self.path,
            json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2),
            private=True,
        )

    def record_flight_sample(
        self,
        *,
        model: str,
        engine_id: str | None = None,
        route_key: str | None = None,
        predicted_fuel_lbs: float,
        observed_fuel_lbs: float,
        predicted_co2_quotas: float,
        observed_co2_quotas: float,
        observed_at: float | None = None,
    ) -> dict[str, Any] | None:
        """Store one verified flight observation comparing predicted vs. actual fuel and CO2."""
        pf = _valid_positive(predicted_fuel_lbs)
        of = _valid_positive(observed_fuel_lbs)
        pc = _valid_positive(predicted_co2_quotas)
        oc = _valid_positive(observed_co2_quotas)
        if not isinstance(model, str) or not model.strip() or None in (pf, of, pc, oc):
            return None
        fuel_ratio = of / pf  # type: ignore[operator]
        co2_ratio = oc / pc   # type: ignore[operator]
        if not (0.25 <= fuel_ratio <= 4.0 and 0.25 <= co2_ratio <= 4.0):
            return None
        sample = {
            "model": model.strip(),
            "engine_id": str(engine_id).strip() if engine_id else None,
            "route_key": str(route_key).strip() if route_key else None,
            "predicted_fuel_lbs": round(pf, 2),  # type: ignore[arg-type]
            "observed_fuel_lbs": round(of, 2),   # type: ignore[arg-type]
            "fuel_ratio": round(fuel_ratio, 4),
            "predicted_co2_quotas": round(pc, 2),  # type: ignore[arg-type]
            "observed_co2_quotas": round(oc, 2),   # type: ignore[arg-type]
            "co2_ratio": round(co2_ratio, 4),
            "observed_at": float(observed_at) if observed_at is not None else time.time(),
        }
        with _LOCK:
            rows = self._load()
            rows.append(sample)
            self._save(rows)
        return sample

    def summary(self, *, min_samples: int = MIN_SAMPLES_FOR_CALIBRATION) -> dict[str, Any]:
        """Compute bounded median calibration factors globally and per model."""
        with _LOCK:
            rows = self._load()
        min_req = max(1, int(min_samples))
        by_model: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            by_model.setdefault(str(row.get("model", "")), []).append(row)

        def aggregate(group: list[dict[str, Any]]) -> dict[str, Any]:
            n = len(group)
            fuel_ratios = [float(r["fuel_ratio"]) for r in group if _valid_positive(r.get("fuel_ratio"))]
            co2_ratios = [float(r["co2_ratio"]) for r in group if _valid_positive(r.get("co2_ratio"))]
            calibrated = n >= min_req and len(fuel_ratios) >= min_req and len(co2_ratios) >= min_req
            raw_fuel = statistics.median(fuel_ratios) if fuel_ratios else 1.0
            raw_co2 = statistics.median(co2_ratios) if co2_ratios else 1.0
            bounded_fuel = max(MIN_FACTOR, min(MAX_FACTOR, raw_fuel)) if calibrated else 1.0
            bounded_co2 = max(MIN_FACTOR, min(MAX_FACTOR, raw_co2)) if calibrated else 1.0
            return {
                "samples": n,
                "calibrated": calibrated,
                "min_samples_required": min_req,
                "fuel_factor": round(bounded_fuel, 4),
                "co2_factor": round(bounded_co2, 4),
                "effective_co2_kg_per_pax_km": round(CO2_PER_PAX_KM * bounded_co2, 4),
                "fuel_deviation_pct": round((raw_fuel - 1.0) * 100.0, 2) if fuel_ratios else 0.0,
                "co2_deviation_pct": round((raw_co2 - 1.0) * 100.0, 2) if co2_ratios else 0.0,
            }

        models_report = {name: aggregate(group) for name, group in sorted(by_model.items()) if name}
        overall = aggregate(rows)
        return {
            "status": "calibrado" if overall["calibrated"] else "amostras_insuficientes",
            "read_only": True,
            "overall": overall,
            "by_model": models_report,
        }

    def calibrated_co2_coeff(self, model: str | None = None, *, base: float = CO2_PER_PAX_KM) -> float:
        """Return calibrated CO2 kg/pax/km for *model* when enough samples exist, else *base*."""
        report = self.summary()
        if model and model in report["by_model"] and report["by_model"][model]["calibrated"]:
            return round(base * report["by_model"][model]["co2_factor"], 4)
        if report["overall"]["calibrated"]:
            return round(base * report["overall"]["co2_factor"], 4)
        return base


def extract_sample_from_flight_record(record: Mapping[str, Any]) -> dict[str, Any] | None:
    """Helper to normalize a raw flight history dict before recording."""
    if not isinstance(record, Mapping):
        return None
    required = ("model", "predicted_fuel_lbs", "observed_fuel_lbs",
                "predicted_co2_quotas", "observed_co2_quotas")
    if any(k not in record for k in required):
        return None
    return {
        "model": str(record["model"]),
        "engine_id": record.get("engine_id"),
        "route_key": record.get("route_key"),
        "predicted_fuel_lbs": float(record["predicted_fuel_lbs"]),
        "observed_fuel_lbs": float(record["observed_fuel_lbs"]),
        "predicted_co2_quotas": float(record["predicted_co2_quotas"]),
        "observed_co2_quotas": float(record["observed_co2_quotas"]),
        "observed_at": record.get("observed_at"),
    }
