"""Render only facts available in the catalog view pinned for this request."""
import re
from agent import _parse_requested_return_period, _period_human_label, _period_months_estimate
from catalog import day_text, percent

LABELS = {
    "fee": "Фактические расходы за год", "drawdown": "Историческая просадка",
    "return": "Историческая доходность", "minimum": "Минимум для входа",
    "unit-price": "Цена пая", "stars": "Рейтинг", "manager": "Управляющая компания",
    "fund-types": "Тип фонда", "group": "Группа фонда", "fund-nav": "СЧА",
    "payouts": "Выплаты", "source": "Источник и дата проверки",
}
PATTERNS = {
    "fee": "расход|комисси|издерж", "drawdown": "просад|падал|от пика|снижал",
    "return": "доходност|заработал|принес|вырос|прибыл", "minimum": "миним|порог входа|сколько нужно для входа",
    "unit-price": "цен[ауые] па|стоимость па|стоит пай|котиров", "stars": "рейтинг|звезд",
    "manager": r"управляющ|кто управляет|\bук\b", "fund-types": "тип фонд|бпиф|опиф|какого типа",
    "group": "категори|групп", "fund-nav": r"\bсча\b|чисты[ех] актив", "payouts": "выплат|дивиденд",
    "source": "источник|когда провер|откуда данн",
}


def parse_period(text):
    if re.search(r"\d{3,}\s*(?:год|лет|мес)|\b0\s*(?:год|лет|мес)", text):
        return ""
    for number, word in enumerate(("один", "два", "три", "четыре", "пять", "шесть", "семь",
                                   "восемь", "девять", "десять", "одиннадцать", "двенадцать"), 1):
        text = re.sub(rf"\b{word}\s+(?=месяц|год|лет)", f"{number} ", text)
    return _parse_requested_return_period(text)


def label(period):
    return _period_human_label(period)


def dated(value, date):
    return f"{value} ({day_text(date)})" if date else f"{value} (дата не указана)"


def fact(f, metric, period):
    if metric == "return":
        entry = f.get_period_return(period)
        if entry:
            return dated(percent(entry[0], signed=True), entry[1])
    if metric == "drawdown" and f.drawdown is not None:
        if period and (period in {"ytd", "all"} or _period_months_estimate(period) != f.drawdown_months):
            return None
        window = f" за {f.drawdown_months} мес." if f.drawdown_months else " (период не указан)"
        return dated(percent(f.drawdown) + window, f.drawdown_date)
    if metric == "fee" and f.fee is not None:
        return dated(percent(f.fee), f.fee_date)
    if metric == "stars" and f.stars is not None:
        return dated(str(f.stars) + " из 5", f.rating_date)
    if metric == "minimum" and f.min_amount_verified and f.min_amount is not None:
        return dated(f"{f.min_amount:f} ₽".replace(".", ","), f.min_amount_date)
    if metric == "unit-price" and f.live_price_rub is not None and f.live_price_at:
        value = f"{f.live_price_rub:f} ₽".replace(".", ",")
        return f"{value} (наблюдение на {f.live_price_at})"
    if metric == "source":
        return "Карточка ФинМаяка, проверена " + day_text(f.checked_on)
    if metric in {"manager", "fund-types", "group"}:
        from catalog import GROUPS
        return {"manager": f.manager, "fund-types": f.kind, "group": GROUPS.get(f.group)}[metric] or None
    return None


def point(f, metric, period=""):
    """Structured fact with raw Decimal, float value_pct (preserving 0.0), date, months, and used_field."""
    if metric == "return":
        entry = f.get_period_return(period)
        pcode = period or "1y"
        if entry:
            val, dt = entry
            months = _period_months_estimate(period) if period and period not in {"ytd", "all"} else None
            return {
                "value_pct": float(val),
                "decimal": val,
                "date": dt,
                "date_text": day_text(dt) if dt else "",
                "months": months,
                "text": dated(percent(val, signed=True), dt),
                "used_field": f"period:{pcode}",
            }
        return {"value_pct": None, "decimal": None, "date": None, "date_text": "", "months": None, "text": None, "used_field": f"period:{pcode}"}
    if metric == "drawdown" and f.drawdown is not None:
        if period and (period in {"ytd", "all"} or _period_months_estimate(period) != f.drawdown_months):
            return {"value_pct": None, "decimal": None, "date": None, "date_text": "", "months": None, "text": None, "used_field": "drawdown"}
        window = f" за {f.drawdown_months} мес." if f.drawdown_months else " (период не указан)"
        return {
            "value_pct": float(f.drawdown),
            "decimal": f.drawdown,
            "date": f.drawdown_date,
            "date_text": day_text(f.drawdown_date) if f.drawdown_date else "",
            "months": f.drawdown_months,
            "text": dated(percent(f.drawdown) + window, f.drawdown_date),
            "used_field": "drawdown",
        }
    if metric == "fee" and f.fee is not None:
        return {
            "value_pct": float(f.fee),
            "decimal": f.fee,
            "date": f.fee_date,
            "date_text": day_text(f.fee_date) if f.fee_date else "",
            "months": None,
            "text": dated(percent(f.fee), f.fee_date),
            "used_field": "fee",
        }
    return {
        "value_pct": None,
        "decimal": None,
        "date": None,
        "date_text": "",
        "months": None,
        "text": fact(f, metric, period),
        "used_field": metric,
    }


def common_periods(funds):
    return [p for p in funds[0].available_return_periods()
            if p != "all" and all(f.get_period_return(p) for f in funds)]


def period_plan(text, metrics):
    """Attach each explicit time window to its nearest preceding time-series metric."""
    # "за 1, 3 и 5 лет" shares the final unit. Expand only a list introduced by "за".
    def expand(match):
        unit = "месяцев" if match[2].startswith("мес") else "лет"
        return " и ".join("за " + n + " " + unit for n in re.findall(r"\d+", match[1]))
    text = re.sub(r"\bза\s+((?:\d{1,2}\s*(?:,|\bи\b)\s*)+\d{1,2})\s*(лет|год\w*|месяц\w*)\b", expand, text)
    anchors = sorted((m.start(), k) for k in metrics if k in ("return", "drawdown")
                     for m in re.finditer(PATTERNS[k], text))
    windows = {}
    for match in re.finditer(r"\b(?:с начала года|за все время|за всю историю|полгода|квартал|"
                             r"(?:(?:\d+|один|два|три|четыре|пять|шесть|семь|восемь|девять|десять|одиннадцать|двенадцать)\s*)?"
                             r"(?:месяц\w*|год(?:а)?|лет))\b", text):
        if not anchors:
            break
        period = parse_period(match.group())
        if not period:
            continue
        owner = next((k for pos, k in reversed(anchors) if pos < match.start()), anchors[0][1])
        values = windows.setdefault(owner, [])
        if period not in values:
            values.append(period)
    return windows
