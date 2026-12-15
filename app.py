from dataclasses import replace
from html import escape

import streamlit as st

from catalog import CRITERIA, GROUP_SOURCES, GROUPS, SNAPSHOT, Fund, compare, day_text, load_catalog, percent
from dialogue import GREETING, HORIZONS, TOPICS, Intent, Session, respond
from model import classify, cloud_configured
from questionnaire import questionnaire


st.set_page_config(page_title="Маяк выбора", page_icon="🧭", layout="wide")
st.html("""
<style>
.stMainBlockContainer {max-width: 1160px; padding-top: 2.4rem; padding-bottom: 2.4rem;}
.mayak-hero {background: #123d37; color: #f4faf4; padding: 29px 35px 31px;
    border-radius: 19px; margin-bottom: 13px;}
.mayak-hero h1 {color: #f4faf4; padding: 0; font-size: clamp(2.1rem, 5vw, 3.25rem);
    letter-spacing: -.055em; line-height: 1.05;}
.mayak-hero p {color: #def2e8; margin: .8rem 0 .6rem; max-width: 650px; font-size: 1.04rem;}
.mayak-hero small {color: #bbddd2; font-size: .83rem;}
.mayak-card {background: #fff; border: 1px solid #d9e7de; border-radius: 13px;
    padding: 14px 15px 12px; margin-bottom: 9px;}
.mayak-card h3 {font-size: 1rem; font-weight: 680; margin: 0; padding: 0; line-height: 1.25;}
.mayak-card .meta {font-size: .78rem; color: #50655b; margin: 4px 0 9px;}
.mayak-card .metrics {display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 5px;}
.mayak-card .metric {padding: 6px 7px; border-radius: 7px; background: #f4f7f3; line-height: 1.2;}
.mayak-card .metric.active {background: #dcefe6;}
.mayak-card .metric span, .mayak-card .metric small {display: block; color: #3c554d; font-size: .72rem;}
.mayak-card .metric strong {display: block; font-size: 1rem; margin: 3px 0; color: #173531;}
.mayak-card footer {display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 12px;
    margin-top: 9px; font-size: .75rem; color: #50655b;}
.mayak-card a {color: #07655a; font-weight: 650;}
@media (max-width: 580px) {
    .stMainBlockContainer {padding-top: 1.6rem;}
    .mayak-hero {padding: 22px;}
    .mayak-card .metric {padding: 5px;}
    .mayak-card .metric strong {font-size: .9rem;}
}
</style>
""")


def submit(label: str, intent: Intent) -> None:
    state, answer = respond(st.session_state.conversation, intent, funds)
    st.session_state.conversation = state
    st.session_state.messages = [*st.session_state.messages, ("user", label), ("assistant", answer)][-30:]


def submit_text() -> None:
    label = st.session_state.entry.strip()
    if not label:
        return
    intent, failed = classify(label, st.session_state.conversation, offline=st.session_state.offline)
    st.session_state.model_failed = failed
    submit(label, intent)


def reset() -> None:
    st.session_state.conversation = Session()
    st.session_state.messages = [("assistant", GREETING)]
    st.session_state.model_failed = False


def start_demo() -> None:
    reset()
    st.session_state.conversation = Session(group="bonds", horizon="long", demo=True)
    submit(
        "Я смотрю фонды гособлигаций, но не понимаю, что такое просадка.",
        Intent(topic="drawdown"),
    )


def resume() -> None:
    st.session_state.conversation = replace(st.session_state.conversation, paused=False)
    current = st.session_state.conversation
    submit("Продолжить учебное сравнение", Intent(group=current.group, criterion=current.criterion))


def open_group() -> None:
    st.session_state.conversation = replace(st.session_state.conversation, demo=False)
    submit("Показать всю группу в снимке", Intent(group=st.session_state.conversation.group))


def action(label: str, key: str, intent: Intent) -> None:
    st.button(label, key=key, on_click=submit, args=(label, intent), width="stretch")


def chat_actions(session: Session) -> None:
    if session.paused:
        st.button("Продолжить учебное сравнение", on_click=resume, width="stretch")
        action("Объяснить просадку", "paused_drawdown", Intent(topic="drawdown"))
        return
    if not session.horizon and not (session.group or session.criterion):
        timeline = st.columns(2)
        for index, (code, label) in enumerate(HORIZONS.items()):
            with timeline[index % 2]:
                action(label, f"horizon_{code}", Intent(horizon=code))
    if session.group or session.horizon:
        columns = st.columns(2)
        for column, (code, label) in zip(columns, (("drawdown", "Меньше просадка"), ("fee", "Ниже расходы"))):
            with column:
                action(label, f"criterion_{code}", Intent(criterion=code))
    if not session.group:
        with st.expander("Выбрать группу фондов", expanded=bool(session.horizon or session.criterion)):
            for code, label in GROUPS.items():
                action(label, f"group_{code}", Intent(group=code))
            action("Чем отличаются группы?", "explain_groups", Intent(topic="groups"))
    else:
        with st.expander("Другая группа или значение термина"):
            for code, label in GROUPS.items():
                if code != session.group:
                    action(label, f"group_{code}", Intent(group=code))
            action("Что такое просадка?", "explain_drawdown", Intent(topic="drawdown"))
            action("Что такое фактические расходы?", "explain_fee", Intent(topic="fee"))
            action("Что означают звёзды?", "explain_stars", Intent(topic="stars"))


def metric_html(label: str, value: str, caption: str, *, active: bool) -> str:
    css_class = "metric active" if active else "metric"
    return (
        f'<div class="{css_class}"><span>{escape(label)}</span>'
        f"<strong>{escape(value)}</strong><small>{escape(caption)}</small></div>"
    )


def rating_text(fund: Fund) -> str:
    if fund.rating_kind == "not_rated":
        return "Группа без звёзд"
    if fund.stars is None:
        return "Рейтинг отсутствует"
    label = "Предварительный рейтинг" if fund.rating_kind == "young" else "Рейтинг группы"
    return f"{label} · {fund.stars}/5 · {day_text(fund.rating_date)}"


def fund_card(fund: Fund, criterion: str) -> None:
    fee_note = f"карточка {day_text(fund.card_date)}" if fund.fee is not None else ""
    drawdown_length = {24: "Просадка · 2 года", 36: "Просадка · 3 года"}.get(fund.drawdown_months, "Просадка")
    metrics = (
        metric_html("Расходы · год", percent(fund.fee), fee_note, active=criterion == "fee")
        + metric_html(drawdown_length, percent(fund.drawdown), day_text(fund.drawdown_date), active=criterion == "drawdown")
        + metric_html("Доходность · год", percent(fund.annual_return, signed=True), day_text(fund.return_date), active=False)
    )
    meta = " · ".join(filter(None, (fund.ticker, fund.kind, fund.manager)))
    st.html(
        '<article class="mayak-card">'
        f"<h3>{escape(fund.name)}</h3><p class='meta'>{escape(meta)}</p>"
        f"<div class='metrics'>{metrics}</div><footer><span>{escape(rating_text(fund))}</span>"
        f'<a href="{escape(fund.source)}" target="_blank" rel="noopener noreferrer">Карточка фонда ↗</a>'
        "</footer></article>"
    )


def comparison_panel(session: Session) -> None:
    if session.paused:
        st.info("Можно продолжить учебное сравнение после пояснения о риске.")
        return
    if not session.group:
        st.info("Здесь появятся фонды после выбора группы и критерия.")
        return

    st.subheader(GROUPS[session.group])
    if session.group == "stocks":
        st.caption("Рост и смешанный стиль")
    if session.demo:
        st.caption("Демонстрационная пара INFL и SUGB")
    if not session.criterion:
        st.info("Выберите расходы или историческую просадку.")
        return

    result = compare(funds, session.group, session.criterion, demo=session.demo)
    rule = f"{CRITERIA[session.criterion]} · по возрастанию"
    if result.drawdown_date:
        rule += f" · на {day_text(result.drawdown_date)}"
    st.caption(rule)
    if result.ranked:
        for fund in result.ranked:
            fund_card(fund, session.criterion)
        st.caption(f"Показано {len(result.ranked)} · сопоставимых {result.comparable} из {result.considered}")
    else:
        st.info("Для сравнения нужны хотя бы два фонда с сопоставимыми данными.")
    if session.demo:
        st.button("Показать всю группу в снимке", on_click=open_group, width="stretch")


def catalog_panel() -> None:
    query = st.text_input("Найти фонд", placeholder="Название, тикер или управляющая компания")
    selected_group = st.selectbox("Группа", ["Все группы", *GROUPS.values()])
    chosen = st.multiselect(
        "Фонды для сравнения",
        options=[fund.id for fund in funds],
        format_func=lambda fund_id: next(fund.name for fund in funds if fund.id == fund_id),
        max_selections=3,
        key="selected_funds",
    )
    if chosen:
        st.caption(f"Выбрано фондов: {len(chosen)} из 3")
        if st.button("Показать выбранные", disabled=len(chosen) < 2):
            st.session_state.show_selected = True
        if st.session_state.get("show_selected") and len(chosen) >= 2:
            selected = [fund for fund in funds if fund.id in chosen]
            if len({fund.group for fund in selected}) > 1:
                st.info("Фонды относятся к разным группам. Их звёзды напрямую не сравниваются.")
            for fund in selected:
                fund_card(fund, "")
    for code, label in GROUPS.items():
        if selected_group != "Все группы" and selected_group != label:
            continue
        group = [
            fund for fund in funds
            if fund.group == code and query.casefold() in
            f"{fund.name} {fund.ticker} {fund.manager}".casefold()
        ]
        if not group:
            continue
        with st.expander(f"{label} · {len(group)}"):
            st.markdown(f"[Страница группы ↗](https://finmayak.com/groups/{GROUP_SOURCES[code]})")
            for fund in sorted(group, key=lambda item: item.name.casefold()):
                fund_card(fund, "")
    st.download_button("Скачать снимок CSV", SNAPSHOT.read_bytes(), "funds.csv", "text/csv", width="stretch")


try:
    funds = load_catalog()
except (OSError, ValueError, ArithmeticError, KeyError) as error:
    st.error(f"Снимок каталога не загрузился. {error}")
    st.stop()

cloud = cloud_configured()
if "conversation" not in st.session_state:
    reset()
if "offline" not in st.session_state:
    st.session_state.offline = not cloud

snapshot = day_text(max(fund.checked_on for fund in funds))
st.html(
    '<header class="mayak-hero"><h1>Маяк выбора</h1>'
    '<p>Сравните фонды и узнайте, как меняется выбор, если важнее расходы или историческая просадка.</p>'
    f"<small>{len(funds)} фондов из «Фин Маяка» · {len(GROUPS)} группы · снимок от {snapshot}</small></header>"
)
with st.expander("Определим за 7 вопросов", expanded=False):
    questionnaire(funds, fund_card)
st.info("Каталог и диалог используют учебный снимок 12 фондов. Полный каталог доступен на сайте «Фин Маяка».")
left, right = st.columns([1.1, 1], gap="large")
with left:
    st.subheader("Диалог")
    buttons = st.columns([1.6, 1])
    with buttons[0]:
        st.button("Запустить демо на двух фондах", type="primary", on_click=start_demo, width="stretch")
    with buttons[1]:
        st.button("Новый диалог", on_click=reset, width="stretch")
    with st.container(height=254, border=True):
        for role, message in st.session_state.messages:
            with st.chat_message(role):
                if role == "user":
                    st.text(message)
                else:
                    st.markdown(message)
    session = st.session_state.conversation
    st.chat_input("Например: «А если мне важнее расходы?»", key="entry", on_submit=submit_text, max_chars=500)
    chat_actions(session)
    if st.session_state.model_failed:
        st.caption("Облачная модель не ответила. Реплику обработал локальный режим.")
    if cloud:
        st.toggle("Автономный режим", key="offline", help="Обрабатывать текст локально, без облачного API.")
    if not cloud:
        st.caption("Автономный режим · свободный текст и кнопки")
with right:
    comparison, catalog, methodology = st.tabs(["Сравнение", "Снимок", "Как считаем"])
    with comparison:
        comparison_panel(st.session_state.conversation)
    with catalog:
        catalog_panel()
    with methodology:
        st.markdown(
            "Выберите группу и один критерий. Фонды с меньшим значением идут выше. "
            "Для просадки используем трёхлетнее окно и одну дату окончания. При равенстве сортируем по названию. "
            "Доходность и звёзды показываем для справки."
        )
        st.markdown(TOPICS["stars"])
        st.markdown("[Методология «Фин Маяка» ↗](https://finmayak.com/methodology)")
st.caption("Данные для ознакомления. Сравнение не является индивидуальной инвестиционной рекомендацией.")
