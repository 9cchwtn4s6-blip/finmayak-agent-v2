"""Hybrid live fund monitor: MOEX ISS (118 exchange-traded BPIF) + FinMayak public data (all 376 BPIF/OPIF)."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import logging
import math
import os
import re
import ssl
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import guardrails
from catalog import Fund
from contest_catalog import RATING_GROUPS, _PERIOD_ORDER, load_public_catalog


_LOGGER = logging.getLogger("finmayak.monitor")
_BOOT_RE = re.compile(r'<script\b[^>]*\bdata-page="app"[^>]*>(.*?)</script>', re.S)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_utc_iso(raw: str) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _safe_decimal(val: Any) -> Decimal | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not num.is_finite():
        return None
    return num


def _safe_date(val: Any) -> date | None:
    if not isinstance(val, str) or len(val.strip()) < 10:
        return None
    try:
        parsed = date.fromisoformat(val.strip()[:10])
    except ValueError:
        return None
    if parsed > date.today() + timedelta(days=7) or parsed.year < 1995:
        return None
    return parsed


def _sanitize_error_reason(prefix: str, exc: BaseException) -> str:
    if isinstance(exc, HTTPError):
        return f"{prefix}:HTTPError_{exc.code}"
    if isinstance(exc, TimeoutError):
        return f"{prefix}:TimeoutError"
    return f"{prefix}:{type(exc).__name__}"


def _safe_num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return value if math.isfinite(value) else None
    except OverflowError:
        return None


def _safe_sparkline(raw: Any) -> list[float]:
    if not isinstance(raw, list):
        return []
    values = [_safe_num(value) for value in raw[:100]]
    return values if len(values) >= 2 and all(value is not None and value > 0 for value in values) else []


def _safe_monthly(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    result = {}
    for row in raw[:600]:
        if not isinstance(row, dict):
            continue
        month = row.get("month")
        val = _safe_num(row.get("fund"))
        if not isinstance(month, str) or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month) or val is None or val < -1:
            continue
        result[month] = {
            "month": month, "fund": val,
            "riskFree": _safe_num(row.get("riskFree", row.get("risk_free"))),
            "benchmark": _safe_num(row.get("benchmark")), "peer": _safe_num(row.get("peer")),
        }
    return [result[key] for key in sorted(result)]


def _safe_prices(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    result = {}
    for row in raw[:120]:
        if not isinstance(row, dict):
            continue
        day = _safe_date(row.get("as_of_date"))
        price = _safe_num(row.get("price"))
        source = row.get("source")
        if day and price is not None and price > 0 and source in ("moex", "uk_nav", "cbr_nav", "public_data"):
            result[day] = {"as_of_date": day.isoformat(), "price": price, "nav": _safe_num(row.get("nav")), "source": source}
    return [result[key] for key in sorted(result, reverse=True)[:30]]


def _apply_detail_updates(slot: dict[str, Any], props: dict[str, Any]) -> None:
    fund = props["fund"]
    fee = _safe_decimal(fund.get("actual_ter_pct"))
    fee_date = _safe_date(fund.get("actual_ter_through"))
    if fee is not None and Decimal("0") <= fee <= Decimal("25") and fee_date:
        slot.update(fee=fee, fee_date=fee_date)
    analytics = props.get("analytics") or {}
    analytics_date = _safe_date(analytics.get("as_of"))
    windows = analytics.get("windows") or {}
    if analytics_date and isinstance(windows, dict):
        slot["analytics_windows"] = {
            key: {name: _safe_num(values.get(name)) for name in (
                "volatility", "max_drawdown", "sharpe", "alpha", "benchmark_months", "beta",
                "ear", "r_squared", "tev",
            )}
            for key, values in windows.items()
            if key in {"24", "36", "48"} and isinstance(values, dict)
        }
    for window in ("36", "24", "48"):
        drawdown = _safe_decimal((windows.get(window) or {}).get("max_drawdown"))
        if drawdown is not None and 0 <= drawdown <= 1 and analytics_date:
            slot.update(drawdown=drawdown * 100, drawdown_months=int(window), drawdown_date=analytics_date)
            break
    for entry in fund.get("returns") or []:
        period = entry.get("period")
        as_of = _safe_date(entry.get("as_of_date"))
        fraction = _safe_decimal(entry.get("return_fraction"))
        if period in _PERIOD_ORDER and as_of and fraction is not None and (
            period not in slot["periods"] or as_of >= slot["periods"][period][1]
        ):
            slot["periods"][period] = (fraction * 100, as_of)
    prices = _safe_prices(props.get("priceHistory"))
    if prices:
        slot["price_history"] = prices
    monthly = _safe_monthly(props.get("monthlySeries"))
    if monthly:
        slot["detail_monthly"] = monthly
    nav = props.get("latestNav") or {}
    nav_date = _safe_date(nav.get("as_of_date"))
    nav_rub = _safe_decimal(nav.get("nav"))
    unit_price = _safe_decimal(nav.get("unit_price"))
    if nav_date and nav_rub is not None and nav_rub >= 0:
        slot.update(nav=nav_rub, nav_date=nav_date)
    if nav_date and unit_price is not None and unit_price > 0:
        slot.update(nav_unit_price=unit_price, nav_unit_date=nav_date)


def _validated_origin(raw: str, default_origin: str) -> str:
    cand = (raw or default_origin).strip().rstrip("/")
    parsed = urlsplit(cand)
    default_host = urlsplit(default_origin).netloc
    if parsed.scheme != "https" or parsed.netloc != default_host:
        return default_origin
    return f"{parsed.scheme}://{parsed.netloc}"


def _extract_inertia_page(raw_bytes: bytes) -> dict[str, Any]:
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if text.startswith("{"):
        obj = json.loads(text)
        if isinstance(obj, dict) and "props" in obj:
            return obj
    match = _BOOT_RE.search(text)
    if not match:
        raise ValueError("Ответ страницы не содержит Inertia data-page JSON")
    payload_str = html.unescape(match.group(1))
    obj = json.loads(payload_str)
    if not isinstance(obj, dict) or "props" not in obj:
        raise ValueError("Некорректная структура props на странице ФинМаяка")
    return obj


def _http_get_bytes(
    url: str,
    *,
    expected_host: str,
    timeout: float = 12.0,
    retries: int = 2,
    headers: dict[str, str] | None = None,
    opener: Callable[..., Any] | None = None,
) -> bytes:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != expected_host:
        raise ValueError(f"Запрещённый внешний хост: {parsed.netloc}")
    capped_timeout = max(0.5, min(float(timeout), 12.0))
    open_fn = opener or urlopen
    ssl_ctx = None
    if opener is None:
        bundle = os.getenv("FINMAYAK_CA_BUNDLE", "").strip()
        ssl_ctx = ssl.create_default_context()
        if bundle:
            ssl_ctx.load_verify_locations(cafile=bundle)

    last_exc: BaseException | None = None
    attempts = max(1, int(retries) + 1)
    for attempt in range(attempts):
        req = Request(url, headers={"User-Agent": "FinMayak-Hybrid-Monitor/1.0", **(headers or {})}, method="GET")
        kwargs: dict[str, Any] = {"timeout": capped_timeout}
        if ssl_ctx is not None:
            kwargs["context"] = ssl_ctx
        try:
            with open_fn(req, **kwargs) as resp:
                return resp.read()
        except HTTPError as exc:
            last_exc = exc
            if exc.code not in {429, 500, 502, 503, 504} or attempt + 1 >= attempts:
                raise
        except URLError as exc:
            last_exc = exc
            reason_txt = str(getattr(exc, "reason", ""))
            if "CERTIFICATE_VERIFY_FAILED" in reason_txt or isinstance(getattr(exc, "reason", None), ssl.SSLError) or attempt + 1 >= attempts:
                raise
        except (OSError, TimeoutError) as exc:
            last_exc = exc
            if attempt + 1 >= attempts:
                raise
        time.sleep(0.05 * (2 ** attempt))
    assert last_exc is not None
    raise last_exc


def _merge_period_returns(
    existing: tuple[tuple[str, Decimal, date], ...],
    updates: dict[str, tuple[Decimal, date]],
) -> tuple[tuple[str, Decimal, date], ...]:
    merged = {p: (v, d) for p, v, d in existing}
    for p, (v, d) in updates.items():
        if v.is_finite() and isinstance(d, date) and (p not in merged or d >= merged[p][1]):
            merged[p] = (v, d)
    ordered = [(p, *merged[p]) for p in _PERIOD_ORDER if p in merged]
    extras = [(p, *merged[p]) for p in sorted(merged) if p not in _PERIOD_ORDER]
    return tuple([*ordered, *extras])


def _table_rows(section: dict[str, Any]) -> list[dict[str, Any]]:
    cols = section.get("columns") or []
    rows = section.get("data") or []
    return [dict(zip(cols, row)) for row in rows if len(row) == len(cols)]


def fetch_moex_iss_updates(
    current_funds: tuple[Fund, ...],
    *,
    moex_origin: str = "https://iss.moex.com",
    boards: tuple[str, ...] = ("TQTF", "TQIF"),
    timeout: float = 10.0,
    opener: Callable[..., Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Query MOEX ISS boards in bulk JSON to fetch latest BPIF market prices and dates."""
    origin = _validated_origin(moex_origin, "https://iss.moex.com")
    host = urlsplit(origin).netloc
    tickers_needed = {f.ticker.strip().upper(): f.id for f in current_funds if f.ticker and f.kind == "БПИФ"}
    updates: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    boards_checked: list[str] = []

    for raw_board in boards:
        board = re.sub(r"[^A-Za-z0-9]", "", str(raw_board)).upper()
        if not board:
            continue
        url = f"{origin}/iss/engines/stock/markets/shares/boards/{board}/securities.json?iss.meta=off&iss.only=securities,marketdata"
        try:
            raw = _http_get_bytes(url, expected_host=host, timeout=timeout, opener=opener)
            payload = json.loads(raw.decode("utf-8"))
        except (HTTPError, URLError, OSError, ValueError, TimeoutError) as exc:
            errors.append(f"{board}:{type(exc).__name__}")
            continue

        boards_checked.append(board)
        sec_by_id = {
            str(r.get("SECID") or "").strip().upper(): r
            for r in _table_rows(payload.get("securities") or {})
        }
        md_by_id = {
            str(r.get("SECID") or "").strip().upper(): r
            for r in _table_rows(payload.get("marketdata") or {})
        }
        for ticker, fund_id in tickers_needed.items():
            sec = sec_by_id.get(ticker)
            md = md_by_id.get(ticker)
            if not sec and not md:
                continue
            systime = str((md or {}).get("SYSTIME") or "")
            trade_day = _safe_date(systime)
            prev_day = _safe_date((sec or {}).get("PREVDATE"))
            for kind, cand, price_day, stamp in (
                ("last", (md or {}).get("LAST"), trade_day, systime),
                ("close", (sec or {}).get("PREVPRICE"), prev_day, prev_day.isoformat() if prev_day else ""),
            ):
                dec = _safe_decimal(cand)
                if dec is not None and dec > 0 and price_day:
                    old = updates.get(fund_id)
                    if not old or (price_day, kind == "last", stamp) > (
                        old["trade_date"], old["kind"] == "last", old["price_at"],
                    ):
                        updates[fund_id] = {
                            "price_rub": dec, "trade_date": price_day,
                            "price_at": stamp, "board": board, "kind": kind,
                        }
                    break

    meta = {
        "source": "moex_iss",
        "status": ("partial" if errors else "ok") if updates else ("error" if errors else "no_matches"),
        "boards_checked": boards_checked,
        "updated_funds": len(updates),
        "errors": errors,
        "checked_utc": _utc_now_iso(),
    }
    return updates, meta


def fetch_finmayak_updates(
    current_funds: tuple[Fund, ...],
    *,
    finmayak_origin: str = "https://finmayak.com",
    include_compare_batches: bool = True,
    watched_ids: tuple[str, ...] = (),
    timeout: float = 12.0,
    opener: Callable[..., Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Fetch public catalog pages (+ optional compare batches) from real FinMayak for all BPIF and OPIF funds."""
    origin = _validated_origin(finmayak_origin, "https://finmayak.com")
    host = urlsplit(origin).netloc
    updates: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    try:
        p1_raw = _http_get_bytes(f"{origin}/funds?page=1", expected_host=host, timeout=timeout, opener=opener)
        p1_page = _extract_inertia_page(p1_raw)
    except (HTTPError, URLError, OSError, ValueError, TimeoutError) as exc:
        errors.append(f"page_1:{type(exc).__name__}")
        p1_page = {}

    p1_funds = (p1_page.get("props") or {}).get("funds") or {}
    last_page = max(1, min(30, int(p1_funds.get("last_page") or 1)))
    all_rows = list(p1_funds.get("data") or [])

    if last_page > 1:
        def _fetch_page(pg: int) -> list[dict[str, Any]]:
            raw = _http_get_bytes(f"{origin}/funds?page={pg}", expected_host=host, timeout=timeout, opener=opener)
            page_obj = _extract_inertia_page(raw)
            return list(((page_obj.get("props") or {}).get("funds") or {}).get("data") or [])

        with ThreadPoolExecutor(max_workers=4) as pool:
            for pg, fut_res in zip(range(2, last_page + 1), pool.map(
                lambda n: _safe_fetch_list(_fetch_page, n, errors), range(2, last_page + 1)
            )):
                all_rows.extend(fut_res)

    for row in all_rows:
        fid = str(row.get("id") or "").strip()
        if not fid:
            continue
        item: dict[str, Any] = {"periods": {}}
        fee_val = _safe_decimal(row.get("actual_ter_pct"))
        if fee_val is not None and Decimal("0") <= fee_val <= Decimal("25"):
            item["fee"] = fee_val
            item["fee_date"] = _safe_date(row.get("actual_ter_through"))
        stars_val = row.get("stars_overall")
        if isinstance(stars_val, int) and 1 <= stars_val <= 5:
            item["stars"] = stars_val
            item["rating_kind"] = "young" if row.get("rating_division") == "young" else "main"
            r_date = _safe_date(row.get("rating_as_of"))
            if r_date:
                item["rating_date"] = r_date
        ret_date = _safe_date(row.get("returns_as_of"))
        for period_key in _PERIOD_ORDER:
            frac = _safe_decimal(row.get(f"return_{period_key}"))
            if frac is not None and ret_date:
                item["periods"][period_key] = (frac * 100, ret_date)
        nav_date = _safe_date(row.get("nav_as_of"))
        nav = _safe_decimal(row.get("nav"))
        if nav is not None and nav >= 0 and nav_date:
            item["nav"] = nav
            item["nav_date"] = nav_date
        sparkline = _safe_sparkline(row.get("sparkline"))
        if sparkline and ret_date:
            item["sparkline"] = sparkline
            item["sparkline_date"] = ret_date
        updates[fid] = item

    if include_compare_batches and updates:
        ids = [f.id for f in current_funds if f.id in updates] or [f.id for f in current_funds]
        batches = [ids[i:i + 5] for i in range(0, len(ids), 5)]

        def _fetch_compare(batch_ids: list[str]) -> list[dict[str, Any]]:
            q = urlencode({"funds": ",".join(batch_ids)})
            raw = _http_get_bytes(f"{origin}/compare?{q}", expected_host=host, timeout=timeout, opener=opener)
            page_obj = _extract_inertia_page(raw)
            return list((page_obj.get("props") or {}).get("funds") or [])

        with ThreadPoolExecutor(max_workers=4) as pool:
            for entries in pool.map(lambda b: _safe_fetch_list(_fetch_compare, b, errors), batches):
                for entry in entries:
                    fid = str(entry.get("id") or "").strip()
                    if not fid:
                        continue
                    slot = updates.setdefault(fid, {"periods": {}})
                    ret_map = entry.get("returns") or {}
                    date_map = entry.get("returnDates") or {}
                    fallback_date = _safe_date(entry.get("returnsAsOf"))
                    for p, raw_frac in ret_map.items():
                        frac = _safe_decimal(raw_frac)
                        as_of = _safe_date(date_map.get(p)) or fallback_date
                        if p in _PERIOD_ORDER and frac is not None and as_of and (
                            p not in slot["periods"] or as_of >= slot["periods"][p][1]
                        ):
                            slot["periods"][str(p)] = (frac * 100, as_of)
                    fees = entry.get("fees") or {}
                    ter = _safe_decimal(fees.get("actualTerPct"))
                    if ter is not None and Decimal("0") <= ter <= Decimal("25"):
                        slot["fee"] = ter
                        slot["fee_date"] = _safe_date(fees.get("actualTerThrough")) or slot.get("fee_date")
                    analytics = entry.get("analytics") or {}
                    dd = _safe_decimal(analytics.get("maxDrawdown"))
                    win = str(analytics.get("window") or "")
                    if dd is not None and 0 <= dd * 100 <= 100 and win.endswith("m") and win[:-1].isdigit():
                        slot["drawdown"] = dd * 100
                        slot["drawdown_months"] = int(win[:-1])
                        slot["drawdown_date"] = _safe_date(analytics.get("asOf") or analytics.get("as_of"))
                    monthly = _safe_monthly(entry.get("monthly"))
                    if monthly:
                        slot["monthly"] = monthly
                    nav = entry.get("nav") or {}
                    nav_date = _safe_date(nav.get("asOf"))
                    nav_rub = _safe_decimal(nav.get("rub"))
                    if nav_rub is not None and nav_rub >= 0 and nav_date:
                        slot.update(nav=nav_rub, nav_date=nav_date)
                    min_rub = _safe_decimal(entry.get("minInvestmentRub"))
                    if min_rub is not None and min_rub > 0:
                        slot["min_amount"] = min_rub
                        slot["min_amount_by_price"] = bool(entry.get("minInvestmentByPrice"))

    def load_detail(fid: str) -> list[dict[str, Any]]:
        raw = _http_get_bytes(f"{origin}/funds/{fid}", expected_host=host, timeout=timeout, opener=opener)
        props = _extract_inertia_page(raw).get("props") or {}
        return [props] if str((props.get("fund") or {}).get("id")) == fid else []

    active_ids = {f.id for f in current_funds}
    with ThreadPoolExecutor(max_workers=4) as pool:
        selected = tuple(fid for fid in watched_ids if fid in active_ids)
        for fid, found in zip(selected, pool.map(lambda key: _safe_fetch_list(load_detail, key, errors), selected)):
            if found:
                _apply_detail_updates(updates.setdefault(fid, {"periods": {}}), found[0])

    meta = {
        "source": "finmayak",
        "status": "ok" if updates and not errors else ("partial" if updates else "error"),
        "updated_funds": len(updates),
        "errors": errors[:10],
        "checked_utc": _utc_now_iso(),
    }
    return updates, meta


def _safe_fetch_list(fn: Callable[[Any], list[dict[str, Any]]], arg: Any, errors: list[str]) -> list[dict[str, Any]]:
    try:
        return fn(arg)
    except (HTTPError, URLError, OSError, ValueError, TimeoutError) as exc:
        errors.append(_sanitize_error_reason(str(arg), exc))
        return []


def _is_valid_monitor_date(val: Any) -> bool:
    return isinstance(val, date) and 1995 <= val.year and val <= date.today() + timedelta(days=7)


def _merge_finmayak(previous: dict, incoming: dict, known_ids: set[str]) -> dict:
    merged = dict(previous)
    date_fields = {
        "fee_date": ("fee",), "rating_date": ("stars", "rating_kind"),
        "drawdown_date": ("drawdown", "drawdown_months", "analytics_windows"),
        "nav_date": ("nav",), "nav_unit_date": ("nav_unit_price",), "sparkline_date": ("sparkline",),
    }
    for fid, raw_current in incoming.items():
        if fid not in known_ids or not isinstance(raw_current, dict):
            continue
        current = dict(raw_current)
        if "fee" in current:
            fee_val = _safe_decimal(current["fee"])
            if fee_val is None or fee_val < 0 or fee_val > Decimal("25"):
                current.pop("fee", None)
                current.pop("fee_date", None)
        if "drawdown" in current:
            dd_val = _safe_decimal(current["drawdown"])
            if dd_val is None or dd_val < 0 or dd_val > Decimal("100"):
                current.pop("drawdown", None)
                current.pop("drawdown_months", None)
                current.pop("drawdown_date", None)
        for dkey in (*date_fields, "checked_on"):
            if current.get(dkey) is not None and not _is_valid_monitor_date(current[dkey]):
                current.pop(dkey, None)
                for mkey in date_fields.get(dkey, ()):
                    current.pop(mkey, None)

        has_metric = any(
            k not in {"id", "checked_on"} and current.get(k) not in (None, {}, [])
            for k in current
        )
        if not has_metric:
            continue
        old = merged.get(fid, {})
        values = {**old, **current}
        for date_key, metrics in date_fields.items():
            old_date, new_date = old.get(date_key), current.get(date_key)
            if old_date and any(key in current for key in metrics) and (not new_date or new_date < old_date):
                for key in (*metrics, date_key):
                    if key in old:
                        values[key] = old[key]
                    else:
                        values.pop(key, None)
        periods = dict(old.get("periods") or {})
        for key, entry in (current.get("periods") or {}).items():
            if isinstance(entry, (tuple, list)) and len(entry) >= 2 and _is_valid_monitor_date(entry[1]):
                if key not in periods or entry[1] >= periods[key][1]:
                    periods[key] = tuple(entry)
        values["periods"] = periods
        for key in ("monthly", "detail_monthly"):
            if current.get(key):
                by_month = {row["month"]: row for row in old.get(key, []) + current[key]}
                values[key] = [by_month[m] for m in sorted(by_month)[-600:]]
        if current.get("price_history"):
            # Within a source, the latest fetch takes precedence for the same date.
            values["price_history"] = _safe_prices(old.get("price_history", []) + current["price_history"])
        if periods or any(key not in {"id", "checked_on", "periods"} and value is not None for key, value in values.items()):
            merged[fid] = values
    return merged


def _merge_quotes(previous: dict, incoming: dict) -> dict:
    merged = dict(previous)
    for fid, current in incoming.items():
        old = previous.get(fid, {})
        old_date = old.get("trade_date")
        # A previous-session closing price is authoritative for its daily point.
        old_marks = old.get("history", [])
        raw_day = current["trade_date"]
        day = raw_day.isoformat() if isinstance(raw_day, date) else str(raw_day)
        old_day = old_date.isoformat() if isinstance(old_date, date) else str(old_date or "")
        point = {"as_of_date": day, "price": float(current["price_rub"]), "nav": None, "source": "moex"}
        history = _safe_prices(old_marks + [point])
        cur_at = str(current.get("price_at") or "")
        old_at = str(old.get("price_at") or "")
        latest = current if not old_day or (day, cur_at) >= (old_day, old_at) else old
        merged[fid] = {**latest, "history": history}
    return merged


def apply_hybrid_updates(
    base_funds: tuple[Fund, ...],
    finmayak_updates: dict[str, dict[str, Any]],
    moex_updates: dict[str, dict[str, Any]],
) -> tuple[tuple[Fund, ...], dict[str, int]]:
    """Merge verified live updates into immutable Fund records without fabricating missing metrics."""
    updated_list: list[Fund] = []
    fm_count = 0
    moex_count = 0

    for fund in base_funds:
        fm = finmayak_updates.get(fund.id)
        mx = moex_updates.get(fund.id)
        if not fm and not mx:
            updated_list.append(fund)
            continue

        new_fields: dict[str, Any] = {}
        origins: list[str] = []
        live_fields: list[str] = []
        if fm:
            fm_count += 1
            origins.append("finmayak_live")
            if "fee" in fm and (not fm.get("fee_date") or not fund.fee_date or fm["fee_date"] >= fund.fee_date):
                new_fields["fee"] = fm["fee"]
                new_fields["fee_date"] = fm.get("fee_date") or (fund.fee_date if fm["fee"] == fund.fee else None)
                live_fields.append("fee")
            if "stars" in fm and fm.get("rating_date") and (not fund.rating_date or fm["rating_date"] >= fund.rating_date):
                new_fields["stars"] = fm["stars"]
                new_fields["rating_kind"] = fm["rating_kind"]
                new_fields["rating_date"] = fm["rating_date"]
                live_fields.append("stars")
            if "drawdown" in fm and fm.get("drawdown_date") and (not fund.drawdown_date or fm["drawdown_date"] >= fund.drawdown_date):
                new_fields["drawdown"] = fm["drawdown"]
                new_fields["drawdown_months"] = fm["drawdown_months"]
                new_fields["drawdown_date"] = fm["drawdown_date"]
                live_fields.append("drawdown")
            if fm.get("periods"):
                merged_pr = _merge_period_returns(fund.period_returns, fm["periods"])
                new_fields["period_returns"] = merged_pr
                pr_map = {p: (v, d) for p, v, d in merged_pr}
                for p in fm["periods"]:
                    if p in pr_map:
                        live_fields.append(f"period:{p}")
                if "1y" in fm["periods"] and "1y" in pr_map:
                    new_fields["annual_return"] = pr_map["1y"][0]
                    new_fields["return_date"] = pr_map["1y"][1]
                    live_fields.append("annual_return")
            if "min_amount" in fm and fm.get("min_amount_by_price") and not fund.min_amount_verified:
                new_fields["min_amount"] = fm["min_amount"]
                new_fields["min_amount_date"] = None
                live_fields.append("min_amount")

        if mx:
            moex_count += 1
            origins.append("moex_iss")
            new_fields["live_price_rub"] = mx["price_rub"]
            new_fields["live_price_at"] = mx["price_at"]
            t_day = mx["trade_date"]
            new_fields["live_price_day"] = t_day
            new_fields["live_price_kind"] = mx.get("kind", "")
            live_fields.append("live_price_rub")
            if not fund.min_amount_verified and fund.min_amount_basis == "Цена одного пая":
                new_fields["min_amount"] = mx["price_rub"]
                new_fields["min_amount_date"] = t_day
                if "min_amount" not in live_fields:
                    live_fields.append("min_amount")

        new_fields["data_origin"] = "+".join(origins) if origins else fund.data_origin
        new_fields["live_fields"] = tuple(dict.fromkeys(live_fields))
        updated_list.append(replace(fund, **new_fields))

    return tuple(updated_list), {"finmayak": fm_count, "moex_iss": moex_count}


def _parse_serialized_overlay(
    raw: dict[str, Any],
    known_ids: set[str] | frozenset[str],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    fm_raw = raw.get("finmayak_updates") or {}
    mx_raw = raw.get("moex_updates") or {}
    fm_updates: dict[str, dict[str, Any]] = {}
    for fid, item in fm_raw.items():
        if fid not in known_ids or not isinstance(item, dict):
            continue
        parsed: dict[str, Any] = {"periods": {}}
        for key in ("fee", "drawdown", "min_amount", "nav", "nav_unit_price"):
            value = _safe_decimal(item.get(key))
            if value is not None:
                if key == "fee" and not (Decimal("0") <= value <= Decimal("25")):
                    continue
                if key == "drawdown" and not (Decimal("0") <= value <= Decimal("100")):
                    continue
                parsed[key] = value
        for key in ("fee_date", "drawdown_date", "rating_date", "nav_date", "nav_unit_date", "sparkline_date", "min_amount_date"):
            value = _safe_date(item.get(key))
            if value:
                parsed[key] = value
        if "stars" in item and item["stars"] is not None:
            stars_i = int(item["stars"])
            if 1 <= stars_i <= 5:
                parsed["stars"] = stars_i
                parsed["rating_kind"] = str(item.get("rating_kind") or "main")
        if "drawdown" in parsed and "drawdown_months" in item and item["drawdown_months"] is not None:
            parsed["drawdown_months"] = int(item["drawdown_months"])
        if "min_amount" in parsed:
            parsed["min_amount_by_price"] = bool(item.get("min_amount_by_price"))
        for key, parse in (
            ("monthly", _safe_monthly),
            ("detail_monthly", _safe_monthly),
            ("price_history", _safe_prices),
            ("sparkline", _safe_sparkline),
        ):
            series = parse(item.get(key))
            if series:
                parsed[key] = series
        if isinstance(item.get("analytics_windows"), dict):
            parsed["analytics_windows"] = item["analytics_windows"]
        for p, pair in (item.get("periods") or {}).items():
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                continue
            v = _safe_decimal(pair[0])
            d = _safe_date(pair[1])
            if v is not None and d is not None:
                parsed["periods"][p] = (v, d)
        fm_updates[fid] = parsed
    mx_updates: dict[str, dict[str, Any]] = {}
    for fid, item in mx_raw.items():
        if fid not in known_ids or not isinstance(item, dict):
            continue
        price = _safe_decimal(item.get("price_rub"))
        t_day = _safe_date(item.get("trade_date"))
        if price is not None and price > 0 and t_day is not None:
            mx_updates[fid] = {
                "price_rub": price,
                "trade_date": t_day,
                "price_at": str(item.get("price_at") or t_day.isoformat()),
                "board": str(item.get("board") or "TQTF"),
                "kind": str(item.get("kind") or ""),
                "history": _safe_prices(item.get("history")),
            }
    return fm_updates, mx_updates


class MonitoringSharedStore:
    """Interface for persistent atomic shared monitoring state across instances."""

    backend_name = "none_ephemeral_local"
    cloud_ready = False

    def read_snapshot(self) -> dict[str, Any] | None:
        return None

    def publish_if_newer(self, payload: dict[str, Any], expected_prev_rev: int) -> tuple[bool, dict[str, Any] | None]:
        return True, payload

    def acquire_refresh_lease(self, owner: str, ttl_sec: int = 120) -> bool:
        return True

    def release_refresh_lease(self, owner: str) -> None:
        return None


class LocalFileSharedStore(MonitoringSharedStore):
    """Explicit local shared-file CAS store for multi-worker local tests (not cloud storage)."""

    backend_name = "local_file_adapter"
    cloud_ready = False

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._proc_lock = threading.Lock()

    def _acquire_file_lock(self, timeout_sec: float = 3.0) -> Path:
        lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + timeout_sec
        while True:
            try:
                fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
                return lock_path
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Shared monitor lock timeout")
                time.sleep(0.01)

    def _lease_path(self) -> Path:
        return self.path.with_suffix(self.path.suffix + ".lease")

    def acquire_refresh_lease(self, owner: str, ttl_sec: int = 120) -> bool:
        lease_path = self._lease_path()
        now_ep = time.time()
        with self._proc_lock:
            lock_path = self._acquire_file_lock()
            try:
                if lease_path.is_file():
                    try:
                        cur = json.loads(lease_path.read_text(encoding="utf-8"))
                        if isinstance(cur, dict) and float(cur.get("expires_at") or 0) > now_ep and cur.get("owner") != owner:
                            return False
                    except (OSError, ValueError, TypeError):
                        pass
                pending = lease_path.with_name(f"{lease_path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
                pending.write_text(json.dumps({"owner": owner, "expires_at": now_ep + max(5, int(ttl_sec))}), encoding="utf-8")
                pending.replace(lease_path)
                return True
            finally:
                try:
                    lock_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def release_refresh_lease(self, owner: str) -> None:
        lease_path = self._lease_path()
        with self._proc_lock:
            try:
                lock_path = self._acquire_file_lock()
            except (OSError, TimeoutError):
                return
            try:
                if lease_path.is_file():
                    try:
                        cur = json.loads(lease_path.read_text(encoding="utf-8"))
                        if isinstance(cur, dict) and cur.get("owner") == owner:
                            lease_path.unlink(missing_ok=True)
                    except (OSError, ValueError):
                        pass
            finally:
                try:
                    lock_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def read_snapshot(self) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except (OSError, ValueError):
            return None

    def publish_if_newer(self, payload: dict[str, Any], expected_prev_rev: int) -> tuple[bool, dict[str, Any] | None]:
        incoming_rev = int(payload.get("revision") or 1)
        with self._proc_lock:
            lock_path = self._acquire_file_lock()
            pending = self.path.with_name(f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            try:
                current = self.read_snapshot()
                current_rev = int((current or {}).get("revision") or 0)
                if current is not None and (current_rev >= incoming_rev or current_rev > expected_prev_rev):
                    return False, current
                pending.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                pending.replace(self.path)
                return True, payload
            finally:
                try:
                    pending.unlink(missing_ok=True)
                except OSError:
                    pass
                try:
                    lock_path.unlink(missing_ok=True)
                except OSError:
                    pass


class UpstashRedisRestStore(MonitoringSharedStore):
    """Atomic HTTPS REST shared store via Vercel KV / Upstash Redis with Lua CAS revision check."""

    backend_name = "upstash_kv"
    cloud_ready = True
    _LUA_CAS = (
        "local cur = redis.call('GET', KEYS[1])\n"
        "local next_rev = tonumber(ARGV[2]) or 0\n"
        "if cur then\n"
        "  local obj = cjson.decode(cur)\n"
        "  local cur_rev = tonumber(obj['revision']) or 0\n"
        "  if cur_rev >= next_rev then\n"
        "    return {0, cur}\n"
        "  end\n"
        "end\n"
        "redis.call('SET', KEYS[1], ARGV[1])\n"
        "return {1, ARGV[1]}"
    )
    _LUA_RELEASE = (
        "if redis.call('GET', KEYS[1]) == ARGV[1] then\n"
        "  return redis.call('DEL', KEYS[1])\n"
        "end\n"
        "return 0"
    )

    def __init__(self, rest_url: str, rest_token: str, key: str = "finmayak:monitor:snapshot:v1") -> None:
        parsed = urlsplit(rest_url.strip().rstrip("/"))
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("Upstash/KV URL must use https")
        self.base_url = f"{parsed.scheme}://{parsed.netloc}"
        self.host = parsed.netloc
        self._token = rest_token.strip()
        self.key = key
        self.lease_key = f"{key}:lease"

    def _cmd(self, command: list[Any], timeout: float = 6.0) -> Any:
        req = Request(
            self.base_url,
            data=json.dumps(command, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"},
            method="POST",
        )
        ctx = ssl.create_default_context()
        bundle = os.getenv("FINMAYAK_CA_BUNDLE", "").strip()
        if bundle:
            ctx.load_verify_locations(cafile=bundle)
        with urlopen(req, timeout=timeout, context=ctx) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return body.get("result")

    def acquire_refresh_lease(self, owner: str, ttl_sec: int = 120) -> bool:
        res = self._cmd(["SET", self.lease_key, owner, "NX", "EX", max(10, int(ttl_sec))])
        return str(res or "").upper() == "OK"

    def release_refresh_lease(self, owner: str) -> None:
        try:
            self._cmd(["EVAL", self._LUA_RELEASE, 1, self.lease_key, owner])
        except (HTTPError, URLError, OSError, ValueError, TimeoutError):
            pass

    def read_snapshot(self) -> dict[str, Any] | None:
        try:
            raw = self._cmd(["GET", self.key])
            if not isinstance(raw, str) or not raw:
                return None
            obj = json.loads(raw)
            return obj if isinstance(obj, dict) else None
        except (HTTPError, URLError, OSError, ValueError, TimeoutError) as exc:
            _LOGGER.warning("shared_kv_read_failed error_type=%s", type(exc).__name__)
            return None

    def publish_if_newer(self, payload: dict[str, Any], expected_prev_rev: int) -> tuple[bool, dict[str, Any] | None]:
        encoded = json.dumps(payload, ensure_ascii=False)
        next_rev = int(payload.get("revision") or 1)
        res = self._cmd(["EVAL", self._LUA_CAS, 1, self.key, encoded, str(next_rev)])
        if isinstance(res, list) and len(res) >= 2:
            ok = int(res[0]) == 1
            winner_raw = res[1]
            winner = json.loads(winner_raw) if isinstance(winner_raw, str) and winner_raw else payload
            return ok, winner
        return False, self.read_snapshot()


def resolve_shared_store() -> MonitoringSharedStore:
    url = (os.getenv("KV_REST_API_URL") or os.getenv("UPSTASH_REDIS_REST_URL") or "").strip()
    token = (os.getenv("KV_REST_API_TOKEN") or os.getenv("UPSTASH_REDIS_REST_TOKEN") or "").strip()
    if url and token:
        try:
            return UpstashRedisRestStore(url, token)
        except ValueError as exc:
            _LOGGER.warning("shared_kv_invalid_config error_type=%s", type(exc).__name__)
    shared_file = os.getenv("FINMAYAK_SHARED_MONITOR_FILE", "").strip()
    if shared_file:
        return LocalFileSharedStore(Path(shared_file))
    return MonitoringSharedStore()


class LiveCatalogStore:
    """Thread-safe holder for live-updated FinMayak + MOEX ISS catalog with baseline fallback and atomic revisioning."""

    def __init__(
        self,
        *,
        baseline_funds: tuple[Fund, ...] | None = None,
        shared_store: MonitoringSharedStore | None = None,
        cache_path: Path | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._baseline_funds: tuple[Fund, ...] = baseline_funds if baseline_funds is not None else load_public_catalog()
        self._funds: tuple[Fund, ...] = self._baseline_funds
        self._finmayak: dict[str, dict[str, Any]] = {}
        self._moex: dict[str, dict[str, Any]] = {}
        self._watched: dict[str, float] = {}
        self._known_ids = {fund.id for fund in self._baseline_funds}
        self._refresh_lock = threading.Lock()
        self._shared_store: MonitoringSharedStore = shared_store if shared_store is not None else resolve_shared_store()
        self._custom_cache_path: Path | None = cache_path
        self._revision: int = 1
        self._live_finmayak_updated: int = 0
        self._live_moex_updated: int = 0
        self._last_sync_utc: str = ""
        self._last_attempt_utc: str = ""
        self._last_success_utc: str = ""
        self._last_moex_sync_utc: str = ""
        self._last_finmayak_sync_utc: str = ""
        self._last_manual_refresh_mono: float = 0.0
        self._consecutive_failures: int = 0
        self._fallback_reason: str = ""
        self._last_write_error: str = ""
        self._source_status: dict[str, Any] = {
            "moex_iss": {
                "source": "moex_iss", "status": "standby", "updated_funds": 0, "errors": [],
                "last_attempt_utc": "", "last_success_utc": "", "indicator_date": "", "no_new_data": False,
            },
            "finmayak": {
                "source": "finmayak", "status": "standby", "updated_funds": 0, "errors": [],
                "last_attempt_utc": "", "last_success_utc": "", "indicator_date": "", "no_new_data": False,
            },
        }
        self._load_cached_overlay_locked()

    def _cache_path(self, cfg: dict[str, Any] | None = None) -> Path:
        if self._custom_cache_path is not None:
            return self._custom_cache_path
        loaded = cfg or guardrails.load_agent_config()
        mon = loaded.get("monitoring") or {}
        rel = str(mon.get("cache_file") or "logs/live_monitoring_cache.json")
        if os.getenv("VERCEL") and not Path(rel).is_absolute():
            return Path("/tmp/finmayak_live_monitoring_cache.json")
        return (guardrails.ROOT_DIR / rel) if not Path(rel).is_absolute() else Path(rel)

    def _serialize_updates(
        self,
        finmayak_updates: dict[str, dict[str, Any]],
        moex_updates: dict[str, dict[str, Any]],
        *,
        revision: int | None = None,
    ) -> dict[str, Any]:
        fm_json = {}
        for fid, item in finmayak_updates.items():
            fm_json[fid] = {
                **{k: (str(v) if isinstance(v, (Decimal, date)) else v) for k, v in item.items() if k != "periods"},
                "periods": {
                    p: [str(v), d.isoformat()] for p, (v, d) in (item.get("periods") or {}).items()
                },
            }
        mx_json = {
            fid: {
                "price_rub": str(item["price_rub"]),
                "trade_date": item["trade_date"].isoformat() if isinstance(item["trade_date"], date) else str(item["trade_date"]),
                "price_at": item.get("price_at", ""),
                "board": item["board"],
                "kind": item.get("kind", ""),
                "history": item.get("history", []),
            }
            for fid, item in moex_updates.items()
        }
        return {
            "revision": int(revision if revision is not None else self._revision),
            "saved_at_utc": self._last_success_utc or _utc_now_iso(),
            "last_attempt_utc": self._last_attempt_utc or _utc_now_iso(),
            "last_success_utc": self._last_success_utc,
            "last_moex_sync_utc": self._last_moex_sync_utc,
            "last_finmayak_sync_utc": self._last_finmayak_sync_utc,
            "fallback_reason": self._fallback_reason,
            "source_status": json.loads(json.dumps(self._source_status, ensure_ascii=False)),
            "finmayak_updates": fm_json,
            "moex_updates": mx_json,
        }

    def _apply_serialized_payload_locked(self, raw: dict[str, Any], *, min_revision: int = 1) -> bool:
        fm_updates, mx_updates = _parse_serialized_overlay(raw, self._known_ids)
        incoming_rev = max(min_revision, int(raw.get("revision") or 1))
        if not (fm_updates or mx_updates) and incoming_rev <= self._revision:
            return False
        merged, counts = apply_hybrid_updates(self._baseline_funds, fm_updates, mx_updates)
        self._funds = merged
        self._finmayak = fm_updates
        self._moex = mx_updates
        self._live_finmayak_updated = counts["finmayak"]
        self._live_moex_updated = counts["moex_iss"]
        self._revision = max(self._revision, incoming_rev)
        self._last_sync_utc = str(raw.get("saved_at_utc") or self._last_sync_utc)
        self._last_success_utc = str(raw.get("last_success_utc") or raw.get("saved_at_utc") or self._last_success_utc)
        self._last_attempt_utc = str(raw.get("last_attempt_utc") or self._last_success_utc or self._last_attempt_utc)
        self._last_moex_sync_utc = str(raw.get("last_moex_sync_utc") or self._last_moex_sync_utc)
        self._last_finmayak_sync_utc = str(raw.get("last_finmayak_sync_utc") or self._last_finmayak_sync_utc)
        if isinstance(raw.get("source_status"), dict):
            self._source_status = {**self._source_status, **raw["source_status"]}
        if isinstance(raw.get("fallback_reason"), str):
            self._fallback_reason = raw["fallback_reason"]
        return True

    def _load_cached_overlay_locked(self) -> None:
        shared_raw = self._shared_store.read_snapshot() if self._shared_store.backend_name != "none_ephemeral_local" else None
        local_raw = None
        path = self._cache_path()
        if path.is_file():
            try:
                loaded_local = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded_local, dict):
                    local_raw = loaded_local
            except (OSError, ValueError) as exc:
                _LOGGER.warning("live_overlay_load_failed error_type=%s", type(exc).__name__)
        candidates = sorted(
            (c for c in (shared_raw, local_raw) if isinstance(c, dict)),
            key=lambda item: (int(item.get("revision") or 1), str(item.get("saved_at_utc") or "")),
            reverse=True,
        )
        for cand in candidates:
            try:
                self._apply_serialized_payload_locked(cand)
                return
            except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
                _LOGGER.warning("live_overlay_load_failed error_type=%s", type(exc).__name__)

    def sync_if_stale(self, *, on_change: Callable[[], None] | None = None) -> bool:
        """Pull newer published snapshot monotonically from shared store without network scraping."""
        if self._shared_store.backend_name == "none_ephemeral_local":
            return False
        shared_raw = self._shared_store.read_snapshot()
        if not isinstance(shared_raw, dict):
            return False
        shared_rev = int(shared_raw.get("revision") or 0)
        synced = False
        with self._lock:
            if shared_rev > self._revision:
                synced = self._apply_serialized_payload_locked(shared_raw)
        if synced and on_change is not None:
            on_change()
        return synced

    def _latest_metrics_indicator_date_locked(self) -> date:
        dates = [f.checked_on for f in self._funds]
        for f in self._funds:
            for d in (f.fee_date, f.drawdown_date, f.return_date, f.rating_date):
                if d is not None:
                    dates.append(d)
        return max(dates)

    def _latest_quote_indicator_date_locked(self) -> date | None:
        dates = [f.live_price_day for f in self._funds if f.live_price_day is not None]
        return max(dates) if dates else None

    def _latest_indicator_date_locked(self) -> date:
        dates = [self._latest_metrics_indicator_date_locked()]
        q_day = self._latest_quote_indicator_date_locked()
        if q_day is not None:
            dates.append(q_day)
        return max(dates)

    def funds(self) -> tuple[Fund, ...]:
        self.sync_if_stale()
        with self._lock:
            return self._funds

    def watch(self, ids: list[str]) -> None:
        now = time.monotonic()
        with self._lock:
            self._watched = {key: when for key, when in self._watched.items() if now - when < 7200}
            for key in ids:
                if key in self._known_ids:
                    self._watched.pop(key, None)
                    self._watched[key] = now
            self._watched = dict(list(self._watched.items())[-12:])

    def view(self) -> tuple[tuple[Fund, ...], dict[str, dict], dict[str, dict], int]:
        # Published overlays are replaced atomically as a unit and synchronized across instances.
        self.sync_if_stale()
        with self._lock:
            return self._funds, self._finmayak, self._moex, self._revision

    @property
    def revision(self) -> int:
        self.sync_if_stale()
        with self._lock:
            return self._revision

    def snapshot_date_iso(self) -> str:
        with self._lock:
            return max(f.checked_on for f in self._funds).isoformat()

    def status(self, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        self.sync_if_stale()
        loaded = cfg or guardrails.load_agent_config()
        mon = loaded.get("monitoring") or {}
        with self._lock:
            total = len(self._funds)
            bpif = sum(1 for f in self._funds if f.kind == "БПИФ")
            opif = sum(1 for f in self._funds if f.kind == "ОПИФ")
            latest = max(f.checked_on for f in self._funds)
            metrics_day = self._latest_metrics_indicator_date_locked()
            quote_day = self._latest_quote_indicator_date_locked()
            ind_date = max(d for d in (metrics_day, quote_day) if d is not None).strftime("%d.%m.%Y")
            fallback_active = self._live_moex_updated == 0 and self._live_finmayak_updated == 0
            fb_reason = self._fallback_reason or (
                "initial_baseline_no_sync_yet" if fallback_active and not self._last_attempt_utc else ""
            )
            missing_cfg: list[str] = []
            if not self._shared_store.cloud_ready:
                missing_cfg.append("KV_REST_API_URL / KV_REST_API_TOKEN (или UPSTASH_REDIS_REST_URL / UPSTASH_REDIS_REST_TOKEN)")
            if not (os.getenv("MONITORING_CRON_SECRET") or os.getenv("CRON_SECRET") or "").strip():
                missing_cfg.append("CRON_SECRET / MONITORING_CRON_SECRET")
            vercel_cfg = guardrails.ROOT_DIR / "vercel.json"
            cron_configured = False
            try:
                if vercel_cfg.is_file():
                    cron_configured = bool(json.loads(vercel_cfg.read_text(encoding="utf-8")).get("crons"))
            except (OSError, ValueError):
                cron_configured = False
            return {
                "status": "ok",
                "enabled": bool(mon.get("enabled", True)),
                "mode": str(mon.get("mode") or "hybrid"),
                "background_refresh_enabled": bool(mon.get("background_refresh_enabled", False)),
                "refresh_interval_sec": int(mon.get("refresh_interval_sec") or 3600),
                "moex_refresh_interval_sec": int(mon.get("moex_refresh_interval_sec") or 300),
                "revision": self._revision,
                "snapshot_date": latest.strftime("%d.%m.%Y"),
                "indicator_date": ind_date,
                "metrics_indicator_date": metrics_day.strftime("%d.%m.%Y"),
                "quote_indicator_date": quote_day.strftime("%d.%m.%Y") if quote_day is not None else "",
                "fund_count": total,
                "bpif_count": bpif,
                "opif_count": opif,
                "live_moex_updated": self._live_moex_updated,
                "live_finmayak_updated": self._live_finmayak_updated,
                "last_sync_utc": self._last_sync_utc,
                "last_attempt_utc": self._last_attempt_utc,
                "last_success_utc": self._last_success_utc,
                "last_moex_sync_utc": self._last_moex_sync_utc,
                "last_finmayak_sync_utc": self._last_finmayak_sync_utc,
                "fallback_active": fallback_active,
                "fallback_reason": fb_reason,
                "degraded": any(item["status"] in {"error", "partial", "no_matches"} for item in self._source_status.values()) or bool(self._last_write_error),
                "consecutive_failures": self._consecutive_failures,
                "last_write_error": self._last_write_error,
                "shared_storage_configured": self._shared_store.cloud_ready,
                "shared_storage_backend": self._shared_store.backend_name,
                "scheduler_configured": cron_configured,
                "double_run_guard": "shared_lease_cas" if self._shared_store.backend_name != "none_ephemeral_local" else "process_and_file_lease",
                "missing_cloud_config": missing_cfg,
                "chart_fund_count": sum(bool(item.get("price_history") or item.get("monthly")) for item in self._finmayak.values()),
                "source_status": json.loads(json.dumps(self._source_status, ensure_ascii=False)),
            }

    def refresh(self, **kwargs: Any) -> dict[str, Any]:
        if not self._refresh_lock.acquire(blocking=False):
            return {**self.status(kwargs.get("cfg")), "refreshed": False, "rate_limited": True, "double_run_blocked": True}
        try:
            return self._refresh(**kwargs)
        finally:
            self._refresh_lock.release()

    def _acquire_local_lease(self, cpath: Path, owner: str, ttl_sec: int = 120) -> bool:
        if os.getenv("VERCEL") or self._shared_store.backend_name != "none_ephemeral_local":
            return True
        lease_path = cpath.with_suffix(".refresh.lease")
        now_ep = time.time()
        try:
            lease_path.parent.mkdir(parents=True, exist_ok=True)
            if lease_path.is_file():
                try:
                    cur = json.loads(lease_path.read_text(encoding="utf-8"))
                    if isinstance(cur, dict) and float(cur.get("expires_at") or 0) > now_ep and cur.get("owner") != owner:
                        return False
                except (OSError, ValueError, TypeError):
                    pass
            pending = lease_path.with_name(f"{lease_path.name}.{os.getpid()}.tmp")
            pending.write_text(json.dumps({"owner": owner, "expires_at": now_ep + ttl_sec}), encoding="utf-8")
            pending.replace(lease_path)
            return True
        except OSError:
            return True

    def _release_local_lease(self, cpath: Path, owner: str) -> None:
        if os.getenv("VERCEL") or self._shared_store.backend_name != "none_ephemeral_local":
            return
        lease_path = cpath.with_suffix(".refresh.lease")
        try:
            if lease_path.is_file():
                cur = json.loads(lease_path.read_text(encoding="utf-8"))
                if isinstance(cur, dict) and cur.get("owner") == owner:
                    lease_path.unlink(missing_ok=True)
        except (OSError, ValueError, TypeError):
            pass

    def _refresh(
        self,
        *,
        mode: str = "hybrid",
        force: bool = False,
        include_compare_batches: bool | None = None,
        on_change: Callable[[], None] | None = None,
        opener: Callable[..., Any] | None = None,
        cfg: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.sync_if_stale(on_change=on_change)
        loaded = cfg or guardrails.load_agent_config()
        mon = loaded.get("monitoring") or {}
        base_cooldown = int(mon.get("manual_refresh_cooldown_sec") or 30)
        backoff_cooldown = min(300, base_cooldown * (2 ** min(self._consecutive_failures, 4))) if self._consecutive_failures else base_cooldown
        now = time.monotonic()
        with self._lock:
            last_attempt_dt = _parse_utc_iso(self._last_attempt_utc) if self._shared_store.backend_name != "none_ephemeral_local" else None
            dist_recent = bool(
                last_attempt_dt is not None
                and (datetime.now(timezone.utc) - last_attempt_dt).total_seconds() < backoff_cooldown
            )
            if not force and (
                (self._last_manual_refresh_mono and (now - self._last_manual_refresh_mono) < backoff_cooldown)
                or dist_recent
            ):
                res = self.status(loaded)
                res["rate_limited"] = True
                res["refreshed"] = False
                return res
            self._last_manual_refresh_mono = now
            base = self._baseline_funds
            watched = tuple(fid for fid, when in self._watched.items() if now - when < 7200)
            start_rev = self._revision
            cpath = self._cache_path(loaded)

        lease_owner = f"{os.getpid()}:{uuid.uuid4().hex[:10]}"
        if self._shared_store.backend_name != "none_ephemeral_local":
            try:
                acquired = self._shared_store.acquire_refresh_lease(lease_owner, ttl_sec=120)
            except (HTTPError, URLError, OSError, ValueError, TimeoutError) as exc:
                with self._lock:
                    self._consecutive_failures += 1
                    self._last_write_error = f"shared_lease:{type(exc).__name__}"
                    self._fallback_reason = self._last_write_error
                out = self.status(loaded)
                out.update(refreshed=False, cas_conflict=False, rate_limited=False, write_failed=True)
                return out
            if not acquired:
                out = self.status(loaded)
                out.update(refreshed=False, cas_conflict=False, rate_limited=True, double_run_blocked=True)
                return out
        elif not self._acquire_local_lease(cpath, lease_owner, ttl_sec=120):
            out = self.status(loaded)
            out.update(refreshed=False, cas_conflict=False, rate_limited=True, double_run_blocked=True)
            return out

        want_fm = mode in {"hybrid", "finmayak"}
        want_mx = mode in {"hybrid", "moex"}
        batches = bool(mon.get("include_finmayak_compare_batches", True)) if include_compare_batches is None else bool(include_compare_batches)

        fm_updates: dict[str, dict[str, Any]] = {}
        mx_updates: dict[str, dict[str, Any]] = {}
        fm_meta: dict[str, Any] = {"source": "finmayak", "status": "skipped", "updated_funds": 0, "errors": []}
        mx_meta: dict[str, Any] = {"source": "moex_iss", "status": "skipped", "updated_funds": 0, "errors": []}

        try:
            if want_fm:
                fm_updates, fm_meta = fetch_finmayak_updates(
                    base,
                    finmayak_origin=str(mon.get("finmayak_origin") or "https://finmayak.com"),
                    include_compare_batches=batches,
                    watched_ids=watched,
                    opener=opener,
                )
            if want_mx:
                mx_updates, mx_meta = fetch_moex_iss_updates(
                    base,
                    moex_origin=str(mon.get("moex_iss_origin") or "https://iss.moex.com"),
                    boards=tuple(mon.get("moex_boards") or ("TQTF", "TQIF")),
                    opener=opener,
                )

            attempt_utc = _utc_now_iso()
            changed = False
            cas_conflict = False
            write_failed = False
            fm_ok = want_fm and fm_meta.get("status") in {"ok", "partial"}
            mx_ok = want_mx and (bool(mx_updates) or mx_meta.get("status") == "ok")
            any_error = any(m.get("status") == "error" for m in (fm_meta, mx_meta) if m.get("status") != "skipped")

            with self._lock:
                if want_fm:
                    fm_meta["last_attempt_utc"] = attempt_utc
                    fm_meta["last_success_utc"] = attempt_utc if fm_ok else self._source_status["finmayak"].get("last_success_utc", "")
                    fm_meta["no_new_data"] = False
                if want_mx:
                    mx_meta["last_attempt_utc"] = attempt_utc
                    mx_meta["last_success_utc"] = attempt_utc if (want_mx and not mx_meta.get("errors")) else self._source_status["moex_iss"].get("last_success_utc", "")
                    mx_meta["no_new_data"] = False

                self._last_attempt_utc = attempt_utc

                if fm_updates or mx_updates:
                    latest_fm = _merge_finmayak(self._finmayak, fm_updates, self._known_ids)
                    latest_mx = _merge_quotes(self._moex, mx_updates)
                    changed = latest_fm != self._finmayak or latest_mx != self._moex
                    merged, counts = apply_hybrid_updates(base, latest_fm, latest_mx)
                    candidate_rev = max(self._revision, start_rev) + (1 if changed else 0)

                    if changed and self._shared_store.backend_name != "none_ephemeral_local":
                        payload = self._serialize_updates(latest_fm, latest_mx, revision=candidate_rev)
                        try:
                            ok_pub, winner = self._shared_store.publish_if_newer(payload, expected_prev_rev=start_rev)
                            if not ok_pub and isinstance(winner, dict):
                                cas_conflict = True
                                self._apply_serialized_payload_locked(winner)
                            elif not ok_pub:
                                write_failed = True
                        except (HTTPError, URLError, OSError, ValueError, TimeoutError) as exc:
                            write_failed = True
                            self._last_write_error = f"shared_write:{type(exc).__name__}"
                            _LOGGER.warning("shared_store_publish_failed error_type=%s", type(exc).__name__)

                    if write_failed:
                        self._consecutive_failures += 1
                        self._fallback_reason = self._last_write_error or "shared_write_failed"
                    elif not cas_conflict:
                        self._funds = merged
                        self._finmayak, self._moex = latest_fm, latest_mx
                        self._live_finmayak_updated = counts["finmayak"]
                        self._live_moex_updated = counts["moex_iss"]
                        self._revision = candidate_rev
                        self._last_write_error = ""
                        if fm_ok or mx_ok or not any_error:
                            self._last_sync_utc = attempt_utc
                            self._last_success_utc = attempt_utc
                        if want_mx and mx_updates:
                            self._last_moex_sync_utc = attempt_utc
                        if fm_ok:
                            self._last_finmayak_sync_utc = attempt_utc
                        if not any_error:
                            self._consecutive_failures = 0
                            self._fallback_reason = ""
                        else:
                            self._fallback_reason = "partial_source_errors"
                        if not changed:
                            if want_fm and fm_ok:
                                fm_meta["no_new_data"] = True
                            if want_mx and not mx_meta.get("errors"):
                                mx_meta["no_new_data"] = True
                        pending = cpath.with_name(f"{cpath.name}.{os.getpid()}.tmp")
                        try:
                            cpath.parent.mkdir(parents=True, exist_ok=True)
                            pending.write_text(
                                json.dumps(self._serialize_updates(latest_fm, latest_mx, revision=self._revision), ensure_ascii=False),
                                encoding="utf-8",
                            )
                            pending.replace(cpath)
                        except OSError as exc:
                            self._last_write_error = f"cache_write:{type(exc).__name__}"
                            _LOGGER.warning("live_overlay_write_failed error_type=%s", type(exc).__name__)
                        finally:
                            try:
                                pending.unlink(missing_ok=True)
                            except OSError:
                                pass
                elif any_error:
                    self._consecutive_failures += 1
                    failed_srcs = [s["source"] for s in (fm_meta, mx_meta) if s.get("status") == "error"]
                    self._fallback_reason = "source_error:" + ",".join(failed_srcs)
                else:
                    # Valid check returned no matching updates and no errors
                    self._consecutive_failures = 0
                    self._last_write_error = ""
                    self._last_sync_utc = attempt_utc
                    self._last_success_utc = attempt_utc
                    if want_fm:
                        fm_meta["no_new_data"] = True
                    if want_mx:
                        mx_meta["no_new_data"] = True

                metrics_ind_str = self._latest_metrics_indicator_date_locked().strftime("%d.%m.%Y")
                quote_day = self._latest_quote_indicator_date_locked()
                quote_ind_str = quote_day.strftime("%d.%m.%Y") if quote_day is not None else ""
                if want_fm:
                    fm_meta["indicator_date"] = metrics_ind_str
                if want_mx:
                    mx_meta["indicator_date"] = quote_ind_str
                self._source_status = {
                    **self._source_status,
                    **({"finmayak": fm_meta} if want_fm else {}),
                    **({"moex_iss": mx_meta} if want_mx else {}),
                }
        finally:
            if self._shared_store.backend_name != "none_ephemeral_local":
                self._shared_store.release_refresh_lease(lease_owner)
            else:
                self._release_local_lease(cpath, lease_owner)

        if (changed or cas_conflict) and not write_failed and on_change is not None:
            on_change()
        out = self.status(loaded)
        out["refreshed"] = bool(changed and not cas_conflict and not write_failed)
        out["cas_conflict"] = cas_conflict
        out["write_failed"] = write_failed
        out["rate_limited"] = False
        return out


CATALOG_STORE = LiveCatalogStore()


def main() -> None:
    parser = argparse.ArgumentParser(description="Hybrid MOEX ISS + FinMayak monitor")
    parser.add_argument("--mode", default="hybrid", choices=("hybrid", "moex", "finmayak"))
    parser.add_argument("--once", action="store_true", help="Run a single monitoring sync and exit")
    parser.add_argument("--interval", type=int, default=0, help="Poll repeatedly every N seconds")
    parser.add_argument("--no-compare-batches", action="store_true", help="Skip per-batch /compare requests on FinMayak")
    args = parser.parse_args()

    if args.once or args.interval <= 0:
        res = CATALOG_STORE.refresh(
            mode=args.mode,
            force=True,
            include_compare_batches=not args.no_compare_batches,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    while True:
        res = CATALOG_STORE.refresh(
            mode=args.mode,
            force=True,
            include_compare_batches=not args.no_compare_batches,
        )
        print(json.dumps(res, ensure_ascii=False))
        time.sleep(max(60, args.interval))


if __name__ == "__main__":
    main()
