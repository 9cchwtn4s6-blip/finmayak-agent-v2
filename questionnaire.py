import streamlit as st

from catalog import GROUPS
from planner import GoalInput, evaluate_goal


def questionnaire(funds, render_card):
    st.subheader("Найдём варианты за 7 вопросов")
    st.caption("Меняйте ответы — сравнение пересчитывается сразу. Данные охватывают 12 фондов из трёх групп.")

    amount = st.number_input("1. Сколько вы готовы вложить, ₽?", min_value=1.0, value=100000.0, step=1000.0)
    target = st.number_input("2. Какую общую сумму хотите получить, ₽?", min_value=1.0, value=120000.0, step=1000.0)
    months = st.slider("3. Через сколько месяцев понадобятся деньги?", 1, 120, 12)
    liquidity_label = st.radio(
        "4. Нужна ли возможность забрать деньги раньше?",
        ["Да, в любой момент", "Скорее нет", "Нет, готов ждать", "Пока не знаю"],
        horizontal=True,
    )
    risk_label = st.radio(
        "5. Как вы отнесётесь к временному снижению стоимости?",
        ["Не готов к снижению", "Небольшое колебание", "Умеренные колебания", "Пока не знаю"],
        horizontal=True,
    )
    group_label = st.selectbox("6. Какие фонды хотите изучить?", ["Подобрать по ответам", *GROUPS.values()])
    kind = st.radio("7. Способ покупки и приоритет", ["Все", "Биржевые БПИФ", "Открытые ОПИФ"], horizontal=True)
    priority = st.radio("Приоритет сравнения", ["Меньше историческая просадка", "Ниже расходы"], horizontal=True)

    liquidity_map = {
        "Да, в любой момент": "anytime",
        "Скорее нет": "rare",
        "Нет, готов ждать": "locked",
        "Пока не знаю": "unknown",
    }
    risk_map = {
        "Не готов к снижению": "none",
        "Небольшое колебание": "low",
        "Умеренные колебания": "moderate",
        "Пока не знаю": "unknown",
    }
    kind_map = {"Все": "all", "Биржевые БПИФ": "БПИФ", "Открытые ОПИФ": "ОПИФ"}
    group_override = next((k for k, v in GROUPS.items() if v == group_label), "")
    criterion = "fee" if priority == "Ниже расходы" else "drawdown"

    evaluation = evaluate_goal(
        GoalInput(
            amount=float(amount),
            target=float(target),
            months=int(months),
            liquidity=liquidity_map[liquidity_label],
            risk_tolerance=risk_map[risk_label],
            kind_filter=kind_map[kind],
            group_override=group_override,
            criterion=criterion,
        ),
        funds,
    )

    st.markdown("#### Ваша цель")
    st.info(evaluation.rate.explanation)
    st.caption(evaluation.rate.disclaimer)

    if evaluation.status != "matched":
        st.warning(evaluation.blocking_reason)
        for adj in evaluation.adjustments:
            st.caption(f"• {adj.label} → расчёт темпа: {adj.preview_rate_text} ({adj.reason})")
        return

    st.markdown(f"#### Фонды для изучения · {GROUPS[evaluation.recommended_group]}")
    for reason in evaluation.rule_trace:
        st.caption(f"• {reason}")
    for fund in evaluation.ranked_funds:
        render_card(fund, criterion)
    for note in evaluation.missing_data_notes:
        st.caption(note)
