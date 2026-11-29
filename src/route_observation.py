"""Inspect explicit route candidates on the worker's existing browser."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from selenium.common.exceptions import WebDriverException

from airport_catalog import game_code
from parked_route_quote import _read_preview
from route_detail_evidence import validated_detail
from route_stopover import research_details


@dataclass(frozen=True)
class RouteObservationRequest:
    routes: tuple[tuple[str, str, int], ...]

    @classmethod
    def from_payload(cls, payload: dict) -> RouteObservationRequest:
        routes = payload.get("routes")
        if set(payload) != {"routes"} or not isinstance(routes, list) or not 1 <= len(routes) <= 3:
            raise ValueError("Informe de uma a três rotas.")
        pairs = {}
        for row in routes:
            if not isinstance(row, dict) or set(row) != {"origin_id", "destination_id", "distance_km"}:
                raise ValueError("Informe origem, destino e distância de cada rota.")
            origin, destination, distance = (row[k] for k in ("origin_id", "destination_id", "distance_km"))
            if (any(type(airport) is not str or not re.fullmatch(r"[1-9][0-9]{0,11}", airport)
                    or not game_code(airport) for airport in (origin, destination))
                    or origin == destination or (origin, destination) in pairs
                    or type(distance) is not int or not 1 <= distance <= 20_100):
                raise ValueError("Use aeroportos conhecidos e distintos, sem repetir rotas, e distância em km.")
            pairs[origin, destination] = distance
        return cls(tuple((origin, destination, distance) for (origin, destination), distance in pairs.items()))


def observe_routes(bot, request: RouteObservationRequest, *, budget_seconds: float = 25) -> dict:
    """Read native details and try one existing aircraft's quote per route.

    The route form is only opened at its preview step. The displayed fee and
    fares belong to the selected aircraft and never become purchase evidence.
    """
    deadline = time.monotonic() + budget_seconds
    results = []
    try:
        bot.close_popup(quiet=True)
        for origin, destination, distance in request.routes:
            row = {"origin_id": origin, "destination_id": destination, "status": "not_observed"}
            results.append(row)
            if bot.stopping or time.monotonic() >= deadline:
                continue
            try:
                first = research_details(bot, origin, destination)
                second = research_details(bot, origin, destination)
                detail = validated_detail(second, origin, destination)
                if not detail or first != second:
                    continue
                row.update(status="observed", detail=detail, observed_at=time.time())
                ids = second.get("capable_aircraft_ids")
                if (detail.get("observed_aircraft_on_route") != 0 or not isinstance(ids, list) or not ids
                        or any(type(value) is not str or not re.fullmatch(r"[1-9][0-9]{0,13}", value) for value in ids)
                        or len(ids) != detail.get("observed_capable_aircraft")
                        or len(set(ids)) != len(ids)
                        or bot.stopping or time.monotonic() >= deadline):
                    continue
                bot.open_popup("routes_main.php", "Routes", "nav_routes")
                form = _read_preview(bot, ids[0], {
                    "origin_id": origin, "destination_id": destination, "distance_km": distance,
                })
                if not form:
                    continue
                (km, fee, _occupied, fuel, co2), fares = form
                row["existing_aircraft_quote"] = {
                    "aircraft_id": ids[0], "distance_km": km, "route_fee": fee, "fares_yjf": fares,
                    "fuel_lbs_per_leg": fuel, "co2_kg_per_pax_km": co2,
                }
            except WebDriverException:
                # Keep successful detail reads even if the form or driver changes.
                continue
    finally:
        bot.close_popup(quiet=True)
    return {"read_only": True, "execution_available": False, "routes": results}
