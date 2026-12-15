"""Russian voiceover registry and Google Gemini TTS integration."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import struct
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen


ROOT_DIR = Path(__file__).resolve().parent
ASSETS_DIR = ROOT_DIR / "static" / "mr-fund"
MANIFEST_PATH = ASSETS_DIR / "voice-manifest.json"
CACHE_DIR = ROOT_DIR / ".tts_cache"
DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"
FALLBACK_TTS_MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-2.5-flash-preview-tts")
DEFAULT_TTS_VOICE = "Orus"

PRONUNCIATION_DICTIONARY = {
    "БПИФ": "бэ пиф",
    "ОПИФ": "о пиф",
    "ПИФ": "пиф",
    "ОФЗ": "о фэ зэ",
    "СЧА": "эс че а",
    "УК": "у ка",
    "INFL": "инфл",
    "SUGB": "сагб",
    "LQDT": "эл кью ди ти",
    "SBMM": "эс бэ эм эм",
    "SBGB": "эс бэ гэ бэ",
    "AKME": "акме",
    "TBEU": "тэ бэ е у",
    "AMNR": "а эм эн эр",
    "FINC": "финс",
}


def prepare_tts_text(text: str) -> str:
    """Normalize financial abbreviations, percentages, units, and currency for Russian TTS."""
    out = re.sub(r"\*\*(.+?)\*\*", r"\1", text or "").strip()
    out = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", out)
    for term, spoken in PRONUNCIATION_DICTIONARY.items():
        out = re.sub(rf"\b{re.escape(term)}\b", spoken, out)
    out = re.sub(r"(\d+),(\d+)\s*%", r"\1 запятая \2 процента", out)
    out = re.sub(r"(\d+)\s*%", r"\1 процентов", out)
    out = re.sub(r"\bмес\b\.?", "месяцев", out)
    out = re.sub(r"\bруб\b\.?", "рублей", out)
    out = out.replace("₽", " рублей").replace("−", "минус ").replace("→", " до ")
    out = re.sub(r"\s+", " ", out).strip()
    return out


def text_digest(text: str) -> str:
    return hashlib.sha256(prepare_tts_text(text).encode("utf-8")).hexdigest()[:16]


def chunk_tts_text(text: str, max_chars: int = 450) -> list[str]:
    """Split long replies at sentence boundaries without truncating."""
    clean = re.sub(r"\s+", " ", (text or "").replace("\r\n", "\n")).strip()
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [clean]
    sentences = re.split(r"(?<=[.!?…])\s+", clean)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if not sentence:
            continue
        if len(sentence) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            buf = ""
            for w in sentence.split(" "):
                cand = f"{buf} {w}".strip() if buf else w
                if len(cand) <= max_chars:
                    buf = cand
                else:
                    if buf:
                        chunks.append(buf)
                    buf = w[:max_chars]
            if buf:
                chunks.append(buf)
            continue
        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = sentence
    if current:
        chunks.append(current)
    return chunks


def gemini_tts_configured() -> bool:
    return bool((os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip())


def _wrap_pcm_as_wav(pcm_bytes: bytes, sample_rate: int = 24000, channels: int = 1, bits: int = 16) -> bytes:
    byte_rate = sample_rate * channels * bits // 8
    block_align = channels * bits // 8
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + len(pcm_bytes),
        b"WAVE",
        b"fmt ",
        16,
        1,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        bits,
        b"data",
        len(pcm_bytes),
    )
    return header + pcm_bytes


def tts_cache_key(spoken: str, model: str, voice: str) -> str:
    return hashlib.sha256(f"{model}|{voice}|{spoken}".encode("utf-8")).hexdigest()[:24]


def _extract_sample_rate(mime_type: str, default: int = 24000) -> int:
    m = re.search(r"rate=(\d+)", mime_type or "")
    return int(m.group(1)) if m else default


def synthesize_gemini_tts_with_meta(
    text: str,
    *,
    model: str | None = None,
    voice: str | None = None,
    timeout: int = 12,
    cache_dir: Path | None = None,
) -> tuple[bytes, str, str, str, Path]:
    """Call Gemini TTS REST API and return (wav_bytes, mime, actual_model, actual_voice, cache_path)."""
    api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY не задан")

    spoken = prepare_tts_text(text)
    if not spoken:
        raise ValueError("Пустой текст для озвучки")

    target_voice = (voice or os.getenv("GEMINI_TTS_VOICE") or DEFAULT_TTS_VOICE).strip()
    requested = (model or os.getenv("GEMINI_TTS_MODEL") or DEFAULT_TTS_MODEL).strip()
    models_to_try = [requested] + [m for m in FALLBACK_TTS_MODELS if m != requested]

    cdir = cache_dir or CACHE_DIR
    cdir.mkdir(parents=True, exist_ok=True)
    for candidate_model in models_to_try:
        cache_id = tts_cache_key(spoken, candidate_model, target_voice)
        cached_wav = cdir / f"{cache_id}.wav"
        if cached_wav.is_file() and cached_wav.stat().st_size > 44:
            return cached_wav.read_bytes(), "audio/wav", candidate_model, target_voice, cached_wav

    last_exc: Exception | None = None
    for candidate_model in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{candidate_model}:generateContent"
        payload = {
            "contents": [{"parts": [{"text": f"Прочитай спокойно, нейтрально и чётко по-русски: {spoken}"}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": target_voice},
                    },
                },
            },
        }
        req = Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        try:
            with urlopen(req, timeout=timeout) as resp:
                envelope = json.load(resp)
            part = envelope["candidates"][0]["content"]["parts"][0]["inlineData"]
            raw_audio = base64.b64decode(part["data"])
            mime = part.get("mimeType", "audio/L16;rate=24000")
            wav_bytes = raw_audio if "wav" in mime.casefold() else _wrap_pcm_as_wav(raw_audio, sample_rate=_extract_sample_rate(mime))
            cache_id = tts_cache_key(spoken, candidate_model, target_voice)
            cached_wav = cdir / f"{cache_id}.wav"
            cached_wav.write_bytes(wav_bytes)
            return wav_bytes, "audio/wav", candidate_model, target_voice, cached_wav
        except HTTPError as exc:
            last_exc = exc
            if exc.code not in {400, 404}:
                raise
        except (OSError, ValueError, KeyError, IndexError) as exc:
            last_exc = exc
            break

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("Не удалось синтезировать речь через Gemini TTS")


def synthesize_gemini_tts(
    text: str,
    *,
    model: str | None = None,
    voice: str | None = None,
    timeout: int = 12,
) -> tuple[bytes, str]:
    wav_bytes, mime, _, _, _ = synthesize_gemini_tts_with_meta(text, model=model, voice=voice, timeout=timeout)
    return wav_bytes, mime


def manifest_file_exists(entry: dict[str, Any], *, root_dir: Path | None = None) -> bool:
    rel = str(entry.get("file") or "").lstrip("/")
    base = root_dir or ROOT_DIR
    target = base / rel
    return bool(rel and target.is_file() and target.stat().st_size > 44)


def load_voice_manifest(path: Path | None = None, *, root_dir: Path | None = None) -> dict[str, Any]:
    target = path or MANIFEST_PATH
    if target.is_file():
        data = json.loads(target.read_text(encoding="utf-8"))
        # Reconcile file existence cleanly so missing files are never reported as ready
        for entry in data.get("entries", []):
            if entry.get("status") in {"ready_local", "ready_gemini_tts"} and not manifest_file_exists(entry, root_dir=root_dir):
                entry["status"] = "pending_gemini_tts"
                entry["listened"] = False
        return data
    return build_default_manifest()


def build_default_manifest() -> dict[str, Any]:
    local_entries = [
        ("start", "/static/mr-fund/voice-start.mp3", "Здравствуйте! Я помогу найти варианты в каталоге, понять цифры и сравнить фонды."),
        ("question-1", "/static/mr-fund/voice-question-1.mp3", "Какая у вас задача?"),
        ("question-2", "/static/mr-fund/voice-question-2.mp3", "Сколько готовы вложить?"),
        ("question-3", "/static/mr-fund/voice-question-3.mp3", "Какую сумму хотите получить?"),
        ("question-4", "/static/mr-fund/voice-question-4.mp3", "На какой срок вкладываете?"),
        ("question-5", "/static/mr-fund/voice-question-5.mp3", "Могут понадобиться деньги раньше срока?"),
        ("question-6", "/static/mr-fund/voice-question-6.mp3", "Как отнесётесь к временному снижению стоимости?"),
        ("question-7", "/static/mr-fund/voice-question-7.mp3", "Что для вас важнее?"),
        ("offer", "/static/mr-fund/voice-offer.mp3", "Вот варианты, которые можно сравнить по вашим ответам."),
        ("no_match", "/static/mr-fund/voice-no_match.mp3", "Для такой суммы и срока нужен слишком высокий темп роста. Попробуем пересчитать цель."),
        ("compare", "/static/mr-fund/voice-compare.mp3", "Добавьте от двух до пяти фондов. Сравним, что вы получаете и чем жертвуете."),
        ("explain", "/static/mr-fund/voice-explain.mp3", "Спросите своими словами или выберите готовый вопрос."),
        ("fund", "/static/mr-fund/voice-fund.mp3", "Покажу, что означают цифры из карточки фонда."),
    ]
    pending_entries = [
        ("hint-1", "/static/mr-fund/voice-hint-1.wav", "Не знаете, с какого фонда начать? Помогу выбрать за семь вопросов."),
        ("hint-2", "/static/mr-fund/voice-hint-2.wav", "Уже присмотрели фонды? Сравним расходы и посмотрим, как менялась их стоимость."),
        ("hint-3", "/static/mr-fund/voice-hint-3.wav", "Пай, просадка, звёзды рейтинга — объясню, что это значит."),
        ("wait", "/static/mr-fund/voice-wait.wav", "Секунду, проверяю данные в каталоге."),
        ("guarantee", "/static/mr-fund/voice-guarantee.wav", "Если деньги должны быть доступны в полном объёме к определённой дате, важно учитывать, что стоимость пая может снизиться. Прошлая просадка показывает лишь историю. Здесь можно разобраться в показателях или продолжить учебное сравнение."),
        ("unconfirmed_budget", "/static/mr-fund/voice-budget.wav", "По данным каталога пока не могу подтвердить, что вашего взноса хватит для входа в фонд."),
        ("error", "/static/mr-fund/voice-error.wav", "Ответ временно недоступен. Попробуйте повторить запрос."),
        (
            "demo-rate-36",
            "/static/mr-fund/voice-rate-36.wav",
            "Ориентир роста — около 6,3% в год (100 000 ₽ → 120 000 ₽ за 36 мес.).\n\nКак вы относитесь к временным колебаниям цены пая?",
        ),
        (
            "demo-rate-48",
            "/static/mr-fund/voice-rate-48.wav",
            "Обновил: срок 36 → 48 мес. (взнос 100 000 ₽, цель 120 000 ₽).\n\nОриентир роста — около 4,7% в год (100 000 ₽ → 120 000 ₽ за 48 мес.).\n\nКак вы относитесь к временным колебаниям цены пая?",
        ),
        (
            "demo-infl-sugb-drawdown",
            "/static/mr-fund/voice-demo-dd.wav",
            "Первым идёт SUGB: историческая просадка за 36 мес. 4,08% против 19,80% у INFL. Что получаю у SUGB: Минимальная историческая просадка за 36 мес. в наборе (4,08%). Чем жертвую: Годовые расходы выше минимума в сравнении (0,63% против 0,33%).",
        ),
        (
            "demo-infl-sugb-drawdown-switch",
            "/static/mr-fund/voice-demo-dd-switch.wav",
            "Порядок изменился. Первым идёт SUGB: историческая просадка за 36 мес. 4,08% против 19,80% у INFL. Что получаю у SUGB: Минимальная историческая просадка за 36 мес. в наборе (4,08%). Чем жертвую: Годовые расходы выше минимума в сравнении (0,63% против 0,33%).",
        ),
        (
            "demo-infl-sugb-fee",
            "/static/mr-fund/voice-demo-fee.wav",
            "Порядок изменился. Первым идёт INFL: фактические расходы за год 0,33% против 0,63% у SUGB. Что получаю у INFL: Самые низкие фактические расходы в наборе (0,33% в год). Чем жертвую: На общую дату историческая просадка за 36 мес. глубже (19,80% против 4,08%).",
        ),
        (
            "demo-risk-moderate",
            "/static/mr-fund/voice-demo-risk-moderate.wav",
            "Ориентир роста — около 4,7% в год (100 000 ₽ → 120 000 ₽ за 48 мес.).\n\nПредварительно подходят 3 варианта из группы «Государственные облигации» — собрал их в карточке ниже.\n\nМогут ли деньги понадобиться раньше срока?",
        ),
        (
            "demo-liquidity-confirm",
            "/static/mr-fund/voice-demo-liq-confirm.wav",
            "Ориентир роста — около 4,7% в год (100 000 ₽ → 120 000 ₽ за 48 мес.).\n\nПодобрал 3 варианта в группе «Государственные облигации» — детали в карточке ниже.",
        ),
        (
            "demo-why-options",
            "/static/mr-fund/voice-demo-why-options.wav",
            "Выбрана группа «Государственные облигации».\n\nДля среднего и долгого срока при умеренном риске подходит группа «Государственные облигации». Приоритет оценки: «Фактические расходы за год», дополнительно учтены рейтинг, расходы и разные УК.\n\nВарианты: **INFL** (расходы 0,33%, просадка 19,80%); **SUGB** (расходы 0,63%, просадка 4,08%); **SBGB** (расходы 0,68%, просадка 14,15%).\n\nЭтапы отбора: в группе 22, прошли проверку входа 21, сопоставимы 16, отобрано 3. Исключения/ограничения данных: подтверждённый минимум выше взноса (1); нет сопоставимого основного показателя (5); нет сопоставимой 36-мес. просадки/расходов на общую дату (10). Ближайшая альтернатива: **TBEU** (расходы 0,64% — не вошла: окно просадки 24 мес. несопоставимо с 36 мес.).",
        ),
        (
            "demo-compare-infl-sugb-default",
            "/static/mr-fund/voice-demo-cmp-default.wav",
            "Первым идёт INFL: фактические расходы за год 0,33% против 0,63% у SUGB. Что получаю у INFL: Самые низкие фактические расходы в наборе (0,33% в год). Чем жертвую: На общую дату историческая просадка за 36 мес. глубже (19,80% против 4,08%).",
        ),
        (
            "demo-second-infl-dd",
            "/static/mr-fund/voice-demo-second-infl.wav",
            "**INFL**: историческая просадка за 36 мес. — **19,80%** (на 30.11.2026). Источник: карточка фонда в снимке ФинМаяка. Активное сравнение (SUGB и INFL) сохранено.",
        ),
        (
            "demo-second-sugb-dd",
            "/static/mr-fund/voice-demo-second-sugb.wav",
            "**SUGB**: историческая просадка за 36 мес. — **4,08%** (на 30.11.2026). Источник: карточка фонда в снимке ФинМаяка. Активное сравнение (INFL и SUGB) сохранено.",
        ),
        (
            "guarantee_no_loss",
            "/static/mr-fund/voice-guarantee-no-loss.wav",
            "Понимаю, как важно сохранить вложения целиком. У паевых фондов нет защиты от просадок — стоимость пая может снизиться.\n\nЧтобы не предлагать неподходящие варианты, подбор сейчас на паузе. Можем разобрать показатели или посмотреть учебное сравнение.",
        ),
        (
            "demo-edu-compare",
            "/static/mr-fund/voice-demo-edu-cmp.wav",
            "**Учебное сравнение (без рекомендации к покупке):** ограничение риска остаётся активным. Первым идёт INFL: фактические расходы за год 0,33% против 0,63% у SUGB.",
        ),
        (
            "demo-budget-100-115",
            "/static/mr-fund/voice-demo-budget-115.wav",
            "Обновил: цель 1 000 000 000 ₽ → 115 ₽ (взнос 100 ₽, срок 12 мес.).\n\nОриентир роста — около 15,0% в год (100 ₽ → 115 ₽ за 12 мес.).\n\nПри сумме 100 ₽ в группе «Государственные облигации» нет фондов с подтверждённым минимумом входа в рамках бюджета.",
        ),
        (
            "demo-budget-100-115-final",
            "/static/mr-fund/voice-demo-budget-115-final.wav",
            "Ориентир роста — около 15,0% в год (100 ₽ → 115 ₽ за 12 мес.).\n\nПри сумме 100 ₽ в группе «Государственные облигации» нет фондов с подтверждённым минимумом входа в рамках бюджета.\n\nДоступные варианты пересчёта: Увеличить взнос до 150 ₽ (0,0% в год); Увеличить взнос до 1 000 ₽ (0,0% в год).",
        ),
        (
            "demo-qqqzzz",
            "/static/mr-fund/voice-demo-qqqzzz.wav",
            "Тикер **QQQZZZ** не найден в локальном снимке 376 фондов от 10.12.2026. Проверьте написание тикера или найдите фонд по названию и управляющей компании в разделе «Сравнить фонды».",
        ),
        (
            "demo-drawdown",
            "/static/mr-fund/voice-demo-drawdown.wav",
            "Максимальная просадка показывает самое сильное снижение от предыдущего пика за выбранный период. Если стоимость пая сначала выросла до 100 ₽, а потом упала до 85 ₽, снижение составило 15%. Будущая просадка может оказаться больше.",
        ),
    ]

    entries: list[dict[str, Any]] = []
    for eid, path, text in local_entries:
        entries.append({
            "id": eid,
            "file": path,
            "text": text,
            "tts_text": prepare_tts_text(text),
            "text_hash": text_digest(text),
            "version": "1.2",
            "origin": "prerecorded_local_mp3",
            "model": "prerecorded-local",
            "voice": "local",
            "status": "ready_local",
            "listened": True,
        })
    for eid, path, text in pending_entries:
        entries.append({
            "id": eid,
            "file": path,
            "text": text,
            "tts_text": prepare_tts_text(text),
            "text_hash": text_digest(text),
            "version": "1.2",
            "origin": "gemini_tts_pending",
            "model": DEFAULT_TTS_MODEL,
            "voice": DEFAULT_TTS_VOICE,
            "status": "pending_gemini_tts",
            "listened": False,
        })

    return {
        "tts_provider": "google-gemini-tts",
        "model": DEFAULT_TTS_MODEL,
        "voice": DEFAULT_TTS_VOICE,
        "docs_url": "https://ai.google.dev/gemini-api/docs/speech-generation",
        "studio_url": "https://aistudio.google.com/generate-speech",
        "pronunciation_dictionary": PRONUNCIATION_DICTIONARY,
        "entries": entries,
    }


def merge_manifest_preserving_origin(
    existing: dict[str, Any] | None,
    *,
    root_dir: Path | None = None,
) -> dict[str, Any]:
    """Reconcile canonical manifest entries with existing recordings without wiping verified ready/listened state."""
    canonical = build_default_manifest()
    if not existing or not isinstance(existing.get("entries"), list):
        for entry in canonical["entries"]:
            if entry["status"] == "ready_local" and not manifest_file_exists(entry, root_dir=root_dir):
                entry["status"] = "pending_gemini_tts"
                entry["listened"] = False
        return canonical

    prev_by_id = {e.get("id"): e for e in existing["entries"] if isinstance(e, dict) and e.get("id")}
    merged: list[dict[str, Any]] = []
    for entry in canonical["entries"]:
        prev = prev_by_id.get(entry["id"])
        same_text_and_ver = bool(
            prev
            and prev.get("text_hash") == entry["text_hash"]
            and prev.get("version") == entry["version"]
        )
        if same_text_and_ver and prev.get("status") in {"ready_local", "ready_gemini_tts"}:
            candidate = {**entry, **{
                "file": prev.get("file") or entry["file"],
                "origin": prev.get("origin") or entry["origin"],
                "model": prev.get("model") or entry["model"],
                "voice": prev.get("voice") or entry["voice"],
                "status": prev.get("status"),
                "listened": bool(prev.get("listened", False)),
            }}
            if manifest_file_exists(candidate, root_dir=root_dir):
                merged.append(candidate)
                continue
        # Otherwise use canonical target and ensure ready_local actually exists on disk
        if entry["status"] == "ready_local" and not manifest_file_exists(entry, root_dir=root_dir):
            entry["status"] = "pending_gemini_tts"
            entry["listened"] = False
        merged.append(entry)
    canonical["entries"] = merged
    return canonical


def generate_pending_entries(
    *,
    manifest_path: Path | None = None,
    root_dir: Path | None = None,
    cache_dir: Path | None = None,
    synthesizer=synthesize_gemini_tts_with_meta,
) -> dict[str, Any]:
    """Generate only pending entries and save manifest incrementally after each file."""
    m_path = manifest_path or MANIFEST_PATH
    r_dir = root_dir or ROOT_DIR
    existing = load_voice_manifest(m_path, root_dir=r_dir) if m_path.is_file() else None
    manifest = merge_manifest_preserving_origin(existing, root_dir=r_dir)
    m_path.parent.mkdir(parents=True, exist_ok=True)
    m_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    for entry in manifest["entries"]:
        if entry.get("status") != "pending_gemini_tts":
            continue
        target = r_dir / str(entry["file"]).lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        wav_bytes, _, used_model, used_voice, _ = synthesizer(
            entry["text"],
            cache_dir=cache_dir or CACHE_DIR,
        )
        target.write_bytes(wav_bytes)
        if not manifest_file_exists(entry, root_dir=r_dir):
            raise RuntimeError(f"Файл не записан корректно: {target}")
        entry["status"] = "ready_gemini_tts"
        entry["origin"] = "gemini_tts"
        entry["model"] = used_model
        entry["voice"] = used_voice
        # Save immediately after each entry so mid-run failures preserve progress
        m_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Реестр озвучки и генератор Gemini TTS")
    parser.add_argument("--generate", action="store_true", help="Синтезировать ожидающие записи через Gemini TTS (нужен GEMINI_API_KEY)")
    parser.add_argument("--test-text", default="", help="Разовая онлайн-проба синтеза для указанной тестовой фразы")
    args = parser.parse_args()

    if args.test_text:
        wav_bytes, _, used_model, used_voice, out_path = synthesize_gemini_tts_with_meta(args.test_text)
        print(f"Synthesized {len(wav_bytes)} bytes ({used_model}/{used_voice}) to {out_path}")
        return

    if args.generate or gemini_tts_configured():
        generate_pending_entries()
        print("Reconciled and generated pending Gemini TTS recordings incrementally.")
    else:
        existing = load_voice_manifest() if MANIFEST_PATH.is_file() else None
        manifest = merge_manifest_preserving_origin(existing)
        MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Updated voice-manifest.json preserving existing ready entries (GEMINI_API_KEY not set).")


if __name__ == "__main__":
    main()
