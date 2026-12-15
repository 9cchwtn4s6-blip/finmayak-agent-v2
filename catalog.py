import csv
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path


GROUPS = {
    "bonds": "Государственные облигации",
    "money": "Денежный рынок в рублях",
    "stocks": "Крупные компании · рост и смешанный стиль",
    "stocks-value": "Акции крупных компаний · стоимость",
    "stocks-mid": "Компании средней капитализации",
    "stocks-small": "Компании малой капитализации",
    "stocks-other": "Акции · стиль не определён",
    "bonds-mixed": "Госбумаги и облигации компаний",
    "bonds-fixed": "Облигации от АА · фиксированный купон",
    "bonds-floating": "Облигации от АА · плавающий купон",
    "bonds-low": "Облигации компаний ниже АА",
    "bonds-currency": "Облигации в иностранной валюте",
    "bonds-other": "Облигации · стиль не определён",
    "money-yuan": "Денежный рынок в юанях",
    "mixed-conservative": "Смешанные · доля акций менее 35%",
    "mixed-moderate": "Смешанные · от 35 до 60% в акциях",
    "mixed-aggressive": "Смешанные · от 60% в акциях",
    "metals": "Товарные фонды",
}
GROUP_SOURCES = {
    "bonds": "gosudarstvennye-obligacii",
    "money": "denezhnyj-rynok-rubli",
    "stocks": "akcii-krupnye-kompanii-rost",
    "stocks-value": "akcii-krupnye-kompanii-stoimost",
    "stocks-mid": "akcii-srednej-kapitalizacii",
    "stocks-small": "akcii-maloj-kapitalizacii",
    "stocks-other": "akcii",
    "bonds-mixed": "gos-i-korporativnye-obligacii",
    "bonds-fixed": "korporativnye-obligacii-aa-fiksirovannyj-kupon",
    "bonds-floating": "obligacii-s-plavayushchim-kuponom",
    "bonds-low": "korporativnye-obligacii-nizhe-aa",
    "bonds-currency": "valyutnye-obligacii",
    "bonds-other": "obligacii",
    "money-yuan": "denezhnyj-rynok-yuani",
    "mixed-conservative": "smeshannye-konservativnye",
    "mixed-moderate": "smeshannye-umerennye",
    "mixed-aggressive": "smeshannye-agressivnye",
    "metals": "dragmetally",
}
CRITERIA = {
    "drawdown": "Максимальная просадка за 3 года",
    "fee": "Фактические расходы за год",
}
DEMO_PAIR = ("191", "152")
SNAPSHOT = Path(__file__).with_name("funds.csv")


@dataclass(frozen=True)
class Fund:
    id: str
    name: str
    ticker: str
    group: str
    kind: str
    manager: str
    source: str
    checked_on: date
    card_date: date
    fee: Decimal | None
    drawdown: Decimal | None
    drawdown_months: int | None
    drawdown_date: date | None
    annual_return: Decimal | None
    return_date: date | None
    stars: int | None
    rating_date: date | None
    rating_kind: str
    min_amount: Decimal | None = None
    min_amount_date: date | None = None
    min_amount_basis: str = ""
    min_amount_verified: bool = False
    pending_verification: str = ""
    fee_date: date | None = None
    period_returns: tuple[tuple[str, Decimal, date], ...] = ()
    data_origin: str = "snapshot"
    live_fields: tuple[str, ...] = ()
    live_price_rub: Decimal | None = None
    live_price_at: str = ""
    live_price_kind: str = ""
    live_price_day: date | None = None

    @property
    def label(self) -> str:
        return self.ticker or self.name

    def period_return_map(self) -> dict[str, tuple[Decimal, date]]:
        mapping = {period: (val, day) for period, val, day in self.period_returns}
        if "1y" not in mapping and self.annual_return is not None and self.return_date is not None:
            mapping["1y"] = (self.annual_return, self.return_date)
        return mapping

    def available_return_periods(self) -> tuple[str, ...]:
        order = ("1m", "3m", "6m", "ytd", "1y", "2y", "3y", "4y", "5y", "all")
        mapping = self.period_return_map()
        ordered = [p for p in order if p in mapping]
        extras = sorted(p for p in mapping if p not in order)
        return tuple([*ordered, *extras])

    def get_period_return(self, period: str) -> tuple[Decimal, date] | None:
        return self.period_return_map().get(period)


def load_catalog(path: Path = SNAPSHOT) -> tuple[Fund, ...]:
    def read_fund(row: dict[str, str]) -> Fund:
        for field in ("id", "name", "group", "kind", "manager", "source", "checked_on", "card_date"):
            if not row[field].strip():
                raise ValueError(f"Пустое обязательное поле {field}")
        fund_id = row["id"]
        if not re.fullmatch(r"[0-9]+", fund_id) or row["source"] != f"https://finmayak.com/funds/{fund_id}":
            raise ValueError(f"Неверная ссылка для фонда {fund_id}")
        if row["group"] not in GROUPS or row["kind"] not in {"БПИФ", "ОПИФ"}:
            raise ValueError(f"Неизвестная группа или тип фонда {fund_id}")

        fee = parse_percent(row["fee"])
        fee_date = parse_date(row.get("fee_date", ""))
        drawdown = parse_percent(row["drawdown"])
        annual_return = parse_percent(row["annual_return"])
        months = int(row["drawdown_months"]) if row["drawdown_months"] else None
        drawdown_date = parse_date(row["drawdown_date"])
        return_date = parse_date(row["return_date"])
        stars = int(row["stars"]) if row["stars"] else None
        rating_date = parse_date(row["rating_date"])
        rating_kind = row["rating_kind"]
        checked_on = date.fromisoformat(row["checked_on"])
        card_date = date.fromisoformat(row["card_date"])

        min_amount = parse_percent(row.get("min_amount", ""))
        min_amount_date = parse_date(row.get("min_amount_date", ""))
        min_amount_basis = (row.get("min_amount_basis") or "").strip()
        raw_verified = (row.get("min_amount_verified") or "false").strip().casefold()
        if raw_verified not in {"true", "false"}:
            raise ValueError(f"Некорректный флаг min_amount_verified для фонда {fund_id}")
        min_amount_verified = raw_verified == "true"
        pending_verification = (row.get("pending_verification") or "").strip()

        if fee is not None and fee < 0 or drawdown is not None and not 0 <= drawdown <= 100:
            raise ValueError(f"Недопустимые расходы или просадка фонда {fund_id}")
        if min_amount is not None and min_amount <= 0:
            raise ValueError(f"Недопустимая минимальная сумма фонда {fund_id}")
        if (drawdown, months, drawdown_date).count(None) not in {0, 3} or months is not None and months <= 0:
            raise ValueError(f"Неполное окно просадки фонда {fund_id}")
        if (annual_return is None) != (return_date is None):
            raise ValueError(f"Неполные данные доходности фонда {fund_id}")
        if rating_kind not in {"main", "young", "none", "not_rated"}:
            raise ValueError(f"Неизвестный вид рейтинга фонда {fund_id}")
        if stars is not None and (not 1 <= stars <= 5 or rating_date is None):
            raise ValueError(f"Неполные данные рейтинга фонда {fund_id}")
        if (stars is not None) != (rating_kind in {"main", "young"}):
            raise ValueError(f"Несогласованный рейтинг фонда {fund_id}")
        if any(day and day > checked_on for day in (card_date, fee_date, drawdown_date, return_date, rating_date, min_amount_date)):
            raise ValueError(f"Дата показателя позже даты снимка у фонда {fund_id}")

        return Fund(
            fund_id, row["name"], row["ticker"], row["group"], row["kind"], row["manager"], row["source"],
            checked_on, card_date, fee, drawdown, months, drawdown_date, annual_return, return_date,
            stars, rating_date, rating_kind,
            min_amount=min_amount,
            min_amount_date=min_amount_date,
            min_amount_basis=min_amount_basis,
            min_amount_verified=min_amount_verified,
            pending_verification=pending_verification,
            fee_date=fee_date,
            period_returns=(("1y", annual_return, return_date),) if annual_return is not None and return_date is not None else (),
        )

    with path.open(encoding="utf-8-sig", newline="") as file:
        funds = tuple(read_fund(row) for row in csv.DictReader(file))
    if not funds or len({fund.id for fund in funds}) != len(funds):
        raise ValueError("У каждого фонда в снимке должен быть отдельный ID")
    return funds


def parse_percent(value: str) -> Decimal | None:
    if not value:
        return None
    number = Decimal(value)
    if not number.is_finite():
        raise ValueError("Значение показателя должно быть конечным числом")
    return number


def parse_date(value: str) -> date | None:
    return date.fromisoformat(value) if value else None


@dataclass(frozen=True)
class Comparison:
    ranked: tuple[Fund, ...]
    considered: int
    comparable: int
    drawdown_date: date | None


def compare(
    funds: tuple[Fund, ...], group: str, criterion: str, *, demo: bool = False,
) -> Comparison:
    candidates = [fund for fund in funds if fund.group == group and (not demo or fund.id in DEMO_PAIR)]
    reference_date = None
    if criterion == "fee":
        eligible = [fund for fund in candidates if fund.fee is not None and fund.fee >= 0]
        dd_dates = Counter(
            fund.drawdown_date for fund in eligible
            if fund.drawdown is not None and fund.drawdown >= 0 and fund.drawdown_months == 36 and fund.drawdown_date is not None
        )
        if dd_dates:
            reference_date = max(dd_dates, key=lambda day: (dd_dates[day], day))
    elif criterion == "drawdown":
        dates = Counter(
            fund.drawdown_date for fund in candidates
            if fund.drawdown is not None and fund.drawdown >= 0 and fund.drawdown_months == 36 and fund.drawdown_date is not None
        )
        if dates:
            reference_date = max(dates, key=lambda day: (dates[day], day))
        eligible = [
            fund for fund in candidates
            if fund.drawdown is not None and fund.drawdown >= 0 and fund.drawdown_months == 36 and fund.drawdown_date == reference_date
        ]
    else:
        raise ValueError(f"Неизвестный критерий {criterion}")

    def _compare_sort_key(fund: Fund):
        if criterion == "drawdown":
            secondary = fund.fee if fund.fee is not None and fund.fee >= 0 else None
        else:
            secondary = (
                fund.drawdown
                if (
                    fund.drawdown is not None
                    and fund.drawdown >= 0
                    and fund.drawdown_months == 36
                    and reference_date is not None
                    and fund.drawdown_date == reference_date
                )
                else None
            )
        return (
            getattr(fund, criterion),
            0 if fund.stars is not None else 1,
            -(fund.stars or 0),
            secondary if secondary is not None else Decimal("999"),
            0 if fund.min_amount_verified else 1,
            -(fund.annual_return if fund.annual_return is not None else Decimal("-999")),
            fund.name.casefold(),
            fund.id,
        )

    ranked = sorted(eligible, key=_compare_sort_key)
    return Comparison(tuple(ranked[:3]) if len(ranked) >= 2 else (), len(candidates), len(eligible), reference_date)


@dataclass(frozen=True)
class SelectionComparison:
    ordered: tuple[Fund, ...]
    comparable_ids: tuple[str, ...]
    missing_or_incomparable_ids: tuple[str, ...]
    cross_group: bool
    drawdown_comparable: bool
    drawdown_reference_date: date | None
    warnings: tuple[str, ...]
    headline: str
    tradeoffs: tuple[dict[str, str], ...]
    simple_example: str


def compare_selected(
    funds: tuple[Fund, ...],
    fund_ids: list[str] | tuple[str, ...],
    criterion: str,
    *,
    example_amount: Decimal = Decimal("100000"),
) -> SelectionComparison:
    """Compare 1-5 user-selected funds transparently without dropping missing rows."""
    if criterion not in CRITERIA:
        raise ValueError(f"Неизвестный критерий {criterion}")

    by_id = {fund.id: fund for fund in funds}
    selected = [by_id[fid] for fid in dict.fromkeys(fund_ids) if fid in by_id][:5]
    if not selected:
        return SelectionComparison(
            ordered=(),
            comparable_ids=(),
            missing_or_incomparable_ids=(),
            cross_group=False,
            drawdown_comparable=False,
            drawdown_reference_date=None,
            warnings=("Не выбрано ни одного фонда из локального снимка.",),
            headline="Выберите от 2 до 5 фондов в каталоге или пройдите подбор по цели.",
            tradeoffs=(),
            simple_example="",
        )

    cross_group = len({fund.group for fund in selected}) > 1
    warnings: list[str] = []
    if cross_group:
        warnings.append(
            "Фонды относятся к разным группам сопоставимости. Звёзды рейтинга рассчитаны внутри каждой группы и напрямую не сопоставляются."
        )

    dd_windows = {(f.drawdown_months, f.drawdown_date) for f in selected if f.drawdown is not None}
    has_missing_dd = any(f.drawdown is None for f in selected)
    drawdown_comparable = (
        len(dd_windows) == 1
        and not has_missing_dd
        and all(f.drawdown_months == 36 for f in selected)
    )
    dd_ref_date = next(iter(dd_windows))[1] if len(dd_windows) == 1 else None

    if criterion == "fee":
        comparable = [f for f in selected if f.fee is not None and f.fee >= 0]
        incomparable = [f for f in selected if f.fee is None or f.fee < 0]
        comparable.sort(key=lambda f: (f.fee, f.name.casefold(), f.id))
        if incomparable:
            warnings.append("У части фондов фактические расходы отсутствуют — они вынесены в конец без подстановки нуля.")
        if not drawdown_comparable and any(f.drawdown is None or f.drawdown_months != 36 or len(dd_windows) > 1 for f in selected):
            warnings.append(
                "Историческая просадка в наборе несопоставима (отсутствует, разные окна или даты) — отсутствующие значения не приравнены к 0%."
            )
    else:
        dates = Counter(
            f.drawdown_date for f in selected
            if f.drawdown_months == 36 and f.drawdown is not None and f.drawdown >= 0 and f.drawdown_date is not None
        )
        dd_ref_date = max(dates, key=lambda d: (dates[d], d)) if dates else None
        comparable = [
            f for f in selected
            if f.drawdown is not None and f.drawdown >= 0 and f.drawdown_months == 36 and f.drawdown_date == dd_ref_date
        ]
        incomparable = [f for f in selected if f not in comparable]
        comparable.sort(key=lambda f: (f.drawdown, f.name.casefold(), f.id))
        if incomparable:
            warnings.append(
                "Часть фондов не имеет просадки за сопоставимые 36 месяцев на ту же дату — они показаны отдельно в конце без ранжирования по просадке."
            )

    ordered = tuple(comparable + incomparable)
    tradeoffs = build_tradeoff_summary(ordered, comparable, criterion)
    headline = _comparison_headline(comparable, criterion, cross_group)
    simple_example = build_simple_example(ordered, criterion, example_amount)

    return SelectionComparison(
        ordered=ordered,
        comparable_ids=tuple(f.id for f in comparable),
        missing_or_incomparable_ids=tuple(f.id for f in incomparable),
        cross_group=cross_group,
        drawdown_comparable=drawdown_comparable,
        drawdown_reference_date=dd_ref_date,
        warnings=tuple(warnings),
        headline=headline,
        tradeoffs=tradeoffs,
        simple_example=simple_example,
    )


def _comparison_headline(comparable: list[Fund], criterion: str, cross_group: bool) -> str:
    if len(comparable) < 2:
        if len(comparable) == 1:
            return f"Выбран 1 сопоставимый фонд ({comparable[0].label}). Добавьте ещё один для полноценного сравнения."
        return "Для ранжирования по выбранному критерию нужно минимум два фонда с сопоставимыми данными."
    first, second = comparable[0], comparable[1]
    val1, val2 = getattr(first, criterion), getattr(second, criterion)
    metric_name = "историческая просадка за 36 мес." if criterion == "drawdown" else "фактические расходы за год"
    prefix = "Внутри набора без единой группы: " if cross_group else ""
    if val1 == val2:
        tied = ", ".join(f.label for f in comparable if getattr(f, criterion) == val1)
        return f"{prefix}По показателю «{metric_name}» у {tied} одинаковое значение — {percent(val1)}."
    return f"{prefix}Первым идёт {first.label}: {metric_name} {percent(val1)} против {percent(val2)} у {second.label}."


def build_tradeoff_summary(
    ordered: tuple[Fund, ...],
    comparable: list[Fund],
    criterion: str,
) -> tuple[dict[str, str], ...]:
    """Generate structured 'Что получаю / чем жертвую' entries for each fund."""
    items: list[dict[str, str]] = []
    lead = comparable[0] if comparable else None
    best_fee = min((fund.fee for fund in comparable if fund.fee is not None), default=None)
    for fund in ordered:
        in_comparable = fund in comparable
        matching_drawdowns = [
            peer.drawdown for peer in comparable if peer.id != fund.id and
            fund.drawdown_months == peer.drawdown_months == 36 and
            fund.drawdown_date and fund.drawdown_date == peer.drawdown_date and peer.drawdown is not None
        ]
        best_peer_drawdown = min(matching_drawdowns, default=None)
        if not in_comparable:
            gain = f"Присутствует в наборе для справки ({GROUPS[fund.group]}, {fund.kind})."
            sacrifice = (
                "Не участвует в сортировке по текущему критерию из-за отсутствия сопоставимых данных за 36 мес. на общую дату."
                if criterion == "drawdown"
                else "Не участвует в сортировке по расходам из-за отсутствия фактических расходов."
            )
        elif lead and getattr(fund, criterion) == getattr(lead, criterion):
            if criterion == "drawdown":
                gain = f"Минимальная историческая просадка за 36 мес. в наборе ({percent(fund.drawdown)})."
                if best_fee is not None and fund.fee is not None and fund.fee > best_fee:
                    sacrifice = f"Годовые расходы выше минимума в сравнении ({percent(fund.fee)} против {percent(best_fee)})."
                else:
                    sacrifice = "Прошлая просадка не гарантирует такой же глубины снижения в будущем."
            else:
                gain = f"Самые низкие фактические расходы в наборе ({percent(fund.fee)} в год)."
                if best_peer_drawdown is not None and fund.drawdown is not None and fund.drawdown > best_peer_drawdown:
                    sacrifice = f"На общую дату историческая просадка за 36 мес. глубже ({percent(fund.drawdown)} против {percent(best_peer_drawdown)})."
                else:
                    sacrifice = "Низкие расходы не защищают от рыночных колебаний стоимости пая."
        else:
            if criterion == "drawdown":
                gain = (
                    f"Ниже фактические расходы ({percent(fund.fee)} в год)"
                    if best_fee is not None and fund.fee == best_fee
                    else f"Доступен для сопоставления по расходам ({percent(fund.fee)}) и годовой доходности ({percent(fund.annual_return, signed=True)})."
                )
                sacrifice = (
                    f"Историческая просадка за 36 мес. совпадает с минимумом ({percent(fund.drawdown)})."
                    if fund.drawdown == lead.drawdown else
                    f"Историческая просадка за 36 мес. выше минимума ({percent(fund.drawdown)})."
                )
            else:
                gain = "Для оценки исторической просадки доступны ограниченные данные."
                if fund.drawdown is not None and fund.drawdown_months and fund.drawdown_date:
                    gain = f"Историческая просадка за {fund.drawdown_months} мес. составила {percent(fund.drawdown)} на {day_text(fund.drawdown_date)}."
                    if best_peer_drawdown is not None and fund.drawdown < best_peer_drawdown:
                        gain = f"На общую дату просадка за 36 мес. ниже, чем у остальных сопоставимых фондов ({percent(fund.drawdown)})."
                sacrifice = (
                    f"Фактические расходы за год совпадают с минимумом ({percent(fund.fee)})."
                    if fund.fee == lead.fee else
                    f"Фактические расходы за год выше минимума ({percent(fund.fee)})."
                )

        if not fund.min_amount_verified:
            min_note = (
                f"Ориентир цены пая ~{fund.min_amount} ₽ требует сверки с карточкой; полный заказ и комиссии брокера зависят от сделки."
                if fund.min_amount is not None
                else "Минимальная сумма входа в снимке не подтверждена — проверьте на карточке фонда."
            )
        else:
            min_note = f"Минимальная сумма: от {fund.min_amount} ₽ (проверено {day_text(fund.min_amount_date)})."

        items.append({
            "id": fund.id,
            "label": fund.label,
            "name": fund.name,
            "gain": gain,
            "sacrifice": sacrifice,
            "min_note": min_note,
        })
    return tuple(items)


def build_simple_example(
    ordered: tuple[Fund, ...],
    criterion: str,
    amount: Decimal = Decimal("100000"),
) -> str:
    """Plain-language ruble explanation without page navigation."""
    if not ordered:
        return ""
    base = amount if amount and amount > 0 else Decimal("100000")
    base_str = _example_rubles(base)
    lines = [f"Пример для условной суммы {base_str} ₽:"]
    for fund in ordered[:3]:
        parts = []
        if fund.fee is not None:
            raw_fee = base * fund.fee / Decimal("100")
            if Decimal("0") < raw_fee < Decimal("0.005"):
                fee_amount = "меньше 0,01 ₽"
            else:
                fee_amount = f"около {_example_rubles(raw_fee, whole=raw_fee >= 10)} ₽"
            parts.append(f"расходы {percent(fund.fee)} — {fee_amount} в год (уже учтены в цене пая)")
        else:
            parts.append("расходы неизвестны")
        if fund.drawdown == 0:
            parts.append(f"просадка по итогам месяцев за {fund.drawdown_months} мес. — 0%. Внутри месяца цена могла снижаться")
        elif fund.drawdown is not None:
            left = base * (Decimal("100") - fund.drawdown) / Decimal("100")
            left_str = _example_rubles(left, whole=base >= 1000)
            parts.append(f"просадка {percent(fund.drawdown)} за {fund.drawdown_months} мес. — это снижение с {base_str} ₽ до {left_str} ₽ от пика")
        else:
            parts.append("просадка за 36 мес. не опубликована в снимке")
        lines.append(f"• {fund.label}: " + "; ".join(parts) + ".")
    if criterion == "fee":
        lines.append("Разница в расходах списывается постепенно внутри фонда; дополнительно учитываются комиссии вашего брокера и налоги.")
    else:
        lines.append("Историческая просадка показывает прошлое падение от пика до дна, а не предел возможных потерь в будущем.")
    return "\n".join(lines)


def _example_rubles(value: Decimal, *, whole: bool = False) -> str:
    if value >= Decimal("1e12"):
        return f"{value:.2E}".replace(".", ",")
    places = 0 if whole or value == value.to_integral_value() else 2
    return f"{value:,.{places}f}".replace(",", " ").replace(".", ",")


def percent(value: Decimal | None, *, signed: bool = False) -> str:
    if value is None:
        return "Нет данных"
    number = f"{value:+.2f}" if signed and value else f"{value:.2f}"
    return number.replace(".", ",").replace("-", "−") + "%"


def day_text(value: date | None) -> str:
    return value.strftime("%d.%m.%Y") if value else ""
