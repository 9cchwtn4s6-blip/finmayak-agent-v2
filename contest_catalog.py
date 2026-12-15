"""Adapt public FinMayak data to the existing planner and comparison contract."""

from datetime import date
from decimal import Decimal

from catalog import Fund
from finmayak_snapshot import snapshot


RATING_GROUPS = {
    "Фонд облигаций Гособлигации": "bonds",
    "Фонд денежного рынка — RUB": "money",
    "Фонд акций Large-Blend/Growth": "stocks",
    "Фонд акций Large-Value": "stocks-value",
    "Фонд акций Mid": "stocks-mid",
    "Фонд акций Small": "stocks-small",
    "Фонд акций": "stocks-other",
    "Фонд облигаций Смешанные: гос + корп": "bonds-mixed",
    "Фонд облигаций Corporate High Grade Mostly Fixed": "bonds-fixed",
    "Фонд облигаций Corporate High Grade Floating/Mixed": "bonds-floating",
    "Фонд облигаций Corporate Other Credit": "bonds-low",
    "Фонд облигаций — валютные": "bonds-currency",
    "Фонд облигаций": "bonds-other",
    "Фонд денежного рынка — CNY": "money-yuan",
    "Смешанные фонды — консервативные": "mixed-conservative",
    "Смешанные фонды — умеренные": "mixed-moderate",
    "Смешанные фонды — агрессивные": "mixed-aggressive",
    "Товарный фонд": "metals",
}


def _day(value):
    return date.fromisoformat(value[:10]) if value else None


def _decimal(value):
    return Decimal(str(value)) if value is not None else None


_PERIOD_ORDER = ("1m", "3m", "6m", "ytd", "1y", "2y", "3y", "4y", "5y", "all")


def _extract_period_returns(detail, source):
    """Preserve all confirmed return windows from detail card and compare_examples without dropping non-1y periods."""
    collected = {}
    for point in (detail.get("fund") or {}).get("returns") or ():
        period = str(point.get("period") or "").strip()
        val = _decimal(point.get("return_fraction"))
        as_of = _day(point.get("as_of_date"))
        if period and val is not None and as_of is not None:
            collected[period] = (val * 100, as_of)

    ret_map = source.get("returns") or {}
    date_map = source.get("returnDates") or {}
    for period, raw_val in ret_map.items():
        if period in collected:
            continue
        val = _decimal(raw_val)
        as_of = _day(date_map.get(period) or source.get("returnsAsOf"))
        if period and val is not None and as_of is not None:
            collected[str(period)] = (val * 100, as_of)

    ordered = [(p, *collected[p]) for p in _PERIOD_ORDER if p in collected]
    extras = [(p, *collected[p]) for p in sorted(collected) if p not in _PERIOD_ORDER]
    return tuple([*ordered, *extras])


def load_public_catalog():
    data = snapshot()
    checked = _day(data["date"])
    funds = []
    for row in data["rows"]:
        fund_id = str(row["id"])
        detail = data["routes"][f"/funds/{fund_id}"]["props"]
        source = data["compare_examples"][fund_id]
        analytics = source.get("analytics") or {}
        drawdown = _decimal(analytics.get("maxDrawdown"))
        window = analytics.get("window") or ""
        analytics_date = _day((detail.get("analytics") or {}).get("as_of"))
        price_based = source.get("minInvestmentByPrice")
        minimum = _decimal(source.get("minInvestmentRub"))
        minimum_basis = detail["fund"].get("min_investment_source")
        period_returns = _extract_period_returns(detail, source)
        period_map = {p: (v, d) for p, v, d in period_returns}
        annual_1y = period_map.get("1y")
        annual = annual_1y[0] if annual_1y is not None else None
        return_date = annual_1y[1] if annual_1y is not None else None
        card_date = _day((detail.get("latestNav") or {}).get("as_of_date"))
        stars = row.get("stars_overall")
        group = RATING_GROUPS[row["rating_group"]]
        rating_kind = ("young" if row["rating_division"] == "young" else "main") if stars else (
            "not_rated" if group in {"money", "money-yuan", "metals"} else "none"
        )
        funds.append(Fund(
            id=fund_id,
            name=row["full_name"],
            ticker=row["ticker"] or "",
            group=group,
            kind={"Биржевой": "БПИФ", "Открытый": "ОПИФ"}[row["fund_type"]],
            manager=row["management_company"],
            source=f"https://finmayak.com/funds/{fund_id}",
            checked_on=checked,
            card_date=card_date or checked,
            fee=_decimal(source["fees"].get("actualTerPct")),
            fee_date=_day(detail["fund"].get("actual_ter_through")),
            drawdown=drawdown * 100 if drawdown is not None and window and analytics_date else None,
            drawdown_months=int(window.removesuffix("m")) if drawdown is not None and window and analytics_date else None,
            drawdown_date=analytics_date if drawdown is not None and window else None,
            annual_return=annual,
            return_date=return_date,
            stars=stars,
            rating_date=_day(row["rating_as_of"]) if stars else None,
            rating_kind=rating_kind,
            min_amount=minimum,
            min_amount_date=card_date if price_based else checked if minimum_basis else None,
            min_amount_basis="Цена одного пая" if price_based else {
                "uk_site": "Условия, опубликованные управляющей компанией",
                "public_data": "Минимум по данным публичной карточки",
            }.get(minimum_basis, ""),
            min_amount_verified=minimum is not None and not price_based and bool(minimum_basis),
            period_returns=period_returns,
        ))
    return tuple(funds)
