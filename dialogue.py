import re
from dataclasses import dataclass, replace

from catalog import CRITERIA, GROUPS, Fund, compare, compare_selected, percent


HORIZONS = {
    "soon": "В ближайшие месяцы",
    "year": "Примерно через год",
    "long": "Через несколько лет",
    "unknown": "Пока не знаю",
}
TOPICS = {
    "drawdown": (
        "Максимальная просадка показывает самое сильное снижение от предыдущего пика за выбранный период. "
        "Если стоимость пая сначала выросла до 100 ₽, а потом упала до 85 ₽, снижение составило 15%. "
        "Будущая просадка может оказаться больше."
    ),
    "fee": (
        "Фактические расходы показывают, сколько управление и обслуживание фонда стоили за год "
        "в процентах от средней стоимости его активов. Условия брокера и налоговые последствия проверяются отдельно."
    ),
    "return": (
        "Доходность за год показывает, как изменилась стоимость пая за прошедшие 12 месяцев "
        "с учётом известных выплат, если они были. Результат следующего года может отличаться."
    ),
    "stars": (
        "Звёзды показывают место среди похожих фондов по прошлым результатам с учётом риска. "
        "Сопоставляйте оценки только внутри одной группы и одного вида рейтинга. "
        "Фондам денежного рынка «Фин Маяк» звёзды не назначает."
    ),
    "fund": (
        "Покупая пай, человек получает долю в общем портфеле. В биржевом фонде (БПИФ) паи торгуются на бирже. "
        "В открытом фонде (ОПИФ) выдача и погашение паёв идут по правилам управляющей компании."
    ),
    "groups": (
        "**Государственные облигации** — фонд держит преимущественно государственные бумаги, "
        "а цена пая может реагировать на изменение ставок. **Рублёвый денежный рынок** — "
        "короткие денежные инструменты, доходность которых меняется вслед за ставками. "
        "**Акции крупных компаний** — доли в бизнесе, цена которых может заметно колебаться."
    ),
}
GREETING = (
    "Сравним фонды на примерах из «Фин Маяка». Когда вам могут понадобиться деньги? "
    "Если вы уже знаете группу фондов, можно сразу начать с неё."
)
GUARANTEE_REPLY = (
    "Если деньги должны быть доступны в полном объёме к определённой дате, "
    "важно учитывать, что стоимость пая может снизиться. Прошлая просадка "
    "показывает лишь историю. Здесь можно разобраться в показателях или продолжить учебное сравнение."
)
PRIORITY_QUESTION = "Что посмотрим в первую очередь — фактические расходы или историческую просадку?"


@dataclass(frozen=True)
class Intent:
    group: str = ""
    criterion: str = ""
    horizon: str = ""
    topic: str = ""
    guarantee: bool = False
    outside: bool = False


@dataclass(frozen=True)
class Session:
    group: str = ""
    criterion: str = ""
    horizon: str = ""
    demo: bool = False
    paused: bool = False


def interpret_offline(message: str) -> Intent:
    text = message.casefold().replace("ё", "е")
    group = ""
    match_groups = {
        "bonds": r"офз|гос[\s.-]*облигац|государствен\w*\s+облигац|\bоблигаци",
        "money": r"денежн\w+\s+рын|в рублях|накопительн\w+\s+фонд",
        "stocks": r"\bакци[ийями](?:\w*)\b|\bакция\b|голуб\w+\s+фишк",
    }
    matches = [name for name, pattern in match_groups.items() if re.search(pattern, text)]
    if len(matches) == 1:
        group = matches[0]

    horizon = ""
    months = re.search(r"\b(\d+)\s*мес", text)
    if months:
        count = int(months[1])
        horizon = "soon" if count < 12 else "year" if count < 24 else "long"
    elif re.search(r"месяц|недел|скоро|завтра|не надолго", text):
        horizon = "soon"
    elif re.search(r"несколько лет|(?:[2-9]|\d{2,})\s*(?:года|лет)|два года|три года|пять лет|долгосроч", text):
        horizon = "long"
    elif re.search(r"год|12\s+мес", text):
        horizon = "year"
    if re.search(r"не знаю,?\s+когда|еще не решил\w*\s*,?\s*когда|^пока не знаю[.!]?$", text):
        horizon = "unknown"

    topic = ""
    criterion = ""
    terms = {
        "drawdown": r"просад|падени|колебани|меньше риск",
        "fee": r"комисси|расход|издерж|подешевле|дешевле|переплач",
        "return": r"доходност|заработ|доход",
        "stars": r"звезд|рейтинг",
        "fund": r"пай|па[ия]\b|пиф|фонд",
    }
    question = re.search(r"что (?:такое|знач(?:ит|ат)|означа(?:ет|ют))|что за|объясни|расскажи|не понима|как (?:счит|работ)|зачем", text)
    preference = re.search(r"важн|по расход|по комисси|по просад|меньш|минимальн|сортир|сравни|постав|переключ|боюсь", text)
    if question:
        phrase = text[question.end():] or text
        topic = next((key for key, pattern in terms.items() if re.search(pattern, phrase)), "")
    elif preference or re.fullmatch(r"[\s\w-]{1,28}", text):
        phrase = text[preference.start():] if preference else text
        detected = [key for key in CRITERIA if re.search(terms[key], phrase)]
        if len(detected) == 1:
            criterion = detected[0]
    if re.search(r"не знаю что выбрать|с чего начать|какие (?:бывают|есть) фонд|в чем разница между групп", text):
        topic = "groups"
    if re.search(r"что изменил|почему (?:перв|поряд|поменял)|почему (?:он|этот фонд) выше", text):
        topic = "why"
    if re.search(r"безусловн\w+\s+гаранти|с гаранти|\bесть(?:\s+ли)?\s+гаранти|гаранти[яиюей]\b|гаранти\w+\s+(?:сохран|доход|возврат)|без\s+(?:любых\s+)?(?:потерь|риска)|нельзя\s+(?:ничего\s+)?(?:потер|теря)|не (?:могу|готов\w*)\s+(?:потер|теря)|потерять\s+не\s+готов|точно не потер|вернуть всю сумму", text):
        return Intent(guarantee=True)
    outside = bool(re.search(r"юан|валютн|золот|драгметалл|корпоративн|крипт|смешанн\w+\s+фонд", text))
    if outside:
        group = ""
    if len(matches) > 1:
        topic, criterion = "groups", ""
    if topic and (not preference or criterion == ""):
        criterion = ""
    if horizon != "unknown" and not re.search(r"срок|деньг|понадоб|через|на\s+\w+\s+(?:месяц|год|лет)", text):
        if not re.fullmatch(r"(?:примерно\s+)?(?:пару|несколько|\d+|два|три|пять)?\s*(?:месяц\w*|год\w*|лет)", text):
            horizon = ""
    return Intent(group, criterion, horizon, topic, outside=outside)


def respond(session: Session, intent: Intent, funds: tuple[Fund, ...]) -> tuple[Session, str]:
    if intent.guarantee:
        return replace(session, paused=True), GUARANTEE_REPLY
    if session.paused:
        definition = TOPICS.get(intent.topic)
        return session, definition or "Чтобы вернуться к сравнению, нажмите «Продолжить учебное сравнение»."
    if intent.outside:
        return session, (
            "Этой группы пока нет в снимке демо. Выберите одну из трёх доступных групп "
            "или откройте [полный каталог «Фин Маяка»](https://finmayak.com/funds)."
        )

    updated = replace(session, horizon=intent.horizon or session.horizon)
    if intent.group:
        updated = replace(
            updated, group=intent.group, demo=session.demo and session.group == intent.group,
            criterion=session.criterion if session.group in {"", intent.group} else "",
        )
    if intent.criterion:
        updated = replace(updated, criterion=intent.criterion)

    definition = TOPICS.get(intent.topic, "")
    if updated.group and updated.criterion and (intent.criterion or intent.group or intent.topic == "why"):
        result = explain_comparison(updated, session, funds)
        if definition:
            result = f"{definition}\n\n{result}"
        return updated, result
    if definition:
        question = PRIORITY_QUESTION if updated.group and not updated.criterion else ""
        return updated, f"{definition}\n\n{question}".rstrip()
    if updated.group and not updated.criterion:
        return updated, f"Открыта группа **«{GROUPS[updated.group]}»**. {PRIORITY_QUESTION}"
    if intent.horizon == "soon":
        return updated, (
            "Если деньги понадобятся скоро, полезно проверить, как менялась стоимость пая. "
            "Что больше беспокоит — возможное снижение или расходы? Можно сначала открыть интересующую группу."
        )
    if intent.horizon:
        return updated, "Понял. Что для вас важнее при сравнении — меньшая просадка в прошлом или меньшие расходы?"
    if intent.criterion:
        return updated, "Выберите группу из списка. Сравню фонды внутри неё по выбранному показателю."
    if intent.topic == "why":
        return updated, "Выберите группу и показатель. Я покажу порядок и объясню, откуда он взялся."
    if not updated.horizon:
        return updated, GREETING
    return updated, "Уточните группу, критерий или термин. Можно начать с одной из кнопок под диалогом."


def explain_comparison(session: Session, previous: Session, funds: tuple[Fund, ...]) -> str:
    result = compare(funds, session.group, session.criterion, demo=session.demo)
    if not result.ranked:
        return (
            f"Для показателя «{CRITERIA[session.criterion]}» в этой выборке недостаточно "
            "сопоставимых значений. Попробуйте другой показатель."
        )

    first, second, *_ = result.ranked
    first_value = getattr(first, session.criterion)
    second_value = getattr(second, session.criterion)
    old = compare(funds, previous.group, previous.criterion, demo=previous.demo) if (
        previous.group == session.group and previous.criterion and previous.criterion != session.criterion
    ) else None
    switched = bool(old and old.ranked and old.ranked[0].id != first.id)
    intro = "Порядок изменился." if switched else "Сравниваю по выбранному показателю."
    if first_value == second_value:
        return f"{intro} У **{first.label}** и **{second.label}** одинаковое значение — **{percent(first_value)}**."
    label = "максимальная просадка за три года" if session.criterion == "drawdown" else "фактические расходы за год"
    answer = (
        f"{intro} У **{first.label}** ниже {label} — **{percent(first_value)}** "
        f"против **{percent(second_value)}** у **{second.label}**."
    )
    if session.demo:
        alternative = "fee" if session.criterion == "drawdown" else "drawdown"
        first_alt, second_alt = getattr(first, alternative), getattr(second, alternative)
        if first_alt is not None and second_alt is not None and second_alt < first_alt:
            alt_label = "годовые расходы" if alternative == "fee" else "историческая просадка за три года"
            answer += (
                f" При этом у **{second.label}** ниже {alt_label} — "
                f"**{percent(second_alt)}** против **{percent(first_alt)}**."
            )
    return answer


def respond_context(
    session: Session,
    intent: Intent,
    funds: tuple[Fund, ...],
    selected_ids: list[str] | tuple[str, ...] = (),
) -> tuple[Session, str]:
    """Respond with awareness of custom 2-5 fund selection when active."""
    if not selected_ids or intent.guarantee or intent.outside or intent.group:
        return respond(session, intent, funds)
    if session.paused:
        return respond(session, intent, funds)

    criterion = intent.criterion or session.criterion or "drawdown"
    updated = replace(
        session,
        horizon=intent.horizon or session.horizon,
        criterion=criterion,
    )
    definition = TOPICS.get(intent.topic, "")

    if intent.criterion or intent.topic == "why":
        before = compare_selected(funds, selected_ids, session.criterion or "drawdown")
        after = compare_selected(funds, selected_ids, criterion)
        switched = bool(
            before.comparable_ids and after.comparable_ids
            and before.comparable_ids[0] != after.comparable_ids[0]
        )
        prefix = "Порядок изменился. " if switched else ""
        text = prefix + after.headline
        if after.tradeoffs and len(after.ordered) >= 2:
            top = after.tradeoffs[0]
            text += f" Что получаю у {top['label']}: {top['gain']} Чем жертвую: {top['sacrifice']}"
        if definition:
            text = f"{definition}\n\n{text}"
        return updated, text

    if definition:
        return updated, definition
    return respond(session, intent, funds)
