import math
import sys
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from catalog import CRITERIA, GROUPS, Fund, build_simple_example, build_tradeoff_summary, compare, day_text, percent


RATE_DISCLAIMER = (
    "Расчёт описывает постоянный среднегодовой темп при единственном вложении без пополнений, "
    "налогов и отдельных издержек (комиссий брокера, спредов, надбавок и скидок). "
    "Он не предсказывает доходность и не подтверждает, что цель достижима."
)

HIGH_RATE_WARNING_THRESHOLD_PCT = 35.0

GOAL_KINDS = {
    "cushion": "Финансовая подушка / резерв",
    "save": "Накопить к определённому сроку",
    "grow": "Долгосрочный рост капитала",
    "explore": "Пока просто разбираюсь",
}

LIQUIDITY_OPTIONS = {
    "anytime": "Да, могут понадобиться в любой момент",
    "rare": "Скорее нет, но важны условия выхода",
    "locked": "Нет, готов ждать весь срок",
    "unknown": "Пока не знаю",
}

RISK_OPTIONS = {
    "none": "Не готов к любому снижению",
    "low": "Допустимо небольшое колебание",
    "moderate": "Готов к умеренным колебаниям",
    "high": "Спокойно отношусь к заметным просадкам",
    "unknown": "Пока не знаю",
}


@dataclass(frozen=True)
class GoalInput:
    goal_kind: str = ""
    amount: float | None = 100000.0
    amount_unknown: bool = False
    target: float | None = 120000.0
    target_skipped: bool = False
    months: int | None = 12
    months_unknown: bool = False
    liquidity: str = ""
    risk_tolerance: str = ""
    kind_filter: str = "all"  # "all" | "БПИФ" | "ОПИФ"
    group_override: str = ""  # "" | "bonds" | "money" | "stocks"
    criterion: str = "drawdown"  # "drawdown" | "fee"


@dataclass(frozen=True)
class RateResult:
    status: str  # "ok" | "overflow" | "no_growth_needed" | "missing_target" | "missing_inputs" | "invalid"
    cagr_percent: float | None
    cagr_display: str
    errors: dict[str, str]
    explanation: str
    disclaimer: str = RATE_DISCLAIMER


@dataclass(frozen=True)
class AdjustmentSuggestion:
    field: str
    label: str
    new_value: float | int | str
    preview_rate_text: str
    reason: str
    still_unrealistic: bool = False


@dataclass(frozen=True)
class GoalEvaluation:
    status: str  # "matched" | "unconfirmed_budget" | "no_match" | "no_match_filter" | "incomplete" | "invalid"
    rate: RateResult
    recommended_group: str
    criterion: str
    ranked_funds: tuple[Fund, ...]
    comparable_count: int
    considered_count: int
    drawdown_date: str
    rule_trace: tuple[str, ...]
    blocking_reason: str
    missing_data_notes: tuple[str, ...]
    fund_min_notes: dict[str, dict[str, str]]
    adjustments: tuple[AdjustmentSuggestion, ...]
    tradeoffs: tuple[dict[str, str], ...]
    simple_example: str
    educational_group: str
    educational_funds: tuple[Fund, ...]
    blocked_by_verified_min: tuple[str, ...] = ()
    above_budget_indicative: tuple[str, ...] = ()
    budget_availability_status: str = "unknown_budget"
    budget_rub: float | None = None
    selection_explanation: dict[str, Any] = field(default_factory=dict)


def format_rate_percent(pct: float) -> str:
    if not math.isfinite(pct):
        return "за пределами числового диапазона"
    if pct >= 1e12:
        return f"{pct:.2e}%".replace(".", ",")
    if pct >= 1000:
        return f"{round(pct):,}%".replace(",", " ")
    if pct >= 100:
        return f"{pct:,.1f}%".replace(",", " ").replace(".", ",")
    return f"{pct:.1f}%".replace(".", ",")


def _format_rub(value: float) -> str:
    if abs(value) >= 1000:
        return f"{round(value):,} ₽".replace(",", " ")
    if value == int(value):
        return f"{int(value)} ₽"
    return f"{value:.2f}".replace(".", ",") + " ₽"


def compute_required_rate(
    amount: float | None,
    target: float | None,
    months: int | None,
    *,
    amount_unknown: bool = False,
    target_skipped: bool = False,
    months_unknown: bool = False,
    external_errors: dict[str, str] | None = None,
) -> RateResult:
    errors: dict[str, str] = dict(external_errors or {})

    if "amount" not in errors and not amount_unknown and amount is not None:
        if not isinstance(amount, (int, float)) or isinstance(amount, bool) or not math.isfinite(amount) or amount <= 0:
            errors["amount"] = "Укажите сумму взноса конечным числом больше нуля."
    if "target" not in errors and not target_skipped and target is not None:
        if not isinstance(target, (int, float)) or isinstance(target, bool) or not math.isfinite(target) or target <= 0:
            errors["target"] = "Укажите положительную целевую сумму конечным числом или пропустите шаг."
    if "months" not in errors and not months_unknown and months is not None:
        if isinstance(months, bool) or not isinstance(months, int) or months <= 0:
            errors["months"] = "Укажите срок целым числом месяцев больше нуля."

    if errors:
        return RateResult(
            status="invalid",
            cagr_percent=None,
            cagr_display="",
            errors=errors,
            explanation="Исправьте значения в полях, чтобы выполнить расчёт.",
        )

    if target_skipped or target is None:
        return RateResult(
            status="missing_target",
            cagr_percent=None,
            cagr_display="",
            errors={},
            explanation="Целевая сумма не указана — расчёт требуемого темпа не выполняется.",
        )

    if amount_unknown or amount is None or months_unknown or months is None:
        return RateResult(
            status="missing_inputs",
            cagr_percent=None,
            cagr_display="",
            errors={},
            explanation="Для расчёта требуемого темпа нужны известные сумма взноса и срок в месяцах.",
        )

    if target <= amount:
        return RateResult(
            status="no_growth_needed",
            cagr_percent=0.0,
            cagr_display="0,0%",
            errors={},
            explanation=(
                "Целевая сумма не превышает первоначальный взнос — дополнительный рост "
                "для достижения указанной суммы не требуется. При этом сохранность взноса фондами не гарантируется."
            ),
        )

    annual_log = (math.log(target) - math.log(amount)) * (12 / months)
    if annual_log >= math.log(sys.float_info.max / 100):
        return RateResult(
            status="overflow",
            cagr_percent=None,
            cagr_display="за пределами числового диапазона",
            errors={},
            explanation=(
                f"Чтобы вырасти с {_format_rub(amount)} до {_format_rub(target)} за {months} мес., "
                "нужен темп, который невозможно представить конечным процентным значением."
            ),
        )

    cagr_pct = math.expm1(annual_log) * 100.0
    if not math.isfinite(cagr_pct):
        return RateResult(
            status="overflow",
            cagr_percent=None,
            cagr_display="за пределами числового диапазона",
            errors={},
            explanation="Требуемый темп слишком велик для представления конечным числом.",
        )

    cagr_display = format_rate_percent(cagr_pct)
    return RateResult(
        status="ok",
        cagr_percent=cagr_pct,
        cagr_display=cagr_display,
        errors={},
        explanation=f"Ориентир роста — около {cagr_display} в год ({_format_rub(amount)} → {_format_rub(target)} за {months} мес.).",
    )


def _group_supported(funds: tuple[Fund, ...] | None, group: str, criterion: str) -> bool:
    if funds is None:
        return True
    crit = criterion if criterion in CRITERIA else "drawdown"
    return len(compare(funds, group, crit).ranked) >= 2


def _choose_group(goal: GoalInput, rate: RateResult | None = None, funds: tuple[Fund, ...] | None = None) -> tuple[str, list[str]]:
    trace: list[str] = []
    if goal.group_override and goal.group_override in GROUPS:
        trace.append(f"Учтена выбранная группа: «{GROUPS[goal.group_override]}».")
        return goal.group_override, trace

    months = goal.months if not goal.months_unknown else None
    short_or_liquid = (
        goal.goal_kind == "cushion"
        or goal.liquidity == "anytime"
        or (months is not None and months < 12)
    )

    if goal.risk_tolerance == "low" or short_or_liquid:
        group = "money"
        if goal.goal_kind == "cushion" or goal.liquidity == "anytime":
            trace.append("Для резерва и быстрого доступа выбрана группа «Денежный рынок в рублях».")
        elif months is not None and months < 12:
            trace.append(f"Для короткого срока ({months} мес.) лучше подходит «Денежный рынок в рублях».")
        else:
            trace.append("При минимальных допустимых колебаниях подходит «Денежный рынок в рублях».")
        return group, trace

    if goal.risk_tolerance == "unknown" or not goal.risk_tolerance:
        group = "money" if (months is None or months < 18) else "bonds"
        trace.append(f"Пока риск не уточнён, взят спокойный базовый ориентир — «{GROUPS[group]}».")
        return group, trace

    if goal.risk_tolerance == "high" and (months is not None and months >= 24) and goal.liquidity != "anytime":
        if goal.liquidity == "rare" and _group_supported(funds, "mixed-moderate", goal.criterion):
            trace.append("При долгом сроке и вероятности редкого вывода добавлен баланс: «Смешанные · от 35 до 60% в акциях».")
            return "mixed-moderate", trace
        if (goal.goal_kind == "grow" or goal.criterion == "fee") and _group_supported(funds, "stocks-value", goal.criterion):
            trace.append("Для долгосрочного роста от 2 лет выбраны недорогие фонды «Акций крупных компаний · стоимость».")
            return "stocks-value", trace
        trace.append("Для долгосрочного горизонта от 2 лет и готовности к просадкам подходят «Акции крупных компаний».")
        return "stocks", trace

    cagr = rate.cagr_percent if (rate and rate.cagr_percent is not None) else None
    if months is not None and months >= 24 and (
        goal.goal_kind == "grow" or (cagr is not None and 14.0 <= cagr <= HIGH_RATE_WARNING_THRESHOLD_PCT)
    ) and _group_supported(funds, "bonds-mixed", goal.criterion):
        trace.append("Для горизонта от 2 лет с заметной целью выбрана группа «Госбумаги и облигации компаний».")
        return "bonds-mixed", trace

    trace.append("Для среднего и долгого срока при умеренном риске подходит группа «Государственные облигации».")
    return "bonds", trace


def _average_ranks(items: list[Fund], value_fn) -> dict[str, float]:
    """Assign identical average 0-based ranks to equal metric values regardless of row order or fund ID."""
    if not items:
        return {}
    ordered = sorted(items, key=value_fn)
    ranks: dict[str, float] = {}
    idx = 0
    total = len(ordered)
    while idx < total:
        cur_val = value_fn(ordered[idx])
        end = idx
        while end + 1 < total and value_fn(ordered[end + 1]) == cur_val:
            end += 1
        avg = (idx + end) / 2.0
        for pos in range(idx, end + 1):
            ranks[ordered[pos].id] = avg
        idx = end + 1
    return ranks


def _select_quality_goal_funds_with_trace(
    eligible_pool: tuple[Fund, ...],
    group: str,
    criterion: str,
) -> tuple[tuple[Fund, ...], int, int, object, dict[str, Any]]:
    """Select up to 3 comparable funds using tie-fair average ranks, period comparability, stars, and UK diversity."""
    crit = criterion if criterion in CRITERIA else "drawdown"
    other_crit = "fee" if crit == "drawdown" else "drawdown"
    base_cmp = compare(eligible_pool, group, crit)
    in_group = [f for f in eligible_pool if f.group == group] if group else list(eligible_pool)
    if not in_group:
        in_group = list(eligible_pool)

    # Compare like periods. Select the most represented date, then the
    # freshest on a tie. The secondary metric uses only the primary cohort.
    fee_pool = [f for f in in_group if f.fee is not None and f.fee >= 0]
    def common_fee_date(items):
        counts = Counter(f.fee_date for f in items if f.fee_date)
        return max(counts, key=lambda day: (counts[day], day), default=None)

    fee_date = common_fee_date(fee_pool)
    fee_cohort = [f for f in fee_pool if f.fee_date == fee_date]
    dd_36 = [
        f for f in (fee_cohort if crit == "fee" else in_group)
        if f.drawdown is not None and f.drawdown >= 0 and f.drawdown_months == 36 and f.drawdown_date is not None
    ]
    dd_dates = Counter(f.drawdown_date for f in dd_36)
    common_dd_date = max(dd_dates, key=lambda d: (dd_dates[d], d)) if dd_dates else None

    if crit == "fee":
        comparable = fee_cohort
        excluded_primary = [f for f in in_group if f not in comparable]
        sec_items = [
            f for f in comparable
            if f.drawdown is not None and f.drawdown >= 0 and f.drawdown_months == 36 and common_dd_date is not None and f.drawdown_date == common_dd_date
        ]
        if len(sec_items) < 2:
            sec_items = []
        sec_ids = {f.id for f in sec_items}
        incomp_sec = {
            f.id: (
                "просадка отсутствует"
                if f.drawdown is None or f.drawdown < 0
                else (f"окно просадки {f.drawdown_months} мес. несопоставимо с 36 мес." if f.drawdown_months != 36 else f"дата просадки {day_text(f.drawdown_date)} не совпадает с {day_text(common_dd_date)}")
            )
            for f in comparable if f.id not in sec_ids
        }
    else:
        comparable = [
            f for f in in_group
            if f.drawdown is not None and f.drawdown >= 0 and f.drawdown_months == 36 and f.drawdown_date == common_dd_date
        ]
        excluded_primary = [f for f in in_group if f not in comparable]
        candidates = [f for f in comparable if f.fee is not None and f.fee >= 0]
        fee_date = common_fee_date(candidates)
        sec_items = [f for f in candidates if f.fee_date == fee_date]
        if len(sec_items) < 2:
            sec_items = []
        sec_ids = {f.id for f in sec_items}
        incomp_sec = {
            f.id: "нет сопоставимых данных о расходах на общую дату"
            for f in comparable if f.id not in sec_ids
        }

    trace_info: dict[str, Any] = {
        "criterion": crit,
        "secondary_criterion": other_crit,
        "common_drawdown_date": day_text(common_dd_date),
        "common_fee_date": day_text(fee_date),
        "comparable_count": len(comparable),
        "excluded_primary_count": len(excluded_primary),
        "secondary_comparable_count": len(sec_items),
        "incomparable_secondary": incomp_sec,
        "selected_details": [],
        "closest_alternative": None,
        "strict_cheapest_first_three": [
            {"id": f.id, "label": f.label, "fee_text": percent(f.fee), "drawdown_text": percent(f.drawdown), "drawdown_months": f.drawdown_months}
            for f in sorted(comparable, key=lambda x: (getattr(x, crit), x.name.casefold(), x.id))[:3]
        ] if comparable else [],
    }

    if len(comparable) < 2:
        return (), base_cmp.considered, len(comparable), common_dd_date, trace_info

    prim_rank = _average_ranks(comparable, lambda f: getattr(f, crit))
    sec_rank = _average_ranks(sec_items, lambda f: getattr(f, other_crit)) if sec_items else {}
    has_rated = any(f.stars is not None for f in comparable)
    fees = [f.fee for f in comparable if f.fee_date == fee_date and f.fee is not None and f.fee >= 0]
    has_low_fee = any(v < Decimal("1.50") for v in fees)
    denom_p = max(len(comparable) - 1, 1)
    denom_s = max(len(sec_items) - 1, 1)
    is_equity_group = group.startswith("stocks") or group == "metals"

    def _quality_score(f: Fund) -> tuple[float, dict[str, Any]]:
        p_norm = prim_rank[f.id] / denom_p if len(comparable) > 1 else 0.0
        p_part = 0.58 * p_norm
        if f.id in sec_rank:
            s_norm = sec_rank[f.id] / denom_s if len(sec_items) > 1 else 0.5
            s_part = 0.18 * s_norm
        else:
            s_part = 0.15

        star_adj = 0.0
        if has_rated:
            if f.stars == 5:
                star_adj = -0.22
            elif f.stars == 4:
                star_adj = -0.14
            elif f.stars == 3:
                star_adj = 0.0
            elif f.stars in {1, 2}:
                star_adj = 0.48
            else:
                low_cost_ok = crit == "fee" and f.fee is not None and f.fee <= Decimal("0.75") and (f.annual_return is None or f.annual_return >= 0)
                star_adj = 0.0 if low_cost_ok else 0.18

        fee_sanity = 0.25 if (has_low_fee and f.fee_date == fee_date and f.fee is not None and f.fee >= Decimal("2.50")) else 0.0
        ret_adj = 0.0
        if not is_equity_group and f.annual_return is not None and f.return_date is not None:
            if f.annual_return <= Decimal("3.0"):
                ret_adj = 0.12
            elif f.annual_return >= Decimal("12.0"):
                ret_adj = -0.05
        min_adj = -0.03 if f.min_amount_verified else 0.0
        total_score = round(p_part + s_part + star_adj + fee_sanity + ret_adj + min_adj, 6)
        breakdown = {
            "score": total_score,
            "primary_rank": prim_rank[f.id],
            "secondary_rank": sec_rank.get(f.id),
            "secondary_comparable": f.id in sec_rank,
            "secondary_note": incomp_sec.get(f.id, ""),
            "stars_adj": star_adj,
            "fee_sanity": fee_sanity,
            "return_adj": ret_adj,
            "verified_min_adj": min_adj,
        }
        return total_score, breakdown

    score_map = {f.id: _quality_score(f) for f in comparable}

    def _sort_key(f: Fund):
        sc, _ = score_map[f.id]
        sec_val = getattr(f, other_crit) if f.id in sec_rank else Decimal("999")
        return (
            sc,
            getattr(f, crit),
            0 if f.stars is not None else 1,
            -(f.stars or 0),
            0 if f.id in sec_rank else 1,
            sec_val,
            f.name.casefold(),
            f.id,
        )

    scored = sorted(comparable, key=_sort_key)

    if len(comparable) == 2:
        chosen = list(scored)
        skipped_by_uk: list[tuple[Fund, str]] = []
        uk_skip_holders: dict[str, str] = {}
    else:
        chosen = []
        seen_managers: dict[str, Fund] = {}
        skipped_by_uk = []
        uk_skip_holders = {}
        for f in scored:
            mgr = f.manager.casefold().strip()
            if mgr not in seen_managers:
                chosen.append(f)
                seen_managers[mgr] = f
                if len(chosen) == 3:
                    break
            else:
                skipped_by_uk.append((f, "повтор управляющей компании"))
                uk_skip_holders[f.id] = seen_managers[mgr].label
        for f in scored:
            if len(chosen) == 3:
                break
            if f not in chosen:
                chosen.append(f)

    ordered = tuple(sorted(
        chosen,
        key=lambda f: (
            getattr(f, crit),
            0 if f.stars is not None else 1,
            -(f.stars or 0),
            0 if f.id in sec_rank else 1,
            getattr(f, other_crit) if f.id in sec_rank else Decimal("999"),
            f.name.casefold(),
            f.id,
        ),
    ))
    chosen_ids = {f.id for f in ordered}

    details = []
    for f in ordered:
        sc, bd = score_map[f.id]
        reasons = [f"приоритет «{CRITERIA[crit]}»: {percent(getattr(f, crit))}"]
        if f.id in sec_rank:
            sec_pct = percent(getattr(f, other_crit))
            reasons.append(f"сопоставимая 36-мес. просадка {sec_pct}" if other_crit == "drawdown" else f"фактические расходы {sec_pct}")
        elif bd["secondary_note"]:
            reasons.append(bd["secondary_note"])
        if f.stars is not None:
            reasons.append(f"рейтинг {f.stars}★")
        if f.min_amount_verified:
            reasons.append("подтверждённый минимум")
        details.append({
            "id": f.id,
            "label": f.label,
            "manager": f.manager,
            "fee_text": percent(f.fee),
            "fee_date": day_text(f.fee_date),
            "drawdown_text": percent(f.drawdown),
            "drawdown_months": f.drawdown_months,
            "drawdown_date": day_text(f.drawdown_date),
            "stars": f.stars,
            "score": sc,
            "primary_rank": bd["primary_rank"],
            "secondary_rank": bd["secondary_rank"],
            "secondary_comparable": bd["secondary_comparable"],
            "reason": "; ".join(reasons),
        })
    trace_info["selected_details"] = details
    trace_info["scored_ids"] = [f.id for f in scored]
    trace_info["chosen_ids"] = [f.id for f in ordered]
    trace_info["uk_skip_holders"] = uk_skip_holders
    trace_info["cutoff_fund_id"] = ordered[-1].id if ordered else ""
    trace_info["score_map"] = {fid: {"score": sc, **bd} for fid, (sc, bd) in score_map.items()}

    # Closest valid alternative not included in final 3 (ordered either by suitability or by raw primary metric)
    not_chosen = [f for f in scored if f.id not in chosen_ids]
    uk_skip_map = {f.id: msg for f, msg in skipped_by_uk}
    by_raw_prim = sorted([f for f in not_chosen], key=lambda f: (getattr(f, crit), _sort_key(f)))
    alt = by_raw_prim[0] if by_raw_prim else None
    if alt is not None:
        _, alt_bd = score_map[alt.id]
        alt_why = uk_skip_map.get(alt.id)
        if not alt_why:
            if alt_bd["secondary_note"]:
                alt_why = alt_bd["secondary_note"]
            elif alt_bd["stars_adj"] > 0:
                alt_why = f"более низкий рейтинг или отсутствие оценки ({alt.stars or 'нет'}★)"
            else:
                alt_why = f"более слабая итоговая оценка по сочетанию критерия ({percent(getattr(alt, crit))}), доп. показателя и рейтинга"
        trace_info["closest_alternative"] = {
            "id": alt.id,
            "label": alt.label,
            "manager": alt.manager,
            "fee_text": percent(alt.fee),
            "drawdown_text": percent(alt.drawdown),
            "drawdown_months": alt.drawdown_months,
            "drawdown_date": day_text(alt.drawdown_date),
            "stars": alt.stars,
            "why_not": alt_why,
        }
    return ordered, base_cmp.considered, len(comparable), common_dd_date, trace_info


def _select_quality_goal_funds(
    eligible_pool: tuple[Fund, ...],
    group: str,
    criterion: str,
) -> tuple[tuple[Fund, ...], int, int, object]:
    """Select up to 3 high-quality comparable funds using average tie ranks, comparability, and UK diversity."""
    ordered, considered, comparable_cnt, dd_ref_date, _ = _select_quality_goal_funds_with_trace(
        eligible_pool, group, criterion
    )
    return ordered, considered, comparable_cnt, dd_ref_date


def _classify_fund_minimum(fund: Fund, amount: float | None, amount_unknown: bool) -> dict[str, str]:
    if amount_unknown or amount is None:
        if fund.min_amount_verified and fund.min_amount is not None:
            return {
                "status": "unknown_budget",
                "text": f"Подтверждённый минимум: от {fund.min_amount} ₽ (на {day_text(fund.min_amount_date)}). Ваш бюджет пока не задан.",
            }
        if fund.min_amount is not None:
            return {
                "status": "unknown_budget",
                "text": f"Ориентир цены 1 пая ~{fund.min_amount} ₽ (не подтверждено прямой проверкой карточки); бюджет пока не задан.",
            }
        return {
            "status": "missing",
            "text": "Минимальная сумма входа в снимке не указана — проверьте на карточке фонда.",
        }

    amt_dec = Decimal(str(amount))
    if fund.min_amount_verified and fund.min_amount is not None:
        if amt_dec < fund.min_amount:
            return {
                "status": "confirmed_blocked",
                "text": f"Подтверждённый минимум ({fund.min_amount} ₽ на {day_text(fund.min_amount_date)}) выше введённого взноса ({_format_rub(amount)}).",
            }
        return {
            "status": "confirmed_ok",
            "text": f"Подтверждённый минимум от {fund.min_amount} ₽ (на {day_text(fund.min_amount_date)}) не превышает взнос.",
        }
    if fund.min_amount is not None and amt_dec < fund.min_amount:
        return {
            "status": "indicative_above",
            "text": (
                f"Ориентир цены 1 пая (~{fund.min_amount} ₽) выше введённого взноса ({_format_rub(amount)}), "
                "при этом минимум в снимке не подтверждён прямой сверкой карточки и сам по себе не доказывает невозможность операции."
            ),
        }
    if fund.min_amount is not None:
        return {
            "status": "unverified_hint",
            "text": f"Ориентир цены 1 пая ~{fund.min_amount} ₽ не выше взноса, но минимум не подтверждён прямой сверкой карточки — проверьте условия брокера.",
        }
    return {
        "status": "missing",
        "text": "Сведений о минимальной сумме в снимке нет — доступность для вашего взноса не подтверждена.",
    }


def _build_high_rate_adjustments(
    amount_val: float,
    target_val: float,
    months_val: int,
    original_rate: RateResult,
) -> tuple[AdjustmentSuggestion, ...]:
    suggestions: list[AdjustmentSuggestion] = []

    # Compare in log space before constructing values near the float limit.
    amount_log, target_log = math.log(amount_val), math.log(target_val)
    example_growth = max(math.log1p(0.12) * (months_val / 12), math.log1p(0.15))
    proposed_target_log = amount_log + example_growth
    if proposed_target_log < target_log:
        suggested_target = round(math.exp(proposed_target_log), 2)
        rate_t = compute_required_rate(amount_val, suggested_target, months_val)
        if rate_t.status == "ok" and rate_t.cagr_display != original_rate.cagr_display:
            suggestions.append(
                AdjustmentSuggestion(
                    field="target",
                    label=f"Снизить цель до {_format_rub(suggested_target)}",
                    new_value=suggested_target,
                    preview_rate_text=rate_t.cagr_display,
                    reason="Снижает требуемый темп при прежних взносе и сроке.",
                )
            )

    # 2) Increase term only if strictly greater than current months and strictly improves rate
    term_candidates = [m for m in (36, 60, 120, 240) if m > months_val]
    for new_months in term_candidates:
        rate_m = compute_required_rate(amount_val, target_val, new_months)
        improved = (
            rate_m.status == "ok"
            and (original_rate.cagr_percent is None or (rate_m.cagr_percent is not None and rate_m.cagr_percent < original_rate.cagr_percent))
            and rate_m.cagr_display != original_rate.cagr_display
        )
        if improved:
            still_high = bool(rate_m.cagr_percent is not None and rate_m.cagr_percent > HIGH_RATE_WARNING_THRESHOLD_PCT)
            reason = (
                f"Снижает требуемый темп до {rate_m.cagr_display} в год, но при прежних взносе и цели "
                f"он всё равно остаётся выше ориентирного порога ({int(HIGH_RATE_WARNING_THRESHOLD_PCT)}% в год)."
                if still_high
                else "Растягивает срок накопления и снижает требуемый среднегодовой темп."
            )
            suggestions.append(
                AdjustmentSuggestion(
                    field="months",
                    label=f"Увеличить срок до {new_months} мес.",
                    new_value=new_months,
                    preview_rate_text=rate_m.cagr_display,
                    reason=reason,
                    still_unrealistic=still_high,
                )
            )
            break

    # The goal itself caps the useful contribution, even when doubling would overflow.
    annual_example = math.log1p(0.12) * (months_val / 12)
    proposed_amount_log = max(target_log - annual_example, amount_log + math.log(2))
    suggested_amount = (
        target_val if proposed_amount_log >= target_log
        else round(math.exp(proposed_amount_log), 2)
    )
    if suggested_amount > amount_val:
        rate_a = compute_required_rate(suggested_amount, target_val, months_val)
        if rate_a.status in {"ok", "no_growth_needed"} and rate_a.cagr_display != original_rate.cagr_display:
            suggestions.append(
                AdjustmentSuggestion(
                    field="amount",
                    label=f"Увеличить взнос до {_format_rub(suggested_amount)}",
                    new_value=suggested_amount,
                    preview_rate_text=rate_a.cagr_display,
                    reason="Увеличивает стартовый взнос, снижая требуемый годовой темп.",
                )
            )

    return tuple(suggestions)


def evaluate_goal(
    goal: GoalInput,
    funds: tuple[Fund, ...],
    *,
    external_errors: dict[str, str] | None = None,
) -> GoalEvaluation:
    rate = compute_required_rate(
        goal.amount,
        goal.target,
        goal.months,
        amount_unknown=goal.amount_unknown,
        target_skipped=goal.target_skipped,
        months_unknown=goal.months_unknown,
        external_errors=external_errors,
    )
    criterion = goal.criterion if goal.criterion in CRITERIA else "drawdown"

    if rate.status == "invalid":
        return GoalEvaluation(
            status="invalid",
            rate=rate,
            recommended_group="",
            criterion=criterion,
            ranked_funds=(),
            comparable_count=0,
            considered_count=0,
            drawdown_date="",
            rule_trace=("Исправьте ошибки ввода суммы или срока, чтобы применить правила отбора.",),
            blocking_reason="Некорректные числовые параметры цели.",
            missing_data_notes=(),
            fund_min_notes={},
            adjustments=(),
            tradeoffs=(),
            simple_example="",
            educational_group="bonds",
            educational_funds=(),
        )

    group, trace = _choose_group(goal, rate, funds)
    if goal.kind_filter != "all":
        trace.append(f"Тип покупки: {goal.kind_filter}.")
    trace.append(f"Приоритет оценки: «{CRITERIA[criterion]}», дополнительно учтены рейтинг, расходы и разные УК.")

    snapshot_date = day_text(max(f.checked_on for f in funds))
    missing_notes: list[str] = [
        "Уточните условия покупки и выхода. Для БПИФ важен биржевой спред, для ОПИФ — правила выдачи и погашения паёв."
    ]
    if goal.amount_unknown or goal.amount is None:
        missing_notes.append("Сумма взноса не задана — порог минимальной покупки не проверялся.")
    elif not any(f.min_amount_verified for f in funds):
        missing_notes.append(
            f"В снимке от {snapshot_date} минимальная сумма входа не подтверждена прямой загрузкой карточек — проверяйте цену одного пая и условия операции на сайте."
        )

    filtered_by_kind = tuple(
        f for f in funds if goal.kind_filter == "all" or f.kind == goal.kind_filter
    )
    edu_cmp = compare(funds, group, criterion)
    edu_funds = edu_cmp.ranked
    fund_min_notes = {
        f.id: _classify_fund_minimum(f, None if goal.amount_unknown else goal.amount, goal.amount_unknown)
        for f in funds
    }

    # Case 0: Both budget and horizon are unknown (cannot check minimum or calculate horizon/rate)
    if (goal.amount_unknown or goal.amount is None) and (goal.months_unknown or goal.months is None) and not goal.group_override:
        return GoalEvaluation(
            status="incomplete",
            rate=rate,
            recommended_group=group,
            criterion=criterion,
            ranked_funds=(),
            comparable_count=0,
            considered_count=len([f for f in filtered_by_kind if f.group == group]),
            drawdown_date="",
            rule_trace=tuple(trace),
            blocking_reason=(
                "Неизвестны и сумма взноса, и срок вложения — без хотя бы одного из этих ориентиров "
                "нельзя проверить порог входа и оценить допустимый горизонт. Ниже показаны учебные ориентиры без подтверждения под ваш запрос."
            ),
            missing_data_notes=tuple(missing_notes),
            fund_min_notes=fund_min_notes,
            adjustments=(
                AdjustmentSuggestion(
                    field="amount",
                    label="Указать пример взноса 100 000 ₽",
                    new_value=100000,
                    preview_rate_text="без цели",
                    reason="Позволит проверить известные пороги входа в каталоге.",
                ),
                AdjustmentSuggestion(
                    field="months",
                    label="Указать срок 36 месяцев",
                    new_value=36,
                    preview_rate_text="без цели",
                    reason="Позволит оценить допустимый уровень колебаний по сроку.",
                ),
            ),
            tradeoffs=(),
            simple_example="",
            educational_group=group,
            educational_funds=edu_funds,
        )

    # Case 1: Strict "no loss at all" tolerance
    if goal.risk_tolerance == "none":
        adjustments = (
            AdjustmentSuggestion(
                field="risk_tolerance",
                label="Допустить небольшие колебания",
                new_value="low",
                preview_rate_text=rate.cagr_display or "без расчёта",
                reason="Позволит рассмотреть фонды денежного рынка с 0,00% просадки в 36-месячном снимке (без гарантии на будущее).",
            ),
        )
        return GoalEvaluation(
            status="no_match",
            rate=rate,
            recommended_group=group,
            criterion=criterion,
            ranked_funds=(),
            comparable_count=0,
            considered_count=0,
            drawdown_date="",
            rule_trace=tuple(trace),
            blocking_reason=(
                "Вы указали «Не готов к любому снижению». Ни один паевой фонд не гарантирует сохранность вложений "
                "или отсутствие убытка — мы не ослабляем ваше ограничение риска автоматически."
            ),
            missing_data_notes=tuple(missing_notes),
            fund_min_notes=fund_min_notes,
            adjustments=adjustments,
            tradeoffs=(),
            simple_example="",
            educational_group="money",
            educational_funds=compare(funds, "money", criterion).ranked,
        )

    # Case 2: Unrealistic / extreme required CAGR (heuristic >35% or overflow)
    is_extreme_rate = (
        rate.status == "overflow"
        or (rate.status == "ok" and rate.cagr_percent is not None and rate.cagr_percent > HIGH_RATE_WARNING_THRESHOLD_PCT)
    )
    if is_extreme_rate:
        amount_val = goal.amount or 100.0
        target_val = goal.target or 120.0
        months_val = goal.months or 12
        adjustments = _build_high_rate_adjustments(amount_val, target_val, months_val, rate)

        extra_min = ""
        if not goal.amount_unknown and goal.amount is not None:
            above = [f"{f.label} (~{f.min_amount} ₽)" for f in funds if f.min_amount is not None and Decimal(str(goal.amount)) < f.min_amount]
            if above:
                tail = f", и др. (всего {len(above)})" if len(above) > 3 else ""
                extra_min = f" Кроме того, при сумме {_format_rub(goal.amount)} ориентир цены 1 пая выше взноса для: {', '.join(above[:3])}{tail}."

        return GoalEvaluation(
            status="no_match",
            rate=rate,
            recommended_group=group,
            criterion=criterion,
            ranked_funds=(),
            comparable_count=0,
            considered_count=len([f for f in filtered_by_kind if f.group == group]),
            drawdown_date="",
            rule_trace=tuple(trace),
            blocking_reason=(
                f"Требуемый среднегодовой темп ({rate.cagr_display}) превышает ориентирный порог предупреждения "
                f"({int(HIGH_RATE_WARNING_THRESHOLD_PCT)}% в год) и не подтверждается локальным снимком {len(funds)} фондов. "
                "Прошлая доходность не является прогнозом или доказательством достижимости цели."
                f"{extra_min}"
            ),
            missing_data_notes=tuple(missing_notes),
            fund_min_notes=fund_min_notes,
            adjustments=adjustments,
            tradeoffs=(),
            simple_example="",
            educational_group=group,
            educational_funds=edu_funds,
            selection_explanation={
                "status": "no_match",
                "group": group,
                "group_name": GROUPS.get(group, ""),
                "criterion": criterion,
                "stage_counts": {"catalog_total": len(funds), "selected": 0},
                "exclusions": [f"требуемый темп {rate.cagr_display} > {int(HIGH_RATE_WARNING_THRESHOLD_PCT)}% в год"],
                "checked_conditions": [p for p in (
                    f"взнос {_format_rub(goal.amount)}" if goal.amount is not None else "",
                    f"цель {_format_rub(goal.target)}" if goal.target is not None else "",
                    f"срок {goal.months} мес." if goal.months is not None else "",
                ) if p],
                "unknown_conditions": [p for p in (
                    "отношение к колебаниям" if not goal.risk_tolerance else "",
                    "доступ к деньгам раньше срока" if not goal.liquidity else "",
                ) if p],
            },
        )

    in_group = tuple(f for f in filtered_by_kind if f.group == group)
    verified_blocked = tuple(f for f in in_group if fund_min_notes[f.id]["status"] == "confirmed_blocked")
    above_indicative = tuple(f for f in in_group if fund_min_notes[f.id]["status"] == "indicative_above")
    blocked_labels = tuple(f"{f.label} (от {f.min_amount} ₽)" for f in verified_blocked)
    indicative_above_labels = tuple(f"{f.label} (~{f.min_amount} ₽)" for f in above_indicative)

    eligible_pool = tuple(
        f for f in in_group
        if fund_min_notes[f.id]["status"] not in {"confirmed_blocked", "indicative_above"}
    )
    if verified_blocked:
        missing_notes.append(
            f"Исключены из-за подтверждённого минимума выше взноса: {', '.join(blocked_labels)}."
        )
    if above_indicative:
        missing_notes.append(
            f"Выше бюджета по ориентировочной цене пая (требуется уточнение условий брокера): {', '.join(indicative_above_labels)}."
        )
    ranked, considered_cnt, comparable_cnt, dd_ref_date, q_trace = _select_quality_goal_funds_with_trace(
        eligible_pool, group, criterion
    )
    if not q_trace.get("common_fee_date"):
        missing_notes.append("В каталоге нет даты расчёта расходов. Показатели расходов служат только ориентиром.")
    elif criterion == "fee" and q_trace["excluded_primary_count"]:
        missing_notes.append(
            f"Для сравнения расходов использованы данные на {q_trace['common_fee_date']}. "
            f"Без данных на эту дату исключено фондов — {q_trace['excluded_primary_count']}."
        )

    def _suggest_budget_adjustments() -> tuple[AdjustmentSuggestion, ...]:
        adjs: list[AdjustmentSuggestion] = []
        verified_mins = [float(f.min_amount) for f in verified_blocked if f.min_amount is not None]
        indic_mins = [float(f.min_amount) for f in above_indicative if f.min_amount is not None]
        if indic_mins:
            min_ind = min(indic_mins)
            s_ind = float(max(round(min_ind + 50, -1), round(min_ind + 1)))
            r_ind = compute_required_rate(s_ind, goal.target, goal.months, target_skipped=goal.target_skipped, months_unknown=goal.months_unknown)
            adjs.append(
                AdjustmentSuggestion(
                    field="amount",
                    label=f"Увеличить взнос до {_format_rub(s_ind)}",
                    new_value=s_ind,
                    preview_rate_text=r_ind.cagr_display or "без расчёта",
                    reason="Покроет минимальный ориентир цены пая (условия брокера проверяются отдельно).",
                )
            )
        if verified_mins and min(verified_mins) <= 50000:
            s_ver = float(round(min(verified_mins)))
            if not adjs or s_ver != adjs[0].new_value:
                r_ver = compute_required_rate(s_ver, goal.target, goal.months, target_skipped=goal.target_skipped, months_unknown=goal.months_unknown)
                adjs.append(
                    AdjustmentSuggestion(
                        field="amount",
                        label=f"Увеличить взнос до {_format_rub(s_ver)}",
                        new_value=s_ver,
                        preview_rate_text=r_ver.cagr_display or "без расчёта",
                        reason="Достаточно для первого подтверждённого минимума входа в этой группе.",
                    )
                )
        return tuple(adjs)

    budget_val = None if goal.amount_unknown or goal.amount is None else float(goal.amount)
    budget_limited = bool(budget_val is not None and (verified_blocked or above_indicative))

    if len(ranked) < 2:
        if budget_limited and goal.kind_filter == "all":
            return GoalEvaluation(
                status="unconfirmed_budget",
                rate=rate,
                recommended_group=group,
                criterion=criterion,
                ranked_funds=(),
                comparable_count=comparable_cnt,
                considered_count=considered_cnt,
                drawdown_date=day_text(dd_ref_date),
                rule_trace=tuple(trace),
                blocking_reason=(
                    f"При сумме {_format_rub(goal.amount)} в группе «{GROUPS[group]}» пока не подтверждён порог входа — ориентиры пая начинаются выше."
                ),
                missing_data_notes=tuple(missing_notes),
                fund_min_notes=fund_min_notes,
                adjustments=_suggest_budget_adjustments(),
                tradeoffs=(),
                simple_example="",
                educational_group=group,
                educational_funds=ranked or edu_funds,
                blocked_by_verified_min=blocked_labels,
                above_budget_indicative=indicative_above_labels,
                budget_availability_status="unconfirmed_budget",
                budget_rub=budget_val,
            )
        adjustments = ()
        if goal.kind_filter != "all":
            adjustments = (
                AdjustmentSuggestion(
                    field="kind_filter",
                    label="Показать все типы фондов (БПИФ и ОПИФ)",
                    new_value="all",
                    preview_rate_text=rate.cagr_display or "без расчёта",
                    reason=f"В группе «{GROUPS[group]}» при фильтре «{goal.kind_filter}» недостаточно сопоставимых фондов в снимке из {len(funds)} фондов.",
                ),
            )
        return GoalEvaluation(
            status="no_match_filter",
            rate=rate,
            recommended_group=group,
            criterion=criterion,
            ranked_funds=(),
            comparable_count=comparable_cnt,
            considered_count=considered_cnt,
            drawdown_date=day_text(dd_ref_date),
            rule_trace=tuple(trace),
            blocking_reason=(
                f"В выбранном срезе («{GROUPS[group]}», тип: {goal.kind_filter}) недостаточно вариантов, "
                f"прошедших фильтр и сопоставимость по критерию «{CRITERIA[criterion]}»."
            ),
            missing_data_notes=tuple(missing_notes),
            fund_min_notes=fund_min_notes,
            adjustments=adjustments,
            tradeoffs=(),
            simple_example="",
            educational_group=group,
            educational_funds=edu_funds,
            blocked_by_verified_min=blocked_labels,
            above_budget_indicative=indicative_above_labels,
            budget_availability_status="unconfirmed_budget" if budget_val is not None else "unknown_budget",
            budget_rub=budget_val,
        )

    # Check if entered amount lacks ANY confirmed minimum in ranked funds while peers in group are above budget
    if budget_val is not None:
        statuses = [fund_min_notes[f.id]["status"] for f in ranked]
        has_confirmed = any(s == "confirmed_ok" for s in statuses)
        if not has_confirmed and above_indicative:
            return GoalEvaluation(
                status="unconfirmed_budget",
                rate=rate,
                recommended_group=group,
                criterion=criterion,
                ranked_funds=(),
                comparable_count=comparable_cnt,
                considered_count=considered_cnt,
                drawdown_date=day_text(dd_ref_date),
                rule_trace=tuple(trace),
                blocking_reason=(
                    f"При сумме {_format_rub(goal.amount)} в группе «{GROUPS[group]}» нет фондов с подтверждённым минимумом входа в рамках бюджета."
                ),
                missing_data_notes=tuple(missing_notes),
                fund_min_notes=fund_min_notes,
                adjustments=_suggest_budget_adjustments(),
                tradeoffs=(),
                simple_example="",
                educational_group=group,
                educational_funds=ranked,
                blocked_by_verified_min=blocked_labels,
                above_budget_indicative=indicative_above_labels,
                budget_availability_status="unconfirmed_budget",
                budget_rub=budget_val,
            )

    if len(eligible_pool) > comparable_cnt:
        missing_dd = [
            f.label for f in eligible_pool
            if f.drawdown is None or f.drawdown_months != 36 or f.drawdown_date != dd_ref_date
        ]
        if criterion == "drawdown" and missing_dd:
            missing_notes.append(
                f"Исключены из сравнения по 36-мес. просадке без сопоставимой даты: {len(missing_dd)}."
            )
    if criterion == "fee" and q_trace.get("incomparable_secondary"):
        missing_notes.append(
            f"Для {len(q_trace['incomparable_secondary'])} из {comparable_cnt} фондов с расходами дополнительная просадка за 36 мес. "
            f"на дату {day_text(dd_ref_date) or snapshot_date} отсутствует или за другой период — к 0% она не приравнена."
        )

    example_amt = Decimal(str(goal.amount)) if not goal.amount_unknown and goal.amount else Decimal("100000")
    tradeoffs = build_tradeoff_summary(ranked, list(ranked), criterion)
    simple_example = build_simple_example(ranked, criterion, example_amt)
    tradeoff_by_id = {t["id"]: t for t in tradeoffs}

    avail_status = (
        "unknown_budget" if budget_val is None
        else "confirmed" if any(fund_min_notes[f.id]["status"] == "confirmed_ok" for f in ranked)
        else "unverified_only"
    )
    checked_conds = [p for p in (
        f"взнос {_format_rub(goal.amount)}" if not goal.amount_unknown and goal.amount is not None else "",
        f"цель {_format_rub(goal.target)}" if not goal.target_skipped and goal.target is not None else "",
        f"срок {goal.months} мес." if not goal.months_unknown and goal.months is not None else "",
        f"риск: {RISK_OPTIONS.get(goal.risk_tolerance, goal.risk_tolerance)}" if goal.risk_tolerance and goal.risk_tolerance != "unknown" else "",
        f"доступ: {LIQUIDITY_OPTIONS.get(goal.liquidity, goal.liquidity)}" if goal.liquidity and goal.liquidity != "unknown" else "",
        f"приоритет: {CRITERIA[criterion]}",
    ) if p]
    unknown_conds = [p for p in (
        "сумма взноса" if goal.amount_unknown or goal.amount is None else "",
        "целевая сумма" if goal.target_skipped or goal.target is None else "",
        "срок вложения" if goal.months_unknown or goal.months is None else "",
        "отношение к колебаниям" if not goal.risk_tolerance or goal.risk_tolerance == "unknown" else "",
        "доступность до срока" if not goal.liquidity or goal.liquidity == "unknown" else "",
        "подтверждённый минимум входа в части карточек" if avail_status != "confirmed" else "",
    ) if p]
    exclusions: list[str] = []
    if verified_blocked:
        exclusions.append(f"подтверждённый минимум выше взноса ({len(verified_blocked)})")
    if above_indicative:
        exclusions.append(f"ориентир пая выше взноса ({len(above_indicative)})")
    if q_trace.get("excluded_primary_count"):
        exclusions.append(f"нет сопоставимого основного показателя ({q_trace['excluded_primary_count']})")
    if q_trace.get("incomparable_secondary"):
        exclusions.append(f"нет сопоставимой 36-мес. просадки/расходов на общую дату ({len(q_trace['incomparable_secondary'])})")

    selected_reasons = []
    for item in q_trace.get("selected_details") or []:
        tr = tradeoff_by_id.get(item["id"]) or {}
        selected_reasons.append({
            **item,
            "min_status": fund_min_notes[item["id"]]["status"],
            "tradeoff": f"{tr.get('gain', '')} {tr.get('sacrifice', '')}".strip(),
        })

    sel_explanation = {
        "status": "matched",
        "snapshot_date": snapshot_date,
        "group": group,
        "group_name": GROUPS.get(group, ""),
        "criterion": criterion,
        "drawdown_date": day_text(dd_ref_date),
        "stage_counts": {
            "catalog_total": len(funds),
            "kind_filtered": len(filtered_by_kind),
            "in_group": len(in_group),
            "passed_minimum": len(eligible_pool),
            "comparable": comparable_cnt,
            "secondary_comparable": q_trace.get("secondary_comparable_count", 0),
            "selected": len(ranked),
        },
        "exclusions": exclusions,
        "checked_conditions": checked_conds,
        "unknown_conditions": unknown_conds,
        "selected_reasons": selected_reasons,
        "closest_alternative": q_trace.get("closest_alternative"),
        "strict_cheapest_first_three": q_trace.get("strict_cheapest_first_three"),
        "budget_availability_status": avail_status,
    }
    return GoalEvaluation(
        status="matched",
        rate=rate,
        recommended_group=group,
        criterion=criterion,
        ranked_funds=ranked,
        comparable_count=comparable_cnt,
        considered_count=considered_cnt,
        drawdown_date=day_text(dd_ref_date),
        rule_trace=tuple(trace),
        blocking_reason="",
        missing_data_notes=tuple(missing_notes),
        fund_min_notes=fund_min_notes,
        adjustments=(),
        tradeoffs=tradeoffs,
        simple_example=simple_example,
        educational_group=group,
        educational_funds=edu_funds,
        blocked_by_verified_min=blocked_labels,
        above_budget_indicative=indicative_above_labels,
        budget_availability_status=avail_status,
        budget_rub=budget_val,
        selection_explanation=sel_explanation,
    )


def explain_fund_in_goal(
    goal: GoalInput,
    funds: tuple[Fund, ...],
    fund_id: str,
) -> dict[str, Any]:
    """Explain accurately why a specific fund entered or did not enter the current goal selection."""
    target = next((f for f in funds if f.id == str(fund_id)), None)
    if target is None:
        return {
            "found": False,
            "outcome": "not_found",
            "stage": "not_found",
            "reason": "Фонд с таким идентификатором не найден в текущем снимке каталога.",
        }

    ev = evaluate_goal(goal, funds)
    crit = ev.criterion if ev.criterion in CRITERIA else "drawdown"
    group = ev.recommended_group
    snapshot_date = day_text(max(f.checked_on for f in funds))
    base: dict[str, Any] = {
        "found": True,
        "fund_id": target.id,
        "label": target.label,
        "name": target.name,
        "ticker": target.ticker,
        "kind": target.kind,
        "manager": target.manager,
        "group": target.group,
        "group_name": GROUPS.get(target.group, target.group),
        "recommended_group": group,
        "recommended_group_name": GROUPS.get(group, group),
        "criterion": crit,
        "criterion_name": CRITERIA[crit],
        "fee_text": percent(target.fee),
        "drawdown_text": percent(target.drawdown),
        "drawdown_months": target.drawdown_months,
        "drawdown_date": day_text(target.drawdown_date),
        "stars": target.stars,
        "snapshot_date": snapshot_date,
    }

    ranked_ids = [f.id for f in ev.ranked_funds]
    if target.id in ranked_ids:
        pos = ranked_ids.index(target.id) + 1
        return {
            **base,
            "outcome": "already_selected",
            "stage": "selected",
            "rank": pos,
            "comparable_count": ev.comparable_count,
            "reason": (
                f"**{target.label}** уже входит в текущий подбор (#{pos} в группе "
                f"«{GROUPS.get(group, group)}» по приоритету «{CRITERIA[crit]}»)."
            ),
        }

    if ev.rate.status == "invalid":
        return {
            **base,
            "outcome": "excluded",
            "stage": "input",
            "reason": "Параметры цели содержат ошибку ввода — подбор ещё не построен.",
        }

    if goal.risk_tolerance == "none":
        return {
            **base,
            "outcome": "excluded",
            "stage": "risk_none",
            "reason": (
                "Подбор полностью остановлен: вы указали «Не готов к любому снижению», "
                "а ни один паевой фонд не гарантирует отсутствие убытка."
            ),
        }

    if ev.rate.status == "overflow" or (
        ev.rate.status == "ok"
        and ev.rate.cagr_percent is not None
        and ev.rate.cagr_percent > HIGH_RATE_WARNING_THRESHOLD_PCT
    ):
        return {
            **base,
            "outcome": "excluded",
            "stage": "rate_threshold",
            "reason": (
                f"Подбор остановлен для всех фондов: требуемый темп ({ev.rate.cagr_display}) "
                f"превышает ориентирный порог предупреждения {int(HIGH_RATE_WARNING_THRESHOLD_PCT)}% в год."
            ),
        }

    if ev.status == "incomplete":
        return {
            **base,
            "outcome": "excluded",
            "stage": "incomplete",
            "reason": "Подбор ещё не сформирован: не заданы ни сумма взноса, ни срок вложения.",
        }

    if goal.kind_filter != "all" and target.kind != goal.kind_filter:
        return {
            **base,
            "outcome": "excluded",
            "stage": "kind_filter",
            "reason": (
                f"**{target.label}** отсеян фильтром типа покупки: сейчас выбран «{goal.kind_filter}», "
                f"а этот фонд — {target.kind}."
            ),
        }

    if target.group != group:
        reason_tail = f"для ваших условий (срок и отношение к колебаниям) отобрана группа «{GROUPS.get(group, group)}»"
        if goal.goal_kind == "cushion":
            reason_tail = f"для финансовой подушки и быстрого доступа выбрана группа «{GROUPS.get(group, group)}»"
        elif goal.liquidity == "anytime":
            reason_tail = f"при условии быстрого доступа к деньгам выбрана группа «{GROUPS.get(group, group)}»"
        elif not goal.months_unknown and goal.months is not None and goal.months < 12:
            reason_tail = f"для короткого срока ({goal.months} мес.) выбрана группа «{GROUPS.get(group, group)}»"
        return {
            **base,
            "outcome": "excluded",
            "stage": "group",
            "reason": (
                f"**{target.label}** относится к группе «{GROUPS.get(target.group, target.group)}», "
                f"а {reason_tail}."
            ),
        }

    min_info = ev.fund_min_notes.get(target.id) or _classify_fund_minimum(
        target, None if goal.amount_unknown else goal.amount, goal.amount_unknown
    )
    if min_info["status"] == "confirmed_blocked":
        return {
            **base,
            "outcome": "excluded",
            "stage": "minimum_confirmed",
            "reason": f"**{target.label}** не прошёл порог входа: {min_info['text']}",
        }
    if min_info["status"] == "indicative_above":
        return {
            **base,
            "outcome": "excluded",
            "stage": "minimum_indicative",
            "reason": f"**{target.label}** не включён по бюджету: {min_info['text']}",
        }

    filtered_by_kind = tuple(
        f for f in funds if goal.kind_filter == "all" or f.kind == goal.kind_filter
    )
    in_group = tuple(f for f in filtered_by_kind if f.group == group)
    eligible_pool = tuple(
        f for f in in_group
        if (ev.fund_min_notes.get(f.id) or {}).get("status") not in {"confirmed_blocked", "indicative_above"}
    )
    ordered, _, comparable_cnt, dd_ref_date, q_trace = _select_quality_goal_funds_with_trace(
        eligible_pool, group, crit
    )

    if crit == "fee" and (target.fee is None or target.fee < 0):
        return {
            **base,
            "outcome": "missing_data",
            "stage": "missing_fee",
            "comparable_count": comparable_cnt,
            "reason": (
                f"**{target.label}** исключён из сопоставления по расходам: "
                f"в снимке от {snapshot_date} нет данных о фактических расходах за год."
            ),
        }

    if crit == "drawdown":
        if target.drawdown is None or target.drawdown < 0:
            return {
                **base,
                "outcome": "missing_data",
                "stage": "missing_drawdown",
                "comparable_count": comparable_cnt,
                "reason": (
                    f"**{target.label}** исключён из сопоставления по просадке: "
                    f"в снимке от {snapshot_date} историческая просадка отсутствует."
                ),
            }
        if target.drawdown_months != 36:
            period_label = f"за {target.drawdown_months} мес." if target.drawdown_months else "без указания 36-месячного периода"
            return {
                **base,
                "outcome": "excluded",
                "stage": "window_24m_vs_36m",
                "comparable_count": comparable_cnt,
                "reason": (
                    f"**{target.label}** не сопоставляется на равных: в снимке указана просадка {period_label}, "
                    "а подбор сравнивает строго 36-месячную просадку и не подменяет период."
                ),
            }
        if dd_ref_date is not None and target.drawdown_date != dd_ref_date:
            return {
                **base,
                "outcome": "missing_data",
                "stage": "drawdown_date_mismatch",
                "comparable_count": comparable_cnt,
                "drawdown_reference_date": day_text(dd_ref_date),
                "reason": (
                    f"**{target.label}** не прошёл проверку единой даты: просадка указана на {day_text(target.drawdown_date)}, "
                    f"а группа сравнивается на общую дату {day_text(dd_ref_date)}."
                ),
            }

    scored_ids = q_trace.get("scored_ids") or []
    if target.id in scored_ids:
        rank_pos = scored_ids.index(target.id) + 1
        holder = (q_trace.get("uk_skip_holders") or {}).get(target.id, "")
        sc_bd = (q_trace.get("score_map") or {}).get(target.id) or {}
        cutoff_id = q_trace.get("cutoff_fund_id") or ""
        cutoff_fund = next((f for f in ordered if f.id == cutoff_id), ordered[-1] if ordered else None)
        cutoff_label = cutoff_fund.label if cutoff_fund else ""
        if holder:
            return {
                **base,
                "outcome": "below_cutoff",
                "stage": "skipped_by_uk",
                "rank": rank_pos,
                "comparable_count": comparable_cnt,
                "uk_holder": holder,
                "cutoff_label": cutoff_label,
                "reason": (
                    f"**{target.label}** занял {rank_pos}-е место из {comparable_cnt} в группе "
                    f"(расходы {percent(target.fee)}, 36-мес. просадка {percent(target.drawdown)}), "
                    f"но отложен правилом разнообразия УК: в тройку уже вошёл фонд **{holder}** той же УК «{target.manager}»."
                ),
            }

        extra_bits = [f"расходы {percent(target.fee)}", f"просадка {percent(target.drawdown)}"]
        if target.stars is not None:
            extra_bits.append(f"рейтинг {target.stars}★")
        if sc_bd.get("secondary_note"):
            extra_bits.append(sc_bd["secondary_note"])
        cutoff_bit = ""
        if cutoff_fund is not None:
            cutoff_bit = (
                f" В итоговую тройку замыкающим вошёл **{cutoff_fund.label}** "
                f"(расходы {percent(cutoff_fund.fee)}, просадка {percent(cutoff_fund.drawdown)})."
            )
        return {
            **base,
            "outcome": "below_cutoff",
            "stage": "rank_below_3",
            "rank": rank_pos,
            "comparable_count": comparable_cnt,
            "cutoff_label": cutoff_label,
            "reason": (
                f"**{target.label}** соответствует группе, но занял {rank_pos}-е место из {comparable_cnt} "
                f"по итоговому рейтингу ({', '.join(extra_bits)}). В подбор попадают первые 3 фонда.{cutoff_bit}"
            ),
        }

    return {
        **base,
        "outcome": "excluded",
        "stage": "insufficient_comparable",
        "comparable_count": comparable_cnt,
        "reason": (
            f"В группе «{GROUPS.get(group, group)}» недостаточно сопоставимых фондов ({comparable_cnt}) "
            f"по критерию «{CRITERIA[crit]}» для формирования итоговой тройки."
        ),
    }
