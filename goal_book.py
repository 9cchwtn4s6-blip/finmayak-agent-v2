"""Independent, bounded goal profiles. No raw conversation or computed values in the book."""
import re
from dataclasses import replace
from agent import AgentState, _extract_horizon_with_spans, _extract_amounts, _parse_risk_and_liquidity
from agent_decisions import conflict, decide

NAMES = {
    "initial": ("Первая цель", r"перв(?:ая|ой|ую) цел[ьи]"),
    "reserve": ("Подушка", r"подушк\w*|резерв\w*"),
    "home": ("Жильё", r"жиль\w*|квартир\w*|ипотек\w*|первоначальн\w+ взнос"),
    "education": ("Образование", r"образовани\w*|уч[её]б\w*|обучени\w*"),
    "pension": ("Пенсия", r"пенси\w*"),
    "trip": ("Отпуск", r"отпуск\w*|путешестви\w*"),
    "car": ("Автомобиль", r"машин\w*|автомобил\w*"),
    "growth": ("Рост капитала", r"рост\w* капитала"),
}
FIELDS = ("goal", "amount_rub", "target_rub", "horizon_months", "risk_tolerance",
          "liquidity", "amount_unknown", "target_skipped", "months_unknown", "criterion",
          "paused", "educational_only", "awaiting_slot")


def snapshot(state):
    return {k: getattr(state, k) for k in FIELDS}


def parse_part(key, text):
    text = re.sub(r"^(?:у меня |мои |есть |добав\w* |еще |одна |новую |одну |две |три |четыре |\d+ )*цел(?:и|ь)\s*[:—-]?\s*", "", text, count=1)
    text = re.sub(r"^хочу (?:вложить|инвестировать|отложить) ", "", text)
    horizon = _extract_horizon_with_spans(text, None)
    amount, target, ambiguous = _extract_amounts(text, horizon.spans)
    risk, liquidity, uncertain = _parse_risk_and_liquidity(text, "")
    if ambiguous or uncertain or conflict(text) or horizon.missing_base:
        return None
    goal = {"reserve": "cushion", "growth": "grow"}.get(key, "save")
    return snapshot(AgentState(goal=goal, amount_rub=amount, target_rub=target,
                               risk_tolerance=risk or "", liquidity=liquidity or "",
                               horizon_months=horizon.months))


class Book:
    def __init__(self, raw):
        raw = raw if isinstance(raw, dict) else {}
        data = raw.get("goals")
        self.items = {}
        if isinstance(data, dict):
            for key, value in list(data.items())[:4]:
                if key in NAMES and isinstance(value, dict):
                    st = AgentState.from_dict(value)
                    if st.goal:
                        self.items[key] = snapshot(st)
        self.active = raw.get("active_goal") if raw.get("active_goal") in list(self.items) else ""
        if not self.active:
            self.items.clear()
        self.style = raw.get("speech") if raw.get("speech") in ("simple", "detail") else ""
        self.notice = ""
        self.prompt = ""
        self.event = ""
        self.events = []
        self.new_keys = []

    def prepare(self, state, message):
        text = message.casefold().replace("ё", "е")
        if re.search(r"по-простому|простыми словами|как новичку|без терминов|попроще", text):
            self.style = "simple"
        elif re.search(r"подробн|профессиональным языком", text):
            self.style = "detail"
        if state.pending_action or len(text) > 700:
            return state
        if self.active:
            self.items[self.active] = snapshot(state)
        hits = [(m.start(), k) for k, (_, pattern) in NAMES.items()
                for m in re.finditer(r"\b(?:" + pattern + r")\b", text)]
        hits = [(pos, k) for pos, k in hits if k != "initial" or k in self.items]
        hits.sort()
        keys = list(dict.fromkeys(k for _, k in hits))
        key = ""
        if self.items and re.fullmatch(r"(?:покажи |какие у меня )?(?:мои )?цели[?.! ]*", text):
            summaries = []
            for code, item in self.items.items():
                heading = NAMES[code][0] + (" (открыта)" if code == self.active else "")
                amount = item["amount_rub"]
                term = item["horizon_months"]
                budget = f"{amount:,.0f} ₽".replace(",", " ") if amount else "взнос не указан"
                summaries.append(f"{heading} — {budget}, " + (f"{term} мес." if term else "срок не указан"))
            self.prompt = "\n".join(summaries) + "\n\nКакую цель разберём?"
            return state
        if self.items and re.search(r"верн|перей|переключ|продолж|теперь|открой|давай|следующ", text):
            if len(keys) == 1 and not re.search(r"добав|еще одна", text):
                key = keys[0]
            elif not keys:
                for i, ordinal in enumerate(("перв", "втор", "трет", "четверт")):
                    if re.search(r"\b" + ordinal + r"\w* цел", text):
                        key = list(self.items)[i] if i < len(self.items) else "missing"
                if "следующ" in text and "цел" in text:
                    key = list(self.items)[(list(self.items).index(self.active) + 1) % len(self.items)]
            if key and (key not in self.items or re.search(r"\d|риск|измени|добав|уменьш|увелич|исправ", text)):
                self.prompt = "Выберите сохранённую цель, затем укажите новые условия отдельным сообщением."
                return state
        adding = len(keys) == 1 and re.search(r"добав\w* (?:еще )?(?:одну |новую )?цел|еще одна цель", text)
        if len(keys) >= 2 or adding:
            existing = {}
            if state.goal and not self.items and adding:
                old_key = {"cushion": "reserve", "grow": "growth"}.get(state.goal, "initial")
                existing[old_key] = snapshot(state)
            if state.paused or state.risk_tolerance == "none" or (state.goal and not self.items and not existing):
                self.prompt = "Сначала завершите текущий подбор или сбросьте его. Условия пока не изменены."
                return state
            chunks = re.split(r"\s*(?:[;\n]|,\s*(?:а\s+)?|\s+и\s+|\s+а\s+)\s*", text)
            parts = {}
            for part in chunks:
                labels = [k for k in keys if re.search(r"\b(?:" + NAMES[k][1] + r")\b", part)]
                if len(labels) != 1 or labels[0] in parts:
                    if not labels and not re.search(r"\d|руб|тысяч|млн|лет|год|риск|потер|доступ|снять|забра", part):
                        continue
                    parts = {}
                    break
                parts[labels[0]] = parse_part(labels[0], part)
            has_specs = {
                k: bool(
                    v
                    and (
                        v["amount_rub"] is not None
                        or v["target_rub"] is not None
                        or v["horizon_months"] is not None
                        or v["risk_tolerance"]
                        or v["liquidity"]
                    )
                )
                for k, v in parts.items()
            }
            mixed_attribution = len(parts) >= 2 and any(has_specs.values()) and not all(has_specs.values())
            if (set(parts) != set(keys) or not all(parts.values()) or mixed_attribution
                    or set(keys).intersection({**existing, **self.items})
                    or len(parts) + len(self.items) > 4 or re.search(r"раздел|распредел|всего|общий бюджет|гарант|без потерь|не готов терять", text)):
                self.prompt = ("Пока ничего не меняю. Уточните принадлежность суммы или срока и укажите до четырёх отдельных целей, "
                               "каждую со своими условиями (например: «подушка 50 000 ₽ на 6 месяцев; жильё 300 000 ₽ на 5 лет»). "
                               "Для изменения сохранённой цели сначала откройте её.")
                return state
            self.items.update(existing)
            self.items.update(parts)
            self.new_keys = keys
            key = keys[0]
            self.event = "goals.split"
            self.notice = "Разбираем цели отдельно. " + " · ".join(NAMES[k][0] for k in self.items) + ".\n"
        if not key:
            if len(keys) == 1 and self.active and keys[0] != self.active:
                self.prompt = "Чтобы не смешать условия, сначала выберите цель."
            return state
        self.active = key
        self.event = self.event or "goals.switch"
        self.notice += "Сейчас — " + NAMES[key][0].lower() + "."
        return replace(AgentState.from_dict(self.items[key]), snapshot_date=state.snapshot_date,
                       profile_version=state.profile_version + 1)

    async def prioritize(self, state, message, started):
        if self.event != "goals.split" or len(self.new_keys) < 2:
            return state
        if re.search(r"сначала|в первую очередь|начн", message.casefold()):
            return state
        # The model may order independent interviews, never move money between goals.
        order = ["start_" + k for k in self.items]
        picked = await decide(order, {"tool": "prioritize_goals", "goals": [
            dict(code=k, months=v["horizon_months"], risk_known=bool(v["risk_tolerance"]),
                 amount_known=bool(v["amount_rub"])) for k, v in self.items.items()
        ]}, self.events, started)
        if not picked:
            return state
        self.active = picked.removeprefix("start_")
        self.notice = self.notice.split("\n")[0] + "\nСейчас — " + NAMES[self.active][0].lower() + "."
        return replace(AgentState.from_dict(self.items[self.active]), snapshot_date=state.snapshot_date,
                       profile_version=state.profile_version)

    def finish(self, payload):
        state = payload["state"]
        if payload.get("action") == "reset_goal":
            self.items.clear()
            self.active = ""
            self.style = ""
        if self.style:
            state["speech"] = self.style
        if self.active:
            self.items[self.active] = snapshot(AgentState.from_dict(state))
            state.update(goals=self.items, active_goal=self.active)
            if self.prompt:
                payload["quick_replies"] = [dict(label=NAMES[k][0], message="Перейдём к цели " + NAMES[k][0])
                                            for k in self.items]
            if self.notice:
                payload["reply"] = self.notice + "\n\n" + payload["reply"]
                if payload.get("brief"):
                    payload["brief"] = "Сейчас — " + NAMES[self.active][0].lower() + ". " + payload["brief"]
        return payload
