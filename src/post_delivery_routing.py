"""Post-delivery routing handoff: link a confirmed purchase plan to a Parked aircraft.

When an approved aircraft order is delivered and appears in ``Routes -> Parked``,
this per-profile store lets the routing layer look up the exact hub, destination,
stopover and seat configuration originally planned for that registration or ID.
"""
from __future__ import annotations

import json
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import paths

FILENAME = "post_delivery_plans.json"
_LOCK = threading.RLock()
_STATES = frozenset(("awaiting_delivery", "routed", "cancelled"))


class PostDeliveryRoutingStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else paths.current().data / FILENAME

    def _load(self) -> list[dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(raw, dict) or raw.get("schema_version") != 1:
            return []
        rows = raw.get("plans")
        return [dict(item) for item in rows if isinstance(item, dict)] if isinstance(rows, list) else []

    def _save(self, rows: list[dict[str, Any]]) -> None:
        payload = {
            "schema_version": 1,
            "profile_id": paths.current().label,
            "updated_at": time.time(),
            "plans": rows[-100:],
        }
        paths.write_atomic(
            self.path,
            json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2),
            private=True,
        )

    def register_plan(
        self,
        *,
        intent_key: str,
        hub_id: str,
        destination_id: str,
        model_id: str,
        engine_id: str,
        configuration_yjf: Mapping[str, int],
        registration: str | None = None,
        aircraft_id: str | None = None,
        stopover_id: str | None = None,
        optimal_pricing: bool = False,
    ) -> dict[str, Any]:
        record = {
            "intent_key": str(intent_key),
            "aircraft_id": str(aircraft_id) if aircraft_id else None,
            "registration": str(registration).strip().upper() if registration else None,
            "hub_id": str(hub_id),
            "destination_id": str(destination_id),
            "stopover_id": str(stopover_id) if stopover_id else None,
            "model_id": str(model_id),
            "engine_id": str(engine_id),
            "configuration_yjf": {k: int(configuration_yjf[k]) for k in ("y", "j", "f")},
            "optimal_pricing": bool(optimal_pricing),
            "state": "awaiting_delivery",
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        with _LOCK:
            rows = [r for r in self._load() if r.get("intent_key") != record["intent_key"]]
            rows.append(record)
            self._save(rows)
        return record

    def lookup_for_aircraft(
        self,
        *,
        aircraft_id: str | None = None,
        registration: str | None = None,
        hub_id: str | None = None,
    ) -> dict[str, Any] | None:
        aid = str(aircraft_id) if aircraft_id else None
        reg = str(registration).strip().upper() if registration else None
        with _LOCK:
            rows = self._load()
        for row in reversed(rows):
            if row.get("state") != "awaiting_delivery":
                continue
            if aid and row.get("aircraft_id") == aid:
                return row
            if reg and row.get("registration") == reg:
                return row
        if hub_id:
            for row in reversed(rows):
                if row.get("state") == "awaiting_delivery" and not row.get("aircraft_id") and not row.get("registration"):
                    if row.get("hub_id") == str(hub_id):
                        return row
        return None

    def mark_state(self, intent_key: str, state: str) -> bool:
        if state not in _STATES:
            raise ValueError(f"Estado inválido: {state}")
        changed = False
        with _LOCK:
            rows = self._load()
            for row in rows:
                if row.get("intent_key") == intent_key:
                    row["state"] = state
                    row["updated_at"] = time.time()
                    changed = True
            if changed:
                self._save(rows)
        return changed

    def has_plan(self, intent_key: str) -> bool:
        key = str(intent_key or "")
        if not key:
            return False
        with _LOCK:
            return any(row.get("intent_key") == key for row in self._load())

    def awaiting(self) -> list[dict[str, Any]]:
        with _LOCK:
            return [row for row in self._load() if row.get("state") == "awaiting_delivery"]
