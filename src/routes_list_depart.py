"""Safe individual departures using AM4's real Fleet route rows.

Verified against the AM4 game HTML supplied on 2026-11-17:
  #routeMainList36562620 (route ID)
    a[onclick*="fleet_details.php?id=24265127"] (aircraft ID)
    button#listDepart36562620
      Ajax('route_depart.php?id=36562620&ref=list&costIndex=200','runme',this)

IMPORTANT: route_depart.php?id is a ROUTE ID, not an aircraft ID.
Only the native button inside a route row explicitly bound to the eligible
aircraft may be clicked; never synthesize an API call or use Depart All.
"""
from __future__ import annotations

import html
import logging
import re
from urllib.parse import parse_qs

from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By

from fleet_single_depart import _confirm_inflight

log = logging.getLogger("am4bot.vuelos")
_ID = re.compile(r"^[0-9]{1,14}$")
_ROUTE_REQUEST = re.compile(r"""route_depart\.php\?([^'"<>\s();]{1,320})""", re.I)

# Read ONLY the 20-or-fewer routes visible on the current Fleet page. The
# aircraft-to-route association is established in the same native route row.
# The link's ID is the AIRCRAFT; row/button IDs are the ROUTE.
_LIST_ROWS_JS = r"""
const root = document.querySelector("#routeAction #routesContainer");
if (!root) return [];
return Array.from(root.querySelectorAll('[id^="routeMainList"]')).map(row => {
  const routeMatch = row.id.match(/^routeMainList(\d{1,14})$/);
  const routeId = routeMatch ? routeMatch[1] : "";
  const links = Array.from(row.querySelectorAll('a[onclick*="fleet_details.php?id="]'));
  const aircraftIds = links.map(link => {
    const hit = (link.getAttribute("onclick") || "").match(/fleet_details\.php\?id=(\d{1,14})/);
    return hit ? hit[1] : "";
  }).filter(Boolean);
  const aircraftId = aircraftIds.length === 1 ? aircraftIds[0] : "";
  const button = routeId ? row.querySelector('[id="listDepart' + routeId + '"]') : null;
  return {
    row_id: row.id,
    route_id: routeId,
    aircraft_id: aircraftId,
    link_count: links.length,
    button_id: button ? button.id : "",
    action: button ? (button.getAttribute("onclick") || "") : "",
    label: button ? (button.textContent || "").trim().slice(0, 40) : "",
    visible: !!button && !!button.getClientRects().length,
    disabled: !button || !!button.disabled || button.classList.contains("not-active") ||
              button.getAttribute("aria-disabled") === "true",
  };
});
"""

# Validate the same native row AND native button immediately before Selenium
# clicks. A different aircraft/route after page mutation is never accepted.
_MARK_ROUTE_JS = r"""
const [aircraftId, routeId, expected] = Array.from(arguments, String);
if (!/^\d{1,14}$/.test(aircraftId) || !/^\d{1,14}$/.test(routeId)) return false;
const root = document.querySelector("#routeAction #routesContainer");
const row = document.getElementById("routeMainList" + routeId);
if (!root || !row || !root.contains(row)) return false;
const anchors = Array.from(row.querySelectorAll('a[onclick*="fleet_details.php?id="]'));
if (anchors.length !== 1) return false;
const hit = (anchors[0].getAttribute("onclick") || "").match(/fleet_details\.php\?id=(\d{1,14})/);
if (!hit || hit[1] !== aircraftId) return false;
const button = row.querySelector('[id="listDepart' + routeId + '"]');
if (!button || !button.getClientRects().length || button.disabled ||
    button.classList.contains("not-active") || button.getAttribute("aria-disabled") === "true")
    return false;
if ((button.getAttribute("onclick") || "") !== expected) return false;
root.querySelectorAll("[data-am4-safe-route-depart]").forEach(el =>
  el.removeAttribute("data-am4-safe-route-depart"));
button.setAttribute("data-am4-safe-route-depart", aircraftId);
return true;
"""


# Read-only post-click reconciliation. The native game's route_depart.php
# request can be rejected while the Selenium click itself succeeds. After
# refreshing routes_main.php we only label it a *definite no-departure* if:
#   1. the aircraft is still in the game's LANDED list,
#   2. it is not in the game's INFLIGHT list,
#   3. the SAME aircraft->route mapping is still present,
#   4. its native single-route Depart button remains enabled.
# Otherwise the outcome is uncertain and we abort further departures.
_RECHECK_GAME_JS = r"""
const aircraftId = String(arguments[0]), routeId = String(arguments[1]);
const status = document.getElementById("flightStatus" + aircraftId);
const inflightList = document.getElementById("inflightList");
const landedList = document.getElementById("landedList");
const inflight = !!status && !!inflightList && inflightList.contains(status);
const landed = !!status && !!landedList && landedList.contains(status);
const routes = document.querySelector("#routeAction #routesContainer");
const row = document.getElementById("routeMainList" + routeId);
let matchingRoute = false, enabled = false;
if (routes && row && routes.contains(row)) {
  const links = Array.from(row.querySelectorAll('a[onclick*="fleet_details.php?id="]'));
  const link = links.length === 1 ? links[0].getAttribute("onclick") || "" : "";
  const match = link.match(/fleet_details\.php\?id=(\d{1,14})/);
  matchingRoute = !!match && match[1] === aircraftId;
  const button = row.querySelector('[id="listDepart' + routeId + '"]');
  enabled = !!button && !!button.getClientRects().length && !button.disabled &&
    !button.classList.contains("not-active") &&
    button.getAttribute("aria-disabled") !== "true";
}
const runme = document.getElementById("runme");
const reply = (runme ? (runme.innerText || "") : "").toLowerCase();
let reason = "nao_informado";
if (/insufficient|not enough|unable|cannot|can't|failed|error|rejected|unavailable/.test(reply))
    reason = "resposta_de_recusa";
if (/fuel|combust[ií]vel/.test(reply)) reason = "combustivel";
if (/co2|co₂|carbon/.test(reply)) reason = "co2";
if (/maintenance|manuten[cç][aã]o/.test(reply)) reason = "manutencao";
return {inflight, landed, same_route: matchingRoute, button_ready: enabled,
        response_reason: reason};
"""


# The live response from route_depart.php is often replaced when the Routes
# popup is refreshed. Sample it *while* waiting for the flight to appear.
# Only a fixed failure category and an opaque local fingerprint are returned:
# never raw response text, HTML, URLs, auth tokens or arbitrary user data.
_DEPART_FEEDBACK_JS = r"""
const elements = [document.getElementById("runme"),
  ...Array.from(document.querySelectorAll(".toast-body,.toast.show,.alert"))];
const text = elements.filter(e => e && (e.id === "runme" || !!e.getClientRects().length))
  .map(e => e.innerText || e.textContent || "").join(" ").trim().slice(0, 2800);
let hash = 2166136261;
for (let i = 0; i < text.length; i++)
  hash = Math.imul(hash ^ text.charCodeAt(i), 16777619) >>> 0;
const plain = text.toLowerCase();
let reason = "nao_informado";
if (plain.length > 0) {
  if (/(?:co2|co₂|carbon)\b/.test(plain) && /(insufficient|not enough|low|missing|need|lacking|falta|sem)/.test(plain))
      reason = "co2_insuficiente";
  else if (/(fuel|combust[ií]vel)/.test(plain) && /(insufficient|not enough|low|missing|need|lacking|falta|sem)/.test(plain))
      reason = "combustivel_insuficiente";
  else if (/maintenan|manuten[cç]|a.check/.test(plain))
      reason = "manutencao";
  else if (/\baudit\b|auditoria/.test(plain))
      reason = "auditoria";
  else if (/not enough money|insufficient funds|saldo insuficiente/.test(plain))
      reason = "saldo_insuficiente";
  else if (/cooldown|too many requests|try again|wait .+ second|limite de requisi/.test(plain))
      reason = "limite_temporario";
  else if (/error|failed|cannot|can't|unable|rejected|unavailable|insufficient|not enough|não foi poss[ií]vel/.test(plain))
      reason = "recusa_generica";
}
return {fingerprint: String(text.length) + ":" + hash.toString(16), reason};
"""


def _reply_observer(bot):
    """Create a per-attempt reader that ignores old toasts/messages."""
    from selenium.common.exceptions import WebDriverException

    try:
        before = bot.js(_DEPART_FEEDBACK_JS) or {}
    except WebDriverException:
        before = {}
    baseline = before.get("fingerprint") if isinstance(before, dict) else ""
    hint = {"reason": "nao_informado"}

    def sample(driver):
        try:
            value = driver.execute_script(_DEPART_FEEDBACK_JS)
        except WebDriverException:
            return
        if not isinstance(value, dict):
            return
        if value.get("fingerprint") == baseline:
            return
        reason = str(value.get("reason") or "")
        if reason and reason != "nao_informado":
            hint["reason"] = reason

    return hint, sample


def reconcile_failed_confirmation(bot, aircraft_id: str, route_id: str) -> dict:
    """Read actual refreshed game state; never re-send a departure request."""
    try:
        result = bot.js(_RECHECK_GAME_JS, str(aircraft_id), str(route_id))
        return result if isinstance(result, dict) else {}
    except WebDriverException:
        return {}


def native_route_button(aircraft_id: str, item: dict) -> dict | None:
    """Validate the real aircraft->route->button correspondence from one row.

    ID in the HTTP request is the ROUTE ID. We require the native game's
    ref=list contract, the unique matching row and non-bulk behavior.
    """
    aircraft_id = str(aircraft_id)
    if not _ID.fullmatch(aircraft_id) or not isinstance(item, dict):
        return None
    route_id = str(item.get("route_id") or "")
    if not _ID.fullmatch(route_id):
        return None
    if (str(item.get("aircraft_id")) != aircraft_id
            or item.get("link_count") != 1
            or item.get("row_id") != "routeMainList" + route_id
            or item.get("button_id") != "listDepart" + route_id):
        return None
    if item.get("disabled") or not item.get("visible"):
        return None
    if str(item.get("label") or "").lower() not in ("depart", "decolar", "despegar"):
        return None
    action = html.unescape(str(item.get("action") or ""))
    if action.lower().count("route_depart.php?") != 1:
        return None
    request = _ROUTE_REQUEST.search(action)
    if not request or "departAll" in action:
        return None
    query = {key.lower(): values for key, values in
             parse_qs(request.group(1), keep_blank_values=True).items()}
    # Exact live game contract. Reject unknown endpoint parameters, bulk IDs,
    # reordered/multiple targets, or a route belonging to a different row.
    if set(query) - {"id", "ref", "costindex"}:
        return None
    if query.get("id") != [route_id] or query.get("ref") != ["list"]:
        return None
    if "costindex" in query and (
        len(query["costindex"]) != 1
        or not query["costindex"][0].isdigit()
    ):
        return None
    if "Ajax(" not in action:
        return None
    return item


def collect_route_rows(bot) -> list[dict]:
    rows = bot.js(_LIST_ROWS_JS)
    return rows if isinstance(rows, list) else []


_NEXT_ROUTES_PAGE_JS = r"""
const links = Array.from(document.querySelectorAll(
  '#routeAction .pagination a[onclick*="routes.php?start="], #popContent .pagination a[onclick*="routes.php?start="]'
));
const next = links.find(a => {
  const txt = (a.textContent || '').trim().toLowerCase();
  const li = a.closest('li');
  if (li && (li.classList.contains('not-active') || li.classList.contains('disabled'))) return false;
  return txt === 'next' || txt === 'próxima' || txt === 'siguiente' || txt === '»' || txt === '>';
});
if (!next) return null;
const m = String(next.getAttribute('onclick') || '').match(/routes\.php\?[^'"\\]+/i);
return m ? m[0] : null;
"""


def find_next_routes_page(bot) -> str | None:
    """Return the native 'Next' pagination URL (routes.php?start=...) when present and active."""
    js_fn = getattr(bot, "js", None)
    if not callable(js_fn):
        return None
    try:
        next_url = js_fn(_NEXT_ROUTES_PAGE_JS)
    except WebDriverException:
        return None
    if isinstance(next_url, str) and next_url.lower().startswith("routes.php?"):
        return next_url
    return None


def route_list_dispatch(bot, registry, eligible: list, *, limit: int = 100) -> dict:
    """Click verified Fleet row controls across paginated Routes pages; confirm each flight before the next."""
    from selective_depart import collect_dispatch_rows, plan_dispatch

    result = {"status": "controle_individual_nao_disponivel", "departed": 0,
              "native_individual": 0, "not_supported": 0, "rejected": 0}
    if not eligible:
        return result
    target_decisions = list(eligible[:max(0, int(limit))])
    pending = {str(d.aircraft_id): d for d in target_decisions}
    handled_ids: set[str] = set()
    max_pages = 30
    max_consecutive_empty = 6
    max_passes = 3
    aborted = False
    ajax_fn = getattr(bot, "ajax", None)

    for pass_idx in range(max_passes):
        if not pending or aborted or bot.dry_run or bot.stopping:
            break
        visited_pages: set[str] = set()
        consecutive_empty = 0
        pass_departed = 0
        current_page_url: str | None = None
        same_page_restores = 0
        page_idx = 0

        while page_idx < max_pages:
            if not pending or aborted or bot.dry_run or bot.stopping:
                break
            try:
                rows = collect_route_rows(bot)
            except WebDriverException:
                if pass_idx == 0 and page_idx == 0:
                    result["not_supported"] = len(pending)
                break
            if rows:
                consecutive_empty = 0
            else:
                consecutive_empty += 1
            matching_rows: dict[str, list[dict]] = {}
            for row in rows:
                if not isinstance(row, dict):
                    continue
                matching_rows.setdefault(str(row.get("aircraft_id") or ""), []).append(row)
            log.info(
                "Fleet: mapeadas %d rotas da página %d com vínculo aeronave→rota→botão.",
                len(rows), page_idx + 1,
            )

            restored_same_page = False
            for decision in list(pending.values()):
                if bot.dry_run or bot.stopping:
                    aborted = True
                    break
                aircraft_id = str(decision.aircraft_id)
                candidates = matching_rows.get(aircraft_id, [])
                if len(candidates) == 0:
                    continue  # May appear on a subsequent Routes page.
                if len(candidates) > 1:
                    pending.pop(aircraft_id, None)
                    handled_ids.add(aircraft_id)
                    result["not_supported"] += 1
                    continue
                row = native_route_button(aircraft_id, candidates[0])
                if not row:
                    pending.pop(aircraft_id, None)
                    handled_ids.add(aircraft_id)
                    result["not_supported"] += 1
                    log.info(
                        "Fleet: %s está na página, mas o botão de sua rota não "
                        "corresponde ao contrato individual do jogo.",
                        decision.registration,
                    )
                    continue

                # Re-read the game's live landing state and the current duplicate
                # policy before any native click. No stale or blocked route may depart.
                # Allow 600s within the same dispatch run so large 30+ plane waves do not
                # expire mid-loop after 180s of sequential individual departures.
                ready = {str(item.get("id")) for item in collect_dispatch_rows(bot)}
                fresh = plan_dispatch(
                    [aircraft_id], registry.snapshot(allow_duplicates=False), max_age_seconds=600,
                )
                if aircraft_id not in ready or len(fresh) != 1 or not fresh[0].approved:
                    pending.pop(aircraft_id, None)
                    handled_ids.add(aircraft_id)
                    log.info(
                        "Fleet: %s não está mais pousada ou aprovada; sem despacho.",
                        decision.registration,
                    )
                    continue

                # The live route row could have changed since the first read.
                # AM4's #runme after a departure often resets #routeAction back to page 1
                # (with 0, 1, or more unrelated rows). When this aircraft disappeared from
                # #routeAction while on a paginated page, restore current_page_url before
                # concluding the aircraft/route binding changed.
                all_latest = collect_route_rows(bot)
                latest = [
                    item for item in all_latest
                    if str(item.get("aircraft_id") or "") == aircraft_id
                ]
                if not latest and current_page_url and callable(ajax_fn) and same_page_restores < 30:
                    same_page_restores += 1
                    try:
                        ajax_fn(current_page_url, "routeAction", timeout=12)
                        restored_same_page = True
                    except WebDriverException:
                        pass
                    break
                pending.pop(aircraft_id, None)
                handled_ids.add(aircraft_id)
                if len(latest) != 1 or not native_route_button(aircraft_id, latest[0]):
                    log.warning(
                        "Fleet: vínculo aeronave/rota mudou para %s; sem despacho.",
                        decision.registration,
                    )
                    continue
                if (latest[0]["route_id"] != row["route_id"]
                        or latest[0]["action"] != row["action"]):
                    log.warning(
                        "Fleet: rota de %s mudou desde a leitura anterior; sem despacho.",
                        decision.registration,
                    )
                    continue
                if not bot.js(
                    _MARK_ROUTE_JS, aircraft_id, row["route_id"], row["action"]
                ):
                    log.warning(
                        "Fleet: comando nativo da rota %s mudou; sem despacho.",
                        decision.registration,
                    )
                    continue

                # Final authorization. The native game route button carries a ROUTE ID.
                ready = {str(item.get("id")) for item in collect_dispatch_rows(bot)}
                fresh = plan_dispatch(
                    [aircraft_id], registry.snapshot(allow_duplicates=False), max_age_seconds=600,
                )
                if aircraft_id not in ready or len(fresh) != 1 or not fresh[0].approved:
                    continue
                result["native_individual"] += 1
                reply_hint, reply_observer = _reply_observer(bot)
                try:
                    control = bot.driver.find_element(
                        By.CSS_SELECTOR,
                        f'#routeAction #routeMainList{row["route_id"]} '
                        f'[data-am4-safe-route-depart="{aircraft_id}"]',
                    )
                    if bot.dry_run or bot.stopping:
                        aborted = True
                        break
                    control.click()
                except WebDriverException as exc:
                    result["status"] = "clique_individual_resultado_incerto"
                    log.warning(
                        "Fleet: clique de %s na rota %s incerto (%s); interrompendo.",
                        decision.registration, row["route_id"], type(exc).__name__,
                    )
                    aborted = True
                    break
                confirmed = _confirm_inflight(
                    bot, aircraft_id, on_poll=reply_observer
                )
                if not confirmed:
                    status = reconcile_failed_confirmation(
                        bot, aircraft_id, row["route_id"]
                    )
                    if status.get("inflight") is True:
                        confirmed = True  # late confirmation after the UI refresh
                    elif (
                        status.get("inflight") is False
                        and status.get("landed") is True
                        and status.get("same_route") is True
                        and status.get("button_ready") is True
                    ):
                        result["rejected"] += 1
                        if result["departed"] == 0:
                            result["status"] = "comandos_recusados_no_jogo"
                        else:
                            result["status"] = "decolagens_parciais_com_recusas"
                        log.warning(
                            "Fleet: %s (rota %s) CONTINUA POUSADA após atualização "
                            "do jogo; comando individual não foi efetivado "
                            "(resposta: %s). Sem repetição; verificando outras "
                            "aeronaves aprovadas.",
                            decision.registration, row["route_id"],
                            (
                                reply_hint["reason"] if reply_hint["reason"] != "nao_informado"
                                else status.get("response_reason", "nao_informado")
                            ),
                        )
                        continue
                    else:
                        result["status"] = "decolagem_sem_confirmacao"
                        log.warning(
                            "Fleet: envio individual da rota %s para %s com estado "
                            "inconclusivo após atualizar o jogo "
                            "(em_voo=%s, pousada=%s, rota_igual=%s, botao_ativo=%s). "
                            "Interrompendo para evitar ação duplicada.",
                            row["route_id"], decision.registration,
                            status.get("inflight"), status.get("landed"),
                            status.get("same_route"), status.get("button_ready"),
                        )
                        aborted = True
                        break
                result["departed"] += 1
                pass_departed += 1
                result["status"] = ("decolagens_parciais_com_recusas"
                                    if result["rejected"] else "decolagens_confirmadas")
                bot.count("departures")
                log.info(
                    "Fleet: decolagem individual CONFIRMADA de %s "
                    "(aeronave ID %s, rota ID %s).",
                    decision.registration, aircraft_id, row["route_id"],
                )
                # AM4's server script frequently reloads routes.php (page 1, with 0 or more
                # unrelated rows) after confirming a single departure. If none of the other
                # pending aircraft from this page remain visible, restore current_page_url
                # immediately so all remaining approved aircraft on this page depart.
                if pending and current_page_url and callable(ajax_fn) and same_page_restores < 30:
                    try:
                        post_rows = collect_route_rows(bot)
                    except WebDriverException:
                        post_rows = []
                    post_ids = {
                        str(item.get("aircraft_id") or "")
                        for item in post_rows
                        if isinstance(item, dict)
                    }
                    remaining_on_page = {aid for aid in matching_rows if aid in pending}
                    if not post_rows or (remaining_on_page and not (remaining_on_page & post_ids)):
                        same_page_restores += 1
                        try:
                            ajax_fn(current_page_url, "routeAction", timeout=12)
                            restored_same_page = True
                        except WebDriverException:
                            pass
                        break

            if restored_same_page:
                continue
            if not pending or aborted or consecutive_empty >= max_consecutive_empty:
                break
            if not callable(ajax_fn):
                break
            next_url = find_next_routes_page(bot)
            if not next_url or next_url in visited_pages:
                break
            visited_pages.add(next_url)
            try:
                ajax_fn(next_url, "routeAction", timeout=12)
            except WebDriverException:
                break
            current_page_url = next_url
            same_page_restores = 0
            page_idx += 1

        if not pending or aborted or pass_departed <= 0 or pass_idx + 1 >= max_passes:
            break
        if not callable(ajax_fn):
            break
        try:
            ajax_fn("routes.php", "routeAction", timeout=12)
        except WebDriverException:
            break

    if pending and not aborted:
        result["not_supported"] += len(pending)
    return result
