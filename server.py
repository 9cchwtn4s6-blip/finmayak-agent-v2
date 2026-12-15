import argparse
import fund_conversation
import asyncio
import csv
import hashlib
import hmac
import io
import json
import math
import os
import re
import sqlite3
import time
from contextlib import asynccontextmanager
from urllib.error import HTTPError
from dataclasses import asdict, replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from catalog import (
    CRITERIA,
    DEMO_PAIR,
    GROUP_SOURCES,
    GROUPS,
    Fund,
    compare_selected,
    day_text,
    percent,
)
from contest_catalog import load_public_catalog
from dialogue import GREETING, HORIZONS, TOPICS, Intent, Session, respond_context
from agent import AgentState, _stale_revision_guard, run_agent_turn, coaching_intent, _requests_guarantee_or_zero_loss
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
import guardrails
import goal_book
import contextual_tools
import agent_decisions
from monitor import CATALOG_STORE
from guardrails import (
    GuardVerdict,
    ResponseCache,
    authorize_tool_call,
    build_cache_key,
    build_trace_record,
    classify_simple_deterministic,
    config_fingerprint,
    inspect_input_guardrails,
    is_context_independent_message,
    load_agent_config,
    mask_sensitive_data,
    record_trace,
    resolve_public_role,
    route_query,
)
from model import (
    _load_local_env,
    active_cloud_model,
    active_cloud_provider,
    answer_from_knowledge,
    agent_prompt_fingerprint,
    chat_prompt_fingerprint,
    classify,
    cloud_configured,
    gigachat_embeddings,
    knowledge_prompt_fingerprint,
    minimize_cloud_state,
    plan_cloud_action,
)
from knowledge import (
    CORPUS_VERSION, Passage, explanation_style, fallback_text, find_passages,
    prior_passage, teaching_example,
)
from knowledge_index import SPARSE_MODEL, rank_passages, text_vectors
from tts import (
    CACHE_DIR as TTS_CACHE_DIR,
    chunk_tts_text,
    gemini_tts_configured,
    load_voice_manifest,
    manifest_file_exists,
    prepare_tts_text,
    synthesize_gemini_tts_with_meta,
    text_digest,
)
from planner import (
    GOAL_KINDS,
    LIQUIDITY_OPTIONS,
    RISK_OPTIONS,
    GoalInput,
    evaluate_goal,
)


STATIC_DIR = Path(__file__).with_name("static")
ROOT_DIR = Path(__file__).resolve().parent
_INITIAL_FUNDS: tuple[Fund, ...] = CATALOG_STORE.funds()
FUNDS: tuple[Fund, ...] = _INITIAL_FUNDS


def active_funds() -> tuple[Fund, ...]:
    """Return live updated funds unless a test explicitly overrode server.FUNDS."""
    if FUNDS is not _INITIAL_FUNDS:
        return FUNDS
    CATALOG_STORE.sync_if_stale(on_change=RESPONSE_CACHE.clear)
    return CATALOG_STORE.funds()


_BUILD_FILES = (
    "agent.py",
    "catalog.py",
    "contest_catalog.py",
    "dialogue.py",
    "knowledge.py",
    "knowledge_index.py",
    "guardrails.py",
    "monitor.py",
    "agent_config.json",
    "model.py",
    "contextual_tools.py",
    "agent_decisions.py",
    "fund_conversation.py",
    "fund_evidence.py",
    "goal_book.py",
    "planner.py",
    "server.py",
    "tts.py",
    "finmayak_snapshot.py",
    "static/mr-fund.js",
    "static/mr-fund.css",
    "static/finmayak-contest.js",
    "static/finmayak-guide.js",
    "static/finmayak-addon.js",
    "static/finmayak-addon.css",
    "static/mr-fund/idle.webp",
    "static/mr-fund/idle.webm",
    "static/mr-fund/voice-manifest.json",
)

@lru_cache(maxsize=2)
def _health_config_snapshot(loader, path, stamp):
    return loader()


def _health_config():
    path = guardrails.CONFIG_PATH
    try:
        attrs = path.stat()
    except OSError:
        return load_agent_config()
    return _health_config_snapshot(load_agent_config, path, (
        attrs.st_mtime_ns, attrs.st_ctime_ns, attrs.st_size, attrs.st_ino))


_INIT_CFG = _health_config()
_ROUTING_CFG = _INIT_CFG.get("routing") or {}
RESPONSE_CACHE = ResponseCache(
    ttl_sec=int(_ROUTING_CFG.get("cache_ttl_sec") or 300),
    max_entries=int(_ROUTING_CFG.get("cache_max_entries") or 256),
)


@lru_cache(maxsize=2)
def _fingerprint_for_files(files):
    h = hashlib.sha256()
    for rel, path, *_ in files:
        h.update(rel.encode("utf-8"))
        h.update(path.read_bytes())
    return h.hexdigest()[:12]


def _scan_build_files() -> str:
    # Avoid reading all assets on each chat message. Invalidate on edit or replacement.
    files = []
    for rel in _BUILD_FILES:
        path = ROOT_DIR / rel
        try:
            st = path.stat()
        except FileNotFoundError:
            continue
        files.append((rel, path, st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino))
    return _fingerprint_for_files(tuple(files))


STARTUP_BUILD_FINGERPRINT: str = _scan_build_files()
_disk_fp = STARTUP_BUILD_FINGERPRINT
_scan_after = time.monotonic() + 1
_scanner = ThreadPoolExecutor(max_workers=1, thread_name_prefix="build-check")
_scan_task = None


def compute_build_fingerprint() -> str:
    """Serve the last completed disk check without blocking an async request on asset I/O."""
    global _scan_after, _disk_fp, _scan_task
    now = time.monotonic()
    if _scan_task is not None and _scan_task.done():
        try:
            _disk_fp = _scan_task.result()
        except OSError:
            _disk_fp = "unavailable"
        _scan_task = None
    if _scan_task is None and now >= _scan_after:
        _scan_after = now + 1
        _scan_task = _scanner.submit(_scan_build_files)
    return _disk_fp


STARTUP_TIME_ISO: str = datetime.now(timezone.utc).isoformat(timespec="seconds")


def runtime_fingerprint_fields() -> dict[str, Any]:
    """Bind reported fingerprint to the actual startup code while exposing live disk drift."""
    disk_fp = compute_build_fingerprint()
    return {
        "build_fingerprint": STARTUP_BUILD_FINGERPRINT,
        "disk_fingerprint": disk_fp,
        "stale_process": disk_fp != STARTUP_BUILD_FINGERPRINT,
        "started_at": STARTUP_TIME_ISO,
        "pid": os.getpid(),
    }


def serialize_fund(fund: Fund) -> dict[str, Any]:
    return {
        "id": fund.id,
        "name": fund.name,
        "ticker": fund.ticker,
        "label": fund.label,
        "group": fund.group,
        "group_name": GROUPS[fund.group],
        "group_source": f"https://finmayak.com/groups/{GROUP_SOURCES[fund.group]}",
        "kind": fund.kind,
        "manager": fund.manager,
        "source": fund.source,
        "checked_on": day_text(fund.checked_on),
        "checked_on_iso": fund.checked_on.isoformat(),
        "card_date": day_text(fund.card_date),
        "fee": float(fund.fee) if fund.fee is not None else None,
        "fee_text": percent(fund.fee),
        "fee_date": day_text(fund.fee_date),
        "drawdown": float(fund.drawdown) if fund.drawdown is not None else None,
        "drawdown_text": percent(fund.drawdown),
        "drawdown_months": fund.drawdown_months,
        "drawdown_date": day_text(fund.drawdown_date),
        "annual_return": float(fund.annual_return) if fund.annual_return is not None else None,
        "annual_return_text": percent(fund.annual_return, signed=True),
        "return_date": day_text(fund.return_date),
        "period_returns": {
            p: {"value": float(val), "text": percent(val, signed=True), "date": day_text(dt)}
            for p, (val, dt) in fund.period_return_map().items()
        },
        "available_periods": list(fund.available_return_periods()),
        "stars": fund.stars,
        "rating_date": day_text(fund.rating_date),
        "rating_kind": fund.rating_kind,
        "rating_text": _rating_label(fund),
        "min_amount": float(fund.min_amount) if fund.min_amount is not None else None,
        "min_amount_date": day_text(fund.min_amount_date),
        "min_amount_basis": fund.min_amount_basis,
        "min_amount_verified": fund.min_amount_verified,
        "pending_verification": fund.pending_verification,
        "data_origin": getattr(fund, "data_origin", "snapshot"),
        "live_price_rub": float(fund.live_price_rub) if getattr(fund, "live_price_rub", None) is not None else None,
        "live_price_at": getattr(fund, "live_price_at", ""),
    }


def _rating_label(fund: Fund) -> str:
    if fund.rating_kind == "not_rated":
        return "Группа без звёзд"
    if fund.stars is None:
        return "Рейтинг отсутствует"
    kind_name = "Предварительный рейтинг" if fund.rating_kind == "young" else "Рейтинг группы"
    return f"{kind_name} · {fund.stars}/5 · {day_text(fund.rating_date)}"


def _build_demo_intro() -> str:
    funds = active_funds()
    cmp_res = compare_selected(funds, list(DEMO_PAIR), "drawdown")
    if len(cmp_res.ordered) >= 2:
        first, second = cmp_res.ordered[0], cmp_res.ordered[1]
        dd_date = day_text(cmp_res.drawdown_reference_date) or "общую дату"
        return (
            f"Сравнение {first.label} и {second.label} по исторической просадке за 36 мес. "
            f"(на {dd_date}): первым идёт {first.label} — {percent(first.drawdown)} против {percent(second.drawdown)} у {second.label}. "
            "Переключите критерий на «Ниже расходы» или напишите «Мне важнее расходы»."
        )
    return "Выберите два фонда из каталога, чтобы сравнить их по расходам или исторической просадке."


def bootstrap_payload(*, include_funds=True) -> dict[str, Any]:
    funds = active_funds()
    snapshot_date = day_text(max(f.checked_on for f in funds))
    mon_status = CATALOG_STORE.status(load_agent_config())
    payload = {
        "snapshot_date": snapshot_date,
        "fund_count": len(funds),
        "group_count": len(GROUPS),
        "groups": GROUPS,
        "group_sources": {k: f"https://finmayak.com/groups/{v}" for k, v in GROUP_SOURCES.items()},
        "criteria": CRITERIA,
        "demo_pair": list(DEMO_PAIR),
        "demo_intro": _build_demo_intro(),
        "greeting": GREETING,
        "horizons": HORIZONS,
        "topics": TOPICS,
        "goal_kinds": GOAL_KINDS,
        "liquidity_options": LIQUIDITY_OPTIONS,
        "risk_options": RISK_OPTIONS,
        "cloud_configured": cloud_configured(),
        "cloud_provider": active_cloud_provider(),
        "cloud_model": active_cloud_model(),
        "gemini_tts_configured": gemini_tts_configured(),
        "monitoring": mon_status,
        **runtime_fingerprint_fields(),
    }
    if include_funds:
        payload["funds"] = [serialize_fund(f) for f in funds]
    return payload


async def workspace_handler(request: Request) -> Response:
    path = "/" + request.path_params["path"]
    if path not in {"/", "/guide", "/compare", "/funds", "/methodology"} and not re.fullmatch(r"/funds/\d+", path):
        return Response(status_code=404)
    query = "?" + request.url.query if request.url.query else ""
    return RedirectResponse(path + query, status_code=307)


async def api_funds(_request: Request) -> JSONResponse:
    return JSONResponse(bootstrap_payload())


async def api_guide_options(_request: Request) -> JSONResponse:
    return JSONResponse(bootstrap_payload(include_funds=False))


async def api_health(_request: Request) -> JSONResponse:
    cfg = _health_config()
    funds = active_funds()
    prompt_ver, cfg_hash = config_fingerprint(cfg)
    snap_date = day_text(max(f.checked_on for f in funds))
    mon = CATALOG_STORE.status(cfg)
    rev = CATALOG_STORE.revision
    plan_hash = agent_prompt_fingerprint(snapshot_date=snap_date, fund_count=len(funds), catalog_revision=rev, cfg=cfg)
    return JSONResponse({
        "status": "ok",
        **runtime_fingerprint_fields(),
        "snapshot_date": snap_date,
        "fund_count": len(funds),
        "cloud_configured": cloud_configured(),
        "cloud_provider": active_cloud_provider(),
        "cloud_model": active_cloud_model(),
        "gemini_tts_configured": gemini_tts_configured(),
        "prompt_version": prompt_ver,
        "config_hash": cfg_hash,
        "effective_prompt_hash": plan_hash,
        "knowledge_version": CORPUS_VERSION,
        "knowledge_prompt_hash": knowledge_prompt_fingerprint(plan_hash, CORPUS_VERSION),
        "chat_prompt_hash": chat_prompt_fingerprint(snapshot_date=snap_date, fund_count=len(funds), catalog_revision=rev, cfg=cfg),
        "monitoring_revision": rev,
        "monitoring_mode": mon["mode"],
        "live_moex_updated": mon["live_moex_updated"],
        "live_finmayak_updated": mon["live_finmayak_updated"],
    })


async def api_monitoring_status(request: Request) -> JSONResponse:
    CATALOG_STORE.sync_if_stale(on_change=RESPONSE_CACHE.clear)
    CATALOG_STORE.watch(request.query_params.get("funds", "").split(",")[:5])
    return JSONResponse(CATALOG_STORE.status(load_agent_config()))


def _verify_monitoring_auth(request: Request, *, require_secret: bool = False) -> JSONResponse | None:
    secret = (os.getenv("MONITORING_CRON_SECRET") or os.getenv("CRON_SECRET") or "").strip()
    auth = (request.headers.get("authorization") or "").strip()
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    client_host = (request.client.host if request.client else "").strip()
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    is_loopback = client_host in {"127.0.0.1", "::1", "localhost", "testclient"} and (
        not forwarded or forwarded in {"127.0.0.1", "::1", "localhost"}
    )
    if secret:
        if not token or not hmac.compare_digest(token, secret):
            return JSONResponse({"error": "Требуется корректный токен авторизации служебного мониторинга."}, status_code=401)
        return None
    if require_secret or os.getenv("VERCEL") or not is_loopback:
        return JSONResponse({"error": "Служебный запуск мониторинга требует настроенного секрета авторизации."}, status_code=401)
    return None


async def api_monitoring_refresh(request: Request) -> JSONResponse:
    raw = await request.body()
    mode = "hybrid"
    if raw and raw.strip():
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            return JSONResponse({"error": "Некорректный JSON в теле запроса."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Тело запроса должно быть JSON-объектом."}, status_code=400)
        raw_mode = body.get("mode", "hybrid")
        if not isinstance(raw_mode, str) or raw_mode not in {"hybrid", "moex", "finmayak"}:
            return JSONResponse({"error": "Допустимые режимы мониторинга: hybrid, moex, finmayak."}, status_code=400)
        mode = str(raw_mode)

    auth_err = _verify_monitoring_auth(request, require_secret=False)
    if auth_err is not None:
        return auth_err

    cfg = load_agent_config()
    if not bool((cfg.get("monitoring") or {}).get("enabled", True)):
        return JSONResponse({"status": "disabled", **CATALOG_STORE.status(cfg)}, status_code=503)

    res = await asyncio.to_thread(
        CATALOG_STORE.refresh,
        mode=mode,
        force=False,
        on_change=RESPONSE_CACHE.clear,
        cfg=cfg,
    )
    return JSONResponse(res)


async def api_monitoring_cron(request: Request) -> JSONResponse:
    auth_err = _verify_monitoring_auth(request, require_secret=True)
    if auth_err is not None:
        return auth_err
    cfg = load_agent_config()
    mon = cfg.get("monitoring") or {}
    if not bool(mon.get("enabled", True)):
        return JSONResponse({"status": "disabled", **CATALOG_STORE.status(cfg)}, status_code=503)
    mode = str(request.query_params.get("mode") or mon.get("mode") or "hybrid")
    if mode not in {"hybrid", "moex", "finmayak"}:
        return JSONResponse({"error": "Допустимые режимы мониторинга: hybrid, moex, finmayak."}, status_code=400)
    res = await asyncio.to_thread(
        CATALOG_STORE.refresh,
        mode=mode,
        force=False,
        on_change=RESPONSE_CACHE.clear,
        cfg=cfg,
    )
    return JSONResponse(res)


async def api_snapshot_csv(_request: Request) -> Response:
    rows = [asdict(fund) for fund in active_funds()]
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return Response(stream.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="funds.csv"'})


async def favicon_handler(_request: Request) -> Response:
    return Response(status_code=204)


async def _read_json_dict(request: Request) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    try:
        raw = await request.body()
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None, JSONResponse({"error": "Некорректный JSON в теле запроса."}, status_code=400)
    if not isinstance(data, dict):
        return None, JSONResponse({"error": "Тело запроса должно быть JSON-объектом."}, status_code=400)
    return data, None


def _parse_finite_float(value: Any, field: str, errors: dict[str, str], label: str) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        errors[field] = f"Поле «{label}» должно быть конечным числом."
        return None
    try:
        parsed = float(str(value).strip()) if isinstance(value, str) else float(value)
    except (ValueError, OverflowError):
        errors[field] = f"Поле «{label}» должно быть конечным числом."
        return None
    if not math.isfinite(parsed) or parsed <= 0:
        errors[field] = f"Укажите значение «{label}» конечным числом больше нуля."
        return None
    return parsed


def _parse_positive_int(value: Any, field: str, errors: dict[str, str], label: str) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        errors[field] = f"Поле «{label}» должно быть целым положительным числом."
        return None
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            errors[field] = f"Поле «{label}» должно быть целым числом месяцев."
            return None
        parsed = int(value)
    elif isinstance(value, int):
        parsed = value
    else:
        raw = value.strip()
        if not re.fullmatch(r"[+-]?\d+", raw):
            errors[field] = f"Поле «{label}» должно быть целым числом месяцев."
            return None
        try:
            parsed = int(raw)
        except ValueError:
            errors[field] = f"Число в поле «{label}» слишком длинное."
            return None
    if parsed <= 0:
        errors[field] = f"Укажите значение «{label}» больше нуля."
        return None
    return parsed


async def api_evaluate(request: Request) -> JSONResponse:
    body, err_resp = await _read_json_dict(request)
    if err_resp is not None:
        return err_resp
    assert body is not None

    field_errors: dict[str, str] = {}
    amount_unknown = bool(body.get("amount_unknown", False))
    target_skipped = bool(body.get("target_skipped", False))
    months_unknown = bool(body.get("months_unknown", False))

    amount = None if amount_unknown else _parse_finite_float(body.get("amount"), "amount", field_errors, "Сумма взноса")
    target = None if target_skipped else _parse_finite_float(body.get("target"), "target", field_errors, "Целевая сумма")
    months = None if months_unknown else _parse_positive_int(body.get("months"), "months", field_errors, "Срок в месяцах")

    for str_key in ("goal_kind", "liquidity", "risk_tolerance", "kind_filter", "group_override", "criterion"):
        val = body.get(str_key)
        if val is not None and not isinstance(val, str):
            return JSONResponse({"error": f"Поле {str_key} должно быть строкой."}, status_code=400)

    goal = GoalInput(
        goal_kind=str(body.get("goal_kind") or ""),
        amount=amount,
        amount_unknown=amount_unknown,
        target=target,
        target_skipped=target_skipped,
        months=months,
        months_unknown=months_unknown,
        liquidity=str(body.get("liquidity") or ""),
        risk_tolerance=str(body.get("risk_tolerance") or ""),
        kind_filter=str(body.get("kind_filter") or "all"),
        group_override=str(body.get("group_override") or ""),
        criterion=str(body.get("criterion") or "drawdown"),
    )
    current, fm, quotes, revision = CATALOG_STORE.view()
    funds = current if FUNDS is _INITIAL_FUNDS else FUNDS
    ev = evaluate_goal(goal, funds, external_errors=field_errors)
    status_code = 422 if ev.status == "invalid" else 200
    return JSONResponse(
        {
            "status": ev.status,
            "catalog_revision": revision,
            "catalog_data_mode": "monitoring" if fm or quotes else "snapshot",
            "snapshot_date": day_text(max(f.checked_on for f in funds)),
            "errors": ev.rate.errors,
            "rate": asdict(ev.rate),
            "recommended_group": ev.recommended_group,
            "recommended_group_name": GROUPS.get(ev.recommended_group, ""),
            "criterion": ev.criterion,
            "ranked_funds": [serialize_fund(f) for f in ev.ranked_funds],
            "comparable_count": ev.comparable_count,
            "considered_count": ev.considered_count,
            "drawdown_date": ev.drawdown_date,
            "rule_trace": list(ev.rule_trace),
            "blocking_reason": ev.blocking_reason,
            "missing_data_notes": list(ev.missing_data_notes),
            "fund_min_notes": {fund.id: ev.fund_min_notes[fund.id] for fund in (*ev.ranked_funds, *ev.educational_funds)
                               if fund.id in ev.fund_min_notes},
            "adjustments": [asdict(a) for a in ev.adjustments],
            "tradeoffs": list(ev.tradeoffs),
            "simple_example": ev.simple_example,
            "educational_group": ev.educational_group,
            "educational_group_name": GROUPS.get(ev.educational_group, ""),
            "educational_funds": [serialize_fund(f) for f in ev.educational_funds],
            "blocked_by_verified_min": list(ev.blocked_by_verified_min),
            "above_budget_indicative": list(ev.above_budget_indicative),
            "budget_availability_status": ev.budget_availability_status,
            "budget_rub": ev.budget_rub,
            "selection_explanation": ev.selection_explanation,
            "data_status": agent_decisions.build_data_status(
                funds,
                revision=revision,
                used_funds=list(ev.ranked_funds),
                used_metrics=("fee", "drawdown", "annual_return"),
            ),
        },
        status_code=status_code,
    )


async def api_compare(request: Request) -> JSONResponse:
    body, err_resp = await _read_json_dict(request)
    if err_resp is not None:
        return err_resp
    assert body is not None

    raw_ids = body.get("fund_ids", [])
    if not isinstance(raw_ids, list) or any(not isinstance(x, (str, int)) or isinstance(x, bool) for x in raw_ids):
        return JSONResponse({"error": "Поле fund_ids должно быть списком строковых идентификаторов."}, status_code=400)
    fund_ids = [str(x) for x in raw_ids]

    raw_criterion = body.get("criterion", "drawdown")
    if not isinstance(raw_criterion, str) or raw_criterion not in CRITERIA:
        return JSONResponse({"error": "Неизвестный критерий сравнения."}, status_code=400)
    criterion = raw_criterion

    err_map: dict[str, str] = {}
    raw_amt = _parse_finite_float(body.get("example_amount"), "example_amount", err_map, "Сумма для примера")
    if err_map:
        return JSONResponse({"error": err_map["example_amount"], "errors": err_map}, status_code=400)
    example_amt = Decimal(str(raw_amt)) if raw_amt is not None else Decimal("100000")

    current, fm, quotes, revision = CATALOG_STORE.view()
    funds = current if FUNDS is _INITIAL_FUNDS else FUNDS
    data_mode = "monitoring" if fm or quotes else "snapshot"
    cmp_res = compare_selected(funds, fund_ids, criterion, example_amount=example_amt)
    return JSONResponse({
        "ordered": [serialize_fund(f) for f in cmp_res.ordered],
        "comparable_ids": list(cmp_res.comparable_ids),
        "missing_or_incomparable_ids": list(cmp_res.missing_or_incomparable_ids),
        "cross_group": cmp_res.cross_group,
        "drawdown_comparable": cmp_res.drawdown_comparable,
        "drawdown_reference_date": day_text(cmp_res.drawdown_reference_date),
        "warnings": list(cmp_res.warnings),
        "headline": cmp_res.headline,
        "tradeoffs": list(cmp_res.tradeoffs),
        "simple_example": cmp_res.simple_example,
        "criterion": criterion,
        "catalog_revision": revision,
        "catalog_data_mode": data_mode,
        "snapshot_date": day_text(max(f.checked_on for f in funds)),
        "data_status": agent_decisions.build_data_status(
            funds,
            revision=revision,
            used_funds=list(cmp_res.ordered),
            used_metrics=tuple(dict.fromkeys([criterion, "fee", "drawdown"])),
        ),
    })


async def api_chat(request: Request) -> JSONResponse:
    started = time.monotonic()
    body, err_resp = await _read_json_dict(request)
    if err_resp is not None:
        return err_resp
    assert body is not None

    raw_session = body.get("session")
    if raw_session is None:
        raw_session = {}
    if not isinstance(raw_session, dict):
        return JSONResponse({"error": "Поле session должно быть объектом."}, status_code=400)

    raw_selected = body.get("selected_ids", [])
    if not isinstance(raw_selected, list) or any(not isinstance(x, (str, int)) or isinstance(x, bool) for x in raw_selected):
        return JSONResponse({"error": "Поле selected_ids должно быть списком."}, status_code=400)

    session = Session(
        group=str(raw_session.get("group") or ""),
        criterion=str(raw_session.get("criterion") or ""),
        horizon=str(raw_session.get("horizon") or ""),
        demo=bool(raw_session.get("demo", False)),
        paused=bool(raw_session.get("paused", False)),
    )
    selected_ids = [str(x) for x in raw_selected]
    offline = bool(body.get("offline", True))
    cfg = load_agent_config()
    funds = active_funds()
    prompt_ver, cfg_hash = config_fingerprint(cfg)
    snap_date = day_text(max(f.checked_on for f in funds))
    chat_prompt_hash = chat_prompt_fingerprint(
        snapshot_date=snap_date,
        fund_count=len(funds),
        catalog_revision=CATALOG_STORE.revision,
        cfg=cfg,
    )
    public_role = resolve_public_role(cfg)

    intent_payload = body.get("intent")
    model_failed = False
    model_called = False
    guard_verdict_name = "ok"
    if intent_payload is not None:
        if not isinstance(intent_payload, dict):
            return JSONResponse({"error": "Поле intent должно быть объектом."}, status_code=400)
        intent = Intent(
            group=str(intent_payload.get("group") or ""),
            criterion=str(intent_payload.get("criterion") or ""),
            horizon=str(intent_payload.get("horizon") or ""),
            topic=str(intent_payload.get("topic") or ""),
            guarantee=bool(intent_payload.get("guarantee", False)),
            outside=bool(intent_payload.get("outside", False)),
        )
    else:
        raw_msg = body.get("message")
        if not isinstance(raw_msg, str) or not raw_msg.strip():
            return JSONResponse({"error": "Поле message должно быть непустой строкой."}, status_code=400)
        verdict = inspect_input_guardrails(
            raw_msg.strip(),
            role=body.get("role"),
            user_context=body.get("user_context") if isinstance(body.get("user_context"), dict) else None,
            trusted_role=public_role,
            cfg=cfg,
        )
        guard_verdict_name = verdict.verdict
        if not verdict.allowed:
            trace = build_trace_record(
                prompt_version=prompt_ver,
                config_hash=cfg_hash,
                effective_prompt_hash=chat_prompt_hash,
                role=verdict.role,
                router_tier="blocked",
                router_reason=verdict.verdict,
                cache_hit=False,
                guard_verdict=verdict,
                provider="local",
                model_name="guardrail-filter",
                action=verdict.action,
                tools_called=[],
                latency_ms=(time.monotonic() - started) * 1000.0,
                outcome="blocked",
            )
            record_trace(trace, cfg)
            return JSONResponse({
                "session": asdict(session),
                "intent": asdict(Intent(outside=True, guarantee=(verdict.verdict == "ungrounded_policy_denied"))),
                "reply": verdict.refusal_reply,
                "model_failed": False,
                "model_called": False,
                "guard_verdict": verdict.verdict,
                "role": verdict.role,
                "router_tier": "blocked",
                "effective_prompt_hash": chat_prompt_hash,
            })
        safe_msg = verdict.masked_message if verdict.masked_counts else raw_msg.strip()
        used_cloud = (not offline) and cloud_configured()
        model_called = used_cloud
        intent, model_failed = classify(safe_msg, session, offline=offline)
        trace = build_trace_record(
            prompt_version=prompt_ver,
            config_hash=cfg_hash,
            effective_prompt_hash=chat_prompt_hash,
            role=verdict.role,
            router_tier="cloud_llm" if used_cloud else "fast_deterministic",
            router_reason="chat_cloud" if used_cloud else "chat_offline",
            cache_hit=False,
            guard_verdict=verdict,
            provider=(active_cloud_provider() if used_cloud else "local"),
            model_name=(active_cloud_model() if used_cloud else "deterministic-nlu"),
            action="chat_reply",
            tools_called=(["cloud.chat_classify"] if used_cloud else []) + ["chat.respond_context"],
            latency_ms=(time.monotonic() - started) * 1000.0,
            outcome="fallback" if model_failed else "ok",
        )
        record_trace(trace, cfg)

    new_session, reply = respond_context(session, intent, active_funds(), selected_ids=selected_ids)
    if body.get("mascot") is True and not intent.guarantee:
        if intent.outside:
            reply = (
                "Фонды из каталога можно найти по названию или тикеру в разделе «Сравнить фонды». "
                "Если вы только знакомитесь с фондами, выберите «Подобрать по цели» — начнём со срока и суммы."
            )
        elif not selected_ids and not intent.topic:
            reply = (
                "Если вы выбираете фонд, начнём со срока, суммы и отношения к риску в разделе «Подобрать по цели». "
                "Можете также спросить, что такое пай, расходы фонда или просадка."
            )
    return JSONResponse({
        "session": asdict(new_session),
        "intent": asdict(intent),
        "reply": reply,
        "model_failed": model_failed,
        "model_called": model_called,
        "guard_verdict": guard_verdict_name,
        "role": public_role,
        "effective_prompt_hash": chat_prompt_hash,
    })


async def knowledge_reply(
    question: str, previous: str, passages: tuple[Passage, ...],
    state: AgentState, verdict: GuardVerdict, *, offline: bool, use_cache: bool,
    cfg: dict[str, Any], prompt_version: str, config_hash: str, plan_hash: str,
    revision: int, data_mode: str, started: float,
    raw_state: dict | None = None,
) -> JSONResponse:
    prompt_hash = knowledge_prompt_fingerprint(plan_hash, CORPUS_VERSION)
    provider = "" if offline else active_cloud_provider()
    model_name = active_cloud_model() if provider else "reference-passages"
    focus_candidates = passages
    tools_called = ["knowledge.retrieve"]
    stages = {"retrieval_ms": round((time.monotonic() - started) * 1000, 2)}
    retrieval_mode = "lexical"
    style = explanation_style(question, passages[0].id, previous)
    example = teaching_example(question, passages[0].id)
    if example:
        tools_called.append("knowledge.teaching_example")
        passages = passages[:1]
    answer, source_ids = fallback_text(passages, style), [p.id for p in passages[:2]]
    mode, why = "deterministic", "offline_requested" if offline else "cloud_not_configured"
    tier = "fast_deterministic"
    provider_trace = None
    attempted = False
    failed = False
    key = build_cache_key(
        masked_message=question, minimized_state={}, role=verdict.role, offline=offline,
        provider=provider, model_name=model_name, prompt_version=prompt_version,
        config_hash=config_hash, effective_prompt_hash=prompt_hash,
        route="knowledge:" + previous + ":" + ",".join(p.id for p in passages),
        scope="global_faq",
    )
    can_cache = bool(use_cache and not verdict.masked_counts)
    cached = RESPONSE_CACHE.get(key) if can_cache else None
    if cached:
        tools_called.append("cache.lookup")
        answer, source_ids = cached["answer"], cached["source_ids"]
        mode, tier, why = "cache", "cache", "knowledge_answer_cache"
    elif provider:
        embedding_model = str((cfg.get("routing") or {}).get("knowledge_embedding_model") or SPARSE_MODEL)
        if len(passages) > 1 and not previous:
            stage_start = time.monotonic()
            tools_called.append("knowledge.vector_search")
            use_cloud_vectors = provider == "gigachat" and embedding_model in {"Embeddings", "Embeddings-2", "EmbeddingsGigaR"}
            try:
                passages = await asyncio.wait_for(
                    asyncio.to_thread(
                        rank_passages, question[:700], passages,
                        embedding_model if use_cloud_vectors else SPARSE_MODEL,
                        gigachat_embeddings if use_cloud_vectors else text_vectors,
                    ),
                    timeout=5 if use_cloud_vectors else 1,
                )
                retrieval_mode = "hybrid_cloud_vectors" if use_cloud_vectors else "hybrid_text_vectors"
            except (OSError, sqlite3.Error, ValueError, KeyError, IndexError, TypeError, RuntimeError, TimeoutError):
                retrieval_mode = "lexical_fallback"
            stages["vector_search_ms"] = round((time.monotonic() - stage_start) * 1000, 2)
        attempted = True
        mode, tier, why = "cloud", "cloud_rag", "sourced_explanation"
        tools_called.append("cloud.answer_from_knowledge")
        stage_start = time.monotonic()
        try:
            answer, source_ids, provider_trace = await asyncio.wait_for(
                asyncio.to_thread(
                    answer_from_knowledge, question, passages, previous, has_example=bool(example),
                ), timeout=15,
            )
            if provider == "gigachat" and (provider_trace or {}).get("provider") == "gigachat":
                tools_called.append("cloud.verify_sources")
        except (OSError, ValueError, KeyError, IndexError, TypeError, RuntimeError, TimeoutError) as exc:
            failed = True
            mode = "deterministic"
            why = f"cloud_http_error:{exc.code}" if isinstance(exc, HTTPError) else f"answer_error:{type(exc).__name__}"
        stages["generation_ms"] = round((time.monotonic() - stage_start) * 1000, 2)
    if can_cache and not failed and not cached:
        ttl = int((cfg.get("routing") or {}).get("cache_ttl_sec") or 300)
        RESPONSE_CACHE.set(
            key,
            {"answer": answer, "source_ids": source_ids, "source_mode": "reference" if mode == "deterministic" else "knowledge"},
            ttl_sec=ttl,
        )

    if example:
        answer = f"{answer}\n\n{example}"
    outcome = "fallback" if failed else "ok"
    source_set = set(source_ids)
    sources = [p.source() for p in passages if p.id in source_set]
    focus = next(p.id for p in focus_candidates if p.id in source_set)
    trace = build_trace_record(
        prompt_version=prompt_version, config_hash=config_hash, effective_prompt_hash=prompt_hash,
        role=verdict.role, router_tier=tier, router_reason=why, cache_hit=bool(cached),
        guard_verdict=verdict, provider=provider if attempted else "local",
        model_name=model_name if attempted else "reference-passages",
        action="explain_metric", tools_called=tools_called,
        latency_ms=(time.monotonic() - started) * 1000, outcome=outcome,
    )
    trace.update({
        "knowledge_version": CORPUS_VERSION, "retrieved_ids": [p.id for p in passages],
        "cited_ids": source_ids, "catalog_revision": revision, "stages_ms": stages,
        "retrieval_mode": retrieval_mode,
        "tokens": (provider_trace or {}).get("tokens", {}),
    })
    logged, _ = record_trace(trace, cfg)
    public = {field: trace[field] for field in (
        "trace_id", "guard_verdict", "router_tier", "masked_entities", "effective_prompt_hash",
        "knowledge_version", "catalog_revision", "cited_ids", "tools_called", "outcome",
    )}
    public["trace_logged"] = logged
    return JSONResponse({
        "state": {**asdict(replace(state, last_action="explain_metric")),
                  "dialogue": contextual_tools.memory(state, raw_state, focus, aside=True)},
        "reply": answer, "action": "explain_metric", "gesture": "explain",
        "educational_only": state.educational_only, "result_id": state.result_id,
        "profile_version": state.profile_version,
        "topic": focus, "knowledge_ref": focus, "sources": sources,
        "explanation_style": style, "has_teaching_example": bool(example),
        "retryable": failed and not why.startswith(("cloud_http_error:401", "cloud_http_error:403", "cloud_http_error:429")),
        "answer_source": cached.get("source_mode", "knowledge") if cached else ("reference" if mode == "deterministic" else "knowledge"),
        "mode": mode, "execution_source": "deterministic_fallback" if failed else (
            "offline_intentional" if offline and mode != "cache" else mode),
        "model_called": attempted, "model_failed": failed,
        "fallback_reason": why if mode == "deterministic" else "",
        "provider_trace": provider_trace, "cache_hit": bool(cached), "router_tier": tier,
        "guard_verdict": verdict.verdict, "role": verdict.role, "prompt_version": prompt_version,
        "config_hash": config_hash, "effective_prompt_hash": prompt_hash,
        "catalog_revision": revision, "catalog_data_mode": data_mode, "tools_called": tools_called,
        "trace": public, **runtime_fingerprint_fields(),
    })


def _classify_agent_outcome(
    *,
    mode: str,
    offline: bool,
    model_failed: bool,
    fallback_reason: str,
    action_name: str,
) -> tuple[bool, str, str]:
    if mode == "blocked" or action_name == "rbac_denied":
        return False, "guardrails", "blocked"
    if mode == "cache":
        return False, "", "cache"
    if model_failed:
        if fallback_reason.startswith(("cloud_http_error:401", "cloud_http_error:403")):
            return False, "cloud_auth", "forced_reference_fallback"
        if fallback_reason.startswith("cloud_http_error:429"):
            return True, "rate_limit", "forced_reference_fallback"
        if fallback_reason.startswith("cloud_http_error:"):
            return True, "cloud_http", "forced_reference_fallback"
        if any(tok in fallback_reason for tok in ("TimeoutError", "URLError", "OSError")):
            return True, "cloud_transport", "forced_reference_fallback"
        return True, "cloud_validation", "forced_reference_fallback"
    if action_name == "validation_error":
        return False, "validation", "offline_intentional" if offline else "deterministic"
    if offline:
        return False, "", "offline_intentional"
    if mode == "cloud":
        return False, "", "cloud"
    return False, "", "deterministic"


async def api_agent(request: Request) -> JSONResponse:
    body, err_resp = await _read_json_dict(request)
    if err_resp is not None:
        return err_resp
    assert body is not None

    started = time.monotonic()
    conversational = body.get("conversational") is True and not body.get("offline", True)
    if conversational:
        body = {**body, "use_cache": False}
    book = goal_book.Book(body.get("state"))
    response = await _agent_response(body, book)
    if response.status_code != 200:
        return response
    data = json.loads(response.body)
    if book.items or book.style:
        data = book.finish(data)
    if conversational:
        await fund_conversation.finish(body, data, started)
    return JSONResponse(data)


def _collect_used_pairs(payload: dict[str, Any], funds: tuple[Fund, ...]) -> list[tuple[Fund, str]]:
    by_id = {f.id: f for f in funds}
    pairs: list[tuple[Fund, str]] = []
    charts = payload.get("charts")
    if isinstance(charts, list) and charts:
        for ch in charts:
            if not isinstance(ch, dict):
                continue
            metric = str(ch.get("metric") or "")
            pcode = str(ch.get("period_code") or "")
            tag = f"period:{pcode}" if metric == "return" and pcode else (metric or "fee")
            for row in ch.get("rows") or []:
                fid = str((row or {}).get("id") or "")
                if fid in by_id:
                    pairs.append((by_id[fid], tag))
    cmp_data = payload.get("comparison")
    if isinstance(cmp_data, dict):
        crit = str(cmp_data.get("criterion") or "fee")
        metrics = tuple(dict.fromkeys([crit, "fee", "drawdown"]))
        for row in cmp_data.get("ordered") or []:
            fid = str((row or {}).get("id") or "")
            if fid in by_id:
                for m in metrics:
                    pairs.append((by_id[fid], m))
    ev = payload.get("evaluation")
    if isinstance(ev, dict):
        for row in ev.get("ranked_funds") or []:
            fid = str((row or {}).get("id") or "")
            if fid in by_id:
                for m in ("fee", "drawdown", "annual_return"):
                    pairs.append((by_id[fid], m))
    why_not = payload.get("why_not")
    if isinstance(why_not, dict):
        fid = str(why_not.get("fund_id") or "")
        if fid in by_id:
            crit = str(why_not.get("criterion") or "fee")
            for m in tuple(dict.fromkeys([crit, "fee", "drawdown"])):
                pairs.append((by_id[fid], m))
    fund_card = payload.get("fund")
    if isinstance(fund_card, dict):
        fid = str(fund_card.get("id") or "")
        if fid in by_id:
            for m in ("fee", "drawdown", "annual_return", "stars", "min_amount"):
                pairs.append((by_id[fid], m))
    scen = payload.get("scenario")
    if isinstance(scen, dict):
        field = str(scen.get("field") or "horizon_months")
        ids = list(dict.fromkeys([*(scen.get("before_ids") or []), *(scen.get("after_ids") or [])]))
        for fid in ids:
            if str(fid) in by_id:
                for m in tuple(dict.fromkeys([field, "fee", "drawdown"])):
                    pairs.append((by_id[str(fid)], m))
    return pairs


def _finalize_agent_payload(
    payload: dict[str, Any],
    funds: tuple[Fund, ...],
    revision: int,
    *,
    offline: bool,
) -> dict[str, Any]:
    out = dict(payload)
    tools = set(out.get("tools_called") or [])
    is_blocked = out.get("mode") == "blocked" or out.get("action") == "rbac_denied"
    if "dialogue.fallback" in tools or "cloud.llm_fallback" in tools:
        out["model_failed"] = True
        if out.get("mode") != "cache":
            out["mode"] = "deterministic"
            out["execution_source"] = "deterministic_fallback"
            out["fallback_reason"] = out.get("fallback_reason") or "cloud_fallback"
    out["limited_mode"] = bool(
        out.get("model_failed")
        or out.get("execution_source") in {"deterministic_fallback", "forced_reference_fallback"}
        or ("dialogue.fallback" in tools)
        or ("cloud.llm_fallback" in tools)
        or (not offline and not is_blocked and not cloud_configured() and out.get("mode") != "cache")
    )
    pairs = _collect_used_pairs(out, funds)
    out["data_status"] = agent_decisions.build_data_status(
        funds,
        revision=revision,
        pairs=pairs,
    )
    return agent_decisions.reconcile_response_consistency(out, funds)


async def _agent_response(body, book):
    current, fm, quotes, revision = CATALOG_STORE.view()
    funds = current if FUNDS is _INITIAL_FUNDS else FUNDS
    offline = bool(body.get("offline", True))
    resp = await _agent_response_core(body, book, current, fm, quotes, revision, offline)
    if resp.status_code != 200:
        return resp
    payload = json.loads(resp.body)
    finalized = _finalize_agent_payload(payload, funds, revision, offline=offline)
    return JSONResponse(finalized)


async def _agent_response_core(body, book, current, fm, quotes, revision, offline):
    raw_msg = body.get("message")
    if not isinstance(raw_msg, str) or not raw_msg.strip() or len(raw_msg) > 4000:
        return JSONResponse({"error": "Поле message должно содержать от 1 до 4000 символов."}, status_code=400)

    raw_state = body.get("state")
    if raw_state is not None and not isinstance(raw_state, dict):
        return JSONResponse({"error": "Поле state должно быть объектом."}, status_code=400)

    raw_adj = body.get("adjustment")
    if raw_adj is not None and not isinstance(raw_adj, dict):
        return JSONResponse({"error": "Поле adjustment должно быть объектом."}, status_code=400)

    raw_scen = body.get("scenario_action")
    if raw_scen is not None and not isinstance(raw_scen, dict):
        return JSONResponse({"error": "Поле scenario_action должно быть объектом."}, status_code=400)

    started = time.monotonic()
    funds = current if FUNDS is _INITIAL_FUNDS else FUNDS
    valid_ids = {f.id for f in funds}
    data_mode = "monitoring" if fm or quotes else "snapshot"
    snapshot_date = day_text(max(f.checked_on for f in funds))
    agent_state = AgentState.from_dict(raw_state, default_snapshot_date=snapshot_date, valid_ids=valid_ids)
    cfg = load_agent_config()
    prompt_ver, cfg_hash = config_fingerprint(cfg)
    eff_prompt_hash = agent_prompt_fingerprint(
        snapshot_date=snapshot_date,
        fund_count=len(funds),
        catalog_revision=revision,
        cfg=cfg,
    )
    routing_cfg = cfg.get("routing") or {}
    public_role = resolve_public_role(cfg)
    verdict = inspect_input_guardrails(
        raw_msg.strip(),
        role=body.get("role"),
        user_context=body.get("user_context") if isinstance(body.get("user_context"), dict) else None,
        trusted_role=public_role,
        cfg=cfg,
    )

    if not verdict.allowed:
        router_tier, router_reason = route_query(
            guard_verdict=verdict,
            cache_hit=False,
            offline=offline,
            cloud_ok=cloud_configured(),
            has_adjustment=raw_adj is not None,
            message=verdict.masked_message,
            cfg=cfg,
        )
        trace = build_trace_record(
            prompt_version=prompt_ver,
            config_hash=cfg_hash,
            effective_prompt_hash=eff_prompt_hash,
            role=verdict.role,
            router_tier=router_tier,
            router_reason=router_reason,
            cache_hit=False,
            guard_verdict=verdict,
            provider="local",
            model_name="guardrail-filter",
            action=verdict.action,
            tools_called=[],
            latency_ms=(time.monotonic() - started) * 1000.0,
            outcome="blocked",
            error_code=verdict.verdict,
            execution_mode="blocked",
            catalog_revision=revision,
        )
        trace_ok, _ = record_trace(trace, cfg)
        public_trace = {
            "trace_id": trace["trace_id"],
            "guard_verdict": verdict.verdict,
            "router_tier": router_tier,
            "masked_entities": dict(verdict.masked_counts),
            "effective_prompt_hash": eff_prompt_hash,
            "catalog_revision": revision,
            "catalog_data_mode": data_mode,
            "tools_called": [],
            "outcome": "blocked",
            "trace_logged": trace_ok,
        }
        resp_payload = {
            "state": asdict(agent_state),
            "mode": "blocked",
            "execution_source": "blocked",
            "model_called": False,
            "model_failed": False,
            "fallback_reason": "",
            "retryable": False,
            "failure_stage": "guardrails",
            "provider_trace": None,
            "reply": verdict.refusal_reply,
            "action": verdict.action,
            "gesture": "explain",
            "cache_hit": False,
            "router_tier": router_tier,
            "guard_verdict": verdict.verdict,
            "role": verdict.role,
            "prompt_version": prompt_ver,
            "config_hash": cfg_hash,
            "effective_prompt_hash": eff_prompt_hash,
            "catalog_revision": revision,
            "catalog_data_mode": data_mode,
            "trace": public_trace,
            **runtime_fingerprint_fields(),
        }
        return JSONResponse(resp_payload)

    turn_message = verdict.masked_message if verdict.masked_counts else raw_msg.strip()
    if (raw_adj is None and raw_scen is None and not verdict.masked_counts
            and authorize_tool_call(verdict.role, "evaluate_goal", cfg)
            and authorize_tool_call(verdict.role, "update_preferences", cfg)):
        agent_state = book.prepare(agent_state, turn_message)
        if book.prompt:
            return JSONResponse(dict(state={**asdict(agent_state), "dialogue": contextual_tools.memory(agent_state, raw_state)},
                mode="deterministic", action="clarify", reply=book.prompt, gesture="question",
                model_called=False, model_failed=False, tools_called=["goals.clarify"],
                catalog_revision=revision, catalog_data_mode=data_mode, **runtime_fingerprint_fields()))
        if book.event:
            if not offline and active_cloud_provider() == "gigachat":
                agent_state = await book.prioritize(agent_state, turn_message, started)
            turn_message = "Пересчитай подбор"
            verdict = replace(verdict, masked_message=turn_message)
            raw_state = asdict(agent_state)
            body = {**body, "use_cache": False, "knowledge_ref": ""}

    if raw_scen is not None or (raw_adj is None and not verdict.masked_counts):
        scen_tools: list[str] = []
        scen_payload, scen_err = agent_decisions.handle_scenario_turn(
            raw_scen,
            turn_message,
            agent_state,
            raw_state,
            funds,
            catalog_revision=revision,
            role=verdict.role,
            cfg=cfg,
            tool_events=scen_tools,
        )
        if scen_err:
            return JSONResponse({"error": scen_err}, status_code=400)
        if scen_payload is not None:
            action_name = str(scen_payload.get("action") or "")
            outcome = "blocked" if action_name == "rbac_denied" else "ok"
            trace = build_trace_record(
                prompt_version=prompt_ver,
                config_hash=cfg_hash,
                effective_prompt_hash=eff_prompt_hash,
                role=verdict.role,
                router_tier="fast_deterministic",
                router_reason="scenario_preview",
                cache_hit=False,
                guard_verdict=verdict,
                provider="local",
                model_name="deterministic-nlu",
                action=action_name,
                tools_called=scen_tools,
                latency_ms=(time.monotonic() - started) * 1000.0,
                outcome=outcome,
                execution_mode="deterministic" if outcome == "ok" else "blocked",
                catalog_revision=revision,
            )
            trace_ok, _ = record_trace(trace, cfg)
            return JSONResponse({
                "mode": "deterministic",
                "execution_source": "offline_intentional" if offline else "deterministic",
                "model_called": False,
                "model_failed": False,
                "fallback_reason": "",
                "retryable": False,
                "failure_stage": "",
                "provider_trace": None,
                "cache_hit": False,
                "router_tier": "fast_deterministic",
                "guard_verdict": verdict.verdict,
                "role": verdict.role,
                "prompt_version": prompt_ver,
                "config_hash": cfg_hash,
                "effective_prompt_hash": eff_prompt_hash,
                "catalog_revision": revision,
                "catalog_data_mode": data_mode,
                "trace": {
                    "trace_id": trace["trace_id"],
                    "guard_verdict": verdict.verdict,
                    "router_tier": "fast_deterministic",
                    "masked_entities": dict(verdict.masked_counts),
                    "effective_prompt_hash": eff_prompt_hash,
                    "catalog_revision": revision,
                    "catalog_data_mode": data_mode,
                    "tools_called": list(scen_tools),
                    "outcome": outcome,
                    "trace_logged": trace_ok,
                },
                **runtime_fingerprint_fields(),
                **scen_payload,
                "catalog_revision": revision,
                "catalog_data_mode": data_mode,
                "execution_mode": "deterministic" if outcome == "ok" else "blocked",
                "tools_called": list(scen_tools),
            })
    revision_query = turn_message.casefold().replace("ё", "е").strip()
    coaching = raw_adj is None and not verdict.masked_counts and coaching_intent(turn_message)
    contextual_reference = raw_adj is None and bool(
        coaching or
        re.search(r"\b(?:у них|обоих|оба|между ними|у каждого|по нему|по ней)\b", revision_query)
        or (isinstance((raw_state or {}).get("dialogue"), dict) and
            re.match(r"^(?:а |давайте |давай |тогда )?(?:за |с начала |квартал|полгода|продолж|вернемся|вернись)", revision_query)))
    stale_check = _stale_revision_guard(agent_state, revision, snapshot_date, revision_query,
                                        contextual_reference=contextual_reference)
    if stale_check is not None:
        stale_state, stale_res = stale_check
        trace = build_trace_record(
            prompt_version=prompt_ver,
            config_hash=cfg_hash,
            effective_prompt_hash=eff_prompt_hash,
            role=verdict.role,
            router_tier="fast_deterministic",
            router_reason="stale_catalog_revision",
            cache_hit=False,
            guard_verdict=verdict,
            provider="local",
            model_name="deterministic-nlu",
            action="clarify",
            tools_called=[],
            latency_ms=(time.monotonic() - started) * 1000.0,
            outcome="ok",
            execution_mode="deterministic",
            catalog_revision=revision,
        )
        trace_ok, _ = record_trace(trace, cfg)
        return JSONResponse({
            "state": asdict(stale_state),
            "mode": "deterministic",
            "execution_source": "deterministic",
            "model_called": False,
            "model_failed": False,
            "fallback_reason": "stale_catalog_revision",
            "retryable": False,
            "failure_stage": "",
            "provider_trace": None,
            "cache_hit": False,
            "router_tier": "fast_deterministic",
            "guard_verdict": verdict.verdict,
            "role": verdict.role,
            "prompt_version": prompt_ver,
            "config_hash": cfg_hash,
            "effective_prompt_hash": eff_prompt_hash,
            "catalog_revision": revision,
            "catalog_data_mode": data_mode,
            "trace": {
                "trace_id": trace["trace_id"],
                "guard_verdict": verdict.verdict,
                "router_tier": "fast_deterministic",
                "masked_entities": dict(verdict.masked_counts),
                "effective_prompt_hash": eff_prompt_hash,
                "catalog_revision": revision,
                "catalog_data_mode": data_mode,
                "tools_called": [],
                "outcome": "ok",
                "trace_logged": trace_ok,
            },
            **runtime_fingerprint_fields(),
            **stale_res,
            "catalog_revision": revision,
            "catalog_data_mode": data_mode,
            "execution_mode": "deterministic",
            "tools_called": [],
        })
    if (raw_adj is None and raw_scen is None and not book.event and not verdict.masked_counts
            and authorize_tool_call(verdict.role,"explain_metric",cfg)
            and not _requests_guarantee_or_zero_loss(revision_query)[0]):
        aside = fund_conversation.metric_question(turn_message,agent_state,funds)
        if aside:
            return JSONResponse({**aside, "state":{**asdict(agent_state),
                "dialogue":contextual_tools.memory(agent_state,raw_state,aside=True)},
                "mode":"deterministic","model_called":False,"model_failed":False,
                "guard_verdict":verdict.verdict,"role":verdict.role,"tools_called":["catalog."+aside["topic"]],
                "catalog_revision":revision,"catalog_data_mode":data_mode,**runtime_fingerprint_fields()})
    if not coaching and routing_cfg.get("enable_knowledge_answers", True) and raw_adj is None and authorize_tool_call(verdict.role, "explain_metric", cfg):
        contextual = await contextual_tools.respond(
            turn_message, agent_state, raw_state, funds, verdict, cfg, offline, prompt_ver,
            cfg_hash, eff_prompt_hash, revision, started,
        )
        if contextual:
            return JSONResponse({**contextual, "catalog_data_mode": data_mode, **runtime_fingerprint_fields()})
        recent = contextual_tools.memory(agent_state, raw_state)["recent"]
        previous = prior_passage(turn_message, body.get("knowledge_ref", recent[-1] if recent else ""))
        passages = find_passages(turn_message, previous)
        if passages:
            repeat_simple = (
                book.style == "simple"
                or previous == passages[0].id
                or bool(re.search(r"не\s+понял|не\s+понимаю|другими\s+словами|на\s+пальцах", turn_message.casefold().replace("ё", "е")))
            )
            q_hint = (
                " Объясни иначе, простыми словами без сложных терминов."
                if repeat_simple
                else (" Подробно." if book.style == "detail" else "")
            )
            return await knowledge_reply(
                turn_message + q_hint,
                previous, passages, agent_state, verdict,
                offline=offline, use_cache=bool(routing_cfg.get("enable_cache", True) and body.get("use_cache", True)),
                cfg=cfg, prompt_version=prompt_ver, config_hash=cfg_hash, plan_hash=eff_prompt_hash,
                revision=revision, data_mode=data_mode, started=started, raw_state=raw_state,
            )
    min_state = minimize_cloud_state(asdict(agent_state))
    simple_reason = "simple_dialogue" if coaching else classify_simple_deterministic(turn_message, min_state, cfg)
    will_use_cloud = (not offline) and cloud_configured() and raw_adj is None and not simple_reason
    prov = active_cloud_provider() if will_use_cloud else "local"
    mdl = active_cloud_model() if will_use_cloud else "deterministic-nlu"

    use_cache = not coaching and bool(routing_cfg.get("enable_cache", True)) and bool(body.get("use_cache", True)) and raw_adj is None
    session_cache_key = build_cache_key(
        masked_message=verdict.masked_message,
        minimized_state=min_state,
        role=verdict.role,
        offline=(not will_use_cloud),
        provider=prov,
        model_name=mdl,
        prompt_version=prompt_ver,
        config_hash=cfg_hash,
        effective_prompt_hash=eff_prompt_hash,
        route="agent",
        scope="session",
    )
    global_cache_key = (
        build_cache_key(
            masked_message=verdict.masked_message,
            minimized_state={},
            role=verdict.role,
            offline=(not will_use_cloud),
            provider=prov,
            model_name=mdl,
            prompt_version=prompt_ver,
            config_hash=cfg_hash,
            effective_prompt_hash=eff_prompt_hash,
            route="agent",
            scope="global_faq",
        )
        if is_context_independent_message(turn_message)
        else ""
    )

    cached_entry = None
    if use_cache:
        cached_entry = RESPONSE_CACHE.get(session_cache_key)
        if cached_entry is None and global_cache_key:
            cached_entry = RESPONSE_CACHE.get(global_cache_key)

    if cached_entry is not None:
        router_tier, router_reason = route_query(
            guard_verdict=verdict,
            cache_hit=True,
            offline=offline,
            cloud_ok=cloud_configured(),
            has_adjustment=False,
            message=turn_message,
            state=min_state,
            cfg=cfg,
        )
        tool_events: list[str] = ["cache.lookup"]
        cached_plan = cached_entry.get("cloud_plan")
        tools_started = time.monotonic()
        next_state, result = run_agent_turn(
            turn_message,
            agent_state,
            funds,
            cloud_plan=cached_plan,
            adjustment=raw_adj,
            role=verdict.role,
            tool_log=tool_events,
            catalog_revision=revision,
        )
        next_state, result = agent_decisions.check_shortlist(agent_state, next_state, result, funds, tool_events)
        result = agent_decisions.compact_reply(next_state, result, turn_message)
        action_name = str(result.get("action") or "")
        trace = build_trace_record(
            prompt_version=prompt_ver,
            config_hash=cfg_hash,
            effective_prompt_hash=eff_prompt_hash,
            role=verdict.role,
            router_tier=router_tier,
            router_reason=router_reason,
            cache_hit=True,
            guard_verdict=verdict,
            provider="local",
            model_name="cache",
            action=action_name,
            tools_called=tool_events,
            latency_ms=(time.monotonic() - started) * 1000.0,
            outcome="blocked" if action_name == "rbac_denied" else "ok",
            execution_mode="cache",
            catalog_revision=revision,
        )
        trace["stages_ms"] = {"tools": round((time.monotonic() - tools_started) * 1000, 2)}
        trace["catalog_revision"] = revision
        trace_ok, _ = record_trace(trace, cfg)
        public_trace = {
            "trace_id": trace["trace_id"],
            "guard_verdict": verdict.verdict,
            "router_tier": router_tier,
            "masked_entities": dict(verdict.masked_counts),
            "effective_prompt_hash": eff_prompt_hash,
            "catalog_revision": revision,
            "catalog_data_mode": data_mode,
            "tools_called": list(tool_events),
            "outcome": trace["outcome"],
            "trace_logged": trace_ok,
        }
        return JSONResponse({
            "state": contextual_tools.capture(next_state, result, turn_message, raw_state),
            "mode": "cache",
            "execution_source": "cache",
            "model_called": False,
            "model_failed": False,
            "fallback_reason": "",
            "retryable": False,
            "failure_stage": "",
            "provider_trace": None,
            "cache_hit": True,
            "router_tier": router_tier,
            "guard_verdict": verdict.verdict,
            "role": verdict.role,
            "prompt_version": prompt_ver,
            "config_hash": cfg_hash,
            "effective_prompt_hash": eff_prompt_hash,
            "catalog_revision": revision,
            "catalog_data_mode": data_mode,
            "trace": public_trace,
            **runtime_fingerprint_fields(),
            **result,
            "catalog_revision": revision,
            "catalog_data_mode": data_mode,
            "execution_mode": "cache",
            "tools_called": tool_events,
        })

    cloud_plan: dict[str, Any] | None = None
    provider_trace: dict[str, Any] | None = None
    model_called = False
    model_failed = False
    fallback_reason = ""
    tool_events = []
    stages_ms = {}
    router_tier, router_reason = route_query(
        guard_verdict=verdict,
        cache_hit=False,
        offline=offline,
        cloud_ok=cloud_configured(),
        has_adjustment=raw_adj is not None,
        message=turn_message,
        state=min_state,
        cfg=cfg,
    )

    if coaching:
        router_tier, router_reason = "fast_deterministic", "simple_dialogue"
    if book.event:
        tool_events.extend([book.event, *book.events])
    if book.event or router_tier == "fast_deterministic":
        mode = "deterministic"
        execution_source = "offline_intentional" if offline else "deterministic"
        fallback_reason = (
            "offline_requested" if offline
            else ("structured_adjustment" if raw_adj is not None else (
                router_reason if router_reason.startswith("simple_") else "cloud_not_configured"
            ))
        )
    else:
        model_called = True
        tool_events.append("cloud.plan_action")
        plan_started = time.monotonic()
        try:
            cloud_plan, raw_prov_trace = await asyncio.wait_for(
                asyncio.to_thread(plan_cloud_action, verdict.masked_message, min_state),
                timeout=15.0 if active_cloud_provider() in {"geekwo", "gigachat"} else 8.0,
            )
            cloud_plan = agent_decisions.grounded_plan(cloud_plan, verdict.masked_message, agent_state)
            mode = "cloud"
            execution_source = "cloud"
            provider_trace = {
                "provider": (raw_prov_trace or {}).get("provider") or prov,
                "model": (raw_prov_trace or {}).get("model") or mdl,
                "action": (raw_prov_trace or {}).get("action") or "",
                "latency_ms": (raw_prov_trace or {}).get("latency_ms", 0),
            }
        except HTTPError as exc:
            cloud_plan = None
            provider_trace = None
            model_called = True
            model_failed = True
            mode = "deterministic"
            execution_source = "deterministic_fallback"
            fallback_reason = f"cloud_http_error:{exc.code}"
        except (OSError, ValueError, KeyError, IndexError, TypeError, RuntimeError, TimeoutError, asyncio.TimeoutError) as exc:
            cloud_plan = None
            provider_trace = None
            model_failed = True
            mode = "deterministic"
            execution_source = "deterministic_fallback"
            fallback_reason = f"cloud_error:{type(exc).__name__}"
        finally:
            stages_ms["planning"] = round((time.monotonic() - plan_started) * 1000, 2)

    tools_started = time.monotonic()
    next_state, result = run_agent_turn(
        turn_message,
        agent_state,
        funds,
        cloud_plan=cloud_plan,
        adjustment=raw_adj,
        role=verdict.role,
        tool_log=tool_events,
        catalog_revision=revision,
    )
    stages_ms["tools"] = round((time.monotonic() - tools_started) * 1000, 2)
    next_state, result = agent_decisions.check_shortlist(agent_state, next_state, result, funds, tool_events)
    goal_interview = bool(book.event and not offline and active_cloud_provider() == "gigachat")
    if goal_interview or (model_called and not model_failed and prov == "gigachat" and raw_adj is None):
        decision_start = time.monotonic()
        next_state, result = await agent_decisions.interview(
            next_state, result, tool_events, started, verdict.role, cfg,
        )
        result = await agent_decisions.after_search(next_state, result, funds, tool_events, started, verdict.role, cfg)
        if "dialogue.fallback" in tool_events:
            model_called = True
            model_failed = True
            mode = "deterministic"
            execution_source = "deterministic_fallback"
            fallback_reason = fallback_reason or "question_failed"
            provider_trace = provider_trace or dict(provider="gigachat", model=active_cloud_model(), action="interview")
        elif goal_interview and "cloud.next_action" in tool_events:
            model_called = True
            model_failed = False
            mode = execution_source = "cloud"
            fallback_reason = ""
            provider_trace = dict(provider="gigachat", model=active_cloud_model(), action="interview")
        if "profile.missing_fields" in tool_events or "catalog.search_coverage" in tool_events:
            stages_ms["next_question"] = round((time.monotonic() - decision_start) * 1000, 2)
            result["question_source"] = "cloud" if result.get("next_question") else "questionnaire"
    result = agent_decisions.compact_reply(next_state, result, turn_message)
    action_name = str(result.get("action") or "")
    retryable, failure_stage, exec_mode = _classify_agent_outcome(
        mode=mode,
        offline=offline,
        model_failed=model_failed,
        fallback_reason=fallback_reason,
        action_name=action_name,
    )
    outcome = "blocked" if action_name == "rbac_denied" else ("fallback" if model_failed else "ok")
    trace = build_trace_record(
        prompt_version=prompt_ver,
        config_hash=cfg_hash,
        effective_prompt_hash=eff_prompt_hash,
        role=verdict.role,
        router_tier=router_tier,
        router_reason=router_reason,
        cache_hit=False,
        guard_verdict=verdict,
        provider=(provider_trace or {}).get("provider") or "local",
        model_name=(provider_trace or {}).get("model") or "deterministic-nlu",
        action=action_name,
        tools_called=tool_events,
        latency_ms=(time.monotonic() - started) * 1000.0,
        outcome=outcome,
        error_code=fallback_reason if model_failed else failure_stage,
        execution_mode=exec_mode,
        catalog_revision=revision,
    )
    trace.update({"stages_ms": stages_ms, "catalog_revision": revision})
    trace_ok, _ = record_trace(trace, cfg)
    public_trace = {
        "trace_id": trace["trace_id"],
        "guard_verdict": verdict.verdict,
        "router_tier": router_tier,
        "masked_entities": dict(verdict.masked_counts),
        "effective_prompt_hash": eff_prompt_hash,
        "catalog_revision": revision,
        "catalog_data_mode": data_mode,
        "tools_called": list(tool_events),
        "outcome": outcome,
        "trace_logged": trace_ok,
    }

    resp_payload = {
        "state": ({**asdict(next_state), "dialogue": contextual_tools.memory(next_state, raw_state, aside=True)}
                  if coaching else contextual_tools.capture(next_state, result, turn_message, raw_state)),
        "mode": mode,
        "execution_source": execution_source,
        "model_called": model_called,
        "model_failed": model_failed,
        "fallback_reason": fallback_reason,
        "retryable": retryable,
        "failure_stage": failure_stage,
        "provider_trace": provider_trace,
        "cache_hit": False,
        "router_tier": router_tier,
        "guard_verdict": verdict.verdict,
        "role": verdict.role,
        "prompt_version": prompt_ver,
        "config_hash": cfg_hash,
        "effective_prompt_hash": eff_prompt_hash,
        "catalog_revision": revision,
        "catalog_data_mode": data_mode,
        "trace": public_trace,
        **runtime_fingerprint_fields(),
        **result,
        "catalog_revision": revision,
        "catalog_data_mode": data_mode,
        "execution_mode": exec_mode,
        "tools_called": tool_events,
    }
    cache_ttl = int(routing_cfg.get("cache_ttl_sec") or 300)
    if (use_cache and not model_failed
            and not {"profile.missing_fields", "catalog.search_coverage"}.intersection(tool_events)
            and action_name not in {"clarify", "rbac_denied", "validation_error", "confirm_parse"}):
        cache_entry = {
            "kind": "cloud_plan" if cloud_plan is not None else "deterministic_plan",
            "cloud_plan": cloud_plan,
            "action": action_name,
        }
        RESPONSE_CACHE.set(session_cache_key, cache_entry, ttl_sec=cache_ttl)
        if global_cache_key and action_name == "explain_metric":
            RESPONSE_CACHE.set(global_cache_key, cache_entry, ttl_sec=cache_ttl)
    return JSONResponse(resp_payload)


async def api_tts(request: Request) -> Response:
    body, err_resp = await _read_json_dict(request)
    if err_resp is not None:
        return err_resp
    assert body is not None

    raw_text = body.get("text")
    if not isinstance(raw_text, str) or not raw_text.strip() or len(raw_text) > 3000:
        return JSONResponse({"error": "Поле text должно быть строкой длиной от 1 до 3000 символов."}, status_code=400)

    clean = raw_text.strip()
    spoken = prepare_tts_text(clean)
    digest = text_digest(clean)
    chunks = chunk_tts_text(clean)
    manifest = load_voice_manifest()
    for entry in manifest.get("entries", []):
        if (
            entry.get("status") in {"ready_local", "ready_gemini_tts"}
            and manifest_file_exists(entry)
            and (
                entry.get("text_hash") == digest
                or entry.get("text") == clean
                or entry.get("tts_text") == spoken
            )
        ):
            return JSONResponse({
                "available": True,
                "url": entry["file"],
                "origin": entry.get("origin", ""),
                "version": entry.get("version", ""),
                "tts_text": spoken,
                "chunks": chunks,
            })

    if gemini_tts_configured():
        cfg = load_agent_config()
        prompt_ver, cfg_hash = config_fingerprint(cfg)
        snap_date = day_text(max(f.checked_on for f in FUNDS))
        tts_prompt_hash = agent_prompt_fingerprint(snapshot_date=snap_date, fund_count=len(FUNDS), cfg=cfg)
        public_role = resolve_public_role(cfg)
        tts_verdict = inspect_input_guardrails(
            clean,
            role=body.get("role"),
            user_context=body.get("user_context") if isinstance(body.get("user_context"), dict) else None,
            trusted_role=public_role,
            cfg=cfg,
        )
        if not tts_verdict.allowed:
            masked_spoken = prepare_tts_text(tts_verdict.masked_message)
            trace = build_trace_record(
                prompt_version=prompt_ver,
                config_hash=cfg_hash,
                effective_prompt_hash=tts_prompt_hash,
                role=tts_verdict.role,
                router_tier="blocked",
                router_reason=tts_verdict.verdict,
                cache_hit=False,
                guard_verdict=tts_verdict,
                provider="local",
                model_name="guardrail-filter",
                action=tts_verdict.action,
                tools_called=[],
                latency_ms=0.0,
                outcome="blocked",
            )
            record_trace(trace, cfg)
            return JSONResponse({
                "available": False,
                "fallback": "text",
                "reason": f"guard_blocked:{tts_verdict.verdict}",
                "guard_verdict": tts_verdict.verdict,
                "role": tts_verdict.role,
                "tts_text": masked_spoken,
                "chunks": chunk_tts_text(tts_verdict.masked_message),
            })

        safe_tts_input = tts_verdict.masked_message if tts_verdict.masked_counts else clean
        safe_spoken = prepare_tts_text(safe_tts_input)
        safe_chunks = chunk_tts_text(safe_tts_input)
        try:
            wav_bytes, mime, used_model, used_voice, _ = await asyncio.wait_for(
                asyncio.to_thread(synthesize_gemini_tts_with_meta, safe_tts_input),
                timeout=14.0,
            )
            record_trace(
                build_trace_record(
                    prompt_version=prompt_ver,
                    config_hash=cfg_hash,
                    effective_prompt_hash=tts_prompt_hash,
                    role=tts_verdict.role,
                    router_tier="cloud_tts",
                    router_reason="gemini_tts_synthesis",
                    cache_hit=False,
                    guard_verdict=tts_verdict,
                    provider="gemini",
                    model_name=used_model,
                    action="tts_synthesize",
                    tools_called=["cloud.gemini_tts"],
                    latency_ms=0.0,
                    outcome="ok",
                ),
                cfg,
            )
            return Response(
                content=wav_bytes,
                media_type=mime,
                headers={
                    "Cache-Control": "no-store",
                    "X-TTS-Model": used_model,
                    "X-TTS-Voice": used_voice,
                },
            )
        except (OSError, ValueError, KeyError, IndexError, RuntimeError, TimeoutError, asyncio.TimeoutError) as exc:
            return JSONResponse({
                "available": False,
                "fallback": "text",
                "reason": type(exc).__name__,
                "tts_text": safe_spoken,
                "chunks": safe_chunks,
            })

    return JSONResponse({
        "available": False,
        "fallback": "text",
        "reason": "tts_not_configured",
        "tts_text": spoken,
        "chunks": chunks,
    })


async def api_tts_cached_audio(request: Request) -> Response:
    key = request.path_params.get("key", "")
    if not re.fullmatch(r"[a-f0-9]{24}\.wav", key):
        return Response(status_code=404)
    target = TTS_CACHE_DIR / key
    if not target.is_file():
        return Response(status_code=404)
    return Response(content=target.read_bytes(), media_type="audio/wav", headers={"Cache-Control": "private, max-age=3600"})


from finmayak_snapshot import SNAPSHOT as PUBLIC_SNAPSHOT, local_app_entry, local_document, snapshot, snapshot_page


async def live_public_page(request: Request) -> Response:
    path = request.url.path
    if path == "/compare":
        CATALOG_STORE.watch(request.query_params.get("funds", "").split(",")[:5])
    elif path.startswith("/funds/"):
        CATALOG_STORE.watch([path.rsplit("/", 1)[-1]])
    funds, fm, quotes, revision = CATALOG_STORE.view()
    return snapshot_page(request, {
        "funds": {fund.id: fund for fund in funds},
        "finmayak": fm, "moex": quotes, "revision": revision,
    })

routes = [
    Route("/workspace/{path:path}", workspace_handler),
    Route("/api/funds", api_funds, methods=["GET"]),
    Route("/api/guide/options", api_guide_options, methods=["GET"]),
    Route("/api/health", api_health, methods=["GET"]),
    Route("/api/monitoring", api_monitoring_status, methods=["GET"]),
    Route("/api/monitoring/refresh", api_monitoring_refresh, methods=["POST"]),
    Route("/api/monitoring/cron", api_monitoring_cron, methods=["GET", "POST"]),
    Route("/api/snapshot.csv", api_snapshot_csv, methods=["GET"]),
    Route("/favicon.ico", favicon_handler, methods=["GET"]),
    Route("/api/evaluate", api_evaluate, methods=["POST"]),
    Route("/api/compare", api_compare, methods=["POST"]),
    Route("/api/chat", api_chat, methods=["POST"]),
    Route("/api/agent", api_agent, methods=["POST"]),
    Route("/api/tts", api_tts, methods=["POST"]),
    Route("/api/tts/audio/{key}", api_tts_cached_audio, methods=["GET"]),
    Route(snapshot()["entry"], local_app_entry),
    Mount("/assets", app=StaticFiles(directory=str(PUBLIC_SNAPSHOT / "assets"), check_dir=False), name="finmayak-assets"),
    Route("/docs/{name}.pdf", local_document),
    Mount("/static", app=StaticFiles(directory=str(STATIC_DIR)), name="static"),
    Route("/{path:path}", live_public_page),
]

@asynccontextmanager
async def lifespan(_app: Starlette):
    _load_local_env()
    cfg = load_agent_config()
    mon = cfg.get("monitoring") or {}
    bg_task = None
    telegram_task = None
    if os.getenv("TELEGRAM_BOT_TOKEN", "").strip() and os.getenv("TELEGRAM_BOT_ENABLED", "1") != "0":
        from telegram_bot import run_polling
        telegram_task = asyncio.create_task(run_polling(), name="finmayak-telegram-polling")
    if (
        not os.getenv("VERCEL")
        and bool(mon.get("enabled", True))
        and bool(mon.get("background_refresh_enabled", False))
        and os.getenv("FINMAYAK_DISABLE_BG_MONITOR") != "1"
    ):
        init_delay = max(5, int(mon.get("initial_delay_sec") or 120))
        interval = max(60, int(mon.get("refresh_interval_sec") or 3600))
        mode = str(mon.get("mode") or "hybrid")
        quote_interval = max(60, int(mon.get("moex_refresh_interval_sec") or 300))
        intervals = {"moex": quote_interval, "finmayak": interval}
        selected = ("moex", "finmayak") if mode == "hybrid" else (mode,)

        async def _monitor_loop():
            await asyncio.sleep(init_delay)
            due = dict.fromkeys(selected, time.monotonic())
            while True:
                source_mode = min(due, key=due.get)
                await asyncio.sleep(max(0, due[source_mode] - time.monotonic()))
                next_delay = intervals.get(source_mode, interval)
                try:
                    result = await asyncio.to_thread(
                        CATALOG_STORE.refresh,
                        mode=source_mode,
                        force=True,
                        on_change=RESPONSE_CACHE.clear,
                    )
                    if result.get("rate_limited"):
                        next_delay = 30
                except Exception:
                    next_delay = min(next_delay, 120)
                due[source_mode] = time.monotonic() + next_delay

        bg_task = asyncio.create_task(_monitor_loop())
    try:
        yield
    finally:
        if telegram_task is not None:
            telegram_task.cancel()
            try:
                await telegram_task
            except asyncio.CancelledError:
                pass
        if bg_task is not None:
            bg_task.cancel()
            try:
                await bg_task
            except asyncio.CancelledError:
                pass


app = Starlette(routes=routes, lifespan=lifespan)


def main() -> None:
    parser = argparse.ArgumentParser(description="Локальный сервер «Маяк выбора»")
    parser.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"), choices=("127.0.0.1", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
