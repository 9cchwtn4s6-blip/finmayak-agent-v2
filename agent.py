"""Stateful multi-turn conversational agent with validated server actions."""

from __future__ import annotations

import math
import re
import threading
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from catalog import CRITERIA, GROUPS, Fund, compare_selected, day_text, percent
from dialogue import GUARANTEE_REPLY, TOPICS
from guardrails import authorize_tool_call, resolve_role
from planner import (
    GOAL_KINDS,
    LIQUIDITY_OPTIONS,
    RISK_OPTIONS,
    GoalInput,
    evaluate_goal as run_goal_eval,
    explain_fund_in_goal,
)


_TOOL_RECORDER = threading.local()


class _ToolDenied(Exception):
    pass


def _require_action(action: str) -> None:
    role = getattr(_TOOL_RECORDER, "role", None)
    if role and not authorize_tool_call(role, action):
        raise _ToolDenied


def _note_tool(name: str, action: str) -> None:
    _require_action(action)
    tools = getattr(_TOOL_RECORDER, "tools", None)
    if isinstance(tools, list) and name and name not in tools:
        tools.append(name)


def _note_policy_action(name: str) -> None:
    _require_action(name)
    actions = getattr(_TOOL_RECORDER, "actions", None)
    if isinstance(actions, list) and name and name not in actions:
        actions.append(name)


_IGNORED_LATIN_TOKENS = {"ETF", "API", "TTS", "RUB", "USD", "RUS", "BPIF", "OPIF", "EMAIL", "PHONE", "SECRET", "CARD"}

_WORD_NUMBERS: dict[str, float] = {
    "один": 1.0,
    "одного": 1.0,
    "одна": 1.0,
    "одну": 1.0,
    "полгода": 0.5,
    "полтора": 1.5,
    "полторы": 1.5,
    "два": 2.0,
    "две": 2.0,
    "пару": 2.0,
    "пара": 2.0,
    "три": 3.0,
    "четыре": 4.0,
    "пять": 5.0,
    "шесть": 6.0,
    "семь": 7.0,
    "восемь": 8.0,
    "девять": 9.0,
    "десять": 10.0,
    "одиннадцать": 11.0,
    "двенадцать": 12.0,
}

_NUM_WORDS_ALT = "|".join(sorted(_WORD_NUMBERS, key=len, reverse=True))
_CONVERSATION_ACTIONS = {
    "compare_cleared", "compare_funds", "compare_updated", "clarify",
    "clarify_risk_numeric", "confirm_parse", "continue", "evaluate_goal",
    "explain_metric", "explain_selection", "get_fund_details", "guarantee_warning",
    "reset_goal", "search_funds", "start_goal", "ticker_not_found",
}


@dataclass(frozen=True)
class AgentState:
    goal: str = ""
    amount_rub: float | None = None
    target_rub: float | None = None
    horizon_months: int | None = None
    amount_unknown: bool = False
    target_skipped: bool = False
    months_unknown: bool = False
    liquidity: str = ""
    risk_tolerance: str = ""
    criterion: str = "fee"
    fund_ids: tuple[str, ...] = ()
    last_ordered_ids: tuple[str, ...] = ()
    manual_compare_ids: tuple[str, ...] = ()
    last_search_ids: tuple[str, ...] = ()
    focused_fund_id: str = ""
    snapshot_date: str = ""
    paused: bool = False
    educational_only: bool = False
    preliminary: bool = False
    awaiting_slot: str = ""
    pending_action: dict[str, Any] = field(default_factory=dict)
    last_rate_pct: float | None = None
    last_group: str = ""
    last_action: str = ""
    last_turn_diff: dict[str, Any] = field(default_factory=dict)
    profile_version: int = 1
    result_id: str = ""
    catalog_revision: int = 0

    @classmethod
    def from_dict(
        cls,
        raw: dict[str, Any] | None,
        *,
        default_snapshot_date: str = "",
        valid_ids: set[str] | frozenset[str] | None = None,
    ) -> "AgentState":
        if not isinstance(raw, dict):
            return cls(snapshot_date=default_snapshot_date)

        def _num(val: Any) -> float | None:
            if val is None or val == "" or isinstance(val, bool):
                return None
            try:
                f = float(val)
                return f if math.isfinite(f) and f > 0 else None
            except (TypeError, ValueError, OverflowError):
                return None

        def _int(val: Any) -> int | None:
            if val is None or val == "" or isinstance(val, bool):
                return None
            try:
                i = int(val)
                return i if i > 0 else None
            except (TypeError, ValueError, OverflowError):
                return None

        def _choice(field_name: str, values) -> str:
            value = raw.get(field_name)
            return value if isinstance(value, str) and value in values else ""

        def _ids(field_name: str) -> tuple[str, ...]:
            values = raw.get(field_name)
            if not isinstance(values, (list, tuple)):
                return ()
            out = []
            for value in values:
                if type(value) in (str, int):
                    s = str(value)
                    if re.fullmatch(r"[0-9]{1,10}", s) and (valid_ids is None or s in valid_ids):
                        if s not in out:
                            out.append(s)
            return tuple(out[:5])

        crit = str(raw.get("criterion") or "fee")
        if crit not in CRITERIA:
            crit = "fee"

        focused = raw.get("focused_fund_id")
        if isinstance(focused, str) and re.fullmatch(r"[0-9]{1,10}", focused) and (valid_ids is None or focused in valid_ids):
            pass
        else:
            focused = ""
        pending = raw.get("pending_action") if isinstance(raw.get("pending_action"), dict) else {}
        raw_diff = raw.get("last_turn_diff") if isinstance(raw.get("last_turn_diff"), dict) else {}
        diff = {k: raw_diff[k] for k in ("criterion", "changed", "kept", "reset") if k in raw_diff}
        slot = str(raw.get("awaiting_slot") or "")
        if slot not in {"", "goal", "horizon", "risk_tolerance", "liquidity", "amount", "confirmation"}:
            slot = ""
        pver = _int(raw.get("profile_version")) or 1
        cat_rev = _int(raw.get("catalog_revision")) or 0
        raw_res_id = str(raw.get("result_id") or "")
        clean_res_id = raw_res_id if re.fullmatch(r"[a-z]{2,12}-[0-9]{1,10}", raw_res_id) else ""

        return cls(
            goal=_choice("goal", GOAL_KINDS),
            amount_rub=_num(raw.get("amount_rub")),
            target_rub=_num(raw.get("target_rub")),
            horizon_months=_int(raw.get("horizon_months")),
            amount_unknown=bool(raw.get("amount_unknown", False)),
            target_skipped=bool(raw.get("target_skipped", False)),
            months_unknown=bool(raw.get("months_unknown", False)),
            liquidity=_choice("liquidity", LIQUIDITY_OPTIONS),
            risk_tolerance=_choice("risk_tolerance", RISK_OPTIONS),
            criterion=crit,
            fund_ids=_ids("fund_ids"),
            last_ordered_ids=_ids("last_ordered_ids"),
            manual_compare_ids=_ids("manual_compare_ids"),
            last_search_ids=_ids("last_search_ids"),
            focused_fund_id=focused,
            snapshot_date=default_snapshot_date or str(raw.get("snapshot_date") or ""),
            paused=bool(raw.get("paused", False)),
            educational_only=bool(raw.get("educational_only", False)),
            preliminary=bool(raw.get("preliminary", False)),
            awaiting_slot=slot,
            pending_action={"confirm": True} if pending else {},
            last_rate_pct=_num(raw.get("last_rate_pct")),
            last_group=_choice("last_group", GROUPS),
            last_action=_choice("last_action", _CONVERSATION_ACTIONS),
            last_turn_diff=diff,
            profile_version=pver,
            result_id=clean_res_id,
            catalog_revision=cat_rev,
        )


# --- Restricted Server Actions ---

def action_search_funds(
    funds: tuple[Fund, ...],
    query: str,
    *,
    group: str = "",
    limit: int = 6,
) -> dict[str, Any]:
    _note_tool("catalog.search_funds", "search_funds")
    needle = query.casefold().replace("ё", "е").strip()
    if not needle and not group:
        return {"matches": [], "count": 0, "reason": "Пустой запрос поиска."}

    candidates = [f for f in funds if not group or f.group == group]
    if needle:
        scored: list[tuple[int, Fund]] = []
        for f in candidates:
            t_cf = f.ticker.casefold()
            n_cf = f.name.casefold().replace("ё", "е")
            m_cf = f.manager.casefold().replace("ё", "е")
            g_cf = GROUPS.get(f.group, "").casefold().replace("ё", "е")
            if t_cf == needle or f.id == needle:
                scored.append((0, f))
            elif t_cf.startswith(needle):
                scored.append((1, f))
            elif needle in n_cf or needle in m_cf or needle in g_cf:
                scored.append((2, f))
        scored.sort(key=lambda item: (item[0], item[1].name.casefold()))
        matched = [f for _, f in scored]
    else:
        matched = sorted(candidates, key=lambda f: f.name.casefold())

    return {
        "count": len(matched),
        "matches": [
            {
                "id": f.id,
                "label": f.label,
                "name": f.name,
                "ticker": f.ticker,
                "group": f.group,
                "group_name": GROUPS.get(f.group, f.group),
                "kind": f.kind,
                "fee_text": percent(f.fee),
                "drawdown_text": percent(f.drawdown),
                "source": f.source,
            }
            for f in matched[:limit]
        ],
    }


def action_get_fund_details(funds: tuple[Fund, ...], fund_ref: str) -> dict[str, Any]:
    _note_tool("catalog.lookup_fund", "get_fund_details")
    ref = str(fund_ref).strip()
    by_id = {f.id: f for f in funds}
    fund = by_id.get(ref)
    if not fund:
        ref_cf = ref.casefold()
        fund = next((f for f in funds if f.ticker and f.ticker.casefold() == ref_cf), None)
    if not fund:
        search = action_search_funds(funds, ref, limit=5)
        if search["count"] == 1:
            fund = by_id[search["matches"][0]["id"]]
        elif search["count"] > 1:
            return {"found": False, "ambiguous": True, "candidates": search["matches"]}
        else:
            return {"found": False, "ambiguous": False, "reason": f"Фонд «{ref}» не найден в снимке."}

    missing: list[str] = []
    if fund.fee is None:
        missing.append("фактические расходы за год")
    if fund.drawdown is None:
        missing.append("историческая просадка за 36 мес.")
    if fund.annual_return is None:
        missing.append("доходность за 12 мес.")
    if not fund.min_amount_verified:
        missing.append(
            "подтверждённый минимум входа (указан ориентир цены пая или нет данных)"
            if fund.min_amount is not None
            else "минимальная сумма входа"
        )

    period_returns = {
        p: {"value": float(val), "text": percent(val, signed=True), "date": day_text(dt)}
        for p, (val, dt) in fund.period_return_map().items()
    }
    available_periods = list(fund.available_return_periods())

    return {
        "found": True,
        "id": fund.id,
        "label": fund.label,
        "name": fund.name,
        "ticker": fund.ticker,
        "kind": fund.kind,
        "group": fund.group,
        "group_name": GROUPS.get(fund.group, fund.group),
        "manager": fund.manager,
        "source": fund.source,
        "checked_on": day_text(fund.checked_on),
        "fee_text": percent(fund.fee),
        "fee_date": day_text(fund.fee_date),
        "drawdown_text": percent(fund.drawdown),
        "drawdown_months": fund.drawdown_months,
        "drawdown_date": day_text(fund.drawdown_date),
        "annual_return_text": percent(fund.annual_return, signed=True),
        "return_date": day_text(fund.return_date),
        "period_returns": period_returns,
        "available_periods": available_periods,
        "stars": fund.stars,
        "rating_kind": fund.rating_kind,
        "rating_date": day_text(fund.rating_date),
        "min_amount": float(fund.min_amount) if fund.min_amount is not None else None,
        "min_amount_verified": fund.min_amount_verified,
        "min_amount_basis": fund.min_amount_basis,
        "data_origin": getattr(fund, "data_origin", "snapshot"),
        "live_price_rub": float(fund.live_price_rub) if getattr(fund, "live_price_rub", None) is not None else None,
        "live_price_at": getattr(fund, "live_price_at", ""),
        "live_price_kind": fund.live_price_kind,
        "missing_fields": missing,
    }


def _serialize_ranked_fund(f: Fund, min_notes: dict[str, dict[str, str]]) -> dict[str, Any]:
    note_info = min_notes.get(f.id, {})
    return {
        "id": f.id,
        "label": f.label,
        "name": f.name,
        "ticker": f.ticker,
        "kind": f.kind,
        "group": f.group,
        "group_name": GROUPS.get(f.group, f.group),
        "fee": round(float(f.fee), 4) if f.fee is not None else None,
        "fee_text": percent(f.fee),
        "fee_date": day_text(f.fee_date),
        "drawdown": round(float(f.drawdown), 4) if f.drawdown is not None else None,
        "drawdown_text": percent(f.drawdown),
        "drawdown_months": f.drawdown_months,
        "drawdown_date": day_text(f.drawdown_date),
        "annual_return": round(float(f.annual_return), 4) if f.annual_return is not None else None,
        "annual_return_text": percent(f.annual_return, signed=True),
        "return_date": day_text(f.return_date),
        "source": f.source,
        "min_amount": float(f.min_amount) if f.min_amount is not None else None,
        "min_amount_verified": f.min_amount_verified,
        "min_status": note_info.get("status", "missing"),
        "min_note": note_info.get("text", ""),
        "stars": f.stars,
    }


def _plural_variants(n: int) -> str:
    if 11 <= n % 100 <= 14:
        return "вариантов"
    if n % 10 == 1:
        return "вариант"
    if 2 <= n % 10 <= 4:
        return "варианта"
    return "вариантов"


def _goal_match_summary_line(eval_data: dict[str, Any], preliminary: bool) -> str:
    count = len(eval_data.get("ranked_funds") or ())
    group_name = eval_data.get("recommended_group_name") or ""
    word = _plural_variants(count)
    if preliminary:
        return f"Предварительно подходят {count} {word} из группы «{group_name}» — собрал их в карточке ниже."
    return f"Подобрал {count} {word} в группе «{group_name}» — детали в карточке ниже."


def action_evaluate_goal(
    state: AgentState,
    funds: tuple[Fund, ...],
    *,
    defer_funds: bool = False,
    preliminary: bool = False,
) -> tuple[AgentState, dict[str, Any]]:
    _note_tool("goal.evaluate", "evaluate_goal")
    goal_input = GoalInput(
        goal_kind=state.goal or "save",
        amount=state.amount_rub,
        amount_unknown=state.amount_unknown or (state.amount_rub is None),
        target=state.target_rub,
        target_skipped=state.target_skipped or (state.target_rub is None),
        months=state.horizon_months,
        months_unknown=state.months_unknown or (state.horizon_months is None),
        liquidity=state.liquidity,
        risk_tolerance=state.risk_tolerance,
        criterion=state.criterion,
    )
    ev = run_goal_eval(goal_input, funds)

    if defer_funds and (ev.status == "matched" or (ev.status == "incomplete" and not (state.amount_unknown and state.months_unknown))):
        ranked_tuple = ()
        eff_status = "collecting"
    else:
        ranked_tuple = ev.ranked_funds
        eff_status = ev.status

    new_ver = state.profile_version + 1
    res_id = f"eval-{new_ver}"

    # Do NOT retain stale prior recommendations in fund_ids / last_ordered_ids when no_match / collecting / unconfirmed_budget
    if eff_status == "matched" and ranked_tuple:
        ordered_ids = tuple(f.id for f in ranked_tuple)
        active_fund_ids = ordered_ids
    else:
        ordered_ids = ()
        active_fund_ids = ()

    saved_manual = []
    if len(state.manual_compare_ids) >= 2:
        by_id = {f.id: f for f in funds}
        saved_manual = [
            {"id": fid, "label": by_id[fid].label}
            for fid in state.manual_compare_ids if fid in by_id
        ]

    next_state = replace(
        state,
        last_rate_pct=ev.rate.cagr_percent,
        last_group=ev.recommended_group or state.last_group,
        last_ordered_ids=ordered_ids,
        fund_ids=active_fund_ids,
        last_search_ids=(),
        focused_fund_id="",
        preliminary=preliminary if eff_status == "matched" else False,
        last_action="evaluate_goal",
        profile_version=new_ver,
        result_id=res_id,
    )
    return next_state, {
        "result_id": res_id,
        "profile_version": new_ver,
        "status": eff_status,
        "planner_status": ev.status,
        "preliminary": next_state.preliminary,
        "educational_only": state.educational_only,
        "budget_rub": ev.budget_rub if ev.budget_rub is not None else state.amount_rub,
        "budget_availability_status": ev.budget_availability_status,
        "blocked_by_verified_min": list(ev.blocked_by_verified_min),
        "above_budget_indicative": list(ev.above_budget_indicative),
        "rate_display": ev.rate.cagr_display,
        "rate_percent": ev.rate.cagr_percent,
        "rate_explanation": ev.rate.explanation,
        "rate_disclaimer": ev.rate.disclaimer,
        "recommended_group": ev.recommended_group,
        "recommended_group_name": GROUPS.get(ev.recommended_group, ""),
        "criterion": ev.criterion,
        "ranked_funds": [_serialize_ranked_fund(f, ev.fund_min_notes) for f in ranked_tuple],
        "considered_count": ev.considered_count,
        "blocking_reason": ev.blocking_reason,
        "rule_trace": list(ev.rule_trace),
        "missing_data_notes": list(ev.missing_data_notes),
        "adjustments": [asdict(a) for a in ev.adjustments],
        "educational_group": ev.educational_group,
        "educational_funds": [_serialize_ranked_fund(f, ev.fund_min_notes) for f in ev.educational_funds],
        "saved_manual_compare": saved_manual,
        "snapshot_date": day_text(max(f.checked_on for f in funds)),
        "selection_explanation": ev.selection_explanation,
    }


def action_compare_funds(
    state: AgentState,
    funds: tuple[Fund, ...],
    fund_ids: list[str] | tuple[str, ...],
    criterion: str,
    *,
    educational_only: bool = False,
) -> tuple[AgentState, dict[str, Any]]:
    crit = criterion if criterion in CRITERIA else state.criterion
    if crit != state.criterion:
        _require_action("update_preferences")
    _note_tool("catalog.compare", "compare_funds")
    clean_ids = tuple(dict.fromkeys(str(x) for x in fund_ids if any(f.id == str(x) for f in funds)))[:5]
    cmp_res = compare_selected(funds, clean_ids, crit)
    ordered_ids = tuple(f.id for f in cmp_res.ordered)
    new_ver = state.profile_version + 1
    res_id = f"cmp-{new_ver}"
    next_state = replace(
        state,
        criterion=crit,
        fund_ids=clean_ids,
        last_ordered_ids=ordered_ids,
        manual_compare_ids=clean_ids if len(clean_ids) >= 2 else state.manual_compare_ids,
        last_search_ids=(),
        focused_fund_id="",
        educational_only=educational_only,
        awaiting_slot="",
        last_action="compare_funds",
        profile_version=new_ver,
        result_id=res_id,
    )
    return next_state, {
        "result_id": res_id,
        "profile_version": new_ver,
        "criterion": crit,
        "educational_only": educational_only,
        "ordered": [
            {
                "id": f.id,
                "label": f.label,
                "name": f.name,
                "ticker": f.ticker,
                "kind": f.kind,
                "group": f.group,
                "group_name": GROUPS.get(f.group, f.group),
                "fee": round(float(f.fee), 4) if f.fee is not None else None,
                "fee_text": percent(f.fee),
                "fee_date": day_text(f.fee_date),
                "drawdown": round(float(f.drawdown), 4) if f.drawdown is not None else None,
                "drawdown_text": percent(f.drawdown),
                "drawdown_months": f.drawdown_months,
                "drawdown_date": day_text(f.drawdown_date),
                "annual_return": round(float(f.annual_return), 4) if f.annual_return is not None else None,
                "annual_return_text": percent(f.annual_return, signed=True),
                "return_date": day_text(f.return_date),
                "min_amount": float(f.min_amount) if f.min_amount is not None else None,
                "min_amount_verified": f.min_amount_verified,
                "stars": f.stars,
                "source": f.source,
            }
            for f in cmp_res.ordered
        ],
        "comparable_ids": list(cmp_res.comparable_ids),
        "headline": cmp_res.headline,
        "warnings": list(cmp_res.warnings),
        "tradeoffs": list(cmp_res.tradeoffs),
        "simple_example": cmp_res.simple_example,
        "drawdown_reference_date": day_text(cmp_res.drawdown_reference_date),
    }


def action_explain_metric(topic: str, funds: tuple[Fund, ...], fund_ids: tuple[str, ...] = ()) -> dict[str, Any]:
    _note_tool("knowledge.explain_metric", "explain_metric")
    text = TOPICS.get(topic, TOPICS["fund"])
    return {"topic": topic, "text": text, "fund_ids": list(fund_ids)}


def action_update_preferences(state: AgentState, patch: dict[str, Any]) -> AgentState:
    _note_policy_action("update_preferences")
    allowed: dict[str, Any] = {}
    if "goal" in patch and patch["goal"] in {"cushion", "save", "grow", "explore", ""}:
        allowed["goal"] = patch["goal"]
    if "amount_rub" in patch:
        val = patch["amount_rub"]
        if val is None or (isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val) and val > 0):
            allowed["amount_rub"] = float(val) if val is not None else None
            allowed["amount_unknown"] = val is None
    if "target_rub" in patch:
        val = patch["target_rub"]
        if val is None or (isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val) and val > 0):
            allowed["target_rub"] = float(val) if val is not None else None
            allowed["target_skipped"] = val is None
    if "horizon_months" in patch:
        val = patch["horizon_months"]
        if val is None or (isinstance(val, int) and not isinstance(val, bool) and val > 0):
            allowed["horizon_months"] = val
            allowed["months_unknown"] = val is None
    if "months_unknown" in patch and isinstance(patch["months_unknown"], bool):
        allowed["months_unknown"] = patch["months_unknown"]
        if patch["months_unknown"]:
            allowed["horizon_months"] = None
    if "amount_unknown" in patch and isinstance(patch["amount_unknown"], bool):
        allowed["amount_unknown"] = patch["amount_unknown"]
        if patch["amount_unknown"]:
            allowed["amount_rub"] = None
    if "liquidity" in patch and patch["liquidity"] in {"anytime", "rare", "locked", "unknown", ""}:
        allowed["liquidity"] = patch["liquidity"]
    if "risk_tolerance" in patch and patch["risk_tolerance"] in {"none", "low", "moderate", "high", "unknown", ""}:
        allowed["risk_tolerance"] = patch["risk_tolerance"]
        if patch["risk_tolerance"] == "none":
            allowed["paused"] = True
            allowed["educational_only"] = True
    if "criterion" in patch and patch["criterion"] in CRITERIA:
        allowed["criterion"] = patch["criterion"]
    if "paused" in patch and isinstance(patch["paused"], bool):
        allowed["paused"] = patch["paused"]
    if "educational_only" in patch and isinstance(patch["educational_only"], bool):
        allowed["educational_only"] = patch["educational_only"]
    if "awaiting_slot" in patch and isinstance(patch["awaiting_slot"], str):
        allowed["awaiting_slot"] = patch["awaiting_slot"]
    return replace(state, **allowed)


# --- Deterministic Multi-Turn NLU & Validation ---

def _parse_ru_number(raw: str, unit: str = "") -> float | None:
    cleaned = re.sub(r"[\s\u00a0]+", "", raw).replace(",", ".")
    try:
        val = float(cleaned)
    except ValueError:
        return None
    if not math.isfinite(val) or val <= 0:
        return None
    u = unit.casefold()
    if u.startswith("млрд") or u.startswith("миллиард"):
        val *= 1_000_000_000
    elif u.startswith("млн") or u.startswith("миллион"):
        val *= 1_000_000
    elif u.startswith("тыс") or u == "к":
        val *= 1_000
    return val if math.isfinite(val) and val > 0 else None


def _find_invalid_ranges(text: str) -> str | None:
    if re.search(r"(?:^|[\s(,])-\s*\d+(?:[.,]\d+)?\s*(?:тыс|млн|млрд|к|₽|руб|мес|год|лет)", text):
        return "Сумма взноса, целевая сумма и срок должны быть положительными. Пожалуйста, укажите значения больше нуля."
    if re.search(r"\b0+(?:[.,]0+)?\s*(?:₽|руб|тыс\.?\s*руб|мес|год|года|лет)\b", text):
        return "Нулевая сумма или нулевой срок не подходят для расчёта. Укажите положительную сумму и срок от 1 месяца."
    return None


@dataclass(frozen=True)
class _HorizonParse:
    months: int | None = None
    months_unknown: bool = False
    is_relative: bool = False
    missing_base: bool = False
    spans: tuple[tuple[int, int], ...] = ()


def _qty_from_token(tok: str | None) -> float | None:
    if not tok:
        return None
    t = tok.strip().casefold()
    if t in _WORD_NUMBERS:
        return _WORD_NUMBERS[t]
    try:
        return float(t.replace(",", "."))
    except ValueError:
        return None


def _extract_horizon_with_spans(text: str, current_months: int | None) -> _HorizonParse:
    spans: list[tuple[int, int]] = []

    rel_pat = (
        rf"(?:на\s+)?(?:(полтора|полторы|полгода|\d+(?:[.,]\d+)?|{_NUM_WORDS_ALT})\s*)?"
        rf"(год\w*|лет|мес\w*)\s+(дольше|больше|меньше|короче)"
    )
    rel = re.search(rel_pat, text)
    if rel:
        spans.append(rel.span())
        raw_qty = rel.group(1) or "1"
        unit = rel.group(2)
        direction = -1 if rel.group(3) in {"меньше", "короче"} else 1
        qty = _qty_from_token(raw_qty) or 1.0
        delta_months = round(qty * 12) if unit.startswith(("год", "лет")) or raw_qty == "полгода" else round(qty)
        if current_months is None:
            return _HorizonParse(months=None, is_relative=True, missing_base=True, spans=tuple(spans))
        return _HorizonParse(months=max(1, current_months + direction * delta_months), is_relative=True, spans=tuple(spans))

    half_yr = re.search(rf"(?:({_NUM_WORDS_ALT}|\d+)\s+)?(?:год\w*|лет)\s+с\s+половиной\b", text)
    if half_yr:
        spans.append(half_yr.span())
        y_qty = _qty_from_token(half_yr.group(1)) if half_yr.group(1) else 1.0
        return _HorizonParse(months=max(1, round(((y_qty or 1.0) + 0.5) * 12)), spans=tuple(spans))

    comp_pat = (
        rf"(?:(\d+(?:[.,]\d+)?|{_NUM_WORDS_ALT})\s+)?(?:год\w*|лет)\s+и\s+"
        rf"(?:(полгода|\d+|{_NUM_WORDS_ALT})\s*мес\w*|(полгода))"
    )
    comp = re.search(comp_pat, text)
    if comp:
        spans.append(comp.span())
        y_qty = _qty_from_token(comp.group(1)) if comp.group(1) else 1.0
        m_tok = comp.group(2) or comp.group(3)
        m_qty = 6.0 if m_tok == "полгода" else (_qty_from_token(m_tok) or 0.0)
        return _HorizonParse(months=max(1, round((y_qty or 1.0) * 12 + m_qty)), spans=tuple(spans))

    m_half = re.search(r"\bполтора\s+года\b|\bполторы\b|\bполгода\b", text)
    if m_half:
        spans.append(m_half.span())
        return _HorizonParse(months=18 if "полтор" in m_half.group(0) else 6, spans=tuple(spans))

    m_mes = re.search(rf"\b(\d+(?:[.,]\d+)?|{_NUM_WORDS_ALT})\s*мес\w*", text)
    if m_mes:
        spans.append(m_mes.span())
        qty = _qty_from_token(m_mes.group(1))
        if qty and qty > 0:
            return _HorizonParse(months=max(1, round(qty)), spans=tuple(spans))

    m_yrs = re.search(rf"(?:(\d+(?:[.,]\d+)?|{_NUM_WORDS_ALT})\s+)?\b(год|года|лет)\b", text)
    if m_yrs:
        before = text[max(0, m_yrs.start() - 22):m_yrs.start()]
        if not re.search(r"(?:доходност|расход|комисси|прибыл|результат)\w*\s*(?:за\s+)?$", before):
            spans.append(m_yrs.span())
            qty = _qty_from_token(m_yrs.group(1)) if m_yrs.group(1) else 1.0
            if qty and qty > 0:
                return _HorizonParse(months=max(1, round(qty * 12)), spans=tuple(spans))

    m_wks = re.search(rf"\b(\d+|{_NUM_WORDS_ALT})\s*недел\w*", text)
    if m_wks:
        spans.append(m_wks.span())
        qty = _qty_from_token(m_wks.group(1)) or 1.0
        return _HorizonParse(months=max(1, round(qty / 4)), spans=tuple(spans))

    return _HorizonParse()


def _extract_amounts(text: str, time_spans: tuple[tuple[int, int], ...]) -> tuple[float | None, float | None, bool]:
    chars = list(text)
    for start, end in time_spans:
        for idx in range(start, min(end, len(chars))):
            chars[idx] = " "
    masked = "".join(chars)

    # Support numeric values AND "1 миллиард" / "один миллиард"
    text_billion = re.sub(r"\b(\d+|один|два|три|пять)\s+(миллиард\w*|млрд\.?)", r"\1 млрд", masked)
    masked_clean = text_billion

    num_pat = r"(\d+(?:[\s\u00a0]\d{3})*(?:[.,]\d+)?)\s*(млрд\.?|миллиард\w*|млн\.?|миллион\w*|тыс\.?|тысяч[аи]?|к)?(?:\s*(?:₽|руб\w*))?"
    matches = list(re.finditer(num_pat, masked_clean))

    money_vals: list[tuple[int, float, bool]] = []
    for m in matches:
        after = masked_clean[m.end():m.end() + 14]
        before = masked_clean[max(0, m.start() - 14):m.start()]
        if re.match(r"^\s*(?:мес|год|лет|года|недел|дн|%)", after):
            continue
        if re.search(r"(?:номер|id|#)\s*$", before):
            continue
        has_unit = bool(m.group(2) or "₽" in m.group(0) or "руб" in m.group(0))
        if m.group(1).strip() in {"1", "2", "3", "4", "5", "6", "7", "8", "9"} and not has_unit:
            if not re.search(r"(?:влож|взнос|сумм|хоч|получить|у меня|есть|полож|до|→|с|из)", before + after):
                continue
        val = _parse_ru_number(m.group(1), m.group(2) or "")
        if val is not None:
            money_vals.append((m.start(), val, has_unit))

    if not money_vals:
        return None, None, False

    if len(money_vals) == 1 and not money_vals[0][2] and money_vals[0][1] < 500:
        if re.fullmatch(r"\s*\d+\s+(?:на|для|к)\s+\d+\s*", text) or (not time_spans and "₽" not in text and "руб" not in text):
            return money_vals[0][1], None, True

    if len(money_vals) >= 2:
        return money_vals[0][1], money_vals[1][1], False

    pos, val, _ = money_vals[0]
    ctx_before = masked_clean[max(0, pos - 24):pos]
    if re.search(r"хоч|цел|получ|накоп|собрать\s+до|вырасти\s+до|сниз\w*\s+цел\w*\s+до", ctx_before):
        return None, val, False
    return val, None, False


def _extract_tickers_and_unknown(message: str, funds: tuple[Fund, ...]) -> tuple[list[str], list[str]]:
    upper_tokens = re.findall(r"\b[A-Z]{2,8}\b", message.upper())
    by_ticker = {f.ticker.upper(): f.id for f in funds if f.ticker}
    found: list[str] = []
    unknown: list[str] = []
    for tok in upper_tokens:
        if tok in _IGNORED_LATIN_TOKENS:
            continue
        if tok in by_ticker:
            if by_ticker[tok] not in found:
                found.append(by_ticker[tok])
        elif tok not in unknown:
            unknown.append(tok)
    return found, unknown


def _requested_position(text: str) -> int | None:
    if re.search(r"\bперв\w*", text):
        return 0
    if re.search(r"\bвтор\w*", text):
        return 1
    if re.search(r"\bтрет\w*", text):
        return 2
    if re.search(r"\bчетв[её]рт\w*", text):
        return 3
    if re.search(r"\bпят\w*(?:\s+фонд|\s+вариант|\s*[\?\!.,]|$)", text):
        return 4
    return None


def _resolve_positional_fund(text: str, pool: tuple[str, ...]) -> str | None:
    pos = _requested_position(text)
    if pos is not None and 0 <= pos < len(pool):
        return pool[pos]
    return None


def _search_reply(
    state: AgentState,
    funds: tuple[Fund, ...],
    search: dict[str, Any],
    *,
    ambiguous: bool = False,
) -> tuple[AgentState, dict[str, Any]]:
    ids = tuple(item["id"] for item in search["matches"])
    if ids:
        labels = ", ".join(item["label"] for item in search["matches"])
        if ambiguous:
            reply = f"Уточните, какой фонд вы имеете в виду: {labels}."
        else:
            reply = f"Найдено в каталоге: {search['count']}. Показываю: {labels}."
            if len(ids) >= 2:
                reply += " Это результаты поиска. Можете попросить сравнить их или запустить подбор по цели."
    else:
        reply = (
            f"В снимке ФинМаяка от {state.snapshot_date or day_text(max(f.checked_on for f in funds))} "
            f"({len(funds)} фондов) совпадений не найдено. Попробуйте другое название, тикер или название управляющей компании."
        )
    next_state = replace(state, last_action="search_funds", last_search_ids=ids, focused_fund_id="")
    return next_state, {
        "reply": reply,
        "action": "search_funds",
        "search": search,
        "gesture": "question" if ambiguous else "offer" if ids else "explain",
        **_meta_fields(next_state),
    }


def _is_negated_guarantee(text: str) -> bool:
    return bool(re.search(
        r"\bне\s+(?:прошу|жду|требую|ожидаю|ищу|нужн\w*|рассчитыва\w*)\s+гарант"
        r"|\bгаранти\w*\s+не\s+(?:прошу|нужн\w*|требую|жду|ищу)"
        r"|\bбез\s+гаранти[йяи]?\b",
        text,
    ))


def _strip_negated_guarantee(text: str) -> str:
    return re.sub(
        r"\bне\s+(?:прошу|жду|требую|ожидаю|ищу|нужн\w*|рассчитыва\w*)\s+гаранти\w*"
        r"|\bгаранти\w*\s+не\s+(?:прошу|нужн\w*|требую|жду|ищу)"
        r"|\bбез\s+гаранти[йяи]?\b",
        " ",
        text,
    )


def _requests_guarantee_or_zero_loss(text: str) -> tuple[bool, bool]:
    cleaned = _strip_negated_guarantee(text)
    if re.search(r"\bне\s+(?:боюсь|пуга|страш)\w*\s+(?:просад|потер|снижен|риск)", cleaned):
        return False, False

    strict_no_loss = bool(re.search(
        r"нельзя\s+(?:[\w\s]{0,18})?(?:потер|убыт|сниж)"
        r"|ни\s+(?:рубл\w*|копейк\w*|чего)\s+не\s+(?:потер|теря)"
        r"|(?:потер\w*|теря\w*)\s+ни\s+(?:рубл\w*|копейк\w*)"
        r"|не\s+(?:готов\w*|могу|хочу)\s+(?:к\s+)?(?:любому\s+сниж|потер|убыт)"
        r"|без\s+(?:любых\s+)?(?:потерь|риска)"
        r"|вернуть\s+всю\s+сумму\s+точно|риск\s+неприемлем",
        cleaned,
    ))
    asks_guarantee = strict_no_loss or bool(re.search(
        r"гаранти(?:я|и|ю|ей|ровать|руете|рованн\w*)\b|\bс\s+гарант",
        cleaned,
    ))
    return asks_guarantee, strict_no_loss


def _parse_risk_and_liquidity(text: str, awaiting_slot: str) -> tuple[str, str, bool]:
    risk = ""
    liq = ""
    ambiguous_risk = False

    if re.search(r"\bне\s+(?:боюсь|пугают|страшн\w*)\s+(?:просад|потер|колебан|сниж)|готов\w*\s+к\s+(?:сильн|заметн)|спокойно\s+(?:к\s+|отношусь\s+к\s+)?(?:заметн|сильн|просад)|высок\w*\s+риск|\bвысокий\b", text):
        risk = "high"
    elif re.search(r"не\s+готов\w*\s+к\s+любому\s+сниж|нельзя\s+потерять", text):
        risk = "none"
    elif re.search(r"умеренн|средн\w*\s+риск|к\s+умеренн", text):
        risk = "moderate"
    elif re.search(r"(?<!не\s)(?:побаива|опаса|боюсь\s+(?:просад|потер|сниж))|небольш\w*\s+колебан|минимальн\w*\s+риск|чуть-чуть", text):
        risk = "low"
    elif awaiting_slot == "risk_tolerance":
        if re.search(r"\b(?:не\s+знаю|пока\s+не\s+знаю|затрудняюсь)\b", text):
            risk = "unknown"
        elif re.search(r"\b(?:нормально|обычно|зависит|посмотрим|средне|так\s+себе)\b", text):
            ambiguous_risk = True
        elif re.search(r"\bнебольш\w*|\bмаленьк\w*|\bминимальн\w*|\bнизк\w*", text):
            risk = "low"
        elif re.search(r"\bумерен\w*", text):
            risk = "moderate"
        elif re.search(r"\bсильн\w*|\bзаметн\w*|\bвысок\w*", text):
            risk = "high"

    if re.search(r"в\s+любой\s+момент|срочно\s+забрат|забрать\s+раньше\s+срока|возможность\s+забрать\s+раньше|быстр\w*\s+доступ|могут\s+понадоб", text):
        liq = "anytime"
    elif re.search(r"скорее\s+нет|редк|иногда|важны\s+условия\s+выхода", text):
        liq = "rare"
    elif re.search(r"не\s+понадоб|\bготов\w*\s+ждать\b|до\s+конца\s+срока", text):
        liq = "locked"
    elif awaiting_slot == "liquidity":
        if re.search(r"\bпока\s+не\s+знаю\b|\bне\s+знаю\b|\bможет\s+быть\b", text):
            liq = "unknown"
        elif re.search(r"^да\b|\bда[,!.]?\s+(?:конечно|нужны|хочу|могут)", text):
            liq = "anytime"
        elif re.search(r"^нет\b|\bнет[,!.]?\s+(?:не\s+понадоб|не\s+нужн)", text):
            liq = "locked"

    return risk, liq, ambiguous_risk


def _format_money(val: float) -> str:
    if abs(val) >= 1000:
        return f"{round(val):,} ₽".replace(",", " ")
    if val == int(val):
        return f"{int(val)} ₽"
    return f"{val:.2f}".replace(".", ",") + " ₽"


def _describe_state(state: AgentState) -> str:
    parts = []
    if state.amount_rub:
        parts.append(f"взнос {_format_money(state.amount_rub)}")
    elif state.amount_unknown:
        parts.append("взнос пока не задан")
    if state.target_rub:
        parts.append(f"цель {_format_money(state.target_rub)}")
    if state.horizon_months:
        parts.append(f"срок {state.horizon_months} мес.")
    elif state.months_unknown:
        parts.append("срок пока не задан")
    risk_names = {
        "none": "без потерь",
        "low": "небольшие колебания",
        "moderate": "умеренные колебания",
        "high": "заметные просадки",
        "unknown": "риск пока не определён",
    }
    if state.risk_tolerance:
        parts.append(f"риск: {risk_names.get(state.risk_tolerance, state.risk_tolerance)}")
    liq_names = {
        "anytime": "возможен досрочный вывод",
        "rare": "вывод маловероятен",
        "locked": "готов ждать весь срок",
        "unknown": "доступность пока не уточнена",
    }
    if state.liquidity:
        parts.append(liq_names.get(state.liquidity, state.liquidity))
    parts.append(f"сортировка: {'меньше расходы' if state.criterion == 'fee' else 'меньше просадка'}")
    return ", ".join(parts)


def _next_missing_slot_and_question(state: AgentState, ev_status: str) -> tuple[str, str, list[dict[str, str]]]:
    if ev_status in {"no_match", "unconfirmed_budget", "no_match_filter", "incomplete"}:
        return "", "", []
    if state.horizon_months is None and not state.months_unknown:
        return (
            "horizon",
            "На какой примерно срок планируете вложение?",
            [
                {"label": "12 месяцев", "message": "На 12 месяцев"},
                {"label": "3 года", "message": "На 3 года"},
                {"label": "Пока не знаю", "message": "Пока не знаю срок"},
            ],
        )
    if not state.risk_tolerance:
        return (
            "risk_tolerance",
            "Как вы относитесь к временным колебаниям цены пая?",
            [
                {"label": "Никакое", "message": "Мне точно нельзя потерять ни рубля"},
                {"label": "Небольшое", "message": "Допустимо небольшое колебание"},
                {"label": "Умеренное", "message": "Готов к умеренным колебаниям"},
                {"label": "Заметное", "message": "Не боюсь просадок"},
                {"label": "Пока не знаю", "message": "Пока не знаю"},
            ],
        )
    if not state.liquidity:
        return (
            "liquidity",
            "Могут ли деньги понадобиться раньше срока?",
            [
                {"label": "Да, в любой момент", "message": "Да, хочу иметь возможность забрать раньше срока"},
                {"label": "Нет, готов ждать", "message": "Нет, готов ждать весь срок"},
                {"label": "Пока не знаю", "message": "Пока не знаю"},
            ],
        )
    if state.amount_rub is None and not state.amount_unknown:
        return (
            "amount",
            "Какую сумму планируете вложить?",
            [
                {"label": "100 000 ₽", "message": "100 000 ₽"},
                {"label": "Пока не знаю", "message": "Пока не знаю сумму"},
            ],
        )
    return "", "", []


def available_questions(state: AgentState):
    # Reuse the questionnaire's own options and skip semantics. Probes never mutate the profile.
    candidates = {}
    probe = state
    for _ in range(4):
        slot, question, replies = _next_missing_slot_and_question(probe, "")
        if not slot or slot in candidates:
            break
        candidates[slot] = (question, replies)
        patch = {"amount": {"amount_unknown": True}, "horizon": {"months_unknown": True},
                 "risk_tolerance": {"risk_tolerance": "unknown"}, "liquidity": {"liquidity": "unknown"}}
        probe = replace(probe, **patch[slot])
    return candidates


def interview_prompt(slot: str) -> str:
    """Short text for chat. Full legacy transcripts retain their recorded audio match."""
    return {
        "horizon": "Когда примерно понадобятся деньги?",
        "risk_tolerance": "Если вложения подешевеют, какое снижение вы готовы принять?",
        "liquidity": "Могут ли деньги понадобиться раньше срока?",
        "amount": "С какой суммы хотите начать?",
    }.get(slot, "")


def coaching_intent(message: str) -> str:
    """Only whole, non-transactional utterances. Never treat a doubt as a new preference."""
    text = " ".join(message.casefold().replace("ё", "е").strip(" ?.!,…").split())
    if not text or len(text) > 100:
        return ""
    text = re.sub(r"^(?:(?:а|ну|я|но|все еще|все равно|просто|пока|так и|как-то|что-то)[, ]+)+", "", text)
    if re.fullmatch(r"зачем(?: (?:это|тебе|вам|вы|ты|об этом|мне|нужно|знать|спрашиваешь|спрашиваете|важно|уточнять|указывать|срок|сумму|риск))*|почему (?:это важно|спрашиваешь|вы спрашиваете)|на что это влияет", text):
        return "why"
    if re.fullmatch(r"(?:сомневаюсь|не уверен[а]?|беспокоит|волнует|тревожит)(?: (?:из-за|насчет|по поводу))? (?:потер\w*|просад\w*|снижен\w*|риск\w*)|боюсь (?:убытк\w*|снижен\w*|потерять вложен\w*|что подешеве\w*)", text):
        return "doubt:risk"
    if re.fullmatch(r"(?:сомневаюсь|не уверен[а]?|беспокоит|волнует)(?: (?:из-за|насчет|по поводу))? (?:расход\w*|комисс\w*|издерж\w*)", text):
        return "doubt:fee"
    if re.fullmatch(r"(?:сомневаюсь|не уверен[а]?|беспокоит|волнует)(?: (?:из-за|насчет|по поводу))? (?:доступ\w*|срока?|вывод\w*)|вдруг деньги понадобятся|боюсь замороз\w*", text):
        return "doubt:liquidity"
    if re.fullmatch(r"не уверен[а]?|сомневаюсь|мне (?:страшно|тревожно)|боюсь ошибиться|не понимаю (?:вопрос|как ответить|что выбрать)|не знаю[, ]+(?:что|как|какой) (?:ответить|выбрать|решить)|сложно выбрать|помоги определиться|запутал(?:ся|ась)|не могу (?:решить|выбрать|определиться)", text):
        return "doubt"
    if re.fullmatch(r"(?:что|какой(?: фонд)?)(?: из них)? (?:(?:ты |вы )?бы (?:ты |вы )?выбрал[аи]?|выбрать|лучше|взять)|какой из них лучше|что посоветуешь", text):
        return "choose"
    if re.fullmatch(r"что (?:делать )?дальше|продолжим подбор|вернемся к (?:вопросу|подбору|анкете)", text):
        return "resume"
    return ""


def _coach(state: AgentState, intent: str):
    """Offer reversible choices, never mutate a user's profile while discussing a doubt."""
    _note_tool("dialogue.coach", "clarify")
    base_intent, _, worry = intent.partition(":")
    pool = state.last_search_ids or state.last_ordered_ids or state.fund_ids
    slot = state.awaiting_slot
    if worry == "fee":
        if len(pool) >= 2:
            return state, {
                "reply": "Понимаю сомнение по издержкам: в фонде списываются годовые расходы (уже учтены в цене пая), отдельно проверяют спред или надбавки. Посмотреть сравнение активных фондов по расходам?",
                "action": "clarify",
                "gesture": "question",
                "quick_replies": [{"label": "Сравнить по расходам", "message": "Сравни по расходам"}],
                **_meta_fields(state),
            }
        return state, {
            "reply": "Расходы фонда уже учтены внутри стоимости пая, а условия покупки у брокера проверяют отдельно. Продолжим подбор с приоритетом «минимальные расходы»?",
            "action": "clarify",
            "gesture": "question",
            "quick_replies": [{"label": "Смотреть по расходам", "message": "Критерий расходы"}],
            **_meta_fields(state),
        }
    if worry == "liquidity":
        return state, {
            "reply": "Если вас беспокоит доступ к деньгам раньше срока, это важно учесть сразу, но безопасно на пробном расчёте. Проверить вариант «доступ в любой момент»?",
            "action": "clarify",
            "gesture": "question",
            "quick_replies": [{"label": "Доступ в любой момент", "message": "А если деньги понадобятся в любой момент?"}],
            **_meta_fields(state),
        }
    if worry == "risk" and not (slot in {"risk_tolerance"}):
        if len(pool) >= 2:
            return state, {
                "reply": "Понимаю осторожность насчёт возможного снижения цены пая. Показать сравнение активных фондов по исторической 36-месячной просадке?",
                "action": "clarify",
                "gesture": "question",
                "quick_replies": [{"label": "Сравнить по просадке", "message": "Сравни по просадке"}],
                **_meta_fields(state),
            }
    intent = base_intent
    if state.paused or state.risk_tolerance == "none":
        reply = "Сейчас подбор на паузе. Стоимость пая может снизиться. Хотите разобраться, откуда берётся риск?"
        choices = [{"label": "О просадках", "message": "Что такое просадка?"}]
    elif state.pending_action or slot == "confirmation":
        reply = "Сначала уточним исходные условия. Напишите сумму с валютой и срок или отмените ввод."
        choices = [{"label": "Отменить ввод", "message": "Отменить ввод"}]
    elif slot in {"horizon", "amount", "liquidity", "risk_tolerance"} and not (pool and intent == "choose"):
        q = available_questions(state).get(slot)
        if not q:
            return state, dict(reply="Проверим текущие условия?", action="clarify", gesture="question",
                quick_replies=[{"label": "Обновить подбор", "message": "Пересчитай подбор"}], **_meta_fields(state))
        why, hint = {
            "horizon": ("Если деньги нужны скоро, времени переждать падение может не хватить.",
                        "Вспомните ближайшую крупную покупку. Точная дата не нужна."),
            "risk_tolerance": ("От этого зависит, какие группы фондов попадут в подбор. Вложения могут подешеветь.",
                               "Представьте, что сегодня сумма на счёте стала меньше и вы не знаете, когда она восстановится."),
            "liquidity": ("Сроки получения денег после продажи пая могут различаться.",
                          "Представьте незапланированный расход. Получится обойтись без этих денег?"),
            "amount": ("По взносу я проверю известные минимумы входа. Пропущу эту проверку, если сумма пока неизвестна.",
                       "Хватит примерной суммы. Можно пропустить этот вопрос."),
        }[slot]
        prompt, choices = interview_prompt(slot), q[1]
        explanation = why if intent == "why" else hint if intent == "doubt" else ""
        if intent == "doubt" and slot == "liquidity":
            explanation, prompt = "Представьте незапланированный расход.", "Могут ли понадобиться эти деньги?"
        reply = (explanation + " " + prompt).strip()
    elif len(pool) >= 2:
        if intent == "why":
            reply = ("Расходы показывают, сколько фонд тратит за год. Просадка показывает, насколько цена падала от пика. "
                     "Что сравним?")
        elif intent == "choose":
            reply = "Сначала выберем критерий. Сравнить расходы или посмотреть, как сильно падала цена в прошлом?"
        else:
            reply = "Можно не решать сразу. Что вас больше беспокоит — расходы или возможное снижение цены?"
        choices = [{"label": "Расходы", "message": "Сравни по расходам"},
                   {"label": "Падение цены", "message": "Сравни по просадке"}]
        if not state.last_search_ids and state.result_id:
            choices.append({"label": "Плюсы и минусы", "message": "Что получаю и чем жертвую?"})
    elif state.goal:
        reply = "Можно вернуться к подбору или пересмотреть условия. Что сделаем?"
        choices = [{"label": "Проверить заново", "message": "Пересчитай подбор"},
                   {"label": "Про риск", "message": "Что такое просадка?"}]
    else:
        reply = "Давайте начнём с задачи. Эти деньги нужны на непредвиденные расходы или вы копите на будущую покупку?"
        choices = [{"label": "Нужен резерв", "message": "Хочу создать финансовую подушку"},
                   {"label": "Коплю на покупку", "message": "Подбери фонд для накоплений к сроку"},
                   {"label": "Сначала о фондах", "message": "Объясни простыми словами, что такое фонд?"}]
    return state, {"reply": reply, "action": "clarify", "gesture": "question",
                   "quick_replies": choices, **_meta_fields(state)}


def _apply_cloud_plan_merge(
    patch: dict[str, Any],
    cloud_plan: dict[str, Any] | None,
    *,
    block_risk_lift: bool = False,
) -> tuple[str | None, list[str], str, str]:
    if not cloud_plan:
        return None, [], "", ""
    for fld in ("goal", "liquidity", "risk_tolerance", "criterion"):
        if fld == "risk_tolerance" and block_risk_lift and cloud_plan.get(fld) not in ("", "none"):
            continue
        if not patch.get(fld) and cloud_plan.get(fld):
            patch[fld] = cloud_plan[fld]
    if "amount_rub" not in patch and cloud_plan.get("amount_rub"):
        patch["amount_rub"] = float(cloud_plan["amount_rub"])
    if "target_rub" not in patch and cloud_plan.get("target_rub"):
        patch["target_rub"] = float(cloud_plan["target_rub"])
    if "horizon_months" not in patch and cloud_plan.get("horizon_months"):
        patch["horizon_months"] = int(cloud_plan["horizon_months"])
    return (
        cloud_plan.get("action"),
        list(cloud_plan.get("fund_refs") or []),
        str(cloud_plan.get("topic") or ""),
        str(cloud_plan.get("query") or ""),
    )


def _format_profile_diff(old: AgentState, new: AgentState) -> tuple[dict[str, Any], str]:
    """Build exact multi-field diff summary so changed fields NEVER falsely claim to be preserved."""
    changed: dict[str, list[Any]] = {}
    kept: dict[str, Any] = {}
    chg_texts: list[str] = []
    kept_texts: list[str] = []

    if old.amount_rub != new.amount_rub:
        changed["amount_rub"] = [old.amount_rub, new.amount_rub]
        if old.amount_rub is not None and new.amount_rub is not None:
            chg_texts.append(f"взнос {_format_money(old.amount_rub)} → {_format_money(new.amount_rub)}")
        elif new.amount_rub is not None:
            chg_texts.append(f"взнос {_format_money(new.amount_rub)}")
    elif new.amount_rub is not None:
        kept["amount_rub"] = new.amount_rub
        kept_texts.append(f"взнос {_format_money(new.amount_rub)}")

    if old.target_rub != new.target_rub:
        changed["target_rub"] = [old.target_rub, new.target_rub]
        if old.target_rub is not None and new.target_rub is not None:
            chg_texts.append(f"цель {_format_money(old.target_rub)} → {_format_money(new.target_rub)}")
        elif old.target_rub is not None and new.target_skipped:
            chg_texts.append(f"цель {_format_money(old.target_rub)} снята (без целевой суммы)")
        elif new.target_rub is not None:
            chg_texts.append(f"цель {_format_money(new.target_rub)}")
    elif new.target_rub is not None:
        kept["target_rub"] = new.target_rub
        kept_texts.append(f"цель {_format_money(new.target_rub)}")

    if old.horizon_months != new.horizon_months:
        changed["horizon_months"] = [old.horizon_months, new.horizon_months]
        if old.horizon_months is not None and new.horizon_months is not None:
            chg_texts.append(f"срок {old.horizon_months} → {new.horizon_months} мес.")
        elif new.horizon_months is not None:
            chg_texts.append(f"срок {new.horizon_months} мес.")
    elif new.horizon_months is not None:
        kept["horizon_months"] = new.horizon_months
        kept_texts.append(f"срок {new.horizon_months} мес.")

    if old.risk_tolerance != new.risk_tolerance:
        changed["risk_tolerance"] = [old.risk_tolerance, new.risk_tolerance]
    elif new.target_skipped and old.target_rub is not None and new.risk_tolerance:
        risk_labels = {
            "none": "без потерь",
            "low": "небольшие колебания",
            "moderate": "умеренные колебания",
            "high": "заметные просадки",
            "unknown": "риск не определён",
        }
        kept["risk_tolerance"] = new.risk_tolerance
        kept_texts.append(f"риск: {risk_labels.get(new.risk_tolerance, new.risk_tolerance)}")
    if old.liquidity != new.liquidity:
        changed["liquidity"] = [old.liquidity, new.liquidity]
    if old.criterion != new.criterion:
        changed["criterion"] = [old.criterion, new.criterion]

    summary = ""
    has_prior = any(v is not None for v in (old.amount_rub, old.target_rub, old.horizon_months))
    if has_prior and changed and chg_texts:
        kept_clause = f" ({', '.join(kept_texts)})" if kept_texts else ""
        summary = f"Обновил: {', '.join(chg_texts)}{kept_clause}."
    return {"changed": changed, "kept": kept}, summary


def _fund_fact(label: str, value: str, date: str = "") -> str:
    if not value or value == "Нет данных":
        return f"{label} — в снимке нет данных"
    as_of = f" (на {date})" if date else " (дата показателя не указана)"
    return f"{label} — **{value}**{as_of}"


_PERIOD_LABELS_RU = {
    "1m": "1 мес.",
    "3m": "3 мес.",
    "6m": "6 мес.",
    "ytd": "с начала года (YTD)",
    "1y": "12 мес.",
    "2y": "2 года",
    "3y": "3 года",
    "4y": "4 года",
    "5y": "5 лет",
    "all": "всё время",
}


def _period_months_estimate(period: str) -> int:
    fixed = {"1m": 1, "3m": 3, "6m": 6, "ytd": 11, "1y": 12, "2y": 24, "3y": 36, "4y": 48, "5y": 60, "all": 120}
    if period in fixed:
        return fixed[period]
    if period.endswith("y") and period[:-1].isdigit():
        return int(period[:-1]) * 12
    if period.endswith("m") and period[:-1].isdigit():
        return int(period[:-1])
    return 12


def _period_human_label(period: str) -> str:
    if period in _PERIOD_LABELS_RU:
        return _PERIOD_LABELS_RU[period]
    if period.endswith("y") and period[:-1].isdigit():
        n = int(period[:-1])
        suffix = "год" if n % 10 == 1 and n % 100 != 11 else ("года" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "лет")
        return f"{n} {suffix}"
    if period.endswith("m") and period[:-1].isdigit():
        return f"{int(period[:-1])} мес."
    return period or "12 мес."


def _parse_requested_return_period(text: str, plan: dict[str, Any] | None = None) -> str:
    norm = (text or "").casefold().replace("ё", "е")
    if re.search(r"(?:за\s+)?(?:все|всю|весь)\s+(?:время|историю|период)|с\s+основан\w*", norm):
        return "all"
    if re.search(r"с\s+начала\s+года|\bytd\b", norm):
        return "ytd"
    m_num_y = re.search(r"(?:за|на)?\s*(\d{1,2})\s*(?:год\w*|лет)", norm)
    if m_num_y:
        n = int(m_num_y.group(1))
        if n > 0:
            return f"{n}y"
    word_years = (
        (r"(?:за|на)\s+два\s+года|\bдва\s+года\b", "2y"),
        (r"(?:за|на)\s+три\s+года|\bтри\s+года\b", "3y"),
        (r"(?:за|на)\s+четыре\s+года|\bчетыре\s+года\b", "4y"),
        (r"(?:за|на)\s+пять\s+лет|\bпять\s+лет\b", "5y"),
    )
    for pat, code in word_years:
        if re.search(pat, norm):
            return code
    if re.search(r"(?:за\s+)?полгода|полугод\w*", norm):
        return "6m"
    m_num_m = re.search(r"(?:за|на)?\s*(\d{1,2})\s*мес\w*", norm)
    if m_num_m:
        m = int(m_num_m.group(1))
        if m in {12, 24, 36, 48, 60}:
            return f"{m // 12}y"
        if m > 0:
            return f"{m}m"
    if re.search(r"\bквартал\w*", norm):
        return "3m"
    if re.search(r"(?:за\s+)?(?:один\s+)?месяц\b", norm):
        return "1m"
    if re.search(r"(?:за\s+)?(?:один\s+)?год\b|годов\w*", norm):
        return "1y"
    plan_period = str((plan or {}).get("period") or "").strip().casefold()
    if re.fullmatch(r"(?:ytd|all|\d{1,2}[my])", plan_period):
        return plan_period
    return ""


def _format_period_return_reply(details: dict[str, Any], requested_period: str, *, future_asked: bool = False) -> str:
    target = requested_period or "1y"
    p_map: dict[str, dict[str, Any]] = details.get("period_returns") or {}
    if target not in p_map and target == "1y" and details.get("annual_return_text"):
        p_map = {"1y": {"text": details["annual_return_text"], "date": details.get("return_date", "")}}
    target_label = _period_human_label(target)
    forecast_prefix = (
        "Будущую доходность фондов предсказать и гарантировать нельзя — прогнозы не строятся. "
        if future_asked
        else ""
    )
    entry = p_map.get(target)
    if entry and not future_asked:
        as_of = f" (на {entry['date']})" if entry.get("date") else " (дата показателя не указана)"
        return f"историческая доходность за {target_label} — **{entry['text']}**{as_of}"

    available = [p for p in (details.get("available_periods") or list(p_map)) if p in p_map]
    target_m = _period_months_estimate(target)
    nearest = sorted(available, key=lambda p: (abs(_period_months_estimate(p) - target_m), -_period_months_estimate(p)))[:3]
    nearest_txt = ", ".join(
        f"за {_period_human_label(p)} — **{p_map[p]['text']}** (на {p_map[p]['date']})"
        for p in nearest
    )
    if entry and future_asked:
        as_of = f" (на {entry['date']})" if entry.get("date") else ""
        return f"{forecast_prefix}Подтверждённая историческая доходность за {target_label} — **{entry['text']}**{as_of}"
    if nearest_txt:
        return (
            f"{forecast_prefix}подтверждённой исторической доходности за период «{target_label}» в снимке нет "
            f"(отсутствующий период не подменяется и будущее не прогнозируется). "
            f"Ближайшие подтверждённые окна в снимке: {nearest_txt}"
        )
    return f"{forecast_prefix}подтверждённых исторических данных о доходности в снимке нет"


def _format_single_fund_response(
    state: AgentState,
    funds: tuple[Fund, ...],
    details: dict[str, Any],
    text: str,
    *,
    plan: dict[str, Any] | None = None,
) -> tuple[AgentState, dict[str, Any]]:
    requested_period = _parse_requested_return_period(text, plan=plan)
    future_asked = bool(re.search(r"будущ\w*|прогноз|сколько\s+(?:заработает|даст|принес[её]т|будет)|следующ\w*\s+(?:год|мес)|в\s+202[7-9]|через\s+\d+\s+года?\s+принес", text))
    period = details["drawdown_months"]
    drawdown_label = f"историческая просадка за {period} мес." if period else "историческая просадка"
    drawdown_fact = _fund_fact(drawdown_label, details["drawdown_text"], details["drawdown_date"])
    asks_drawdown = "просад" in text
    asks_fee = bool(re.search(r"комисс|расход", text))
    asks_return = future_asked or bool(re.search(r"доход|результат|прибыл|принес|заработ", text))
    if asks_drawdown and requested_period and (
        requested_period in {"ytd", "all"} or _period_months_estimate(requested_period) != period
    ):
        drawdown_fact = f"просадка за период «{_period_human_label(requested_period)}» в снимке не подтверждена. Доступно: {drawdown_fact}"
    facts = [
        (asks_fee, _fund_fact("фактические расходы за год", details["fee_text"], details["fee_date"])),
        (asks_drawdown, drawdown_fact),
        (asks_return, _format_period_return_reply(details, requested_period, future_asked=future_asked)),
    ]
    requested = [fact for asked, fact in facts if asked]
    if re.search(r"минимум|порог входа|сколько нужно для входа", text):
        minimum = details["min_amount"]
        if minimum is None:
            requested.append("минимальная сумма входа в снимке не подтверждена")
        else:
            amount = f"{minimum:.2f}".rstrip("0").rstrip(".").replace(".", ",")
            requested.append(
                f"подтверждённый минимум входа — **{amount} ₽**"
                if details["min_amount_verified"]
                else f"ориентир цены одного пая — **{amount} ₽**. Подтверждённого минимума входа в снимке нет"
            )
    if re.search(r"звезд|рейтинг", text):
        stars = str(details["stars"]) if details["stars"] is not None else ""
        requested.append(_fund_fact("звёзды рейтинга", stars, details["rating_date"]))
    if re.search(r"цена|стоимост\w*\s+пая|котиров", text):
        live_price = details.get("live_price_rub")
        if live_price is not None:
            p_txt = f"{live_price:.2f}".rstrip("0").rstrip(".").replace(".", ",")
            ts_txt = f" (на {details['live_price_at']})" if details.get("live_price_at") else ""
            label = "цена закрытия предыдущей сессии" if details.get("live_price_kind") == "close" else "последняя доступная биржевая цена пая"
            requested.append(f"{label} (MOEX ISS) — **{p_txt} ₽**{ts_txt}")
        elif details["kind"] == "ОПИФ":
            requested.append("биржевая котировка на MOEX ISS отсутствует (внебиржевой ОПИФ; ориентир по карточке УК)")
        else:
            requested.append("подтверждённая свежая биржевая цена пая сейчас недоступна")
    shown = requested or [fact for _, fact in facts]
    return_evidence = None
    if asks_return and requested_period and not future_asked:
        return_evidence = {
            "label": f"Историческая доходность за {_period_human_label(requested_period)}",
            **details["period_returns"].get(requested_period, {}),
        }
    origin = str(details.get("data_origin") or "snapshot")
    feeds = []
    if "moex_iss" in origin:
        feeds.append("MOEX ISS для биржевых цен")
    if "finmayak_live" in origin:
        feeds.append("ФинМаяк для показателей фонда")
    source_note = ("Источники: живой мониторинг — " + ", ".join(feeds) +
                   ". Даты относятся к отдельным показателям.") if feeds else "Источник: карточка фонда в снимке ФинМаяка."
    reply = f"**{details['label']}**: " + "; ".join(shown) + f". {source_note}"
    keep_pair = len(state.fund_ids) >= 2
    next_state = replace(
        state,
        fund_ids=state.fund_ids if keep_pair else (details["id"],),
        last_ordered_ids=state.last_ordered_ids if keep_pair else (details["id"],),
        last_action="get_fund_details",
        focused_fund_id=details["id"],
    )
    if keep_pair:
        pair_labels = " и ".join(
            next((f.label for f in funds if f.id == fid), fid) for fid in state.last_ordered_ids[:2]
        )
        reply += f" Активное сравнение ({pair_labels}) сохранено."
    return next_state, {
        "reply": reply,
        "action": "get_fund_details",
        "fund": details,
        "return_evidence": return_evidence,
        "gesture": "explain",
        **_meta_fields(next_state),
    }


def _saved_manual_items(state: AgentState, funds: tuple[Fund, ...]) -> list[dict[str, str]]:
    if not state.manual_compare_ids:
        return []
    by_id = {f.id: f for f in funds}
    return [{"id": fid, "label": by_id[fid].label} for fid in state.manual_compare_ids if fid in by_id]


def _perform_goal_reset(state: AgentState, funds: tuple[Fund, ...]) -> tuple[AgentState, dict[str, Any]]:
    """Reset the active goal, rate calculation, and fund shortlist while preserving manual compare separately."""
    _note_tool("session.reset_goal", "reset_goal")
    new_ver = state.profile_version + 1
    res_id = f"reset-{new_ver}"
    saved_manual = _saved_manual_items(state, funds)
    has_prior = any([
        state.amount_rub,
        state.target_rub,
        state.horizon_months,
        state.risk_tolerance,
        state.fund_ids,
    ])
    prev_desc = _describe_state(state) if has_prior else ""
    next_state = replace(
        state,
        goal="",
        amount_rub=None,
        target_rub=None,
        horizon_months=None,
        amount_unknown=False,
        target_skipped=False,
        months_unknown=False,
        liquidity="",
        risk_tolerance="",
        fund_ids=(),
        last_ordered_ids=(),
        last_search_ids=(),
        focused_fund_id="",
        paused=False,
        educational_only=False,
        preliminary=False,
        awaiting_slot="horizon",
        pending_action={},
        last_rate_pct=None,
        last_group="",
        last_action="reset_goal",
        last_turn_diff={"reset": True},
        profile_version=new_ver,
        result_id=res_id,
    )
    reset_msg = (
        f"Сбросил прежнюю задачу, расчёт и подбор ({prev_desc}). "
        if prev_desc else
        "Начинаем новый подбор с чистого листа. "
    )
    if len(saved_manual) >= 2:
        reset_msg += f"Ручной набор сравнения ({' и '.join(m['label'] for m in saved_manual[:2])}) сохранён отдельно. "
    elif len(saved_manual) == 1:
        reset_msg += f"Ручной выбор ({saved_manual[0]['label']}) сохранён отдельно. "
    reset_msg += "Укажите новые сумму и срок (например: «У меня 50 000 ₽ на 2 года»)."
    return next_state, {
        "reply": reset_msg,
        "action": "reset_goal",
        "evaluation": None,
        "comparison": None,
        "educational_only": False,
        "saved_manual_compare": saved_manual,
        "result_id": res_id,
        "profile_version": new_ver,
        "gesture": "question",
        "quick_replies": [
            {"label": "Финансовая подушка (до года)", "message": "Финансовая подушка на 6 месяцев"},
            {"label": "Накопить к сроку (1–3 года)", "message": "У меня 100 000, хочу 120 000 через три года"},
            {"label": "Долгосрочный рост (от 3 лет)", "message": "Долгосрочный рост на 5 лет"},
            {"label": "Пока не знаю срок", "message": "Пока не знаю срок"},
        ],
    }


def _meta_fields(state: AgentState) -> dict[str, Any]:
    return {
        "educational_only": state.educational_only,
        "result_id": state.result_id,
        "profile_version": state.profile_version,
        "catalog_revision": state.catalog_revision,
    }


def _stale_revision_guard(
    state: AgentState,
    current_revision: int,
    snap_date: str,
    text: str,
    *, contextual_reference: bool = False,
) -> tuple[AgentState, dict[str, Any]] | None:
    if not current_revision or not state.catalog_revision or state.catalog_revision == current_revision:
        return None
    if not (state.fund_ids or state.last_ordered_ids or state.result_id):
        return None
    references_prior = bool(
        re.search(
            r"\bпочему\b|\bкомпромисс|\bчто получаю|\bчем жертвую|"
            r"не\s+вош[её]л|не\s+вошла|не\s+попал\w*|не\s+взяли|исключ\w+|"
            r"\b(?:у\s+)?(?:перв|втор|трет|четв|пят)\w*|\bу\s+(?:него|нее|этого\s+фонда)|"
            r"\bоткуда\s+(?:цифр|данн)|где\s+источник",
            text,
        )
    )
    if not (references_prior or contextual_reference):
        return None
    is_cmp = state.last_action == "compare_funds" or state.result_id.startswith("cmp-")
    recalc_msg = "Сравни активные фонды заново" if is_cmp else "Пересчитай подбор"
    recalc_lbl = "Обновить сравнение" if is_cmp else "Пересчитать подбор"
    return replace(state, awaiting_slot="confirmation", last_action="clarify"), {
        "reply": (
            f"Каталог обновился: текущая версия данных — {current_revision} (срез от {snap_date}), "
            f"а прежний результат сформирован на версии {state.catalog_revision}. "
            "Чтобы не смешивать цифры разных срезов, пересчитайте подбор или сравнение по актуальным данным."
        ),
        "action": "clarify",
        "gesture": "explain",
        "stale_result": True,
        "stale_catalog_revision": state.catalog_revision,
        "quick_replies": [{"label": recalc_lbl, "message": recalc_msg}],
        **_meta_fields(state),
    }


def _format_sources_reply(
    state: AgentState,
    funds: tuple[Fund, ...],
    snap_date: str,
    current_revision: int,
) -> tuple[AgentState, dict[str, Any]]:
    by_id = {f.id: f for f in funds}
    target_ids = list(
        ([state.focused_fund_id] if state.focused_fund_id else [])
        or state.last_ordered_ids
        or state.fund_ids
        or state.last_search_ids
        or state.manual_compare_ids
    )[:5]
    selected = [by_id[fid] for fid in target_ids if fid in by_id]
    sources_list = []
    if selected:
        parts = []
        for f in selected:
            dates = [
                f"расходы {day_text(f.fee_date)}" if f.fee_date else "",
                f"просадка {day_text(f.drawdown_date)}" if f.drawdown_date else "",
                f"доходность {day_text(f.return_date)}" if f.return_date else "",
            ]
            d_txt = ", ".join(d for d in dates if d) or f"срез {day_text(f.checked_on)}"
            origin = "MOEX ISS / живой мониторинг" if "moex_iss" in f.data_origin else ("живой мониторинг ФинМаяка" if "finmayak_live" in f.data_origin else "снимок ФинМаяка")
            parts.append(f"**{f.label}** ({origin}; {d_txt}; карточка: {f.source})")
            sources_list.append({"id": f.id, "title": f"Карточка {f.label} на ФинМаяке", "url": f.source})
        reply = f"Источники показателей (версия каталога {current_revision or state.catalog_revision or 1}, срез от {snap_date}): " + "; ".join(parts) + "."
    else:
        reply = (
            f"Все расчёты и показатели опираются на официальный каталог ФинМаяка (версия {current_revision or 1}, срез {len(funds)} фондов от {snap_date}) "
            "и, для биржевых котировок БПИФ, данные MOEX ISS. Ссылка на каталог: https://finmayak.com/funds."
        )
        sources_list.append({"id": "catalog", "title": "Каталог фондов ФинМаяка", "url": "https://finmayak.com/funds"})
    return replace(state, last_action="explain_metric"), {
        "reply": reply,
        "action": "explain_metric",
        "topic": "sources",
        "sources": sources_list,
        "gesture": "explain",
        **_meta_fields(state),
    }


def _format_cheapest_reply(
    state: AgentState,
    funds: tuple[Fund, ...],
    text: str,
    snap_date: str,
) -> tuple[AgentState, dict[str, Any]]:
    group_filter = ""
    if re.search(r"денеж|коротк|резерв|ликвид", text):
        group_filter = "money"
    elif re.search(r"гособлигац|офз", text):
        group_filter = "bonds"
    elif re.search(r"облигац", text):
        group_filter = "bonds"
    elif re.search(r"акци", text):
        group_filter = "stocks"
    elif re.search(r"золот|металл", text):
        group_filter = "metals"

    kind_filter = "БПИФ" if re.search(r"\bбпиф\w*", text) else ("ОПИФ" if re.search(r"\bопиф\w*", text) else "all")
    pool = [
        f for f in funds
        if (not group_filter or f.group == group_filter)
        and (kind_filter == "all" or f.kind == kind_filter)
    ]
    with_fee = [f for f in pool if f.fee is not None and f.fee >= 0]
    ordered = sorted(with_fee, key=lambda f: (f.fee, f.name.casefold(), f.id))
    top = ordered[:3]
    scope_name = f"группа «{GROUPS[group_filter]}»" if group_filter else "весь каталог"
    if kind_filter != "all":
        scope_name += f", {kind_filter}"
    if not top:
        return state, {
            "reply": f"В выборке ({scope_name}) на {snap_date} нет фондов с опубликованными фактическими расходами.",
            "action": "explain_selection",
            "gesture": "explain",
            **_meta_fields(state),
        }
    lines = []
    for f in top:
        dd_note = f", просадка {percent(f.drawdown)} за {f.drawdown_months} мес." if f.drawdown is not None and f.drawdown_months else ", 36-мес. просадка отсутствует"
        lines.append(f"**{f.label}** — расходы {percent(f.fee)} ({f.kind}, УК: {f.manager}{dd_note})")
    reply = (
        f"Самые низкие фактические расходы без учёта звёзд и диверсификации УК "
        f"({scope_name}; учтено {len(with_fee)} из {len(pool)} фондов на {snap_date}): "
        + "; ".join(lines) + "."
    )
    cmp_state, cmp_data = action_compare_funds(state, funds, [f.id for f in top], "fee", educational_only=state.educational_only)
    return cmp_state, {
        "reply": reply,
        "action": "compare_funds",
        "comparison": cmp_data,
        "selection_explanation": {
            "mode": "strict_cheapest",
            "scope": scope_name,
            "covered_count": len(with_fee),
            "scope_total": len(pool),
            "ordered_ids": [f.id for f in top],
        },
        "gesture": "offer",
        **_meta_fields(cmp_state),
    }


def _is_why_not_fund_query(text: str, mentioned_ids: list[str], unknown_tickers: list[str]) -> bool:
    if re.search(
        r"не\s+вош[её]л|не\s+вошла|не\s+попал\w*|не\s+включ\w+|не\s+добавлен\w*|"
        r"исключ\w+\s+из\s+(?:подбор\w*|сравнен\w*)",
        text,
    ):
        return True
    if re.search(r"почему\s+(?:не\s+сам\w*\s+деш|не\s+по\s+поряд|не\s+подход\w*\s+мои)", text):
        return False
    if re.search(r"почему\s+(?:в\s+подбор\w*\s+|в\s+сравнен\w*\s+)?не\b", text):
        return bool(mentioned_ids or unknown_tickers or re.search(r"\b(?:фонд|пиф|бпиф|опиф)\b", text))
    return False


def _extract_why_not_name_query(message: str) -> str:
    raw = re.sub(r"[?!.,;]+", " ", message).strip()
    m_fund = re.search(r"(?:фонд[а-я]*|бпиф|опиф)\s+(.+)$", raw, flags=re.IGNORECASE)
    if m_fund:
        cand = m_fund.group(1)
    else:
        m_verb = re.search(
            r"(?:не\s+вош[её]л|не\s+вошла|не\s+попал[аи]?|не\s+включ[её]н\w*|не\s+добавлен\w*|исключ[её]н\w*|почему\s+не)\s+(.+)$",
            raw,
            flags=re.IGNORECASE,
        )
        cand = m_verb.group(1) if m_verb else raw
    cand = re.sub(
        r"\b(?:в\s+подбор[а-я]*|в\s+сравнени[еяю]|в\s+список|в\s+рейтинг|из\s+подбор[а-я]*|из\s+сравнени[еяю]|по\s+цели)\b",
        " ",
        cand,
        flags=re.IGNORECASE,
    )
    return re.sub(r'[«»"\'\(\)]+', " ", cand).strip()


def _handle_why_not_fund(
    state: AgentState,
    funds: tuple[Fund, ...],
    message: str,
    text: str,
    snap_date: str,
    mentioned_ids: list[str],
    unknown_tickers: list[str],
) -> tuple[AgentState, dict[str, Any]]:
    target: Fund | None = None
    by_id = {f.id: f for f in funds}

    if len(mentioned_ids) > 1:
        opts = [by_id[fid] for fid in mentioned_ids if fid in by_id]
        labels = ", ".join(f.label for f in opts[:4])
        return replace(state, awaiting_slot="", last_action="clarify"), {
            "reply": f"В вопросе указаны несколько фондов ({labels}). Уточните, какой именно фонд проверить.",
            "action": "clarify",
            "gesture": "question",
            "quick_replies": [
                {"label": f.label, "message": f"Почему в подбор не вошёл фонд {f.label}"}
                for f in opts[:4]
            ],
            **_meta_fields(state),
        }

    if len(mentioned_ids) == 1 and mentioned_ids[0] in by_id:
        target = by_id[mentioned_ids[0]]
    elif unknown_tickers:
        t_str = ", ".join(unknown_tickers)
        why_payload = {
            "found": False,
            "outcome": "not_found",
            "stage": "not_found",
            "reason": f"Тикер {t_str} не найден в снимке каталога ({len(funds)} фондов от {snap_date}).",
        }
        return replace(state, last_action="explain_selection"), {
            "reply": why_payload["reason"],
            "brief": why_payload["reason"],
            "action": "explain_selection",
            "why_not": why_payload,
            "evaluation": None,
            "gesture": "explain",
            **_meta_fields(state),
        }
    else:
        cand = _extract_why_not_name_query(message)
        norm_cand = re.sub(r"\s+", " ", cand.casefold().replace("ё", "е")).strip()
        pronouns = {"он", "она", "его", "нее", "него", "этот", "эта", "этого", "фонд", "это", "вариант", ""}
        if norm_cand in pronouns or len(norm_cand) < 2:
            if re.search(r"\bэтого\s+фонда\b", text) and state.focused_fund_id in by_id:
                target = by_id[state.focused_fund_id]
            else:
                return replace(state, awaiting_slot="", last_action="clarify"), {
                    "reply": "Уточните тикер или название фонда, чтобы я проверил причину, по которой он не вошёл в подбор или сравнение.",
                    "action": "clarify",
                    "gesture": "question",
                    **_meta_fields(state),
                }

        if target is None:
            exact = [
                f for f in funds
                if norm_cand in {
                    re.sub(r'[«»"\']+', "", f.label).casefold().replace("ё", "е").strip(),
                    re.sub(r'[«»"\']+', "", f.name).casefold().replace("ё", "е").strip(),
                    f.ticker.casefold(),
                    f.id.casefold(),
                }
            ]
            if len(exact) == 1:
                target = exact[0]
            else:
                matches = exact or [
                    f for f in funds
                    if norm_cand in re.sub(r'[«»"\']+', "", f.label).casefold().replace("ё", "е")
                    or norm_cand in re.sub(r'[«»"\']+', "", f.name).casefold().replace("ё", "е")
                    or norm_cand in f.manager.casefold().replace("ё", "е")
                ]
                if len(matches) == 1:
                    target = matches[0]
                elif len(matches) > 1:
                    matches_sorted = sorted(matches, key=lambda x: x.name.casefold())[:4]
                    labels = ", ".join(f.label for f in matches_sorted)
                    return replace(state, awaiting_slot="", last_action="clarify"), {
                        "reply": f"Найдено несколько похожих фондов ({labels}). Уточните, какой именно фонд проверить.",
                        "action": "clarify",
                        "gesture": "question",
                        "quick_replies": [
                            {"label": f.label, "message": f"Почему в подбор не вошёл фонд {f.label}"}
                            for f in matches_sorted
                        ],
                        **_meta_fields(state),
                    }
                else:
                    return replace(state, awaiting_slot="", last_action="clarify"), {
                        "reply": f"Не удалось найти фонд «{cand}» в снимке каталога ({len(funds)} фондов). Проверьте название или тикер.",
                        "action": "clarify",
                        "gesture": "question",
                        **_meta_fields(state),
                    }

    is_compare_mode = (
        (state.last_action == "compare_funds" or state.result_id.startswith("cmp-"))
        and not re.search(r"подбор|цел[ьи]", text)
    )
    if is_compare_mode and state.last_ordered_ids:
        _note_tool("catalog.lookup_fund", "explain_selection")
        if target.id in state.last_ordered_ids:
            pos = list(state.last_ordered_ids).index(target.id) + 1
            why_payload = {
                "found": True,
                "outcome": "already_selected",
                "stage": "comparison_selected",
                "fund_id": target.id,
                "label": target.label,
                "rank": pos,
                "reason": (
                    f"**{target.label}** уже включён в текущее сравнение (#{pos} "
                    f"по приоритету «{CRITERIA.get(state.criterion, state.criterion)}»)."
                ),
            }
        else:
            active_names = ", ".join(by_id[fid].label for fid in state.last_ordered_ids if fid in by_id)
            reason = (
                f"Сейчас в сравнении участвуют только выбранные вами фонды ({active_names}), "
                f"поэтому **{target.label}** в этот список не добавлялся."
            )
            why_payload = {
                "found": True,
                "outcome": "excluded",
                "stage": "not_in_manual_compare",
                "fund_id": target.id,
                "label": target.label,
                "group": target.group,
                "group_name": GROUPS.get(target.group, target.group),
                "reason": reason,
            }
        return replace(state, last_action="explain_selection"), {
            "reply": why_payload["reason"],
            "brief": why_payload["reason"],
            "action": "explain_selection",
            "why_not": why_payload,
            "evaluation": None,
            "gesture": "explain",
            **_meta_fields(state),
        }

    _note_tool("goal.evaluate", "explain_selection")
    goal_input = GoalInput(
        goal_kind=state.goal or "save",
        amount=state.amount_rub,
        amount_unknown=state.amount_unknown or (state.amount_rub is None),
        target=state.target_rub,
        target_skipped=state.target_skipped or (state.target_rub is None),
        months=state.horizon_months,
        months_unknown=state.months_unknown or (state.horizon_months is None),
        liquidity=state.liquidity,
        risk_tolerance=state.risk_tolerance,
        criterion=state.criterion,
    )
    why_payload = explain_fund_in_goal(goal_input, funds, target.id)
    reason = str(why_payload.get("reason") or "")
    extra = (
        f" Данные карточки на {snap_date}: группа «{why_payload.get('group_name', '')}», "
        f"расходы {why_payload.get('fee_text', '—')}, просадка {why_payload.get('drawdown_text', '—')}."
    )
    return replace(state, last_action="explain_selection"), {
        "reply": (reason + extra).strip(),
        "brief": reason,
        "action": "explain_selection",
        "why_not": why_payload,
        "evaluation": None,
        "gesture": "explain",
        **_meta_fields(state),
    }


def _sanitized_state_ids(state: AgentState, funds: tuple[Fund, ...]) -> AgentState:
    valid_ids = {f.id for f in funds}
    return replace(
        state,
        fund_ids=tuple(fid for fid in state.fund_ids if fid in valid_ids)[:5],
        last_ordered_ids=tuple(fid for fid in state.last_ordered_ids if fid in valid_ids)[:5],
        manual_compare_ids=tuple(fid for fid in state.manual_compare_ids if fid in valid_ids)[:5],
        last_search_ids=tuple(fid for fid in state.last_search_ids if fid in valid_ids)[:5],
        focused_fund_id=state.focused_fund_id if state.focused_fund_id in valid_ids else "",
    )


def run_agent_turn(
    message: str,
    state: AgentState,
    funds: tuple[Fund, ...],
    *,
    cloud_plan: dict[str, Any] | None = None,
    adjustment: dict[str, Any] | None = None,
    role: str = "public_client",
    tool_log: list[str] | None = None,
    catalog_revision: int = 0,
) -> tuple[AgentState, dict[str, Any]]:
    """Execute one deterministic (or cloud-guided) turn through a single server-side RBAC ACL gate."""
    state = _sanitized_state_ids(state, funds)
    norm_role = str(role or "").strip().casefold()
    trusted = "readonly_guest" if norm_role in {"guest", "readonly_guest"} else None
    eff_role = resolve_role(trusted_role=trusted)
    if cloud_plan and cloud_plan.get("action") and not authorize_tool_call(eff_role, str(cloud_plan["action"])):
        return state, {
            "reply": "Недостаточно прав роли для выполнения этого действия.",
            "action": "rbac_denied",
            "gesture": "explain",
            "tools_called": [],
            **_meta_fields(state),
        }

    prev_tools = getattr(_TOOL_RECORDER, "tools", None)
    prev_actions = getattr(_TOOL_RECORDER, "actions", None)
    prev_role = getattr(_TOOL_RECORDER, "role", None)
    local_tools: list[str] = []
    local_actions: list[str] = []
    _TOOL_RECORDER.tools = local_tools
    _TOOL_RECORDER.actions = local_actions
    _TOOL_RECORDER.role = eff_role
    try:
        candidate_state, candidate_result = _run_agent_turn_core(
            message,
            state,
            funds,
            cloud_plan=cloud_plan,
            adjustment=adjustment,
            catalog_revision=catalog_revision,
        )
    except _ToolDenied:
        if tool_log is not None:
            tool_log.extend(t for t in local_tools if t not in tool_log)
        return state, {
            "reply": "Недостаточно прав роли для выполнения этого действия.",
            "action": "rbac_denied",
            "gesture": "explain",
            "tools_called": local_tools,
            **_meta_fields(state),
        }
    finally:
        _TOOL_RECORDER.tools = prev_tools
        _TOOL_RECORDER.actions = prev_actions
        _TOOL_RECORDER.role = prev_role

    if catalog_revision and not candidate_result.get("stale_result"):
        candidate_state = replace(candidate_state, catalog_revision=catalog_revision)
        if isinstance(candidate_result.get("state"), dict):
            candidate_result["state"]["catalog_revision"] = catalog_revision

    final_action = str(candidate_result.get("action") or "")
    pref_fields_changed = any(
        getattr(candidate_state, f) != getattr(state, f)
        for f in (
            "goal", "amount_rub", "target_rub", "horizon_months",
            "liquidity", "risk_tolerance", "criterion",
            "amount_unknown", "target_skipped", "months_unknown",
        )
    )
    if pref_fields_changed and final_action != "reset_goal" and "update_preferences" not in local_actions:
        local_actions.append("update_preferences")
    actions_to_check = list(dict.fromkeys([*local_actions, *([final_action] if final_action else [])]))
    if any(not authorize_tool_call(eff_role, act) for act in actions_to_check):
        return state, {
            "reply": "Недостаточно прав роли для выполнения этого действия.",
            "action": "rbac_denied",
            "gesture": "explain",
            "tools_called": [],
            **_meta_fields(state),
        }

    if tool_log is not None:
        for t in local_tools:
            if t not in tool_log:
                tool_log.append(t)
    return candidate_state, {**candidate_result, "tools_called": local_tools}


def _run_agent_turn_core(
    message: str,
    state: AgentState,
    funds: tuple[Fund, ...],
    *,
    cloud_plan: dict[str, Any] | None = None,
    adjustment: dict[str, Any] | None = None,
    catalog_revision: int = 0,
) -> tuple[AgentState, dict[str, Any]]:
    """Core turn router and action executor."""
    snap_date = state.snapshot_date or day_text(max(f.checked_on for f in funds))
    text = message.casefold().replace("ё", "е").strip()

    stale_reply = _stale_revision_guard(state, catalog_revision, snap_date, text, contextual_reference=bool(coaching_intent(text)))
    if stale_reply is not None:
        return stale_reply

    # 0) Structured exact adjustment or explicit reset from button click (no text rounding!)
    if isinstance(adjustment, dict) and adjustment.get("field") == "reset":
        return _perform_goal_reset(state, funds)

    if isinstance(adjustment, dict) and adjustment.get("field") in {"amount", "target", "months", "risk_tolerance", "criterion"}:
        adj_field = adjustment["field"]
        adj_val = adjustment.get("new_value")
        patch: dict[str, Any] = {}
        try:
            if adj_field == "amount":
                v = float(adj_val)
                if math.isfinite(v) and v > 0:
                    patch["amount_rub"] = v
            elif adj_field == "target":
                v = float(adj_val)
                if math.isfinite(v) and v > 0:
                    patch["target_rub"] = v
            elif adj_field == "months":
                v_m = int(adj_val)
                if v_m > 0:
                    patch["horizon_months"] = v_m
            elif adj_field == "risk_tolerance" and str(adj_val) in {"low", "moderate", "high", "unknown"}:
                patch["risk_tolerance"] = str(adj_val)
                patch["paused"] = False
                patch["educational_only"] = False
            elif adj_field == "criterion" and str(adj_val) in CRITERIA:
                patch["criterion"] = str(adj_val)
        except (TypeError, ValueError):
            patch = {}

        if patch:
            updated = action_update_preferences(state, patch)
            diff_dict, diff_line = _format_profile_diff(state, updated)
            horizon_resolved = (updated.horizon_months is not None) or updated.months_unknown
            risk_resolved = bool(updated.risk_tolerance)
            defer_funds = not (horizon_resolved and risk_resolved)
            preliminary = (not defer_funds) and (not updated.liquidity) and updated.risk_tolerance != "none"
            next_state, eval_data = action_evaluate_goal(
                replace(updated, pending_action={}, last_turn_diff=diff_dict),
                funds,
                defer_funds=defer_funds,
                preliminary=preliminary,
            )
            next_slot, follow_up, quick_replies = _next_missing_slot_and_question(next_state, eval_data["status"])
            next_state = replace(next_state, awaiting_slot=next_slot)
            lines = [p for p in (diff_line, eval_data["rate_explanation"]) if p]
            if eval_data["status"] == "matched" and eval_data["ranked_funds"]:
                lines.append(_goal_match_summary_line(eval_data, preliminary))
            elif eval_data["blocking_reason"]:
                lines.append(eval_data["blocking_reason"])
            if follow_up:
                lines.append(follow_up)
            return next_state, {
                "reply": "\n\n".join(lines),
                "action": "evaluate_goal",
                "evaluation": eval_data,
                "educational_only": next_state.educational_only,
                "gesture": "offer" if eval_data["ranked_funds"] else ("question" if follow_up else "explain"),
                "quick_replies": quick_replies,
            }

    if not text:
        return state, {
            "reply": "Напишите вопрос или укажите сумму и срок, например: «У меня 100 000 ₽ на 3 года».",
            "action": "prompt",
        }

    if intent := coaching_intent(text):
        return _coach(state, intent)

    if cloud_plan and cloud_plan.get("action") == "scope_refusal":
        return state, {
            "reply": "Я Мистер Тренд. Могу объяснить, как работают паевые фонды, найти и сравнить варианты в каталоге ФинМаяка или помочь рассчитать цель.",
            "action": "scope_refusal",
            "gesture": "explain",
            **_meta_fields(state),
        }

    range_error = _find_invalid_ranges(text)
    if range_error:
        return state, {
            "reply": range_error,
            "action": "validation_error",
            "gesture": "explain",
        }

    if state.awaiting_slot == "confirmation" and state.pending_action:
        if re.search(r"отмен|другое|сброс", text):
            return replace(state, awaiting_slot="", pending_action={}), {
                "reply": "Хорошо, уточните сумму с единицами измерения и срок, например: «100 000 ₽ на 2 года».",
                "action": "clarify",
                "gesture": "question",
            }

    if re.search(
        r"передумал\w*|нач(?:ат\w*|н[её]м)\s+(?:вс[её]\s+)?заново|\bзаново\b|с\s+чистого\s+листа|"
        r"нач(?:ать|н[её]м)\s+сначала|сброс\w*\s+(?:задач\w*|цел[ьи]|профил\w*|параметр\w*|подбор\w*|вс[её])",
        text,
    ) or (cloud_plan and cloud_plan.get("action") == "reset_goal"):
        return _perform_goal_reset(state, funds)

    # Guarantee / strict zero-loss check (respecting negations like "Я не прошу гарантий")
    asks_guarantee, strict_no_loss = _requests_guarantee_or_zero_loss(text)
    if asks_guarantee or (
        cloud_plan
        and (cloud_plan.get("guarantee") or cloud_plan.get("action") == "guarantee_warning")
        and not _is_negated_guarantee(text)
    ):
        pref_patch: dict[str, Any] = {"paused": True, "educational_only": True, "awaiting_slot": ""}
        if strict_no_loss:
            pref_patch["risk_tolerance"] = "none"
        new_ver = state.profile_version + 1
        res_id = f"guard-{new_ver}"
        saved_manual = _saved_manual_items(state, funds)
        next_state = action_update_preferences(state, pref_patch)
        next_state = replace(
            next_state,
            fund_ids=(),
            last_ordered_ids=(),
            last_search_ids=(),
            focused_fund_id="",
            preliminary=False,
            last_action="guarantee_warning",
            pending_action={},
            profile_version=new_ver,
            result_id=res_id,
        )
        if strict_no_loss:
            reply = (
                "Понимаю, как важно сохранить вложения целиком. У паевых фондов нет защиты от просадок — стоимость пая может снизиться.\n\n"
                "Чтобы не предлагать неподходящие варианты, подбор сейчас на паузе. Можем разобрать показатели или посмотреть учебное сравнение."
            )
        else:
            reply = GUARANTEE_REPLY
        return next_state, {
            "reply": reply,
            "action": "guarantee_warning",
            "evaluation": None,
            "comparison": None,
            "educational_only": True,
            "saved_manual_compare": saved_manual,
            "result_id": res_id,
            "profile_version": new_ver,
            "gesture": "explain",
            "quick_replies": [
                {"label": "Учебное сравнение INFL и SUGB", "message": "Сравни INFL и SUGB как учебный пример"},
                {"label": "Что такое просадка?", "message": "Что такое просадка?"},
                {"label": "Допустить небольшие колебания", "message": "Готов к небольшим колебаниям"},
            ],
        }

    horizon_parse = _extract_horizon_with_spans(text, state.horizon_months)
    if horizon_parse.missing_base:
        return replace(state, awaiting_slot="horizon"), {
            "reply": (
                "Вы попросили изменить срок, но исходный срок пока не задан. "
                "Уточните, от какого срока считать (например: «На 3 года» или «У меня 100 000 ₽ на 12 мес.»)."
            ),
            "action": "clarify",
            "gesture": "question",
            "quick_replies": [
                {"label": "На 12 месяцев", "message": "На 12 месяцев"},
                {"label": "На 3 года", "message": "На 3 года"},
            ],
        }

    is_edu_example_phrase = bool(
        re.search(r"\bпример(?:е|а|ом|ы)?\b", text)
        and not re.search(r"подбер|вложить|купить|хочу|через|срок|месяц|год|лет", text)
    )
    if is_edu_example_phrase:
        amt_parsed, tgt_parsed, is_ambig_num = None, None, False
    else:
        amt_parsed, tgt_parsed, is_ambig_num = _extract_amounts(text, horizon_parse.spans)
    if is_ambig_num and not (state.amount_rub and re.search(r"хоч|цел", text)):
        raw_num = int(amt_parsed) if amt_parsed else 0
        return replace(state, awaiting_slot="confirmation", pending_action={"confirm": True}), {
            "reply": f"Уточните, пожалуйста: вы имели в виду **{raw_num:,} ₽** или **{raw_num:,} тыс. ₽**? Напишите сумму с единицей (например: «100 000 ₽ на 2 года»).".replace(",", " "),
            "action": "confirm_parse",
            "gesture": "question",
            "quick_replies": [
                {"label": f"{raw_num} тыс. ₽ на 2 года", "message": f"{raw_num} тыс. ₽ на 2 года"},
                {"label": f"{raw_num} ₽ на 2 года", "message": f"{raw_num} ₽ на 2 года"},
            ],
        }

    mentioned_ids, unknown_tickers = _extract_tickers_and_unknown(message, funds)
    risk_parsed, liq_parsed, is_ambig_risk = _parse_risk_and_liquidity(text, state.awaiting_slot)

    lifting_restriction = bool(
        (state.paused or state.risk_tolerance == "none")
        and (risk_parsed in {"low", "moderate", "high"} or re.search(r"снять\s+огранич|продолж\w*\s+подбор", text))
    )
    if lifting_restriction:
        state = action_update_preferences(state, {"paused": False, "educational_only": False})

    slot_amount_unknown = state.awaiting_slot == "amount" and bool(re.search(r"\b(?:не\s+знаю|пропуст)\b", text))
    slot_months_unknown = state.awaiting_slot == "horizon" and bool(re.search(r"\b(?:не\s+знаю|пропуст)\b", text))
    if re.search(r"\bпока\s+не\s+знаю\s+срок\b|\bсрок\s+не\s+знаю\b", text):
        slot_months_unknown = True
    if re.search(r"\bпока\s+не\s+знаю\s+сумм\b|\bсумм\w*\s+не\s+знаю\b", text):
        slot_amount_unknown = True

    if is_ambig_risk:
        return replace(state, awaiting_slot="risk_tolerance"), {
            "reply": f"Ответ «{message.strip()}» можно понять по-разному. Выберите допустимое отношение к снижению стоимости:",
            "action": "clarify",
            "gesture": "question",
            "quick_replies": [
                {"label": "Не готов к снижению", "message": "Мне точно нельзя потерять ни рубля"},
                {"label": "Небольшое колебание", "message": "Допустимо небольшое колебание"},
                {"label": "Умеренные колебания", "message": "Готов к умеренным колебаниям"},
                {"label": "Заметные просадки", "message": "Не боюсь просадок"},
                {"label": "Пока не знаю", "message": "Пока не знаю"},
            ],
        }

    # Explicit add/remove commands on active comparison set ("Мне подходят оба. Убери INFL", "Добавь TBEU")
    is_remove_cmd = bool(re.search(r"\b(?:убер\w*|удал\w*|исключ\w*|без)\b", text))
    is_add_cmd = bool(re.search(r"\b(?:добав\w*|включ\w*|докинь)\b", text))
    comparison_pool = state.last_ordered_ids or state.fund_ids or state.manual_compare_ids
    pos_fund_id = _resolve_positional_fund(text, comparison_pool)

    if is_remove_cmd and (mentioned_ids or pos_fund_id or re.search(r"очист\w*\s+сравн|сброс\w*\s+сравн|все\b", text)):
        active_set = list(state.fund_ids or state.manual_compare_ids)
        to_remove = set(mentioned_ids or ([pos_fund_id] if pos_fund_id else active_set))
        remaining = [fid for fid in active_set if fid not in to_remove]
        editing_manual = bool(
            state.manual_compare_ids
            and (
                not state.fund_ids
                or set(active_set) == set(state.manual_compare_ids)
                or state.last_action in {"compare_funds", "compare_updated"}
            )
            and set(remaining).issubset(set(state.manual_compare_ids))
        )
        next_manual = tuple(remaining) if editing_manual else state.manual_compare_ids
        by_id = {f.id: f for f in funds}
        removed_labels = ", ".join(by_id[r].label for r in to_remove if r in by_id) or "выбранные фонды"
        if len(remaining) >= 2:
            next_state, cmp_data = action_compare_funds(state, funds, remaining, state.criterion, educational_only=state.educational_only)
            next_state = replace(next_state, manual_compare_ids=next_manual)
            return next_state, {
                "reply": f"Убрал {removed_labels} из сравнения. {cmp_data['headline']}",
                "action": "compare_funds",
                "comparison": cmp_data,
                "gesture": "offer",
                **_meta_fields(next_state),
            }
        elif len(remaining) == 1:
            rem_f = by_id.get(remaining[0])
            new_ver = state.profile_version + 1
            next_state = replace(
                state,
                fund_ids=tuple(remaining),
                last_ordered_ids=tuple(remaining),
                manual_compare_ids=next_manual,
                last_action="compare_updated",
                profile_version=new_ver,
                result_id=f"cmp-{new_ver}",
            )
            return next_state, {
                "reply": f"Убрал {removed_labels}. В сравнении остался 1 фонд: **{rem_f.label if rem_f else remaining[0]}** — добавьте ещё один фонд для таблицы.",
                "action": "compare_updated",
                "comparison": None,
                "gesture": "explain",
                **_meta_fields(next_state),
            }
        else:
            new_ver = state.profile_version + 1
            next_state = replace(
                state,
                fund_ids=(),
                last_ordered_ids=(),
                manual_compare_ids=() if editing_manual else state.manual_compare_ids,
                last_action="compare_cleared",
                profile_version=new_ver,
                result_id=f"cmp-{new_ver}",
            )
            return next_state, {
                "reply": f"Убрал {removed_labels} — набор сравнения очищен.",
                "action": "compare_updated",
                "comparison": None,
                "gesture": "explain",
                **_meta_fields(next_state),
            }

    if is_add_cmd and mentioned_ids:
        merged = list(dict.fromkeys([*(state.fund_ids or state.manual_compare_ids), *mentioned_ids]))[:5]
        if len(merged) >= 2:
            next_state, cmp_data = action_compare_funds(state, funds, merged, state.criterion, educational_only=state.educational_only)
            return next_state, {
                "reply": f"Добавил в сравнение. {cmp_data['headline']}",
                "action": "compare_funds",
                "comparison": cmp_data,
                "gesture": "offer",
                **_meta_fields(next_state),
            }
        new_ver = state.profile_version + 1
        next_manual = tuple(merged) if state.last_action != "evaluate_goal" else state.manual_compare_ids
        next_state = replace(
            state,
            fund_ids=tuple(merged),
            last_ordered_ids=tuple(merged),
            manual_compare_ids=next_manual,
            last_action="compare_updated",
            profile_version=new_ver,
            result_id=f"cmp-{new_ver}",
        )
        return next_state, {
            "reply": "Фонд добавлен. Укажите ещё один тикер, чтобы сравнить их вместе.",
            "action": "compare_updated",
            "gesture": "explain",
            **_meta_fields(next_state),
        }

    # Explicit sources query ("Где источник?", "Откуда цифра?")
    if re.search(r"откуда\s+(?:цифр|данн|эт\w+)|где\s+(?:источник|взяты|посмотреть\s+источник)|какие\s+источники|покажи\s+источник", text):
        return _format_sources_reply(state, funds, snap_date, catalog_revision)

    # Direct cheapest-funds request without profile distortion ("Покажи самые дешёвые фонды...")
    if re.search(r"\bсам\w*\s+деш[её]в|\bдешевле\s+всего|\bминимальн\w*\s+расход", text) and not re.search(r"почему|не\s+сам", text):
        return _format_cheapest_reply(state, funds, text, snap_date)

    # Direct explanation why a specific fund did or did not enter the current selection/comparison
    if _is_why_not_fund_query(text, mentioned_ids, unknown_tickers):
        return _handle_why_not_fund(state, funds, message, text, snap_date, mentioned_ids, unknown_tickers)

    # Explicit explanation of current shortlist ("Почему эти варианты?", "Почему не самый дешёвый?", "Что получаю и чем жертвую?")
    if (
        re.search(r"\bпочему\b.*(?:порядок|порядке|первым|первой|выше|ниже|дороже|не\s+сам\w*\s+деш)", text)
        or re.search(r"почему\s+(?:эти|такой\s+выбор|этот\s+список|именно\s+они|изменил|поменял|этот\s+фонд|не\s+взял)", text)
        or re.search(r"объясни\s+(?:выбор|подбор)|что\s+получаю|чем\s+жертвую|в\s+ч[её]м\s+компромисс", text)
    ) or (
        cloud_plan and cloud_plan.get("action") == "explain_selection"
    ):
        is_comparison = state.last_action == "compare_funds" or state.result_id.startswith("cmp-")
        # Older browser sessions can have a manual comparison without a server result ID.
        is_comparison = is_comparison or (
            bool(state.manual_compare_ids)
            and set(state.last_ordered_ids) == set(state.manual_compare_ids)
            and not state.result_id.startswith("eval-")
        )
        if len(state.last_ordered_ids) >= 2 and is_comparison and not state.last_search_ids:
            _, cmp_data = action_compare_funds(state, funds, state.last_ordered_ids, state.criterion, educational_only=state.educational_only)
            diff_note = ""
            criterion_change = state.last_turn_diff.get("criterion")
            if isinstance(criterion_change, (list, tuple)) and len(criterion_change) == 2:
                old_c, new_c = criterion_change
                if isinstance(old_c, str) and old_c in CRITERIA and new_c == state.criterion and old_c != new_c:
                    diff_note = f" Критерий изменился с «{CRITERIA[old_c]}» на «{CRITERIA[new_c]}»."
            fact_lines = []
            for fund in cmp_data["ordered"]:
                period = fund["drawdown_months"]
                label = f"просадка за {period} мес." if period else "историческая просадка"
                drawdown = _fund_fact(label, fund["drawdown_text"], fund["drawdown_date"])
                fee = _fund_fact("расходы за год", fund["fee_text"], fund["fee_date"])
                fact_lines.append(f"**{fund['label']}**: {fee}, {drawdown}")
            tradeoff_lines = " ".join(
                f"{tr['label']}: {tr['gain']} {tr['sacrifice']}"
                for tr in cmp_data["tradeoffs"][:2]
            )
            items_desc = "; ".join(fact_lines)
            warn_txt = (" " + " ".join(cmp_data["warnings"])) if cmp_data["warnings"] else ""
            cmp_data.update(result_id=state.result_id, profile_version=state.profile_version)
            sel_exp = {
                "mode": "comparison",
                "criterion": state.criterion,
                "drawdown_reference_date": cmp_data["drawdown_reference_date"],
                "ordered_ids": list(state.last_ordered_ids),
                "tradeoffs": cmp_data["tradeoffs"],
                "warnings": cmp_data["warnings"],
            }
            return state, {
                "reply": (
                    f"Сравнение отсортировано по показателю «{CRITERIA[state.criterion]}». "
                    f"{cmp_data['headline']}{diff_note}\n\n{tradeoff_lines}\n\n"
                    f"Данные из снимка от {snap_date}: {items_desc}.{warn_txt}"
                ).strip(),
                "action": "explain_selection",
                "comparison": cmp_data,
                "selection_explanation": sel_exp,
                "gesture": "explain",
                **_meta_fields(state),
            }

        if state.last_search_ids:
            return state, {
                "reply": "Этот список получен поиском по каталогу. Для сравнения выберите расходы или историческую просадку. "
                         "Для подбора по цели я уточню срок, сумму и готовность к колебаниям.",
                "action": "explain_selection",
                "gesture": "explain",
                **_meta_fields(state),
            }

        defer_funds = not ((state.horizon_months is not None or state.months_unknown) and state.risk_tolerance)
        _, ev_data = action_evaluate_goal(state, funds, defer_funds=defer_funds, preliminary=state.preliminary)
        trace_str = " ".join(ev_data["rule_trace"])
        _, diff_line = _format_profile_diff(state, state)
        changes = state.last_turn_diff.get("changed")
        horizons = changes.get("horizon_months") if isinstance(changes, dict) else None
        if isinstance(horizons, (list, tuple)) and len(horizons) == 2 and all(type(h) is int and h > 0 for h in horizons) and ev_data["rate_display"]:
            old_h, new_h = horizons
            diff_note = f"\nЧто изменилось: срок {old_h} → {new_h} мес., требуемый темп пересчитан до {ev_data['rate_display']} в год."
        elif diff_line:
            diff_note = f"\n{diff_line}"
        else:
            diff_note = ""
        sel_exp = ev_data.get("selection_explanation") or {}
        if ev_data["ranked_funds"]:
            fund_lines = "; ".join(
                f"**{f['label']}** (расходы {f['fee_text']}, просадка {f['drawdown_text']})"
                for f in ev_data["ranked_funds"]
            )
            head = (
                f"Предварительно выбрана группа «{ev_data['recommended_group_name']}»."
                if state.preliminary
                else f"Выбрана группа «{ev_data['recommended_group_name']}»."
            )
            counts = sel_exp.get("stage_counts") or {}
            extra_parts = []
            if counts:
                extra_parts.append(
                    f"Этапы отбора: в группе {counts.get('in_group', 0)}, прошли проверку входа {counts.get('passed_minimum', 0)}, "
                    f"сопоставимы {counts.get('comparable', 0)}, отобрано {counts.get('selected', 0)}."
                )
            excl = sel_exp.get("exclusions") or []
            if excl:
                extra_parts.append("Исключения/ограничения данных: " + "; ".join(excl) + ".")
            alt = sel_exp.get("closest_alternative")
            if alt:
                extra_parts.append(
                    f"Ближайшая альтернатива: **{alt['label']}** (расходы {alt['fee_text']} — не вошла: {alt['why_not']})."
                )
            if re.search(r"что получа|чем жертв|компромисс|плюс\w*\s+и\s+минус", text):
                tr_parts = [
                    f"**{sr['label']}**: {sr['tradeoff']}"
                    for sr in (sel_exp.get("selected_reasons") or [])[:2]
                    if sr.get("tradeoff")
                ]
                if tr_parts:
                    extra_parts.append("Компромиссы (что получаете и чем жертвуете): " + " ".join(tr_parts))
            extra_block = ("\n\n" + " ".join(extra_parts)) if extra_parts else ""
            reply = f"{head}{diff_note}\n\n{trace_str}\n\nВарианты: {fund_lines}.{extra_block}"
        else:
            reply = (
                f"Сейчас подтверждённых вариантов нет. "
                f"{ev_data['blocking_reason'] or 'Уточните срок и отношение к риску, чтобы подобрать группу и фонды.'}"
            )
        ev_data.update(result_id=state.result_id, profile_version=state.profile_version)
        return state, {
            "reply": reply,
            "action": "explain_selection",
            "evaluation": ev_data if ev_data["ranked_funds"] else None,
            "selection_explanation": sel_exp,
            "gesture": "explain",
            **_meta_fields(state),
        }

    req_pos = _requested_position(text)
    if req_pos is not None and not mentioned_ids:
        context_pool = state.last_search_ids or comparison_pool
        if req_pos >= len(context_pool):
            pool_msg = (
                f"В текущем наборе только {len(context_pool)} фонда(ов) — уточните, о каком именно фонде или тикере речь."
                if context_pool else
                "Активный список фондов пуст. Назовите тикер или попросите сравнить пару фондов (например: «Сравни INFL и SUGB»)."
            )
            return replace(state, awaiting_slot="", last_action="clarify"), {
                "reply": pool_msg,
                "action": "clarify",
                "gesture": "question",
                **_meta_fields(state),
            }

    if not mentioned_ids and (
        re.search(r"просад|комисс|расход|доход|миним|звезд|подроб|карточ", text)
        or (req_pos is not None and (state.last_search_ids or comparison_pool))
    ):
        context_pool = state.last_search_ids or comparison_pool
        ref = _resolve_positional_fund(text, context_pool)
        asks_best = bool(re.search(r"сам\w*\s+подходящ|\bлучш\w*\s+(?:фонд|вариант)|\bу\s+лучш", text))
        if asks_best and state.last_search_ids and len(state.last_search_ids) > 1:
            return state, {
                "reply": "В поиске несколько фондов. Какой критерий вам важнее: фактические расходы или историческая просадка?",
                "action": "clarify",
                "gesture": "question",
                "quick_replies": [
                    {"label": "Сравнить по расходам", "message": "Сравни найденные фонды по расходам"},
                    {"label": "Сравнить по просадке", "message": "Сравни найденные фонды по просадке"},
                ],
                **_meta_fields(state),
            }
        if not ref and asks_best and ((state.last_search_ids and len(context_pool) == 1) or (
            state.result_id.startswith(("eval-", "guide-")) and not state.last_search_ids and state.last_ordered_ids
        )):
            ref = context_pool[0]
        if not ref and re.search(r"\b(?:у\s+(?:него|нее|этого\s+фонда)|по\s+нему)\b", text):
            ref = state.focused_fund_id or (context_pool[0] if len(context_pool) == 1 else "")
        details = action_get_fund_details(funds, ref) if ref else {}
        if details.get("found"):
            return _format_single_fund_response(state, funds, details, text, plan=cloud_plan)

    gold_search = re.fullmatch(r"(?:покажи(?:те)?\s+|найди(?:те)?\s+)?(?:фонды?\s+(?:с\s+золотом|на\s+золото)|золотые\s+фонды)[?.!]*", text)
    if gold_search:
        return _search_reply(state, funds, action_search_funds(funds, "золот", group="metals", limit=4))

    # Cloud plan fund references
    cloud_action, cloud_refs, cloud_topic, cloud_query = _apply_cloud_plan_merge({}, cloud_plan)
    if not mentioned_ids and cloud_refs:
        for ref in cloud_refs:
            found_det = action_get_fund_details(funds, ref)
            if found_det.get("found") and found_det["id"] not in mentioned_ids:
                mentioned_ids.append(found_det["id"])
            elif re.fullmatch(r"[A-Za-z]{2,8}", ref.strip()):
                unknown_tickers.append(ref.strip().upper())

    # Single fund inquiry ("Какая комиссия у INFL?" or cloud get_fund_details) - PRESERVES active pair if >=2 funds!
    if len(mentioned_ids) == 1 and not re.search(r"сравн", text):
        details = action_get_fund_details(funds, mentioned_ids[0])
        if details.get("found"):
            return _format_single_fund_response(state, funds, details, text, plan=cloud_plan)

    if cloud_action == "get_fund_details" and not mentioned_ids and (pos_fund_id or cloud_query):
        details = action_get_fund_details(funds, pos_fund_id or cloud_query)
        if details.get("found"):
            return _format_single_fund_response(state, funds, details, text, plan=cloud_plan)
        if details.get("ambiguous"):
            cands = details.get("candidates") or []
            return _search_reply(state, funds, {"count": len(cands), "matches": cands}, ambiguous=True)

    # Resume active fund comparison after an educational/knowledge aside ("Вернёмся к сравнению")
    if re.search(
        r"^(?:давай(?:те)?\s+)?(?:верн[её]мся|вернуться|верни(?:сь)?|продолж\w*|перейд[её]м|назад)\s+к\s+сравнени\w*"
        r"|^продолж\w*\s+сравнени",
        text,
    ):
        resume_ids = (
            state.manual_compare_ids
            if len(state.manual_compare_ids) >= 2
            else (state.last_ordered_ids if len(state.last_ordered_ids) >= 2 else state.fund_ids)
        )
        if len(resume_ids) >= 2:
            edu_mode = state.educational_only or state.paused or state.risk_tolerance == "none"
            next_state, cmp_data = action_compare_funds(state, funds, resume_ids, state.criterion, educational_only=edu_mode)
            labels = " и ".join(row["label"] for row in cmp_data["ordered"][:3])
            reply = f"Возвращаемся к сравнению прежних фондов ({labels}). {cmp_data['headline']}".strip()
            return next_state, {
                "reply": reply,
                "action": "compare_funds",
                "comparison": cmp_data,
                "educational_only": edu_mode,
                "result_id": next_state.result_id,
                "profile_version": next_state.profile_version,
                "gesture": "offer",
            }
        return replace(state, awaiting_slot="", last_action="clarify"), {
            "reply": "Активного сравнения пока нет — назовите два фонда или тикера, например: «Сравни INFL и SUGB».",
            "action": "clarify",
            "gesture": "question",
            **_meta_fields(state),
        }

    # Comparison ("Сравни INFL и SUGB") — also handles educational mode!
    cloud_crit = cloud_plan.get("criterion") if cloud_plan and cloud_plan.get("criterion") in CRITERIA else None
    if len(mentioned_ids) >= 2 or (re.search(r"сравн", text) and len(mentioned_ids) >= 2) or (
        cloud_action == "compare_funds" and len(mentioned_ids) >= 2
    ):
        crit = (
            "fee" if re.search(r"расход|комисс|подешевле|дешевле", text)
            else "drawdown" if re.search(r"просад|риск", text)
            else cloud_crit or state.criterion
        )
        edu_mode = state.educational_only or state.paused or state.risk_tolerance == "none"
        next_state, cmp_data = action_compare_funds(state, funds, mentioned_ids, crit, educational_only=edu_mode)
        prefix = (
            "**Учебное сравнение (без рекомендации к покупке):** при условии сохранности капитала сравнение носит справочный характер. "
            if edu_mode else ""
        )
        reply = prefix + cmp_data["headline"]
        if cmp_data["tradeoffs"]:
            t0 = cmp_data["tradeoffs"][0]
            reply += f" Что получаю у {t0['label']}: {t0['gain']} Чем жертвую: {t0['sacrifice']}"
        return next_state, {
            "reply": reply,
            "action": "compare_funds",
            "comparison": cmp_data,
            "educational_only": edu_mode,
            "result_id": next_state.result_id,
            "profile_version": next_state.profile_version,
            "gesture": "offer",
        }

    # Educational comparison of saved/demo pair when paused
    if (state.paused or state.risk_tolerance == "none") and re.search(r"учебн\w*\s+сравн|покажи\s+сравн|сравни\s+фонд", text):
        pair = state.manual_compare_ids if len(state.manual_compare_ids) >= 2 else (state.fund_ids if len(state.fund_ids) >= 2 else ("191", "152"))
        next_state, cmp_data = action_compare_funds(state, funds, pair, state.criterion, educational_only=True)
        reply = (
            "**Учебное сравнение (без рекомендации к покупке):** ограничение риска остаётся активным. "
            + cmp_data["headline"]
        )
        return next_state, {
            "reply": reply,
            "action": "compare_funds",
            "comparison": cmp_data,
            "educational_only": True,
            "result_id": next_state.result_id,
            "profile_version": next_state.profile_version,
            "gesture": "offer",
        }

    # Criterion switch or paraphrased comparison on active pair ("Разложи эти варианты по тому, сколько из них съедают расходы")
    has_goal_numbers = amt_parsed is not None or tgt_parsed is not None or horizon_parse.months is not None
    asks_term_def = bool(re.search(r"что такое|что за|что знач|как счит|зачем", text))
    new_crit = None
    if not asks_term_def:
        if re.search(
            r"важн\w*\s+(?:расход|комисс)|по\s+(?:величине\s+)?(?:расход|комисс)|ниже\s+(?:расход|комисс)|"
            r"подешевле|\bдешевле\b|съеда\w*\s+расход|(?:разлож|сопостав|пересчит|отсортир|сравн)\w*[^.!?\n]{0,40}(?:расход|комисс)",
            text,
        ):
            new_crit = "fee"
        elif re.search(
            r"важн\w*\s+просад|меньше\s+просад|по\s+(?:величине\s+)?просад|"
            r"(?:разлож|сопостав|пересчит|отсортир|сравн)\w*[^.!?\n]{0,40}просад",
            text,
        ):
            new_crit = "drawdown"
        elif re.search(r"\bнаоборот\b|\bпо\s+другому\s+(?:критери|приоритет)", text):
            new_crit = "drawdown" if state.criterion == "fee" else "fee"
        elif cloud_crit and cloud_action in {"compare_funds", "update_preferences"}:
            new_crit = cloud_crit

    active_pair = state.last_search_ids or (state.fund_ids if len(state.fund_ids) >= 2 else state.manual_compare_ids)
    if not has_goal_numbers and not asks_term_def and len(active_pair) >= 2 and (new_crit or cloud_action == "compare_funds"):
        target_crit = new_crit or state.criterion
        prev_ordered = state.last_ordered_ids
        old_crit = state.criterion
        edu_mode = state.educational_only or state.paused or state.risk_tolerance == "none"
        next_state, cmp_data = action_compare_funds(
            state, funds, active_pair, target_crit, educational_only=edu_mode
        )
        next_state = replace(next_state, last_turn_diff={"criterion": [old_crit, target_crit]})
        switched = bool(prev_ordered and next_state.last_ordered_ids and prev_ordered[0] != next_state.last_ordered_ids[0])
        prefix = "Порядок изменился. " if switched else ""
        if next_state.educational_only:
            prefix = "**Учебное сравнение:** " + prefix
        reply = prefix + cmp_data["headline"]
        if cmp_data["tradeoffs"]:
            t0 = cmp_data["tradeoffs"][0]
            reply += f" Что получаю у {t0['label']}: {t0['gain']} Чем жертвую: {t0['sacrifice']}"
        return next_state, {
            "reply": reply,
            "action": "compare_funds",
            "comparison": cmp_data,
            "gesture": "offer",
            **_meta_fields(next_state),
        }

    if unknown_tickers and not mentioned_ids:
        bad = ", ".join(unknown_tickers)
        return replace(state, awaiting_slot="", last_action="ticker_not_found"), {
            "reply": (
                f"Тикер **{bad}** не найден в локальном снимке {len(funds)} фондов от {snap_date}. "
                "Проверьте написание тикера или найдите фонд по названию и управляющей компании в разделе «Сравнить фонды»."
            ),
            "action": "ticker_not_found",
            "unknown_tickers": unknown_tickers,
            "gesture": "explain",
            "quick_replies": [
                {"label": "Сравнить INFL и SUGB", "message": "Сравни INFL и SUGB"},
            ],
            **_meta_fields(state),
        }

    # Numeric drawdown cap / tolerance ("Я готов к просадке 5%", "допустима просадка до 10%")
    m_num_dd = re.search(
        r"(?:просадк\w*|убыт\w*|снижен\w*|потер\w*)[^\d%]{0,16}(\d+(?:[.,]\d+)?)\s*%|"
        r"(\d+(?:[.,]\d+)?)\s*%[^\n]{0,16}(?:просад|убыт|снижен|потер)",
        text,
    )
    if m_num_dd and amt_parsed is None and tgt_parsed is None and not mentioned_ids:
        pct_raw = (m_num_dd.group(1) or m_num_dd.group(2) or "").replace(".", ",")
        restriction_note = (
            "\n\nТекущее ограничение «без потерь» сохраняется и не снимается числовым упоминанием просадки."
            if state.risk_tolerance == "none" or state.paused
            else ""
        )
        return replace(state, awaiting_slot="risk_tolerance", last_action="clarify_risk_numeric"), {
            "reply": (
                f"Вы упомянули ориентир просадки **{pct_raw}%**, но историческая просадка за 36 мес. на {snap_date} "
                "показывает только прошлое снижение от пика до дна и не может служить гарантией предельного убытка в будущем, "
                "поэтому система не отбирает фонды по точному проценту просадки.\n\n"
                "Укажите, какие колебания допустимы: небольшие (денежный рынок), "
                "умеренные колебания (гособлигации) или заметные просадки (акции), либо выберите сортировку «меньше историческая просадка»."
                + restriction_note
            ),
            "action": "clarify_risk_numeric",
            "gesture": "explain",
            "quick_replies": [
                {"label": "Меньше историческая просадка", "message": "Мне важнее просадка"},
                {"label": "Небольшое колебание", "message": "Допустимо небольшое колебание"},
                {"label": "Умеренные колебания", "message": "Готов к умеренным колебаниям"},
            ],
            **_meta_fields(state),
        }

    # Term / metric explanation
    if (
        re.search(r"что такое|что за|что знач|объясни|как счит|зачем|не понял|попроще|проще|другими словами|на пальцах", text)
        or is_edu_example_phrase
        or cloud_action == "explain_metric"
    ) and not has_goal_numbers and not risk_parsed and not liq_parsed:
        topic = cloud_topic or "fund"
        if "просад" in text:
            topic = "drawdown"
        elif re.search(r"расход|комисс", text):
            topic = "fee"
        elif "доход" in text:
            topic = "return"
        elif "звезд" in text or "рейтинг" in text:
            topic = "stars"
        elif "групп" in text:
            topic = "groups"
        elif re.search(r"\bпа[йяеёю]\b|\bпа[иё]в", text):
            topic = "unit"
        exp = action_explain_metric(topic, funds, state.fund_ids)
        reply_text = exp["text"]
        if is_edu_example_phrase or re.search(r"не понял|попроще|проще|другими словами|на пальцах", text):
            from knowledge import BY_ID, fallback_text, teaching_example
            k_id = topic if topic in BY_ID else "fund"
            ex = teaching_example(message, k_id) if is_edu_example_phrase else ""
            simple_txt = fallback_text((BY_ID[k_id],), "example" if ex else "simple")
            reply_text = f"{simple_txt}\n\n{ex}" if ex else simple_txt
        return replace(state, last_action="explain_metric"), {
            "reply": reply_text,
            "action": "explain_metric",
            "topic": topic,
            "gesture": "explain",
            **_meta_fields(state),
        }

    # Natural start / target clear / goal update
    clears_target = bool(re.search(
        r"(?:цел[ьи]\s+(?:больше\s+)?не\s+важн|не\s+важн\w*\s+цел|без\s+целев\w*\s+сумм|"
        r"убер\w*\s+цел|удал\w*\s+цел|отмен\w*\s+цел|снять\s+цел|пропуст\w*\s+цел)",
        text,
    ))
    patch: dict[str, Any] = {}
    if amt_parsed is not None:
        patch["amount_rub"] = amt_parsed
    elif slot_amount_unknown:
        patch["amount_unknown"] = True
    if clears_target:
        patch["target_rub"] = None
    elif tgt_parsed is not None:
        patch["target_rub"] = tgt_parsed
    if horizon_parse.months is not None:
        patch["horizon_months"] = horizon_parse.months
    elif slot_months_unknown:
        patch["months_unknown"] = True
    if new_crit:
        patch["criterion"] = new_crit
    if risk_parsed:
        patch["risk_tolerance"] = risk_parsed
    if liq_parsed:
        patch["liquidity"] = liq_parsed

    if re.search(r"подушк|резерв", text):
        patch["goal"] = "cushion"
    elif re.search(r"выраст|приумнож|долгосроч", text):
        patch["goal"] = "grow"
    elif has_goal_numbers and not state.goal:
        patch["goal"] = "save"

    if cloud_plan and cloud_action in {"evaluate_goal", "update_preferences"}:
        _apply_cloud_plan_merge(
            patch,
            cloud_plan,
            block_risk_lift=(state.paused or state.risk_tolerance == "none") and not lifting_restriction,
        )

    if not patch and re.search(r"подбер|подобрат|выбрат\w*\s+фонд|подбор\s+фонд|помоги\s+выбр|с\s+чего\s+начат", text):
        return replace(state, awaiting_slot="horizon", last_action="start_goal"), {
            "reply": (
                "Начнём подбор без сложных терминов. Расскажите задачу своими словами или выберите ориентир ниже."
            ),
            "action": "start_goal",
            "gesture": "question",
            "quick_replies": [
                {"label": "Финансовая подушка (до года)", "message": "Финансовая подушка на 6 месяцев"},
                {"label": "Накопить к сроку (1–3 года)", "message": "У меня 100 000, хочу 120 000 через три года"},
                {"label": "Долгосрочный рост (от 3 лет)", "message": "Долгосрочный рост на 5 лет"},
                {"label": "Пока не знаю срок", "message": "Пока не знаю срок"},
            ],
            **_meta_fields(state),
        }

    refresh_goal = bool(state.goal and re.fullmatch(r"(?:обнови|пересчитай)\s+(?:мой\s+)?подбор[.!?]*", text))
    if patch or refresh_goal:
        updated = action_update_preferences(state, patch)
        diff_dict, diff_line = _format_profile_diff(state, updated)

        horizon_resolved = (updated.horizon_months is not None) or updated.months_unknown
        risk_resolved = bool(updated.risk_tolerance)
        defer_funds = not (horizon_resolved and risk_resolved)
        preliminary = (not defer_funds) and (not updated.liquidity) and updated.risk_tolerance != "none"

        next_state, eval_data = action_evaluate_goal(
            replace(updated, pending_action={}, last_turn_diff=diff_dict),
            funds,
            defer_funds=defer_funds,
            preliminary=preliminary,
        )

        next_slot, follow_up, quick_replies = _next_missing_slot_and_question(next_state, eval_data["status"])
        next_state = replace(next_state, awaiting_slot=next_slot)

        lines: list[str] = []
        if diff_line:
            lines.append(diff_line)
        if eval_data["rate_display"]:
            lines.append(eval_data["rate_explanation"])
        elif updated.amount_rub and not horizon_resolved and not diff_line:
            lines.append(f"Взнос **{_format_money(updated.amount_rub)}** учтён.")
        elif updated.amount_rub and horizon_resolved and not risk_resolved and not diff_line:
            h_txt = f"{updated.horizon_months} мес." if updated.horizon_months else "пока не уточнён"
            lines.append(f"Понятно: взнос **{_format_money(updated.amount_rub)}**, срок **{h_txt}**.")
        elif eval_data["rate_explanation"] and (updated.amount_rub or updated.target_rub or updated.target_skipped):
            lines.append(eval_data["rate_explanation"])

        if not defer_funds and eval_data["status"] == "matched" and eval_data["ranked_funds"]:
            lines.append(_goal_match_summary_line(eval_data, preliminary))
        elif eval_data["blocking_reason"] and (
            not defer_funds
            or eval_data["status"] in {"no_match", "unconfirmed_budget"}
            or (updated.amount_unknown and updated.months_unknown)
        ):
            lines.append(eval_data["blocking_reason"])
            adjs = eval_data.get("adjustments") or ()
            if adjs:
                adj_txt = "; ".join(f"{a['label']} ({a['preview_rate_text']} в год)" for a in adjs[:3])
                lines.append(f"Доступные варианты пересчёта: {adj_txt}.")
        elif updated.risk_tolerance and not horizon_resolved:
            lines.append("Учёл ваше отношение к колебаниям.")

        if follow_up:
            lines.append(follow_up)

        gesture = (
            "offer" if eval_data["status"] == "matched" and eval_data["ranked_funds"]
            else "question" if follow_up
            else "explain"
        )
        return next_state, {
            "reply": "\n\n".join(lines),
            "action": "evaluate_goal",
            "evaluation": eval_data,
            "selection_explanation": eval_data.get("selection_explanation"),
            "gesture": gesture,
            "quick_replies": quick_replies,
            **_meta_fields(next_state),
        }

    query_str = cloud_query or (" ".join(cloud_refs) if cloud_refs else message)
    search_res = action_search_funds(funds, query_str, limit=4)
    if search_res["count"] > 0 or cloud_action == "search_funds":
        return _search_reply(state, funds, search_res)

    if _is_negated_guarantee(text):
        slot, next_q, qr = _next_missing_slot_and_question(state, "")
        if state.paused or state.risk_tolerance == "none":
            cont = " Подбор остаётся на паузе, пока не указан допустимый уровень колебаний (например, небольшие или умеренные)."
            qr = [
                {"label": "Допустимо небольшое колебание", "message": "Допустимо небольшое колебание"},
                {"label": "Готов к умеренным колебаниям", "message": "Готов к умеренным колебаниям"},
            ]
        else:
            cont = f" {next_q}" if next_q else " Можете указать сумму, цель, срок или попросить сравнить фонды."
        return replace(state, awaiting_slot="risk_tolerance" if state.paused else slot, last_action="continue"), {
            "reply": f"Понял, продолжаем без требования гарантий.{cont}",
            "action": "continue",
            "gesture": "question" if (next_q or state.paused) else "explain",
            "quick_replies": qr,
            **_meta_fields(state),
        }

    return replace(state, last_action="clarify"), {
        "reply": (
            "Не совсем понял запрос. Опишите задачу своими словами (например: «У меня 100 000 ₽ на 3 года»), "
            "попросите сравнить фонды («Сравни INFL и SUGB») или спросите про показатель («Что такое просадка?»)."
        ),
        "action": "clarify",
        "gesture": "question",
        "quick_replies": [
            {"label": "Подобрать фонд", "message": "Подбери фонд"},
            {"label": "Сравни INFL и SUGB", "message": "Сравни INFL и SUGB"},
        ],
        **_meta_fields(state),
    }
