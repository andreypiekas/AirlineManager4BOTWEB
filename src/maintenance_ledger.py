"""Local per-profile ledger of scheduled maintenance commitments and conservative free cash.

AM4's short transaction history often rolls off older maintenance debits while
A-checks remain in ``Fleet -> Pending``. Recording every cost observed at the
moment the bot schedules a repair or A-check (or reads ``Maintenance -> Schedule``)
lets the planner compute an auditable worst-case cash floor without assuming
unsettled items were already paid.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import paths

FILENAME = "maintenance_commitments.json"
MAX_ENTRIES = 250
DEFAULT_TTL_SECONDS = 7 * 86400
_LOCK = threading.RLock()
_REG_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,15}$")
_ID_RE = re.compile(r"^[1-9][0-9]{0,13}$")
_KINDS = frozenset(("repair", "check"))
_MAINT_DEBIT_RE = re.compile(r"^([A-Z0-9][A-Z0-9-]{0,15})\s+(Repair|A-Check)$", re.IGNORECASE | re.ASCII)


def _valid_stamp(value: object) -> float | None:
    if type(value) in (int, float) and value > 0:
        return float(value)
    return None


def _clean_registration(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip().upper()
    return text if _REG_RE.fullmatch(text) else None


def _clean_aircraft_id(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if _ID_RE.fullmatch(text) else None


class MaintenanceLedger:
    """Thread-safe atomic JSON ledger scoped to the active profile."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else paths.current().data / FILENAME

    def _load(self) -> list[dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(raw, dict) or raw.get("schema_version") != 1:
            return []
        rows = raw.get("entries")
        if not isinstance(rows, list):
            return []
        valid: list[dict[str, Any]] = []
        for row in rows:
            if (isinstance(row, dict)
                    and _clean_registration(row.get("registration")) is not None
                    and row.get("kind") in _KINDS
                    and type(row.get("cost_usd")) is int and row["cost_usd"] > 0
                    and _valid_stamp(row.get("observed_at")) is not None):
                valid.append(dict(row))
        return valid[-MAX_ENTRIES:]

    def _save(self, entries: Sequence[dict[str, Any]]) -> None:
        payload = {
            "schema_version": 1,
            "profile_id": paths.current().label,
            "updated_at": time.time(),
            "entries": list(entries)[-MAX_ENTRIES:],
        }
        paths.write_atomic(
            self.path,
            json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2),
            private=True,
        )

    def entries(self, *, now: float | None = None, max_age_seconds: float = DEFAULT_TTL_SECONDS) -> list[dict[str, Any]]:
        now = time.time() if now is None else now
        with _LOCK:
            rows = self._load()
        return [
            row for row in rows
            if 0 <= now - float(row["observed_at"]) <= max_age_seconds
        ]

    def record_scheduled(
        self,
        *,
        aircraft_id: str | None,
        registration: str,
        kind: str,
        cost_usd: int,
        settled: bool = False,
        source: str = "bot_maintenance_plan",
        observed_at: float | None = None,
    ) -> dict[str, Any] | None:
        """Persist one observed maintenance commitment (repair or A-check)."""
        reg = _clean_registration(registration)
        aid = _clean_aircraft_id(aircraft_id)
        if reg is None or kind not in _KINDS or type(cost_usd) is not int or cost_usd <= 0:
            return None
        stamp = time.time() if observed_at is None else float(observed_at)
        entry = {
            "aircraft_id": aid,
            "registration": reg,
            "kind": kind,
            "cost_usd": cost_usd,
            "settled": bool(settled),
            "source": str(source or "bot_maintenance_plan")[:64],
            "observed_at": stamp,
        }
        with _LOCK:
            rows = self._load()
            # Deduplicate identical recent entries for the same aircraft/kind/cost within 30 min.
            rows = [
                row for row in rows
                if not (
                    row["registration"] == reg
                    and row["kind"] == kind
                    and row["cost_usd"] == cost_usd
                    and abs(stamp - float(row["observed_at"])) <= 1800
                )
            ]
            rows.append(entry)
            self._save(rows)
        return entry

    def mark_settled(self, registration: str, *, kind: str | None = None, cost_usd: int | None = None) -> int:
        """Mark matching open entries as settled once an explicit debit is observed."""
        reg = _clean_registration(registration)
        if reg is None:
            return 0
        updated = 0
        with _LOCK:
            rows = self._load()
            for row in rows:
                if row.get("settled") is True or row["registration"] != reg:
                    continue
                if kind is not None and row["kind"] != kind:
                    continue
                if cost_usd is not None and row["cost_usd"] != cost_usd:
                    continue
                row["settled"] = True
                updated += 1
            if updated:
                self._save(rows)
        return updated


def parse_maintenance_debits(debits: Sequence[tuple[str, int]] | None) -> dict[str, list[dict[str, Any]]]:
    """Extract (registration -> [{kind, amount_usd}]) from native transaction labels."""
    by_reg: dict[str, list[dict[str, Any]]] = {}
    for label, amount in debits or ():
        if not isinstance(label, str) or type(amount) is not int or amount <= 0:
            continue
        match = _MAINT_DEBIT_RE.fullmatch(label.strip())
        if not match:
            continue
        reg = match.group(1).upper()
        kind = "repair" if match.group(2).casefold() == "repair" else "check"
        by_reg.setdefault(reg, []).append({"kind": kind, "amount_usd": amount})
    return by_reg


def conservative_cash_summary(
    *,
    gross_cash_usd: int | None,
    cash_reserve_usd: int = 0,
    pending_maintenance: Sequence[Mapping[str, Any]] | None = None,
    recent_debits: Sequence[tuple[str, int]] | None = None,
    ledger: MaintenanceLedger | None = None,
    fallback_unpriced_usd: int | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Compute an auditable worst-case free-cash floor over pending maintenance.

    Rules:
    - Any pending maintenance item with a confirmed recent debit matching its
      registration and cost is treated as settled (0 remaining exposure).
    - Any pending maintenance item with a recorded ledger cost and no debit proof
      is deducted 100% (worst-case unpaid assumption).
    - Any pending maintenance item with no recorded cost is flagged in
      ``unpriced_pending``; unless ``fallback_unpriced_usd`` is explicitly supplied
      for diagnostic estimation, ``conservative_free_cash_usd`` stays ``None``.
    """
    now = time.time() if now is None else now
    reserve = max(0, int(cash_reserve_usd)) if type(cash_reserve_usd) is int else 0
    store = ledger if ledger is not None else MaintenanceLedger()
    known = store.entries(now=now)
    debits_by_reg = parse_maintenance_debits(recent_debits)

    # Index latest ledger entry by aircraft_id and by registration.
    by_id: dict[str, dict[str, Any]] = {}
    by_reg: dict[str, dict[str, Any]] = {}
    for row in sorted(known, key=lambda item: float(item["observed_at"])):
        if row.get("aircraft_id"):
            by_id[str(row["aircraft_id"])] = row
        by_reg[row["registration"]] = row

    pending_rows = list(pending_maintenance or ())
    priced_open: list[dict[str, Any]] = []
    settled_items: list[dict[str, Any]] = []
    unpriced_pending: list[dict[str, Any]] = []

    for item in pending_rows:
        aid = _clean_aircraft_id(item.get("id") or item.get("aircraft_id"))
        reg = _clean_registration(item.get("registration"))
        match = (by_id.get(aid) if aid else None) or (by_reg.get(reg) if reg else None)
        explicit_cost = item.get("cost_usd")
        cost = explicit_cost if type(explicit_cost) is int and explicit_cost > 0 else (
            match["cost_usd"] if match else None
        )
        debited = False
        if reg and cost is not None:
            for debit in debits_by_reg.get(reg, ()):
                if debit["amount_usd"] == cost:
                    debited = True
                    break
        if match and match.get("settled") is True:
            debited = True

        summary_row = {
            "aircraft_id": aid,
            "registration": reg,
            "cost_usd": cost,
            "settled": debited,
            "source": "pending_explicit" if type(explicit_cost) is int and explicit_cost > 0
                      else (match["source"] if match else None),
        }
        if cost is None:
            unpriced_pending.append(summary_row)
        elif debited:
            settled_items.append(summary_row)
        else:
            priced_open.append(summary_row)

    known_open_usd = sum(row["cost_usd"] for row in priced_open)
    unpriced_count = len(unpriced_pending)
    fully_priced = unpriced_count == 0
    if fully_priced:
        worst_case_commitments = known_open_usd
    elif type(fallback_unpriced_usd) is int and fallback_unpriced_usd > 0:
        worst_case_commitments = known_open_usd + unpriced_count * fallback_unpriced_usd
    else:
        worst_case_commitments = None

    free_cash: int | None = None
    if type(gross_cash_usd) is int and gross_cash_usd >= 0 and worst_case_commitments is not None:
        free_cash = max(0, gross_cash_usd - worst_case_commitments - reserve)

    status = "conciliado_pior_caso" if (fully_priced and free_cash is not None) else (
        "estimado_com_teto" if free_cash is not None else "pendente_de_valores"
    )
    return {
        "status": status,
        "gross_cash_usd": gross_cash_usd if type(gross_cash_usd) is int and gross_cash_usd >= 0 else None,
        "cash_reserve_usd": reserve,
        "pending_maintenance_count": len(pending_rows),
        "priced_open_count": len(priced_open),
        "settled_count": len(settled_items),
        "unpriced_pending_count": unpriced_count,
        "known_open_commitments_usd": known_open_usd,
        "worst_case_commitments_usd": worst_case_commitments,
        "conservative_free_cash_usd": free_cash,
        "commitments_fully_priced": fully_priced,
        "ledger_entries_count": len(known),
        "open_items": priced_open,
        "settled_items": settled_items,
        "unpriced_pending": unpriced_pending,
        "disclaimer": (
            "Piso conservador de caixa livre: desconta 100% dos compromissos de manutenção sem "
            "comprovante de débito mais a reserva operacional."
        ),
    }
