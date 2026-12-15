"""Curated FinMayak passages for read-only retrieval and sourced explanations."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Passage:
    id: str
    title: str
    slug: str
    terms: tuple[str, ...]
    text: str

    def source(self) -> dict[str, str]:
        return {"id": self.id, "title": self.title, "url": f"https://finmayak.com/{self.slug}"}


PASSAGES = (
    Passage("minimum", "Минимум для входа и цена пая", "learn/pif-i-bpif",
            ("минимальная сумма", "минимум входа", "порог входа", "минимум для входа"),
            "В подборе ФинМаяка подтверждённый минимум и ориентир стоимости пая отмечаются отдельно. "
            "Если известна только цена пая, сервис не может подтвердить доступность фонда на ваш бюджет."),
    Passage("periods", "Как выбирать период сравнения", "learn/kak-sravnivat-fondy",
            ("период сравнения", "одинаковые даты", "одинаковый период", "разные даты"),
            "Сначала проверьте, за какой срок рассчитан каждый показатель и на какую дату заканчивается период. "
            "Если нужного срока в карточке нет, можно выбрать другой общий период и сравнить заново."),
    Passage("fund", "Что такое ПИФ", "learn/pif-i-bpif",
            ("фонд", "пиф", "портфель", "управляющ", "общий портфель"),
            "Паевой фонд объединяет деньги участников в портфель. Управляющая компания распоряжается им по правилам фонда. "
            "Пай удостоверяет долю в имуществе фонда. Стоимость доли растёт или падает вместе со стоимостью активов."),
    Passage("unit", "Что получает владелец пая", "learn/pif-i-bpif",
            ("пай", "паи", "пая", "доля", "пайщик", "кусочек"),
            "Пай — доля в общем имуществе фонда. Его стоимость относится к одной доле, "
            "а стоимость чистых активов описывает размер всего фонда."),
    Passage("fund-types", "Чем БПИФ отличается от ОПИФ", "learn/pif-i-bpif",
            ("бпиф", "опиф", "биржев", "открыт", "погаш", "тип фонда", "отлича"),
            "Паи БПИФ покупают и продают на бирже через брокера. В открытом ПИФ паи выдают и погашают через управляющую компанию "
            "или её агентов по правилам фонда. Биржевой тип описывает порядок обращения паёв. Состав портфеля зависит от стратегии фонда."),
    Passage("fund-risk", "Можно ли потерять деньги в фонде", "learn/pif-i-bpif",
            ("потер", "вклад", "депозит", "страх", "гарант", "безопас"),
            "Цена пая может упасть, и доходность не гарантируется. Паи фондов не входят в систему страхования банковских вкладов."),
    Passage("fund-nav", "Что показывает СЧА", "learn/pif-i-bpif",
            ("сча", "чистые активы", "размер фонда"),
            "СЧА показывает стоимость чистых активов фонда целиком. Цена пая относится к одной доле. "
            "Большая СЧА сама по себе не подтверждает более высокую доходность или меньший риск."),
    Passage("drawdown", "Как понимать историческую просадку", "learn/kak-sravnivat-fondy",
            ("просад", "максимальное снижение", "паден", "пик", "с предыдущей вершины"),
            "Максимальная просадка — самое глубокое снижение стоимости пая от предыдущего пика за выбранный период. "
            "Будущее снижение может быть глубже. Для сравнения проверьте периоды и конечные даты."),
    Passage("compare", "Как сравнивать фонды", "learn/kak-sravnivat-fondy",
            ("сопостав", "групп", "сравнив", "сравнить фонд", "категори", "разные фонд"),
            "Сравнение начинают с фондов с похожим составом и стилем. Для доходности и просадки проверяют даты и одинаковые периоды, "
            "для расходов сопоставляют один вид расходов. Звёзды имеют смысл внутри группы."),
    Passage("fee", "Фактические и предельные расходы", "learn/raskhody",
            ("расход", "комисс", "издерж", "тер", "ter", "предельн", "вычит"),
            "Фактические расходы рассчитаны по отчётности и уже отражены в стоимости пая. "
            "Предельные расходы показывают максимум по правилам фонда. Брокерские комиссии, надбавки, скидки и налоги проверяют отдельно."),
    Passage("return", "Как читать доходность фонда", "learn/dohodnost",
            ("доходност", "за период", "годов", "личный результат", "рост за"),
            "Историческая доходность отражает изменение стоимости пая и известные выплаты за выбранный период. "
            "Общий результат за несколько лет отличается от среднегодового темпа. Личный результат зависит от цен и дат сделок, выплат и издержек."),
    Passage("unit-price", "Биржевая и расчётная цена пая", "learn/dohodnost",
            ("расчетная", "биржевая цена", "цена пая", "стоимость пая", "котиров"),
            "Расчётная стоимость пая связана с оценкой активов фонда. Биржевая цена формируется в сделках на торгах. На карточке указаны источник и дата показателя."),
    Passage("payouts", "Как учитывать выплаты фонда", "learn/vyplaty",
            ("выплат", "дивиденд", "периодичност", "купон"),
            "Известные денежные выплаты на пай учитывают вместе с изменением его стоимости за тот же период. "
            "Неполнота истории выплат может повлиять на возможность сравнения."),
    Passage("stars", "Что означают звёзды ФинМаяка", "methodology",
            ("звезд", "рейтинг", "без оценки", "без звезд"),
            "Звёзды отражают прошлые результаты с поправкой на риск внутри сопоставимой группы. Фонды денежного рынка, "
            "товарные фонды и фонды фондов остаются в каталоге без звёзд."),
    Passage("money-market", "Как работают фонды денежного рынка", "learn/fondy-denezhnogo-rynka",
            ("денежн", "репо", "rusfar", "короткие ставки", "денежные инструменты"),
            "Фонды денежного рынка держат преимущественно краткосрочные денежные инструменты. "
            "Их результат зависит от ставок, валюты и расходов. Доходность может меняться, паи не застрахованы как вклад."),
    Passage("bonds", "Какими бывают фонды облигаций", "learn/fondy-obligaciy",
            ("облигац", "офз", "флоатер", "дюрац", "купон"),
            "Фонды облигаций различаются по типу заёмщика, валюте, кредитному качеству и виду купона. "
            "Цена пая зависит, в частности, от изменения ставок и стоимости бумаг в портфеле."),
    Passage("gold", "От чего зависит результат фонда золота", "learn/fondy-zolota",
            ("золот", "драгметалл", "товарн"),
            "На результат фонда золота в рублях влияют цена металла, валютный курс, способ вложения и расходы фонда."),
)
BY_ID = {passage.id: passage for passage in PASSAGES}
CORPUS_VERSION = hashlib.sha256(
    json.dumps([asdict(p) for p in PASSAGES], ensure_ascii=False).encode()
).hexdigest()[:16]

_QUESTION = re.compile(r"\b(?:что|чем|как|почему|зачем|объясни\w*|расскажи\w*|разниц\w*|отличи\w*|можно ли|приведи)\b")
_FOLLOWUP = re.compile(
    r"\b(?:попроще|проще|простыми словами|другими словами|подробнее|пример\w*|почему|зачем|то есть|что это|чем он|чем они|"
    r"а у него|а это|а в чем разница|почему так|как это|не понял\w*|не понимаю|на пальцах)\b"
)
_CATALOG = re.compile(
    r"\b(?:найди\w*|подбери\w*|посоветуй\w*|купить какой|купить лучше|покажи\w*|отсортир\w*|"
    r"выбери|посчитай|рассчитай|сколько|какие у|какой из|у какого|на сегодня|сейчас|"
    r"порядке|порядок|поставил\w*|отобрал\w*|выбрал\w*|эти варианты|именно эти|"
    r"не вош[её]л|не вошла|не попал\w*|не включ\w*|в подбор\w*|из подбор\w*|из сравнен\w*|"
    r"этих фонд\w*|этого фонда|у второго|у первого|у них|добавь|убери)\b|\d|₽"
)
_LATIN_REFS = re.compile(r"\b[a-z]{3,}\b", re.I)
_INTENT_TOKENS = re.compile(r"\b(?:что такое|что значит|что означает|зачем|расскажи|объясни)\b")
_NAMED_FUND_QUERY = re.compile(r"\b(?:расскажи|объясни)\s+(?:мне\s+)?(?:про|о|об)\s+")
_EXAMPLE = re.compile(r"\bпример(?:е|а|ом|ы)?\b")
_RUBLES = re.compile(
    r"(?<![\d.,+-])(?:(?P<number>\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d{1,9})"
    r"\s*(?P<scale>тыс(?:яч\w*|\.)?)?|(?P<thousand>тысяч(?:а|и|у|ей|е)))"
    r"\s*(?:₽|руб(?:л\w*|\.)?|(?(scale)(?=$|[?!.])|(?!)))(?!\w)"
)


def explanation_style(question: str, topic: str, previous: str) -> str:
    text = _norm(question)
    if _EXAMPLE.search(text):
        return "example"
    if "подробно" in text:
        return "detail"
    if topic == previous or re.search(r"проще|простыми словами|на пальцах|не понял|не понимаю", text):
        return "simple"
    return "direct"


def teaching_example(question: str, topic: str) -> str:
    """Only hypothetical arithmetic. No profile updates, market quotes or model numbers."""
    text = _norm(question)
    if not _EXAMPLE.search(text) or topic not in {"fund", "unit", "drawdown"}:
        return ""
    matches = list(_RUBLES.finditer(text))
    if len(matches) > 1 or re.search(r"\d|₽|%|доллар|евро|миллион|рубл|тысяч", _RUBLES.sub("", text)):
        return ""
    amount = 1000
    if matches:
        match = matches[0]
        if match["number"]:
            amount = int("".join(match["number"].split())) * (1000 if match["scale"] else 1)
    if not 1 <= amount <= 1_000_000_000:
        return ""
    initial = f"{amount:,}".replace(",", " ")
    if topic == "drawdown":
        after = f"{amount * 9 // 10:,}".replace(",", " ")
        if amount % 10:
            after += f",{amount * 9 % 10}0"
        return (f"Учебный пример. Стоимость паёв на пике была {initial} ₽, затем снизилась до {after} ₽. "
                "Снижение от пика составило 10%. Это условные цифры.")
    price = 100 if amount >= 100 else 1
    count, remainder = divmod(amount, price)
    noun = "паёв"
    if not 11 <= count % 100 <= 14:
        if count % 10 == 1:
            noun = "пай"
        elif 2 <= count % 10 <= 4:
            noun = "пая"
    rest = f" Останется {remainder} ₽." if remainder else ""
    units = f"{count:,}".replace(",", " ")
    return (f"Учебный пример. Пусть пай стоит {price} ₽. На {initial} ₽ можно купить "
            f"{units} {noun} без учёта комиссий.{rest} Цена пая может измениться.")


def _norm(text: str) -> str:
    return text.casefold().replace("ё", "е")


def _term_matches(text: str, term: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(term), text))


def prior_passage(question: str, value: object) -> str:
    if not isinstance(value, str) or value not in BY_ID:
        return ""
    text = _norm(question)
    if _FOLLOWUP.search(text) or any(_term_matches(text, term) for term in BY_ID[value].terms):
        return value
    return ""


def find_passages(question: str, previous: str = "", *, limit: int = 3) -> tuple[Passage, ...]:
    norm = _norm(question)
    if _EXAMPLE.search(norm) and not re.search(r"подбер|вложить|купить|хочу|через|срок|месяц|год|лет", norm):
        norm = _RUBLES.sub("", norm)
    if _CATALOG.search(norm) or set(_LATIN_REFS.findall(norm)) - {"ter", "rusfar"}:
        return ()
    followup = bool(previous and _FOLLOWUP.search(norm))
    if not (_QUESTION.search(norm) or followup or norm.rstrip("? .") in {"пай", "паи", "пиф", "бпиф", "опиф", "сча", "просадка", "комиссия", "доходность", "звезды", "тер", "ter"}):
        return ()
    scores = {}
    for passage in PASSAGES:
        score = sum(3 if " " in term else 1 for term in passage.terms if _term_matches(norm, term))
        if score:
            scores[passage.id] = score
    # Match the question's main concept rather than the incidental word "фонд".
    if len(scores) > 1 and scores.get("fund") == 1:
        scores.pop("fund")
    if "drawdown" in scores and re.search(r"просад\w+\s+па[яеё]", norm):
        scores.pop("unit", None)
    if previous and followup:
        if not scores:
            scores[previous] = 2
        if previous in {"fund", "unit", "fund-types"} and re.search(r"отлич|разниц", norm) and scores.keys() <= {"fund", "unit", "fund-types"}:
            scores["fund-types"] = 4
    if not scores:
        return ()
    if set(scores) == {"fund"} and scores["fund"] == 1 and (
        _NAMED_FUND_QUERY.search(norm) or not (_INTENT_TOKENS.search(norm) or followup)
    ):
        return ()
    ranked = sorted(scores, key=lambda key: -scores[key])
    return tuple(BY_ID[key] for key in ranked[:limit])


def fallback_text(passages: tuple[Passage, ...], style: str = "direct") -> str:
    if style != "direct":
        simple = {
            "fund": (
                "Представьте общую корзину с ценными бумагами: у каждого участника своя доля, а цена доли меняется с рынком. "
                "Например, условно 10 участников внесли по 1 000 ₽ — портфель в 10 000 ₽ вложен вместе."
            ),
            "unit": (
                "Пай — это условный «кусочек» общего портфеля фонда. "
                "Например, если весь фонд состоит из 1 000 паёв по 100 ₽, то на условные 1 000 ₽ приходится 10 паёв — ваша доля растёт или снижается вместе с активами."
            ),
            "drawdown": (
                "Посмотрите на график цены пая: найдите вершину и самую низкую точку после неё. "
                "Падение от пика до дна (например, со 100 ₽ до 90 ₽ — минус 10%) и есть просадка. В будущем она может быть глубже."
            ),
            "fee": (
                "Расходы самого фонда уже учтены внутри цены пая каждый день, отдельно доплачивать их не нужно. "
                "Комиссии брокера или агента проверяют отдельно."
            ),
            "fund-risk": (
                "Если цена пая снизится, при продаже можно получить меньше вложенного — например, вложив условно 10 000 ₽, вывести 9 200 ₽. "
                "Страхование вкладов на паи не распространяется."
            ),
            "compare": (
                "Фонды сравнивают внутри одной группы, на одном сроке и на одну дату. "
                "Например, сравнивать фонд акций за 3 года и фонд облигаций за 1 год некорректно — условия разные."
            ),
            "stars": (
                "Звёзды показывают прошлый результат фонда с учётом колебаний на фоне других фондов той же группы, а не прогноз на будущее."
            ),
        }
        if passages[0].id in simple:
            return simple[passages[0].id]
    return " ".join(p.text for p in passages[:2])
