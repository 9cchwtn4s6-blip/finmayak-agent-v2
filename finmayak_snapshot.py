"""Serve the captured public frontend and its local Inertia page data."""

import gzip
import json
import math
from collections import Counter
from datetime import date
from functools import lru_cache
from html import escape
from pathlib import Path
from urllib.parse import urlencode

from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response


SNAPSHOT = Path(__file__).resolve().parent / "static" / "finmayak"
FUND_TYPES = {"open": "Открытый", "exchange": "Биржевой"}
SCOPES = ("main", "young", "unrated")
DEFAULT_COLS = ("return_1y", "return_2y", "actual_ter_pct", "nav")
CSP = (
    "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; media-src 'self' blob:; connect-src 'self'; frame-src 'self'; "
    "base-uri 'none'; form-action 'self'; object-src 'none'; frame-ancestors 'none'"
)


@lru_cache(maxsize=1)
def snapshot():
    with gzip.open(SNAPSHOT / "snapshot.json.gz", "rt", encoding="utf-8") as file:
        return json.load(file)


@lru_cache(maxsize=1)
def replica_entry():
    """Keep the original page resolver and register one local contest component."""
    data = snapshot()
    original = (SNAPSHOT / "assets" / Path(data["entry"]).name).read_text(encoding="utf-8")
    resolver = "resolve:e=>ma(`./pages/${e}.tsx`,Object.assign("
    if original.count(resolver) != 1:
        raise ValueError("The captured FinMayak page resolver has changed.")
    extension = 'resolve:e=>e===\x60contest/goal\x60?import("/static/finmayak-guide.js?v=20261213-telegram"):ma(`./pages/${e}.tsx`,Object.assign('
    return original.replace(resolver, extension, 1)


async def local_app_entry(request):
    return Response(replica_entry(), media_type="application/javascript",
                    headers={"Cache-Control": "no-store"})


def page_url(request):
    return request.url.path + (f"?{request.url.query}" if request.url.query else "")


def as_int(value, default):
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


def fund_group(row, reverse_segments):
    segment = row.get("rating_group")
    if segment in reverse_segments:
        return reverse_segments[segment]
    if segment in {"Фонд акций", "Фонд облигаций", "Товарный фонд"}:
        return {"Фонд акций": "eq", "Фонд облигаций": "bd", "Товарный фонд": "cm"}[segment]
    return {
        "equity": "eq", "bond": "bd", "money": "mm", "mixed": "mx", "commodity": "cm",
        "precious_metals": "cm", "eq": "eq", "bd": "bd", "mm": "mm", "mx": "mx", "cm": "cm",
    }.get(row.get("glyph_group"), "cm" if segment and "металл" in segment.lower() else "")


def normalize_query(query):
    return " ".join(query.casefold().replace("ё", "е").split())


def enrich_row(row, detail, columns):
    if not detail:
        return row
    result = dict(row)
    fund = detail["fund"]
    for point in fund.get("returns") or ():
        key = "return_" + point["period"]
        if key in columns and result.get(key) is None:
            result[key] = point.get("return_fraction")
    if columns.intersection({"volatility", "max_drawdown", "sharpe"}):
        window = ((detail.get("analytics") or {}).get("windows") or {}).get("36") or {}
        result.update({key: window.get(key) for key in ("volatility", "max_drawdown", "sharpe")})
    if "data_since" in columns:
        result["data_since"] = detail.get("historySince")
    if "group_benchmark" in columns:
        result["group_benchmark"] = fund.get("benchmark")
    if columns.intersection({"flow_1m", "flow_12m"}):
        flows = [point["flow"] for point in (detail.get("flows") or []) if point.get("flow") is not None]
        result.update(flow_1m=flows[-1] if flows else None,
                      flow_12m=sum(flows[-12:]) if len(flows) >= 12 else None)
    return result


def _day_text(value):
    return value.isoformat() if value else None


def _with_live_row(row, fund, facts):
    if not facts:
        return row
    result = dict(row)
    if fund.fee is not None:
        result["actual_ter_pct"] = float(fund.fee)
    result.update(stars_overall=fund.stars, rating_as_of=_day_text(fund.rating_date))
    for period, (value, day) in fund.period_return_map().items():
        result[f"return_{period}"] = float(value / 100)
        if period == "1y":
            result["returns_as_of"] = day.isoformat()
    if fund.drawdown is not None and fund.drawdown_months == 36:
        result["max_drawdown"] = float(fund.drawdown / 100)
    if facts.get("sparkline") and (_day_text(facts.get("sparkline_date")) or "") >= (row.get("returns_as_of") or ""):
        result["sparkline"] = facts["sparkline"]
    if facts.get("nav_date") and facts["nav_date"].isoformat() >= (row.get("nav_as_of") or ""):
        result.update(nav=float(facts["nav"]), nav_as_of=facts["nav_date"].isoformat())
    return result


def _with_live_detail(props, fund, facts, quote):
    result = dict(props)
    original = props["fund"]
    live = dict(original)
    result["fund"] = live
    live.update(
        actual_ter_pct=float(fund.fee) if fund.fee is not None else None,
        actual_ter_through=_day_text(fund.fee_date),
        min_investment_rub=float(fund.min_amount) if fund.min_amount_verified and fund.min_amount is not None else original.get("min_investment_rub"),
    )
    returns = {item["period"]: item for item in original.get("returns") or []}
    for period, (value, day) in fund.period_return_map().items():
        as_of = day.isoformat()
        old = returns.get(period, {})
        if as_of != old.get("as_of_date") or float(value / 100) != old.get("return_fraction"):
            returns[period] = {
                "id": old.get("id", period), "fund_id": original["id"], "period": period,
                "as_of_date": as_of, "return_fraction": float(value / 100),
                "price_source": None, "start_price": None, "end_price": None, "start_date": None,
            }
    live["returns"] = list(returns.values())
    analytics = props.get("analytics")
    if fund.drawdown is not None and fund.drawdown_date and facts.get("drawdown_date") == fund.drawdown_date:
        analytics_date = fund.drawdown_date.isoformat()
        old_analytics = analytics or {}
        windows = dict(old_analytics.get("windows") or {}) if old_analytics.get("as_of") == analytics_date else {}
        windows.update(facts.get("analytics_windows") or {})
        key = str(fund.drawdown_months)
        empty_window = dict.fromkeys((
            "volatility", "sharpe", "alpha", "benchmark_months", "beta", "ear", "r_squared", "tev",
        ))
        windows[key] = {**empty_window, **(windows.get(key) or {}), "max_drawdown": float(fund.drawdown / 100)}
        result["analytics"] = {**old_analytics, "windows": windows, "as_of": analytics_date}
    rating_key = "latestYoungRating" if fund.rating_kind == "young" else "latestRating"
    if facts.get("rating_date") == fund.rating_date and fund.rating_date and fund.stars is not None:
        old_rating = props.get(rating_key) or {}
        if old_rating.get("as_of_date") == fund.rating_date.isoformat():
            new_rating = {**old_rating, "stars_overall": fund.stars}
        else:
            new_rating = {
                "as_of_date": fund.rating_date.isoformat(), "stars_overall": fund.stars,
                "rating_group": original.get("rating_group"), "window_gaps": {},
                "price_source": None,
                **{f"stars_{window}m": None for window in (12, 24, 36, 48)},
                **{f"mrar_{window}m": None for window in (12, 24, 36, 48)},
            }
        result[rating_key] = new_rating
    if facts.get("detail_monthly"):
        months = {p["month"]: p for p in (props.get("monthlySeries") or [])}
        for p in facts["detail_monthly"]:
            months[p["month"]] = {
                "month": p["month"], "fund": p["fund"], "risk_free": p["riskFree"],
                "benchmark": p["benchmark"], "peer": p["peer"],
            }
        result["monthlySeries"] = [months[m] for m in sorted(months)[-36:]]

    nav = props.get("latestNav") or {}
    if facts.get("nav_unit_date") and facts["nav_unit_date"].isoformat() >= (nav.get("as_of_date") or ""):
        as_of = facts["nav_unit_date"].isoformat()
        result["latestNav"] = {
            "unit_price": float(facts["nav_unit_price"]), "as_of_date": as_of, "source": "public_data",
            "nav": float(facts["nav"]) if facts.get("nav_date") == facts["nav_unit_date"] else (
                nav.get("nav") if nav.get("as_of_date") == as_of else None
            ),
        }
    old_history = props.get("priceHistory") or []
    daily = {p["as_of_date"]: p for p in old_history + facts.get("price_history", [])}
    if fund.kind == "БПИФ":
        for point in quote.get("history", []):
            existing = daily.get(point["as_of_date"])
            if not existing or existing.get("source") == "moex":
                daily[point["as_of_date"]] = point
    result["priceHistory"] = [daily[day] for day in sorted(daily, reverse=True)[:30]]
    result["priceHistoryPointCount"] = len(result["priceHistory"])
    result["priceHistorySinglePointOnly"] = len(result["priceHistory"]) == 1
    if fund.kind == "БПИФ" and fund.live_price_rub is not None:
        moex_hist = [daily[day] for day in sorted(daily) if daily[day].get("source") == "moex"][-30:]
        result["monitoringQuote"] = {
            "price": float(fund.live_price_rub), "as_of": fund.live_price_at, "kind": fund.live_price_kind,
            "history": moex_hist,
            "point_count": len(moex_hist),
            "single_point_only": len(moex_hist) == 1,
        }
    return result


def catalog_props(base, request, live=None):
    data = snapshot()
    query = request.query_params
    filters = {name: query.get(name, default) for name, default in {
        "group": "all", "segment": "", "size": "", "age": "", "type": "", "uk": "", "q": "",
    }.items()}
    filters["stars"] = max(0, min(5, as_int(query.get("stars"), 0)))
    reverse_segments = {name: group for group, names in base["segmentsByGroup"].items() for name in names}
    scopes = [scope for scope in dict.fromkeys(query.get("scope", ",".join(SCOPES)).split(",")) if scope in SCOPES]
    scopes = scopes or list(SCOPES)
    columns = {entry["key"] for entry in base["colsCatalog"]}
    selected_columns = [column for column in dict.fromkeys(query.get("cols", ",".join(DEFAULT_COLS)).split(","))
                        if column in columns]
    sort = query.get("sort", "return_1y")
    if sort not in columns | {"full_name", "name", "stars", "stars_overall", "rating"}:
        sort = "return_1y"
    sort_key = {"name": "full_name", "rating": "stars_overall", "stars": "stars_overall"}.get(sort, sort)
    direction = "asc" if query.get("direction") == "asc" else "desc"
    bands = query.get("bands") == "1"
    text = normalize_query(filters["q"])
    size_ranges = {"small": (0, 2e9), "mid": (2e9, 10e9), "large": (10e9, math.inf)}
    age_ranges = {"lt3": (0, 3), "3to10": (3, 10), "gt10": (10, math.inf)}
    now = date.fromisoformat(data["date"])
    segment_totals = Counter()
    segment_rated = Counter()
    company_counts = Counter()
    scope_counts = Counter()
    rows = []
    for row in data["rows"]:
        fid = str(row["id"])
        if live and fid in live["funds"]:
            row = _with_live_row(row, live["funds"][fid], live["finmayak"].get(fid))
        group = fund_group(row, reverse_segments)
        detail = data["routes"].get(f'/funds/{row["id"]}', {}).get("props")
        matching_scopes = {row["rating_division"]} if row.get("rating_division") else set()
        if row.get("stars_overall") is None:
            matching_scopes.add("unrated")
        if text and not all(token in normalize_query(" ".join(str(row.get(key) or "") for key in
                                    ("full_name", "ticker", "isin", "management_company"))) for token in text.split()):
            continue
        if filters["stars"] and (row.get("stars_overall") or 0) < filters["stars"]:
            continue
        if filters["type"] in FUND_TYPES and row.get("fund_type") != FUND_TYPES[filters["type"]]:
            continue
        if filters["uk"] and str(row.get("management_company_id")) != filters["uk"]:
            continue
        if filters["size"] in size_ranges:
            lower, upper = size_ranges[filters["size"]]
            if row.get("nav") is None or not lower <= row["nav"] < upper:
                continue
        if filters["age"] in age_ranges:
            lower, upper = age_ranges[filters["age"]]
            start = (detail or {}).get("historySince")
            if not start or not lower <= (now - date.fromisoformat(start[:10])).days / 365.25 < upper:
                continue
        segment = row.get("rating_group")
        visible = bool(matching_scopes.intersection(scopes))
        if segment and visible:
            segment_totals[segment] += 1
            if row.get("stars_overall"):
                segment_rated[segment] += 1
        if filters["group"] not in ("all", group) or (filters["segment"] and segment != filters["segment"]):
            continue
        scope_counts.update(matching_scopes)
        if visible:
            company_counts[str(row.get("management_company_id"))] += 1
            enriched = enrich_row(row, detail, {*selected_columns, sort_key})
            if live and fid in live["funds"]:
                enriched = _with_live_row(enriched, live["funds"][fid], live["finmayak"].get(fid))
            rows.append(enriched)

    captured_order = data.get("catalog_orders", {}).get(sort + ":" + direction)
    if captured_order and not (live and live["finmayak"]):
        rows_by_id = {row["id"]: row for row in rows}
        rows = [rows_by_id[fund_id] for fund_id in captured_order if fund_id in rows_by_id]
    elif (live and live["finmayak"]) or sort_key != "return_1y" or direction != "desc":
        def sort_value(row):
            value = row[sort_key]
            return normalize_query(value) if isinstance(value, str) else value
        by_name = sorted(rows, key=lambda row: row["full_name"])
        present = [row for row in by_name if row.get(sort_key) is not None]
        rows = sorted(present, key=sort_value, reverse=direction == "desc") + [
            row for row in by_name if row.get(sort_key) is None
        ]
    if bands:
        rows.sort(key=lambda row: row.get("stars_overall") or 0, reverse=True)
    page_size = base["funds"]["per_page"]
    last_page = max(1, math.ceil(len(rows) / page_size))
    page = max(1, min(last_page, as_int(query.get("page"), 1)))
    offset = (page - 1) * page_size
    page_rows = rows[offset:offset + page_size]

    def link(n):
        params = dict(query)
        params.update(sort=sort, direction=direction, group=filters["group"], bands=int(bands),
                      cols=",".join(selected_columns), scope=",".join(scopes), page=n)
        return "/funds?" + urlencode(params)

    prev = link(page - 1) if page > 1 else None
    next_page = link(page + 1) if page < last_page else None
    links = [{"url": prev, "label": "&laquo; Назад", "active": False}]
    links += [{"url": link(n), "label": str(n), "active": n == page} for n in range(1, last_page + 1)]
    links += [{"url": next_page, "label": "Вперёд &raquo;", "active": False}]
    paginator = dict(base["funds"], data=page_rows, current_page=page, last_page=last_page,
                     first_page_url=link(1), last_page_url=link(last_page), next_page_url=next_page,
                     prev_page_url=prev, total=len(rows), links=links)
    paginator.update({"from": offset + 1 if page_rows else None,
                      "to": offset + len(page_rows) if page_rows else None})
    visible_groups = {key: {"rated": segment_rated[key], "total": total} for key, total in segment_totals.items()}
    companies = [
        dict(company, count=company_counts[str(company["id"])]) for company in base["companies"]
        if company_counts[str(company["id"])]
    ]
    bands_counts = Counter(row.get("stars_overall") for row in rows) if bands else None
    return dict(base, funds=paginator, filters=filters, sort=sort, direction=direction, bands=bands,
                cols=selected_columns, scopes=scopes, visibleTotal=sum(segment_totals.values()),
                visibleGroupCounts=visible_groups, companies=companies,
                segments=base["segmentsByGroup"].get(filters["group"], []),
                scopeCounts={scope: scope_counts[scope] for scope in SCOPES},
                starsBandCounts={str(star): bands_counts[star] for star in range(1, 6)} if bands else None,
                outOfRatingCount=bands_counts[None] if bands else None)


def compare_fund(row, detail):
    fund = detail.get("fund") or {}
    nav = detail.get("latestNav") or {}
    fees = {"limitPct": row.get("limit_fee_pct"), "actualTerPct": row.get("actual_ter_pct"),
            "surchargeText": fund.get("surcharge_text"), "discountText": fund.get("discount_text")}
    company = {"id": str(row["management_company_id"]), "name": row["management_company"]}
    stars = row.get("stars_overall")
    rating = {"stars": stars, "preliminary": row.get("rating_division") == "young"} if stars is not None else None
    returns = {period: row[f"return_{period}"] for period in ("1y", "2y", "3y", "4y")
               if row.get(f"return_{period}") is not None}
    dates = {key: row.get("returns_as_of") for key in returns}
    for point in fund.get("returns") or ():
        returns[point["period"]] = point.get("return_fraction")
        dates[point["period"]] = point.get("as_of_date")
    windows = (detail.get("analytics") or {}).get("windows") or {}
    analytics = next(({"window": period + "m", "volatility": windows[period].get("volatility"),
                       "maxDrawdown": windows[period].get("max_drawdown"), "sharpe": windows[period].get("sharpe")}
                      for period in ("36", "24", "48") if windows.get(period)), None)
    monthly = [{"month": point["month"], "fund": point.get("fund"), "riskFree": point.get("risk_free")}
               for point in detail.get("monthlySeries") or () if point.get("fund") is not None]
    weights = Counter()
    for item in (detail.get("holdings") or {}).get("rows") or ():
        if item.get("weight_pct") is not None:
            weights[item.get("display_name") or item.get("asset_name")] += item["weight_pct"]
    composition = [{"label": label, "weight": weight} for label, weight in weights.most_common() if label]
    return {"id": str(row["id"]), "name": row["full_name"], "company": company, "rating": rating,
            "ratingGroup": row.get("rating_group"), "noRatingReason": row.get("rating_reason"),
            "returns": returns, "returnsAsOf": row.get("returns_as_of"), "returnDates": dates,
            "payoutCaveat": detail.get("payoutCaveat") or False, "analytics": analytics,
            "fees": fees, "minInvestmentRub": fund.get("min_investment_rub"),
            "minInvestmentByPrice": False, "nav": {"rub": row.get("nav"), "asOf": nav.get("as_of_date")},
            "composition": composition, "monthly": monthly}


def compare_props(base, raw_ids, live=None):
    data = snapshot()
    rows = {str(row["id"]): row for row in data["rows"]}
    captured_funds = data["compare_examples"]
    ids = [key for key in dict.fromkeys(raw_ids.split(",")) if key in rows or key in captured_funds][:5]
    funds = []
    for key in ids:
        detail = data["routes"].get(f"/funds/{key}", {}).get("props", {})
        captured = captured_funds.get(key) or compare_fund(rows[key], detail)
        facts = live["finmayak"].get(key) if live else None
        if facts and key in live["funds"]:
            fund = live["funds"][key]
            captured = dict(captured)
            periods = fund.period_return_map()
            captured.update(
                returns={period: float(value / 100) for period, (value, _) in periods.items()},
                returnDates={period: day.isoformat() for period, (_, day) in periods.items()},
                returnsAsOf=_day_text(fund.return_date),
                fees={**captured["fees"], "actualTerPct": float(fund.fee) if fund.fee is not None else None},
            )
            if facts.get("monthly"):
                captured["monthly"] = facts["monthly"]
            if facts.get("nav_date") and facts["nav_date"].isoformat() >= (captured["nav"].get("asOf") or ""):
                captured["nav"] = {"rub": float(facts["nav"]), "asOf": facts["nav_date"].isoformat()}
            if fund.drawdown_date and facts.get("drawdown_date") == fund.drawdown_date:
                metrics = (facts.get("analytics_windows") or {}).get(str(fund.drawdown_months), {})
                captured["analytics"] = {"window": f"{fund.drawdown_months}m", "maxDrawdown": float(fund.drawdown / 100),
                                         "volatility": metrics.get("volatility"), "sharpe": metrics.get("sharpe")}
            if fund.rating_date and facts.get("rating_date") == fund.rating_date:
                captured["rating"] = {"stars": fund.stars, "preliminary": fund.rating_kind == "young"}
            if fund.min_amount is not None:
                captured["minInvestmentRub"] = float(fund.min_amount)
                captured["minInvestmentByPrice"] = not fund.min_amount_verified
        funds.append(captured)
    canonical = "https://finmayak.com/compare" + ("?funds=" + ",".join(ids) if ids else "")
    return dict(base, ids=ids, funds=funds, canonicalUrl=canonical)


def snapshot_page(request, live=None):
    """Render the local snapshot with the original layouts."""
    data = snapshot()
    captured = data["routes"].get(request.url.path)
    status_code = 200
    if request.url.path == "/guide":
        source = data["routes"]["/onboarding/guide"]
        common = ("name", "sidebarOpen", "ratingBatchNotice", "demo", "errors", "auth")
        captured = dict(source, component="contest/goal", props={
            **{key: source["props"][key] for key in common}, "canonicalUrl": "/guide",
        })
    if captured is None:
        captured = data.get("error_page")
        status_code = 404
        if captured is None:
            return HTMLResponse("<h1>Страница не найдена</h1>", status_code=404)
    props = captured["props"]
    if request.url.path == "/funds":
        props = catalog_props(props, request, live)
    elif request.url.path == "/compare":
        props = compare_props(props, request.query_params.get("funds", ""), live)
    elif request.url.path.startswith("/funds/") and "fund" in props:
        if live:
            fid = str(props["fund"]["id"])
            if fid in live["funds"] and (fid in live["finmayak"] or fid in live["moex"]):
                props = _with_live_detail(props, live["funds"][fid], live["finmayak"].get(fid, {}), live["moex"].get(fid, {}))
        if "priceHistoryPointCount" not in props:
            ph = props.get("priceHistory") or []
            props = {**props, "priceHistoryPointCount": len(ph), "priceHistorySinglePointOnly": len(ph) == 1}
    elif live and request.url.path == "/" and live["finmayak"]:
        leaders = []
        for preview in props.get("topFunds", []):
            fund = live["funds"].get(str(preview["id"]))
            if fund and fund.annual_return is not None and str(preview["id"]) in live["finmayak"]:
                preview = {**preview, "return_1y": float(fund.annual_return / 100),
                           "return_as_of": _day_text(fund.return_date), "stars_overall": fund.stars}
            leaders.append(preview)
        props = {**props, "topFunds": leaders}
    elif request.url.path == "/market":
        scope = request.query_params.get("scope", ",".join(SCOPES)).split(",")
        scopes = sorted(set(scope).intersection(SCOPES) or set(SCOPES))
        view = "stories" if request.query_params.get("view") == "stories" else "stats"
        scope_key = ",".join(scopes)
        props = data.get("market_views", {}).get(view + ":" + scope_key, props)
        story = request.query_params.get("story")
        if view == "stories" and story in {"growth", "fees"}:
            props = data.get("market_stories", {}).get(story + ":" + scope_key) or dict(props, story=story)
    if live:
        props = {**props, "monitoringRevision": live["revision"]}
    page = dict(captured, props=props, url=page_url(request))
    static_root = Path(__file__).resolve().parent / "static"
    static_version = max(
        (static_root / name).stat().st_mtime_ns
        for name in ("telegram-miniapp.js", "finmayak-addon.js", "mr-fund.js", "finmayak-contest.js")
    )
    headers = {"Cache-Control": "no-store", "Vary": "X-Inertia", "Content-Security-Policy": CSP,
               "Referrer-Policy": "no-referrer"}
    if request.headers.get("X-Inertia") == "true":
        only = request.headers.get("X-Inertia-Partial-Data")
        if only and request.headers.get("X-Inertia-Partial-Component") == page["component"]:
            page["props"] = {key: props[key] for key in only.split(",") if key in props}
        return JSONResponse(page, status_code=status_code, headers={**headers, "X-Inertia": "true"})

    boot = json.dumps(page, ensure_ascii=False).replace("<", "\\u003c")
    return HTMLResponse(f"""<!doctype html>
<html lang="ru" style="color-scheme:light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta name="finmayak-jsx-runtime" content="{escape('/assets/' + next(item.name for item in (SNAPSHOT / 'assets').glob('jsx-runtime-*.js')))}">
<title>ФинМаяк — конкурсная демонстрационная версия</title>
<link rel="icon" href="/static/replica/logo.svg" type="image/svg+xml">
<link rel="stylesheet" href="{escape(data['css'])}">
<link rel="stylesheet" href="/static/finmayak-addon.css">
<link rel="stylesheet" href="/static/mr-fund.css">
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<script type="module" src="/static/telegram-miniapp.js?v={static_version}"></script>
<script type="module" data-finmayak-entry src="{escape(data['entry'])}"></script>
<script type="module" src="/static/finmayak-addon.js?v={static_version}"></script>
<script type="module" src="/static/mr-fund.js?v={static_version}"></script>
</head>
<body class="font-sans antialiased">
<script data-page="app" type="application/json">{boot}</script>
<div id="app"></div>
</body>
</html>""", status_code=status_code, headers=headers)


async def public_or_local_page(request):
    return snapshot_page(request)


async def local_document(request):
    pdf = SNAPSHOT / "docs" / (request.path_params["name"] + ".pdf")
    if not pdf.is_file():
        return Response(status_code=404)
    return FileResponse(pdf, media_type="application/pdf")
