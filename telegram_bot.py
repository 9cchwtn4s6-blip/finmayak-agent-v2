"""Telegram polling bot for the FinMayak assistant and Mini App."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen


LOG = logging.getLogger("finmayak.telegram")
APP_MODES = ("start", "goal", "compare", "explain")
MODE_LABELS = {
    "start": "Все возможности",
    "goal": "Подобрать по цели",
    "compare": "Сравнить фонды",
    "explain": "Объяснить показатель",
}
_agent_states: dict[int, dict] = {}


class TelegramAPIError(RuntimeError):
    def __init__(self, code: int):
        self.code = code
        super().__init__(f"Telegram Bot API error {code}")


def _token() -> str:
    return os.getenv("TELEGRAM_BOT_TOKEN", "").strip()


def _api(method: str, payload: dict, timeout: float = 40) -> object:
    token = _token()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")
    request = Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        try:
            body = json.loads(error.read().decode("utf-8"))
            code = int(body.get("error_code") or error.code)
        except Exception:
            code = int(error.code)
        raise TelegramAPIError(code) from None
    except URLError as error:
        raise RuntimeError(type(error.reason).__name__) from None
    if not isinstance(result, dict) or not result.get("ok"):
        code = int(result.get("error_code") or 0) if isinstance(result, dict) else 0
        raise TelegramAPIError(code)
    return result.get("result")


def _base_app_url() -> str:
    configured = os.getenv("TELEGRAM_MINI_APP_URL", "").strip()
    if not configured:
        domain = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip()
        configured = f"https://{domain}/" if domain else ""
    if not configured:
        return ""
    parts = urlsplit(configured)
    if parts.scheme != "https" or not parts.netloc:
        return ""
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


def _app_url(mode: str) -> str:
    base = _base_app_url()
    if not base:
        return ""
    parts = urlsplit(base)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["mini"] = mode if mode in APP_MODES else "start"
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", urlencode(query), ""))


def _keyboard(chat_type: str = "private") -> dict:
    rows = []
    for mode in APP_MODES:
        label = MODE_LABELS[mode]
        url = _app_url(mode) if chat_type == "private" else ""
        button = {"text": label}
        if url:
            button["web_app"] = {"url": url}
        else:
            button["callback_data"] = f"open:{mode}"
        rows.append([button])
    return {"inline_keyboard": rows}


def _set_bot_menu() -> None:
    url = _app_url("start")
    if not url:
        return
    _api("setChatMenuButton", {
        "menu_button": {
            "type": "web_app",
            "text": "ФинМаяк",
            "web_app": {"url": url},
        },
    })


def _agent_turn(message: str, state: dict | None) -> dict:
    payload = json.dumps({
        "message": message[:4000],
        "state": state or {},
        "offline": True,
    }, ensure_ascii=False).encode("utf-8")
    request = Request(
        f"http://127.0.0.1:{os.getenv('PORT', '8000')}/api/agent",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=45) as response:
        result = json.loads(response.read().decode("utf-8"))
    return result if isinstance(result, dict) else {}


async def _send_message(chat_id: int, text: str, chat_type: str = "private") -> None:
    await asyncio.to_thread(_api, "sendMessage", {
        "chat_id": chat_id,
        "text": text[:4000],
        "reply_markup": _keyboard(chat_type),
        "disable_web_page_preview": True,
    })


async def _handle_update(update: dict) -> None:
    message = update.get("message")
    if isinstance(message, dict):
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if not isinstance(chat_id, int):
            return
        chat_type = str(chat.get("type") or "private")
        if isinstance(message.get("web_app_data"), dict):
            data = str(message["web_app_data"].get("data") or "")[:1000]
            await _send_message(chat_id, f"Получил данные из мини-приложения: {data}", chat_type)
            return
        text = str(message.get("text") or "").strip()
        if not text:
            await _send_message(chat_id, "Напишите вопрос о фондах или откройте один из режимов ниже.", chat_type)
            return
        command = text.split(maxsplit=1)[0].split("@", 1)[0].casefold()
        if command in {"/start", "/app"}:
            await _send_message(
                chat_id,
                "Привет, я Мистер Тренд, помогу подобрать фонд на Финмаяке MOEX!",
                chat_type,
            )
            return
        if command in {"/help", "/menu"}:
            await _send_message(chat_id, "Откройте один из режимов или задайте вопрос о фондах.", chat_type)
            return
        if text.startswith("/"):
            await _send_message(chat_id, "Не знаю такую команду. Откройте меню или напишите вопрос о фондах.", chat_type)
            return
        try:
            result = await asyncio.to_thread(_agent_turn, text, _agent_states.get(chat_id))
            next_state = result.get("state")
            if isinstance(next_state, dict):
                _agent_states[chat_id] = next_state
            reply = str(result.get("reply") or "Не получилось подготовить ответ. Попробуйте переформулировать вопрос.")
        except Exception as error:
            LOG.warning("Local agent request failed (%s)", type(error).__name__)
            reply = "Локальный помощник сейчас недоступен. Откройте приложение или попробуйте ещё раз позже."
        await _send_message(chat_id, reply, chat_type)
        return

    callback = update.get("callback_query")
    if isinstance(callback, dict):
        callback_id = str(callback.get("id") or "")
        data = str(callback.get("data") or "")
        if callback_id:
            try:
                await asyncio.to_thread(_api, "answerCallbackQuery", {"callback_query_id": callback_id})
            except Exception:
                pass
        if data.startswith("open:"):
            chat = (callback.get("message") or {}).get("chat") or {}
            chat_id = chat.get("id")
            mode = data.split(":", 1)[1]
            if isinstance(chat_id, int):
                if _app_url(mode):
                    await _send_message(chat_id, "Откройте Mini App кнопкой меню «Открыть приложение» и выберите нужный режим.")
                else:
                    await _send_message(chat_id, "Mini App появится в меню после публикации приложения с HTTPS-адресом.")


async def run_polling() -> None:
    if not _token():
        return
    try:
        await asyncio.to_thread(_api, "setMyCommands", {"commands": [
            {"command": "start", "description": "Открыть меню ФинМаяка"},
            {"command": "app", "description": "Открыть режимы помощника"},
            {"command": "help", "description": "Помощь и список режимов"},
        ]})
        try:
            await asyncio.to_thread(_set_bot_menu)
        except Exception as error:
            LOG.warning("Telegram Mini App menu was not set (%s)", type(error).__name__)
    except Exception as error:
        LOG.warning("Telegram bot setup failed (%s)", type(error).__name__)

    offset = 0
    while True:
        try:
            updates = await asyncio.to_thread(_api, "getUpdates", {
                "offset": offset,
                "timeout": 25,
                "allowed_updates": ["message", "callback_query"],
            }, 35)
            for update in updates if isinstance(updates, list) else []:
                if isinstance(update, dict):
                    offset = max(offset, int(update.get("update_id") or 0) + 1)
                    try:
                        await _handle_update(update)
                    except Exception as error:
                        LOG.warning("Telegram update failed (%s)", type(error).__name__)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            LOG.warning("Telegram polling failed (%s)", type(error).__name__)
            await asyncio.sleep(5)
