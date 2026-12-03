"""Telegram notifications through the Bot API, with the standard library only.

Messages are queued and sent from a background thread so the bot never waits
for the network. Failures are logged at most once every 10 minutes.

Set-up: create a bot with @BotFather (you get the token), send it any message,
then open https://api.telegram.org/bot<TOKEN>/getUpdates to read your chat id.
Both values go to config/secrets.ini under [telegram].
"""
from __future__ import annotations

import html
import json
import logging
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("am4bot.telegram")

API_URL = "https://api.telegram.org/bot{token}/{method}"
MAX_LENGTH = 4000  # Telegram allows 4096 characters per message


def esc(value: object) -> str:
    """Escape dynamic text for Telegram's HTML parse mode."""
    return html.escape(str(value), quote=False)


class Telegram:
    def __init__(self, token: str = "", chat_id: str = ""):
        self.token = (token or "").strip()
        self.chat_id = (chat_id or "").strip()
        self._queue: "queue.Queue[tuple[str, bool]]" = queue.Queue()
        self._worker: threading.Thread | None = None
        self._last_failure = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    # ------------------------------------------------------------------ public API
    def send(self, text: str, silent: bool = False) -> None:
        """Queue a message (HTML parse mode). No-op when the token or chat id is missing."""
        if not self.enabled:
            return
        self._queue.put((text, silent))
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._run, name="telegram", daemon=True)
            self._worker.start()

    def send_now(self, text: str, silent: bool = False) -> tuple[bool, str]:
        """Send synchronously and return actual (ok, description) for delivery acknowledgement."""
        if not self.enabled:
            return False, "token ou chat_id ausente em config/secrets.ini"
        return self._post(text, silent=silent)

    # ------------------------------------------------------------------ internals
    def _run(self) -> None:
        while True:
            text, silent = self._queue.get()
            ok, description = self._post(text, silent)
            if not ok and time.time() - self._last_failure > 600:
                log.warning("Falha ao enviar mensagem ao Telegram: %s", description)
                self._last_failure = time.time()
            self._queue.task_done()

    def _post(self, text: str, silent: bool) -> tuple[bool, str]:
        payload = urllib.parse.urlencode({
            "chat_id": self.chat_id,
            "text": text[:MAX_LENGTH],
            "parse_mode": "HTML",
            "disable_web_page_preview": "true",
            "disable_notification": "true" if silent else "false",
        }).encode()
        request = urllib.request.Request(API_URL.format(token=self.token, method="sendMessage"), data=payload)
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                body = json.load(response)
        except urllib.error.HTTPError as exc:
            try:
                body = json.loads(exc.read().decode("utf-8", "replace"))
            except ValueError:
                body = {}
            return False, body.get("description") or f"HTTP {exc.code}"
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return False, str(exc)
        if body.get("ok"):
            return True, "enviado"
        return False, body.get("description") or "erro desconhecido"


def discover_chats(token: str, *, timeout: int = 12) -> tuple[bool, dict]:
    """Query Telegram getMe + getUpdates using the bot token to discover available chat IDs.

    Never returns or logs the raw token. Uses stdlib urllib only.
    """
    clean = (token or "").strip()
    if not clean:
        return False, {"message": "Informe o Bot Token do Telegram (obtido no @BotFather).", "chats": []}

    def _call(method: str) -> tuple[bool, dict, str]:
        url = API_URL.format(token=clean, method=method)
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                body = json.load(response)
        except urllib.error.HTTPError as exc:
            try:
                body = json.loads(exc.read().decode("utf-8", "replace"))
            except ValueError:
                body = {}
            return False, {}, body.get("description") or f"HTTP {exc.code}"
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return False, {}, str(exc)
        if body.get("ok"):
            return True, body, "ok"
        return False, {}, body.get("description") or "erro desconhecido"

    ok_me, me_body, err_me = _call("getMe")
    if not ok_me:
        return False, {
            "message": f"Não foi possível autenticar no Telegram com esse token ({err_me}). Confira o token no @BotFather.",
            "chats": [],
        }
    me = me_body.get("result") or {}
    bot_username = str(me.get("username") or "").strip()
    bot_name = str(me.get("first_name") or "").strip()

    ok_upd, upd_body, err_upd = _call("getUpdates?limit=25")
    if not ok_upd:
        return False, {
            "bot_username": bot_username,
            "bot_name": bot_name,
            "message": f"Bot @{bot_username or bot_name} autenticado, mas falhou ao ler mensagens ({err_upd}).",
            "chats": [],
        }

    chats_by_id: dict[str, dict] = {}
    for update in upd_body.get("result") or ():
        if not isinstance(update, dict):
            continue
        msg = (
            update.get("message")
            or update.get("edited_message")
            or update.get("channel_post")
            or (update.get("my_chat_member") if isinstance(update.get("my_chat_member"), dict) else None)
            or {}
        )
        chat = msg.get("chat") if isinstance(msg, dict) else None
        if not isinstance(chat, dict) or chat.get("id") is None:
            continue
        cid = str(chat["id"])
        ctype = str(chat.get("type") or "private")
        title = str(chat.get("title") or "").strip()
        full_name = " ".join(
            part for part in (str(chat.get("first_name") or "").strip(), str(chat.get("last_name") or "").strip())
            if part
        )
        username = str(chat.get("username") or "").strip()
        label = title or full_name or (f"@{username}" if username else f"Chat {cid}")
        text = str(msg.get("text") or "").strip()[:60]
        date = int(msg.get("date") or 0)
        prev = chats_by_id.get(cid)
        if prev is None or date >= prev["last_date"]:
            chats_by_id[cid] = {
                "chat_id": cid,
                "label": label,
                "type": ctype,
                "username": username,
                "last_text": text,
                "last_date": date,
            }

    chats = sorted(chats_by_id.values(), key=lambda c: c["last_date"], reverse=True)
    if chats:
        summary = f"{len(chats)} conversa(s) encontrada(s) no bot @{bot_username or bot_name}."
    else:
        handle = f"@{bot_username}" if bot_username else (bot_name or "seu bot")
        summary = (
            f"Bot {handle} conectado, mas nenhuma conversa recente foi encontrada. "
            f"Abra o Telegram, envie /start ou 'oi' para {handle} e clique novamente em Detectar Chat ID."
        )
    return True, {
        "bot_username": bot_username,
        "bot_name": bot_name,
        "chats": chats,
        "message": summary,
    }


if __name__ == "__main__":  # quick manual check: python src/notify.py
    import os
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    sys.path.insert(0, str(root / "src"))
    from config import AppConfig

    token, chat_id = AppConfig().telegram
    client = Telegram(token, chat_id)
    print("configured:", client.enabled)
    if client.enabled:
        print(client.send_now("✅ <b>Airline Manager 4 Bot</b> conectado ao Telegram."))
