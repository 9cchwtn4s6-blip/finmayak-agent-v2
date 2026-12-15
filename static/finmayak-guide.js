import { comparisonURL, escapeHTML, getContestOptions, lossExample, postJSON, readSession, resetGoalSession, riskNotice, saveSession, setSelection, syncContextFromGuide, CONTEXT_EVENT }
  from "/static/finmayak-contest.js?v=20261213-telegram";

const runtime = document.querySelector('meta[name="finmayak-jsx-runtime"]').content;
const { t: jsxRuntime } = await import(runtime);
const { jsx } = jsxRuntime();

const QUESTIONS = [
  { field: "goal_kind", title: "Какая у вас задача?", options: "goal_kinds" },
  { field: "amount", title: "С какой суммы хотите начать?", label: "Первоначальный взнос, ₽", skip: "amount_unknown", presets: [10000, 100000, 500000] },
  { field: "target", title: "Сколько хотите накопить всего?", label: "Желаемая сумма, ₽", skip: "target_skipped" },
  { field: "months", title: "Через сколько месяцев могут понадобиться деньги?", label: "Срок в месяцах", skip: "months_unknown", presets: [6, 12, 36, 60] },
  { field: "liquidity", title: "Может ли понадобиться часть денег раньше?", options: "liquidity_options" },
  { field: "risk_tolerance", title: "Какое снижение стоимости вы готовы принять?", options: "risk_options" },
  { field: "criterion", title: "Что важнее при сравнении фондов?", options: "criteria" },
];
const RUB = new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB", minimumFractionDigits: 0, maximumFractionDigits: 2 });
const DECIMAL = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const REVIEW_LABELS = ["Задача", "Взнос", "Цель", "Срок", "Доступ", "Риск", "Приоритет"];
const CHOICE_LABELS = {
  cushion: "Создать запас на непредвиденные расходы", save: "Накопить к определённой дате",
  grow: "Увеличить капитал за несколько лет", explore: "Просто разобраться в фондах",
  anytime: "Да, в любой момент", rare: "Маловероятно, но возможно", locked: "Нет, могу подождать",
  none: "Не могу потерять даже часть суммы", low: "Только небольшое снижение",
  moderate: "Допускаю умеренное снижение", high: "Допускаю и сильное снижение",
  drawdown: "Насколько сильно падала цена пая", fee: "Сколько фонд тратит на управление и другие услуги",
};

function questionHint(field, answers) {
  const amount = !answers.amount_unknown && Number(answers.amount) > 0 ? RUB.format(answers.amount) : "";
  const months = !answers.months_unknown && Number(answers.months) > 0 ? Number(answers.months) : null;
  switch (field) {
    case "goal_kind": return "Для запаса на всякий случай и для покупки к сроку важны разные условия.";
    case "amount": return "Если точной суммы пока нет, можно указать примерную или пропустить вопрос";
    case "target": return amount ? `Включите в цель и стартовые ${amount}. Если суммы нет, пропустите этот шаг.` :
      "Укажите всю сумму вместе со взносом. Можно продолжить и без цели в рублях.";
    case "months": return answers.goal_kind === "cushion" ? "Если у запаса нет срока, выберите «Пока не знаю»." :
      "Укажите срок до покупки или другой цели. Один год — это 12 месяцев.";
    case "liquidity": return months ? `Вы указали срок ${months} мес. А если до этого появятся срочные расходы?` :
      "Подумайте, сможете ли вы отложить незапланированную покупку.";
    case "risk_tolerance": return amount ? `Представьте, что при продаже вы получите меньше ${amount}. Насколько это критично?` :
      "Стоимость пая может упасть и не восстановиться к нужной дате.";
    case "criterion": return "Учту оба показателя. Выберите тот, которому дать больший вес.";
  }
}
const GOAL_ICONS = {
  cushion: "M12 3 4 6v5c0 5 4 8 8 10 4-2 8-5 8-10V6L12 3ZM8 12l3 3 5-6",
  save: "M6 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2H6ZM7 3v4m10-4v4M3 10h18m-13 5 3 3 5-5",
  grow: "M3 18l7-7 4 4 7-9m-7 0h7v7",
  explore: "M11 3a8 8 0 1 0 0 16 8 8 0 0 0 0-16Zm6 14 4 4",
};

function fundTitle(fund) {
  return String(fund.ticker || fund.label || fund.name || "").trim()
    .replace(/^(?:ОПИФ|БПИФ)\s+(?:рыночных\s+финансовых\s+инструментов\s+)?/i, "")
    .replace(/^[«"](.+)[»"]$/u, "$1");
}

function metricPanel(funds, metric, answers) {
  const fee = metric === "fee";
  const rows = funds.filter(f => Number.isFinite(f[metric]) && f[metric] >= 0);
  const endDate = rows[0]?.[metric + "_date"];
  const months = rows[0]?.drawdown_months;
  const comparable = rows.length > 1 && endDate && rows.every(f =>
    f[metric + "_date"] === endDate && (fee || (months && f.drawdown_months === months)));
  const max = Math.max(0, ...rows.map(f => f[metric]));
  const caption = fee ? "Фактические расходы за год" : "Максимальная просадка по итогам месяцев";
  const period = !fee && comparable ? " за " + months + " мес." : "";
  const warning = rows.length > 1 && !comparable ? "Даты или периоды различаются. Сравнивать напрямую нельзя." :
    fee ? "Расходы уже учтены в цене пая." : rows.length && !max ?
    "Внутри месяца цена могла падать. Риск потерь остаётся." : "В будущем падение может быть сильнее.";
  return `<figure class="goal-chart">
    <figcaption>${caption}${period}</figcaption>
    <ul class="contest-fund-list">${funds.map(f => {
      const valid = rows.includes(f);
      const value = valid ? f[metric + "_text"] : "Нет данных";
      const meta = valid && !comparable ? [fee ? "" : f.drawdown_months ? f.drawdown_months + " мес." : "Период неизвестен",
        f[metric + "_date"] || "Дата неизвестна"].filter(Boolean).join(" · ") : "";
      return `<li><a href="/funds/${escapeHTML(f.id)}" title="${escapeHTML(f.name)}">${escapeHTML(fundTitle(f))}</a>
        <strong>${escapeHTML(value)}</strong>
        ${valid && comparable && max > 0 ? `<div class="goal-track" aria-hidden="true"><i style="width:${100 * f[metric] / max}%"></i></div>` : ""}
        ${meta ? `<small>${escapeHTML(meta)}</small>` : ""}</li>`;
    }).join("")}</ul>
    <p class="contest-muted">${comparable ? escapeHTML(endDate) + " · " : ""}${warning}</p>
  </figure>${fee ? "" : lossExample(funds, answers.amount_unknown ? null : answers.amount)}`;
}

function amountChart(answers) {
  const amount = Number(answers.amount), target = Number(answers.target);
  if (!Number.isFinite(amount) || !Number.isFinite(target) || amount <= 0 || target <= 0 ||
      answers.amount_unknown || answers.target_skipped) return "";
  const max = Math.max(amount, target);
  return `<figure class="goal-amounts" aria-label="Взнос и цель">
    ${[["Взнос", amount], ["Цель", target]].map(([label, value]) => `<div>${label}
      <strong>${RUB.format(value)}</strong>
      <div class="goal-track" aria-hidden="true"><i style="width:${100 * value / max}%"></i></div>
    </div>`).join("")}</figure>`;
}
const RESULT_MESSAGES = {
  invalid: "Проверьте введённые суммы и срок.",
  incomplete: "Укажите хотя бы примерный взнос или срок, чтобы я мог продолжить подбор.",
  no_match_filter: "По этим условиям не нашлось двух фондов с сопоставимыми данными.",
  unconfirmed_budget: "По данным каталога не могу подтвердить, что этой суммы хватит для покупки.",
  no_match: "Для такой цели нужен слишком высокий темп роста. Можно изменить сумму или срок.",
};

function resultMessage(evaluation, answers, funds) {
  if (answers.risk_tolerance === "none") return "Вы не готовы к потерям. Цена пая может снизиться, поэтому я остановил подбор.";
  if (!funds.length) return RESULT_MESSAGES[evaluation.status] || evaluation.blocking_reason || "Проверьте условия подбора.";
  const metric = answers.criterion === "fee" ? "fee" : "drawdown";
  const first = funds[0];
  const tied = funds.length > 1 && Number.isFinite(first[metric]) && first[metric + "_date"] &&
    funds.every(f => f[metric] === first[metric] && f[metric + "_date"] === first[metric + "_date"] &&
      (metric === "fee" || (first.drawdown_months && f.drawdown_months === first.drawdown_months)));
  if (tied) return metric === "fee" ? "Расходы одинаковые. Сравните, как снижалась цена пая." :
    "По итогам месяцев просадка одинаковая. Посмотрите, отличаются ли расходы.";
  if (answers.goal_kind === "cushion" || answers.liquidity === "anytime")
    return "Вам важен доступ к деньгам. Проверьте, как быстро можно продать паи и получить деньги.";
  if (answers.risk_tolerance === "unknown") return "Вы пока не определились с риском. Сначала посмотрите, как менялась цена пая.";
  return metric === "fee" ? "Начнём с расходов. Затем можно сравнить, как сильно падала цена пая." :
    "Сначала посмотрим, как сильно падала цена пая. Затем можно сравнить расходы.";
}

class FinmayakGoal extends HTMLElement {
  connectedCallback() {
    this.embedded = this.hasAttribute("embedded");
    this.fieldPrefix = this.embedded ? "mr-fund-goal" : "contest-goal";
    this.restore();
    this.bind();
    this._onExternalSync = event => {
      if (!this.isConnected || this._restarting) return;
      if (["agent", "compare", "compare-chat", "guide-reset"].includes(event.detail?.source)) {
        this.restore();
      }
    };
    window.addEventListener(CONTEXT_EVENT, this._onExternalSync);
    this._onCatalogUpdate = () => {
      if (this.options && this.isConnected && this.step === QUESTIONS.length) this.calculate();
    };
    window.addEventListener("finmayak:catalog-updated", this._onCatalogUpdate);
    this.loadOptions();
  }

  restore() {
    const saved = readSession().guide || {};
    this.editing = false;
    this.chartMetric = null;
    this.answers = { criterion: "drawdown", kind_filter: "all", ...saved.answers };
    this.step = Number.isInteger(saved.step) && saved.step >= 0 ? Math.min(saved.step, QUESTIONS.length) : 0;
    if (this.step === 0 && !saved.answers?.goal_kind && !saved.answers?.amount) {
      this.evaluation = null;
    }
    if (this.options) {
      this.renderQuestion();
      this.calculate();
      return;
    }
    this.innerHTML = `
      <div class="contest-guide">
        ${this.embedded ? "" : `<header class="contest-guide-header">
          <a href="/funds" class="contest-muted">Рейтинг фондов</a>
          <h1>Подбор по моей цели</h1>
          <p>Ответьте на короткие вопросы о сроке, сумме и допустимых колебаниях.</p>
        </header>${riskNotice}`}
        <div class="contest-guide-layout">
          <div class="contest-card" data-goal-question></div>
          <div class="contest-card" data-goal-result aria-label="Расчёт и результаты" ${this.embedded ? "hidden" : ""}></div>
        </div>
      </div>`;
    this.question = this.querySelector("[data-goal-question]");
    this.result = this.querySelector("[data-goal-result]");
  }

  disconnectedCallback() {
    this.timer && clearTimeout(this.timer);
    this.request?.abort();
    if (this._onExternalSync) window.removeEventListener(CONTEXT_EVENT, this._onExternalSync);
    window.removeEventListener("finmayak:catalog-updated", this._onCatalogUpdate);
  }

  async loadOptions() {
    this.question.textContent = "Загружаем вопросы…";
    try {
      const options = await getContestOptions();
      if (!this.isConnected) return;
      if (!options.goal_kinds) throw new Error();
      this.options = options;
      this.renderQuestion();
      this.announceQuestion();
      this.calculate();
    } catch {
      this.question.innerHTML = '<p>Загрузить вопросы не удалось.</p><button class="contest-control" type="button" data-action="load">Повторить</button>';
    }
  }

  save() {
    saveSession({ guide: { step: this.step, answers: this.answers } });
    syncContextFromGuide(this.answers, this.step, this.evaluation);
    if (this.embedded) this.dispatchEvent(new CustomEvent("finmayak:guide-saved", { bubbles: true }));
  }

  goto(step) {
    this.question.dataset.direction = step < this.step ? "back" : "forward";
    this.chartMetric = null;
    this.evaluation = null;
    this.result.hidden = true;
    this.step = Math.max(0, Math.min(step, QUESTIONS.length));
    this.save();
    this.renderQuestion();
    // Each new form animates once. Keep the progress label stationary.
    if (this.embedded) this.closest(".mr-fund-scroll")?.scrollTo({top:0,behavior:"instant"});
    this.querySelector("[data-question-title]")?.focus({ preventScroll: true });
    this.announceQuestion();
    this.calculate();
  }

  announceQuestion() {
    const question = QUESTIONS[this.step];
    if (this.embedded && question) this.dispatchEvent(new CustomEvent("finmayak:guide-question", {
      bubbles: true, detail: { title: question.title, number: this.step + 1, hint: questionHint(question.field, this.answers) },
    }));
  }

  optionsFor(question) {
    if (question.field === "criterion") {
      return { drawdown: "Меньше историческая просадка", fee: "Меньше расходы" };
    }
    return this.options[question.options];
  }

  renderQuestion() {
    const question = QUESTIONS[this.step];
    if (!question) {
      this.question.innerHTML = `
        <details class="goal-review"${this.embedded ? "" : " open"}>
        <summary data-question-title>Ваши ответы <span>Изменить</span></summary>
        <ul class="contest-review">${QUESTIONS.map((item, index) => {
          const value = this.answers[item.field];
          const answer = this.answers[item.skip] ? (item.field === "target" ? "Без целевой суммы" : "Пока не знаю") :
            item.options ? this.optionsFor(item)[value] : item.field === "months" ?
              `${DECIMAL.format(value)} мес.` : RUB.format(value);
          return `<li><button class="contest-control" data-edit="${index}" type="button">
            <span>${REVIEW_LABELS[index]}</span><strong>${escapeHTML(CHOICE_LABELS[value] || answer || "Пока не знаю")}</strong></button></li>`;
        }).join("")}</ul></details>
        <button class="contest-control" type="button" data-action="restart">Начать заново</button>`;
      return;
    }
    const progress = `<p class="contest-muted goal-step">Вопрос ${this.step + 1} из ${QUESTIONS.length}</p>
      <progress value="${this.step + 1}" max="${QUESTIONS.length}" aria-label="Ход подбора"></progress>`;
    const value = this.answers[question.field] ?? "";
    const options = question.options ? Object.entries(this.optionsFor(question)).map(([key, label]) =>
      `<button class="contest-control contest-choice" data-option="${escapeHTML(key)}" type="button"
        aria-pressed="${String(value === key)}">
        ${GOAL_ICONS[key] ? `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
          stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${GOAL_ICONS[key]}"/></svg>` : ""}
        ${escapeHTML(CHOICE_LABELS[key] || label)}<span aria-hidden="true">›</span></button>`).join("") : "";
    const presets = (question.presets || []).map(amount =>
      `<button class="contest-control" type="button" data-preset="${amount}">${question.field === "months" ?
        DECIMAL.format(amount) + " мес." : RUB.format(amount)}</button>`).join("");
    const numeric = question.label ? `
      <label for="${this.fieldPrefix}-value">${question.label}</label>
      <input id="${this.fieldPrefix}-value" name="value" type="number" inputmode="${question.field === "months" ? "numeric" : "decimal"}"
        min="${question.field === "months" ? 1 : 0.01}" step="${question.field === "months" ? 1 : "any"}"
        value="${escapeHTML(this.answers[question.skip] ? "" : value)}" aria-describedby="${this.fieldPrefix}-error">
      <div class="contest-options">${presets}
        <button class="contest-control" type="button" data-action="skip" aria-pressed="${Boolean(this.answers[question.skip])}">
          ${question.field === "target" ? "Пропустить" : "Пока не знаю"}
        </button>
      </div>` : "";
    this.question.innerHTML = `
      ${progress}<h2 tabindex="-1" data-question-title>${question.title}</h2>
      <p class="goal-hint">${escapeHTML(questionHint(question.field, this.answers))}</p>
      <form class="contest-goal-form">
        ${question.options ? `<div class="contest-choices">${options}</div>` : numeric}
        <p id="${this.fieldPrefix}-error" class="contest-error" role="status"></p>
        <div class="contest-actions">
          ${this.step || this.editing ? '<button class="contest-control" type="button" data-action="back">Назад</button>' : ""}
          ${question.label ? '<button class="contest-control contest-primary" type="submit">Дальше</button>' : ""}
        </div>
      </form>`;
  }

  bind() {
    this.oninput = event => {
      if (event.target.name !== "value") return;
      this.evaluation = null;
      this.answers[QUESTIONS[this.step].skip] = false;
      this.querySelector("[data-action='skip']").setAttribute("aria-pressed", "false");
      this.question.querySelector(".contest-error").textContent = "";
      this.answers[QUESTIONS[this.step].field] = event.target.value;
      this.save();
      this.calculate(180);
    };
    this.onsubmit = event => {
      event.preventDefault();
      const question = QUESTIONS[this.step];
      if (!this.answers[question.skip] && !(Number(this.answers[question.field]) > 0)) {
        this.question.querySelector(".contest-error").textContent = "Введите число больше нуля или пропустите вопрос.";
        return;
      }
      this.advance();
    };
    this.onclick = event => {
      const button = event.target.closest("button, a[data-compare]");
      if (!button) return;
      const { action, option, edit, preset, adjustment, compare } = button.dataset;
      const question = QUESTIONS[this.step];
      if (button.dataset.chartMetric) {
        this.chartMetric = button.dataset.chartMetric;
        this.result.querySelectorAll("[data-chart-metric]").forEach(item =>
          item.setAttribute("aria-pressed", String(item.dataset.chartMetric === this.chartMetric)));
        this.result.querySelector("[data-goal-chart]").innerHTML = metricPanel(this.evaluation.ranked_funds, this.chartMetric, this.answers);
        return;
      }
      if (compare) setSelection(compare.split(","));
      if (edit !== undefined) {
        this.beforeEdit = { ...this.answers };
        this.editing = true;
        this.goto(Number(edit));
      }
      if (option !== undefined) {
        this.answers[question.field] = option;
        this.advance();
      }
      if (preset !== undefined) {
        this.evaluation = null;
        this.answers[question.skip] = false;
        this.answers[question.field] = preset;
        this.save();
        const input = this.querySelector('input[name="value"]');
        input.disabled = false;
        input.value = preset;
        this.querySelector("[data-action='skip']").setAttribute("aria-pressed", "false");
        if (!matchMedia("(pointer:coarse)").matches) input.focus();
        this.calculate();
      }
      if (adjustment !== undefined) {
        const change = this.evaluation?.adjustments[Number(adjustment)];
        if (!change) return;
        this.answers[change.field] = change.new_value;
        const changedQuestion = QUESTIONS.find(item => item.field === change.field);
        if (changedQuestion?.skip) this.answers[changedQuestion.skip] = false;
        this.goto(QUESTIONS.length);
      }
      if (action === "back") {
        if (this.editing) {
          this.answers = this.beforeEdit;
          this.advance();
        }
        else this.goto(this.step - 1);
      }
      if (action === "skip") {
        this.answers[question.skip] = true;
        this.advance();
      }
      if (action === "restart") {
        this.chartMetric = null;
        this._restarting = true;
        try {
          const resetState = resetGoalSession({ source: "guide-reset" });
          this.answers = { criterion: resetState.criterion || "drawdown", kind_filter: "all" };
          this.evaluation = null;
          this.editing = false;
          this.step = 0;
          if (this.embedded) this.dispatchEvent(new CustomEvent("finmayak:guide-saved", { bubbles: true }));
          this.renderQuestion();
          this.querySelector("[data-question-title]")?.focus({ preventScroll: true });
          this.announceQuestion();
          this.calculate();
        } finally {
          this._restarting = false;
        }
      }
      if (action === "load") this.loadOptions();
      if (action === "retry") this.calculate();
    };
  }

  advance() {
    const next = this.editing ? QUESTIONS.length : this.step + 1;
    this.editing = false;
    this.goto(next);
  }

  calculate(delay = 0) {
    clearTimeout(this.timer);
    this.request?.abort();
    // A hidden partial ranking is never actionable and must not overwrite the chat.
    if (this.embedded && this.step !== QUESTIONS.length &&
        (this.step !== 3 || !amountChart(this.answers) || !Number(this.answers.months) || this.answers.months_unknown)) {
      this.result.hidden = true;
      this.result.removeAttribute("aria-busy");
      return;
    }
    const controller = new AbortController();
    this.request = controller;
    const input = { ...this.answers };
    this.timer = setTimeout(async () => {
      this.result.setAttribute("aria-busy", "true");
      try {
        const evaluation = await postJSON("/api/evaluate", input, controller.signal);
        if (controller.signal.aborted) return;
        this.evaluation = evaluation;
        if (this.step === QUESTIONS.length) syncContextFromGuide(this.answers, this.step, this.evaluation);
        this.renderResult();
      } catch {
        if (controller.signal.aborted) return;
        this.result.hidden = false;
        const error = document.createElement("p");
        error.className = "contest-error";
        error.innerHTML = 'Расчёт временно недоступен. <button class="contest-control" data-action="retry" type="button">Повторить</button>';
        this.result.replaceChildren(error);
      } finally {
        if (this.request === controller) this.result.setAttribute("aria-busy", "false");
      }
    }, delay);
  }

  renderResult() {
    const evaluation = this.evaluation;
    const rate = evaluation.rate;
    const goalReady = this.step === QUESTIONS.length;
    const rateValue = rate.cagr_display;
    const noLoss = this.answers.risk_tolerance === "none";
    const paused = noLoss || (this.answers.risk_tolerance === "unknown" && readSession().agentState?.paused);
    const funds = goalReady && !paused ? evaluation.ranked_funds : [];
    const adjustments = goalReady && !paused && !funds.length && (evaluation.adjustments.length > 0 || evaluation.status === "incomplete");
    const ids = funds.map(fund => fund.id);
    const screened = evaluation.considered_count;
    const outcome = funds.length ? "offer" : goalReady ? "no-match" : "calculation";
    const message = paused && !noLoss ? "Подбор на паузе. Уточните, допустимо ли для вас снижение стоимости." :
      resultMessage(evaluation, this.answers, funds);
    this.result.toggleAttribute("data-completed", goalReady);
    const amounts = amountChart(this.answers);
    this.result.hidden = this.embedded && !goalReady && (this.step !== 3 || !amounts);
    this.result.dataset.outcome = outcome;
    const rateView = `
      <div data-live-rate aria-live="polite">
        ${rateValue ? `<p class="contest-rate">${escapeHTML(rateValue)} <small>в год</small></p>
          <p>${rate.status === "no_growth_needed" ? "Ваша стартовая сумма уже покрывает цель. Стоимость пая может снизиться." :
            "Столько в среднем за год нужно для цели без пополнений. Это не прогноз."}</p>${amounts}
          <details class="contest-inline"><summary>Как считается темп</summary>
          <p>${escapeHTML(rate.explanation)}</p><p class="contest-muted">${escapeHTML(rate.disclaimer)}</p></details>`
          : `${amounts}<p class="contest-muted">${this.answers.target_skipped ? "Вы выбрали подбор без целевой суммы." :
            "Укажите взнос, цель и срок, чтобы увидеть нужный темп роста."}</p>`}
      </div>`;
    const blocking = funds.length ? "" : !this.embedded ? message :
      paused ? "Покажу варианты только после того, как вы сами измените условие о риске." :
      evaluation.status === "no_match" ?
        (rateValue && rate.cagr_percent > 0 && rate.cagr_percent < 1000 ?
          `Для цели без пополнений нужен рост на ${rateValue} в год. Это расчёт, а не прогноз.` :
          "При таком взносе и сроке я не могу обоснованно предложить фонд для этой цели.") :
      evaluation.status === "incomplete" ? "Достаточно ответить на один из двух вопросов ниже." :
      evaluation.status === "unconfirmed_budget" ? "Для проверки важны цена одного пая и условия покупки." : message;
    const compareAction = this.embedded && ids.length > 1 ?
      `<button class="contest-control contest-primary" type="button" data-mr-compare="${ids.join(",")}"
        data-criterion="${escapeHTML(this.answers.criterion)}">Сравнить здесь</button>` :
      `<a class="contest-control contest-primary" data-compare="${ids.join(",")}"
        href="${escapeHTML(comparisonURL(ids, this.answers.criterion))}">Открыть сравнение и диалог</a>`;
    const metric = (this.chartMetric || this.answers.criterion) === "fee" ? "fee" : "drawdown";
    const chart = funds.length ? `
      <p class="goal-group">${escapeHTML(evaluation.recommended_group_name)}</p>
      <p class="goal-hint">${escapeHTML(message)}</p>
      <div role="group" aria-label="Показатель графика" class="goal-switch">
        <button type="button" data-chart-metric="drawdown" aria-pressed="${metric === "drawdown"}">Просадка</button>
        <button type="button" data-chart-metric="fee" aria-pressed="${metric === "fee"}">Расходы</button>
      </div>
      <div data-goal-chart aria-live="polite">${metricPanel(funds, metric, this.answers)}</div>
      ${ids.length > 1 ? compareAction : ""}
      ${funds.some(f => !f.min_amount_verified) ? '<p class="contest-muted">Проверьте минимальную сумму покупки у брокера или управляющей компании.</p>' : ""}
      <details class="contest-inline"><summary>Почему эти фонды</summary>
        <p>Рассмотрено фондов — ${Number(screened)}. С сопоставимыми данными — ${Number(evaluation.comparable_count)}. В подборке — ${funds.length}.</p>
        <p>Приоритет — ${this.answers.criterion === "fee" ? "меньшие расходы" : "меньшая просадка в прошлом"}. Переключение графика не меняет подборку.</p>
        <ul class="contest-fund-list">${funds.map(f => {
          const note = evaluation.fund_min_notes?.[f.id]?.text;
          const trade = evaluation.tradeoffs?.find(t => t.id === f.id);
          return `<li><strong>${escapeHTML(fundTitle(f))}</strong>
            ${trade ? `<p>${escapeHTML(trade.gain)} ${escapeHTML(trade.sacrifice)}</p>` : ""}
            ${note ? `<small>${escapeHTML(note)}</small>` : ""}</li>`;
        }).join("")}</ul></details>` : "";
    const details = goalReady ? `<details class="contest-inline"><summary>Как получился результат</summary>
      ${rateValue && outcome !== "calculation" ? rateView : ""}
      ${!paused && evaluation.blocking_reason && evaluation.blocking_reason !== blocking ? `<p>${escapeHTML(evaluation.blocking_reason)}</p>` : ""}
      <ul class="contest-fund-list">${[...evaluation.rule_trace, ...evaluation.missing_data_notes].map(text =>
        `<li>${escapeHTML(text)}</li>`).join("")}</ul>
      <p class="contest-muted">${evaluation.catalog_data_mode === "monitoring"
        ? "Расчёт по последним доступным показателям каталога."
        : `Сохранённый каталог от ${escapeHTML(evaluation.snapshot_date || this.options.snapshot_date)}.`}</p>
      </details>` : "";
    const view = `
      <h2 tabindex="-1">${funds.length ? "Фонды для сравнения" : outcome === "no-match" ?
        "Невозможно подобрать фонд на заданных условиях" : "Расчёт цели"}</h2>
      ${!goalReady || outcome === "calculation" ? rateView : ""}
      ${goalReady && blocking ? `<p role="status">${escapeHTML(blocking)}</p>` : ""}
      ${goalReady && paused ? '<button class="contest-control" type="button" data-edit="5">Проверить ответ о риске</button>' : ""}
      ${chart}
      ${adjustments ? `
        <h3>Что можно изменить</h3>
        <div class="goal-adjustments">${evaluation.adjustments.map((item, index) =>
          item.still_unrealistic || item.field === "amount" ? "" :
            `<button class="contest-control" type="button" data-adjustment="${index}">${escapeHTML(item.label)}</button>`
        ).join("")}<button class="contest-control" type="button" data-edit="1">Изменить взнос</button>
        <button class="contest-control" type="button" data-edit="3">Указать другой срок</button></div>` : ""}
      ${details}
      ${this.embedded || !goalReady ? "" : '<a class="contest-muted" href="/compare?funds=152%2C191">Учебный пример · INFL и SUGB</a>'}`;
    const open = Array.from(this.result.querySelectorAll("details[open]"), d => d.querySelector("summary").textContent);
    this.result.innerHTML = view;
    this.result.querySelectorAll("details").forEach(d => {
      if (open.includes(d.querySelector("summary").textContent)) d.open = true;
    });
    if (this.embedded) this.dispatchEvent(new CustomEvent("finmayak:goal-result", {
      bubbles: true, detail: { outcome, completed: goalReady, fundCount: funds.length, message },
    }));
  }
}

customElements.define("finmayak-goal", FinmayakGoal);

export default function GoalPage() {
  return jsx("finmayak-goal", {});
}
