(() => {
  "use strict";

  const BOOT = JSON.parse(document.getElementById("bootstrap-data").textContent);
  const FUNDS = BOOT.funds;
  const BY_ID = Object.fromEntries(FUNDS.map((f) => [f.id, f]));
  const STORAGE_KEY = "mayak_v1_session";

  const DEFAULT_STATE = () => ({
    selectedIds: [],
    criterion: "drawdown",
    mobilePane: "chat",
    simpleOpen: false,
    offline: true,
    modelFailed: false,
    stepError: "",
    evalError: "",
    cmpError: "",
    chatError: "",
    chatDraft: "",
    catalog: { q: "", group: "all", kind: "all", sort: "name" },
    returnContext: { url: "/workspace/funds", lastFundId: "" },
    guide: {
      step: 1,
      goal_kind: "",
      amount: "100000",
      amount_unknown: false,
      target: "120000",
      target_skipped: false,
      months: "12",
      months_unknown: false,
      liquidity: "",
      risk_tolerance: "",
      kind_filter: "all",
      group_override: "",
    },
    chatSession: { group: "", criterion: "", horizon: "", demo: false, paused: false },
    messages: [{ role: "assistant", text: BOOT.greeting }],
  });

  function loadState() {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      if (!raw) return DEFAULT_STATE();
      const parsed = JSON.parse(raw);
      const base = DEFAULT_STATE();
      return {
        ...base,
        ...parsed,
        stepError: "",
        evalError: "",
        cmpError: "",
        chatError: "",
        catalog: { ...base.catalog, ...(parsed.catalog || {}) },
        returnContext: { ...base.returnContext, ...(parsed.returnContext || {}) },
        guide: { ...base.guide, ...(parsed.guide || {}) },
        chatSession: { ...base.chatSession, ...(parsed.chatSession || {}) },
        messages: Array.isArray(parsed.messages) && parsed.messages.length ? parsed.messages : base.messages,
      };
    } catch {
      return DEFAULT_STATE();
    }
  }

  let state = loadState();
  let lastEvaluation = null;
  let lastEvaluationKey = "";
  let lastComparison = null;
  let lastComparisonKey = "";
  let pendingFocusId = "";
  let pendingScrollFundId = "";

  // Concurrency & ordering guards
  let renderSeq = 0;
  let evalSeq = 0;
  let evalCtrl = null;
  let cmpSeq = 0;
  let cmpCtrl = null;
  let chatSeq = 0;
  let failedChat = null;

  function saveState() {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      // Ignore storage quota errors
    }
  }

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function announce(text) {
    const el = document.getElementById("live-status");
    if (el) el.textContent = text;
  }

  function formatMoney(num) {
    if (num === null || num === undefined || num === "") return "";
    const n = Number(num);
    if (!Number.isFinite(n)) return String(num);
    return n.toLocaleString("ru-RU") + " ₽";
  }

  function parseRoute() {
    const path = window.location.pathname || "/";
    const params = new URLSearchParams(window.location.search);
    if (path.startsWith("/workspace/funds/")) {
      const fid = path.slice("/workspace/funds/".length).replace(/\/+$/, "");
      return { name: "card", fundId: fid, params };
    }
    if (path === "/workspace/funds") return { name: "catalog", params };
    if (path === "/workspace/guide") return { name: "guide", params };
    if (path === "/workspace/compare") return { name: "compare", params };
    if (path === "/workspace/methodology") return { name: "methodology", params };
    return { name: "home", params };
  }

  function syncUrlStateFromRoute(route) {
    if (route.name === "catalog") {
      state.catalog = {
        q: route.params.get("q") || "",
        group: route.params.get("group") || "all",
        kind: route.params.get("kind") || "all",
        sort: route.params.get("sort") || "name",
      };
      saveState();
    } else if (route.name === "compare") {
      if (route.params.has("funds")) {
        const ids = (route.params.get("funds") || "")
          .split(",")
          .map((s) => s.trim())
          .filter((id) => BY_ID[id]);
        state.selectedIds = [...new Set(ids)].slice(0, 5);
      } else if (window.location.search.includes("criterion=") && !route.params.has("funds")) {
        state.selectedIds = [];
      }
      if (route.params.get("criterion") === "fee" || route.params.get("criterion") === "drawdown") {
        state.criterion = route.params.get("criterion");
      }
      saveState();
    }
  }

  function catalogQueryString() {
    const p = new URLSearchParams();
    if (state.catalog.q) p.set("q", state.catalog.q);
    if (state.catalog.group && state.catalog.group !== "all") p.set("group", state.catalog.group);
    if (state.catalog.kind && state.catalog.kind !== "all") p.set("kind", state.catalog.kind);
    if (state.catalog.sort && state.catalog.sort !== "name") p.set("sort", state.catalog.sort);
    const s = p.toString();
    return s ? `?${s}` : "";
  }

  function compareQueryString() {
    const p = new URLSearchParams();
    if (state.selectedIds.length) p.set("funds", state.selectedIds.join(","));
    if (state.criterion) p.set("criterion", state.criterion);
    const s = p.toString();
    return s ? `?${s}` : "";
  }

  function syncCompareUrlIfActive() {
    if (parseRoute().name === "compare") {
      window.history.replaceState({}, "", `/workspace/compare${compareQueryString()}`);
    }
  }

  async function navigate(url, { replace = false, focusId = "", scrollFundId = "", syncFromUrl = true } = {}) {
    pendingFocusId = focusId;
    pendingScrollFundId = scrollFundId;
    state.stepError = "";
    if (replace) {
      window.history.replaceState({}, "", url);
    } else {
      window.history.pushState({}, "", url);
    }
    await render({ syncFromUrl });
    if (!scrollFundId && !focusId) {
      window.scrollTo({ top: 0, behavior: "auto" });
    }
  }

  function updateHeaderNav(routeName) {
    document.querySelectorAll(".main-nav .nav-link").forEach((link) => {
      const target = link.getAttribute("data-nav");
      const active =
        (routeName === "home" && target === "/") ||
        ((routeName === "catalog" || routeName === "card") && target === "/workspace/funds") ||
        (routeName === "guide" && target === "/workspace/guide") ||
        (routeName === "compare" && target === "/workspace/compare") ||
        (routeName === "methodology" && target === "/workspace/methodology");
      link.classList.toggle("active", Boolean(active));
      if (active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    const badge = document.getElementById("nav-compare-badge");
    if (badge) {
      badge.textContent = String(state.selectedIds.length);
      badge.hidden = state.selectedIds.length === 0;
    }
  }

  function guideReadyForResults() {
    const g = state.guide;
    const hasGoal = Boolean(g.goal_kind);
    const hasAmount = g.amount_unknown || (String(g.amount).trim() !== "" && Number(g.amount) > 0);
    const hasMonths = g.months_unknown || (/^\d+$/.test(String(g.months).trim()) && Number(g.months) > 0);
    const hasLiquidity = Boolean(g.liquidity);
    const hasRisk = Boolean(g.risk_tolerance);
    return hasGoal && hasAmount && hasMonths && hasLiquidity && hasRisk;
  }

  function evaluationPayload() {
    const g = state.guide;
    return {
      goal_kind: g.goal_kind,
      amount: g.amount_unknown ? null : g.amount,
      amount_unknown: g.amount_unknown,
      target: g.target_skipped ? null : g.target,
      target_skipped: g.target_skipped,
      months: g.months_unknown ? null : g.months,
      months_unknown: g.months_unknown,
      liquidity: g.liquidity,
      risk_tolerance: g.risk_tolerance,
      kind_filter: g.kind_filter,
      group_override: g.group_override,
      criterion: state.criterion,
    };
  }

  function currentEvaluation() {
    return lastEvaluationKey === JSON.stringify(evaluationPayload()) ? lastEvaluation : null;
  }

  async function fetchEvaluation() {
    if (evalCtrl) evalCtrl.abort();
    const ctrl = new AbortController();
    evalCtrl = ctrl;
    const seq = ++evalSeq;
    const key = JSON.stringify(evaluationPayload());
    try {
      const res = await fetch("/api/evaluate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: key,
        signal: ctrl.signal,
      });
      if (seq !== evalSeq) return { stale: true };
      if (!res.ok && res.status !== 422) {
        state.evalError = "Сервер расчёта временно не ответил. Введённые ответы сохранены.";
        return { error: true };
      }
      const data = await res.json();
      if (seq !== evalSeq) return { stale: true };
      state.evalError = "";
      lastEvaluation = data;
      lastEvaluationKey = key;
      return { ok: true, data };
    } catch (err) {
      if (err && err.name === "AbortError") return { aborted: true };
      if (seq === evalSeq) {
        state.evalError = "Нет ответа от локального сервера при расчёте. Введённые ответы сохранены.";
      }
      return { error: true };
    }
  }

  function comparisonPayload() {
    const amount = Number(state.guide.amount);
    return {
      fund_ids: state.selectedIds,
      criterion: state.criterion,
      example_amount: state.chatSession.demo || state.guide.amount_unknown || !Number.isFinite(amount) || amount <= 0
        ? 100000 : amount,
    };
  }

  function currentComparison() {
    return lastComparisonKey === JSON.stringify(comparisonPayload()) ? lastComparison : null;
  }

  async function fetchComparison() {
    if (cmpCtrl) cmpCtrl.abort();
    const ctrl = new AbortController();
    cmpCtrl = ctrl;
    const seq = ++cmpSeq;

    const key = JSON.stringify(comparisonPayload());
    try {
      const res = await fetch("/api/workspace/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: key,
        signal: ctrl.signal,
      });
      if (seq !== cmpSeq) return { stale: true };
      if (!res.ok) {
        state.cmpError = "Не удалось получить таблицу для текущего набора и критерия.";
        return { error: true };
      }
      const data = await res.json();
      if (seq !== cmpSeq) return { stale: true };
      state.cmpError = "";
      lastComparison = data;
      lastComparisonKey = key;
      return { ok: true, data };
    } catch (err) {
      if (err && err.name === "AbortError") return { aborted: true };
      if (seq === cmpSeq) {
        state.cmpError = "Локальный сервер не ответил. Выбор фондов сохранён.";
      }
      return { error: true };
    }
  }

  async function sendChat({ message = "", intent = null, userLabel = "", fromDraft = false } = {}) {
    const label = userLabel || message;
    if (!label && !intent) return { error: true };
    const seq = ++chatSeq;
    const contextUrl = window.location.pathname + window.location.search;
    const draftAtSend = state.chatDraft;
    const isCurrent = () => seq === chatSeq && contextUrl === window.location.pathname + window.location.search;
    const saveFailure = () => {
      failedChat = { message, intent, userLabel, fromDraft };
      state.chatError = "Не удалось отправить реплику. Можно повторить.";
    };
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message,
          intent,
          session: { ...state.chatSession, criterion: state.criterion },
          selected_ids: state.selectedIds,
          offline: state.offline,
        }),
      });
      if (!isCurrent()) return { stale: true };
      if (!res.ok) {
        saveFailure();
        return { error: true };
      }
      const data = await res.json();
      if (!isCurrent()) return { stale: true };
      state.chatError = "";
      failedChat = null;
      if (fromDraft && state.chatDraft === draftAtSend && draftAtSend.trim() === message) state.chatDraft = "";
      state.chatSession = data.session;
      state.modelFailed = Boolean(data.model_failed);
      if (data.intent?.criterion && (data.session.criterion === "fee" || data.session.criterion === "drawdown")) {
        state.criterion = data.session.criterion;
      }
      state.messages = [...state.messages, { role: "user", text: label }, { role: "assistant", text: data.reply }].slice(-30);
      saveState();
      syncCompareUrlIfActive();
      return { ok: true };
    } catch {
      if (!isCurrent()) return { stale: true };
      saveFailure();
      return { error: true };
    }
  }

  function startDemoPair() {
    chatSeq += 1;
    failedChat = null;
    state.selectedIds = [...BOOT.demo_pair];
    state.criterion = "drawdown";
    state.mobilePane = "funds";
    state.chatError = "";
    state.chatDraft = "";
    state.chatSession = { group: "bonds", criterion: "drawdown", horizon: "long", demo: true, paused: false };
    state.messages = [
      { role: "assistant", text: BOOT.greeting },
      { role: "user", text: "Открыть демо-сравнение INFL и SUGB (гособлигации)" },
      { role: "assistant", text: BOOT.demo_intro },
    ];
    const url = `/workspace/compare${compareQueryString()}`;
    state.returnContext = { url, lastFundId: "" };
    saveState();
    navigate(url, { syncFromUrl: true });
  }

  function renderMdText(text) {
    return esc(text)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1 ↗</a>')
      .replace(/\n/g, "<br>");
  }

  function renderFundCardHtml(fund, { activeCriterion = "", showCompareBtn = true, contextOrigin = "catalog", minStatusNote = "" } = {}) {
    const inCompare = state.selectedIds.includes(fund.id);
    const meta = [fund.ticker, fund.kind, BOOT.groups[fund.group], fund.manager].filter(Boolean).join(" · ");
    const ddLabel = fund.drawdown_months ? `Просадка · ${fund.drawdown_months} мес.` : "Просадка · 36 мес.";
    const minNote = minStatusNote || (
      fund.min_amount_verified && fund.min_amount
        ? `От ${fund.min_amount} ₽ (проверено ${fund.min_amount_date})`
        : fund.min_amount
          ? `Ориентир 1 пая: ~${fund.min_amount} ₽ (не подтверждено прямой сверкой карточки)`
          : "Мин. сумма не подтверждена в снимке"
    );

    return `
      <article class="fund-card" id="fund-row-${esc(fund.id)}">
        <div class="fund-card-head">
          <div>
            <h3>${esc(fund.name)}</h3>
            <p class="fund-meta">${esc(meta)}</p>
          </div>
          <span class="chip-btn">${esc(fund.rating_text)}</span>
        </div>
        <div class="metrics-grid">
          <div class="metric-box ${activeCriterion === "fee" ? "active" : ""}">
            <span>Расходы за год</span>
            <strong>${esc(fund.fee_text)}</strong>
            <small>карточка ${esc(fund.card_date)}</small>
          </div>
          <div class="metric-box ${activeCriterion === "drawdown" ? "active" : ""}">
            <span>${esc(ddLabel)}</span>
            <strong>${esc(fund.drawdown_text)}</strong>
            <small>${fund.drawdown_date ? `на ${esc(fund.drawdown_date)}` : "окно не опубликовано"}</small>
          </div>
          <div class="metric-box">
            <span>Доходность · 12 мес.</span>
            <strong>${esc(fund.annual_return_text)}</strong>
            <small>${fund.return_date ? `на ${esc(fund.return_date)}` : ""}</small>
          </div>
        </div>
        <p class="fund-meta">${esc(minNote)}</p>
        <div class="card-actions">
          <div style="display:flex;flex-wrap:wrap;gap:8px;">
            ${showCompareBtn ? `
              <button
                type="button"
                class="btn btn-sm ${inCompare ? "btn-active" : "btn-primary"}"
                data-action="toggle-compare"
                data-fund-id="${esc(fund.id)}"
                aria-pressed="${inCompare ? "true" : "false"}"
              >
                ${inCompare ? "В сравнении ✓" : "Добавить к сравнению"}
              </button>
            ` : ""}
            <a
              href="/workspace/funds/${esc(fund.id)}"
              id="open-card-${esc(fund.id)}"
              class="btn btn-sm"
              data-open-card="${esc(fund.id)}"
              data-origin="${esc(contextOrigin)}"
            >
              Открыть карточку
            </a>
          </div>
          <a href="${esc(fund.source)}" target="_blank" rel="noopener noreferrer">Источник ↗</a>
        </div>
      </article>
    `;
  }

  function renderHome() {
    return `
      <section class="hero">
        <h1>Маяк выбора: понятный подбор и сравнение фондов</h1>
        <p>
          Пройдите 5–7 коротких вопросов о цели, сумме и сроке, увидьте расчёт требуемого темпа,
          сравните до трёх вариантов по расходам или исторической просадке и проверьте исходную карточку на ФинМаяке.
        </p>
        <div class="hero-actions">
          <a href="/workspace/guide" class="btn btn-hero-light" data-nav="/workspace/guide">Подобрать по моей цели</a>
          <a href="/workspace/funds" class="btn btn-hero-outline" data-nav="/workspace/funds">Открыть каталог (${BOOT.fund_count} фондов)</a>
          <button type="button" class="btn btn-hero-outline" id="btn-start-demo">Демо на паре INFL и SUGB</button>
        </div>
        <div class="hero-meta">
          Снимок каталога: ${BOOT.fund_count} фондов · ${BOOT.group_count} группы · дата среза ${esc(BOOT.snapshot_date)} · работает локально без сети и API-ключей
        </div>
      </section>

      <div class="grid-3">
        <section class="panel">
          <h2>1. Не знаете, с чего начать?</h2>
          <p>Отвечайте на один короткий вопрос за раз. Вариант «Пока не знаю» позволяет продолжить без знания типов фондов и не повышает риск.</p>
          <a href="/workspace/guide" class="btn btn-primary" data-nav="/workspace/guide">Подобрать по моей цели</a>
        </section>
        <section class="panel">
          <h2>2. Знаете тикер или группу?</h2>
          <p>Ищите по названию, тикеру (например, <code>INFL</code>, <code>SUGB</code>, <code>SBMM</code>) или управляющей компании и отмечайте 2–5 фондов для сравнения.</p>
          <a href="/workspace/funds" class="btn" data-nav="/workspace/funds">Перейти в каталог</a>
        </section>
        <section class="panel">
          <h2>3. Сравнение с компромиссами</h2>
          <p>Переключайте «Ниже расходы» и «Меньше историческая просадка», открывайте «Объясни по-простому» и «Что получаю / чем жертвую».</p>
          <button type="button" class="btn" id="btn-start-demo-2">Сравнить INFL и SUGB</button>
        </section>
      </div>
    `;
  }

  function renderMobileSwitch() {
    const evaluation = currentEvaluation();
    const count = parseRoute().name === "guide"
      ? (guideReadyForResults() ? evaluation?.ranked_funds.length || 0 : 0)
      : state.selectedIds.length;
    return `
      <div class="mobile-pane-switch" role="group" aria-label="Переключение между диалогом и фондами">
        <button type="button" class="pane-tab ${state.mobilePane === "chat" ? "active" : ""}" aria-pressed="${state.mobilePane === "chat"}" data-pane="chat">
          Вопросы и диалог
        </button>
        <button type="button" class="pane-tab ${state.mobilePane === "funds" ? "active" : ""}" aria-pressed="${state.mobilePane === "funds"}" data-pane="funds">
          Фонды и сравнение (${count})
        </button>
      </div>
    `;
  }

  function renderDialogueBox() {
    const msgs = state.messages.map((m) => `
      <div class="chat-msg ${m.role}">${m.role === "user" ? esc(m.text) : renderMdText(m.text)}</div>
    `).join("");

    const resumeBtn = state.chatSession.paused
      ? `<div class="notice notice-warn">Сравнение приостановлено после вопроса о гарантии. <button type="button" class="btn btn-sm btn-primary" id="btn-resume-chat" style="margin-top:6px;">Продолжить учебное сравнение</button></div>`
      : "";

    const chatErrHtml = state.chatError
      ? `<div class="notice notice-err" role="alert">${esc(state.chatError)} <button type="button" class="btn btn-sm" id="btn-retry-chat" style="margin-top:6px;">Повторить отправку</button></div>`
      : "";

    return `
      <div class="chat-box">
        <h3 style="margin:0 0 8px;">Диалог с помощником</h3>
        ${resumeBtn}
        <div class="chat-log" id="chat-log" aria-live="polite">${msgs}</div>
        ${chatErrHtml}
        <form class="chat-form" id="chat-form">
          <label for="chat-input" class="sr-only">Вопрос или команда</label>
          <input id="chat-input" class="input" type="text" maxlength="500" value="${esc(state.chatDraft)}" placeholder="Например: «Мне важнее расходы» или «Что такое просадка?»">
          <button type="submit" class="btn btn-primary">Спросить</button>
        </form>
        <div class="quick-prompts">
          <button type="button" class="chip-btn" data-quick-chat="Мне важнее расходы">Мне важнее расходы</button>
          <button type="button" class="chip-btn" data-quick-chat="Что такое просадка?">Что такое просадка?</button>
          <button type="button" class="chip-btn" data-quick-chat="А есть гарантия?">А есть гарантия?</button>
          <button type="button" class="chip-btn" data-quick-chat="Что означают звёзды?">Что означают звёзды?</button>
        </div>
        <p class="fund-meta" style="margin-top:8px;">
          Автономный режим: ответы и расчёты работают локально без сети.${state.modelFailed ? " (Облачная модель не ответила — использован локальный обработчик.)" : ""}
        </p>
      </div>
    `;
  }

  function stepChipsHtml() {
    const g = state.guide;
    const items = [
      { s: 1, label: g.goal_kind ? `1. Цель: ${BOOT.goal_kinds[g.goal_kind]}` : "1. Цель" },
      { s: 2, label: g.amount_unknown ? "2. Взнос: пока не знаю" : `2. Взнос: ${formatMoney(g.amount)}` },
      { s: 3, label: g.target_skipped ? "3. Цель ₽: пропущено" : `3. Цель ₽: ${formatMoney(g.target)}` },
      { s: 4, label: g.months_unknown ? "4. Срок: пока не знаю" : `4. Срок: ${g.months} мес.` },
      { s: 5, label: g.liquidity ? `5. Доступ: ${g.liquidity === "anytime" ? "в любой момент" : g.liquidity === "unknown" ? "не знаю" : "по сроку"}` : "5. Ранний доступ" },
      { s: 6, label: g.risk_tolerance ? `6. Снижение: ${BOOT.risk_options[g.risk_tolerance].split(" ")[0]}…` : "6. Риск" },
      { s: 7, label: `7. Приоритет: ${state.criterion === "fee" ? "расходы" : "просадка"}` },
    ];
    return `
      <div class="answer-chips" aria-label="Ответы подбора">
        ${items.map((it) => `
          <button type="button" class="chip-btn ${g.step === it.s ? "current" : ""}" data-jump-step="${it.s}">
            ${esc(it.label)}
          </button>
        `).join("")}
      </div>
    `;
  }

  function renderGuideStepBody(ev) {
    const g = state.guide;
    const errs = (ev && ev.rate && ev.rate.errors) || {};
    const stepErrHtml = state.stepError ? `<div class="field-error" role="alert" id="step-error">${esc(state.stepError)}</div>` : "";

    if (g.step === 1) {
      return `
        <h2>1. Какая у вас главная задача?</h2>
        <p class="fund-meta">Обязательный шаг: помогает понять, важнее ли быстрый доступ к деньгам или рост на долгом сроке.</p>
        ${stepErrHtml}
        <div class="choice-list">
          ${Object.entries(BOOT.goal_kinds).map(([k, label]) => `
            <button type="button" class="choice-btn ${g.goal_kind === k ? "selected" : ""}" data-set-goal="${esc(k)}">
              <span>${esc(label)}</span>
              <span>${g.goal_kind === k ? "Выбрано ✓" : "Выбрать →"}</span>
            </button>
          `).join("")}
        </div>
      `;
    }
    if (g.step === 2) {
      return `
        <h2>2. Какую сумму готовы вложить?</h2>
        <p class="fund-meta">Обязательный шаг (или выберите «Пока не знаю»): нужен для проверки известного порога входа и расчёта цели.</p>
        ${stepErrHtml}
        <div class="field-group">
          <label for="guide-amount">Первоначальный взнос, ₽</label>
          <input id="guide-amount" class="input ${errs.amount ? "input-error" : ""}" type="number" step="any" value="${esc(g.amount)}" ${g.amount_unknown ? "disabled" : ""}>
          <div id="err-amount">${errs.amount ? `<div class="field-error" role="alert">${esc(errs.amount)}</div>` : ""}</div>
        </div>
        <div class="quick-prompts">
          <button type="button" class="chip-btn" data-preset-amount="10000">10 000 ₽</button>
          <button type="button" class="chip-btn" data-preset-amount="100000">100 000 ₽</button>
          <button type="button" class="chip-btn" data-preset-amount="500000">500 000 ₽</button>
          <button type="button" class="chip-btn ${g.amount_unknown ? "current" : ""}" id="btn-amount-unknown">Пока не знаю</button>
        </div>
      `;
    }
    if (g.step === 3) {
      return `
        <h2>3. Какую сумму хотите получить в итоге? <small style="font-weight:400;color:var(--muted);">(необязательно)</small></h2>
        <p class="fund-meta">Если указать цель, калькулятор покажет требуемый темп роста в год. Шаг можно пропустить.</p>
        ${stepErrHtml}
        <div class="field-group">
          <label for="guide-target">Желаемая сумма, ₽</label>
          <input id="guide-target" class="input ${errs.target ? "input-error" : ""}" type="number" step="any" value="${esc(g.target)}" ${g.target_skipped ? "disabled" : ""}>
          <div id="err-target">${errs.target ? `<div class="field-error" role="alert">${esc(errs.target)}</div>` : ""}</div>
        </div>
        <div class="quick-prompts">
          <button type="button" class="chip-btn" data-preset-target="120000">120 000 ₽</button>
          <button type="button" class="chip-btn" data-preset-target="150000">150 000 ₽</button>
          <button type="button" class="chip-btn ${g.target_skipped ? "current" : ""}" id="btn-target-skip">Пропустить / пока не знаю</button>
        </div>
      `;
    }
    if (g.step === 4) {
      return `
        <h2>4. На какой срок вкладываете деньги?</h2>
        <p class="fund-meta">Обязательный шаг (целое число месяцев или «Пока не знаю»).</p>
        ${stepErrHtml}
        <div class="field-group">
          <label for="guide-months">Срок в месяцах</label>
          <input id="guide-months" class="input ${errs.months ? "input-error" : ""}" type="number" step="1" value="${esc(g.months)}" ${g.months_unknown ? "disabled" : ""}>
          <div id="err-months">${errs.months ? `<div class="field-error" role="alert">${esc(errs.months)}</div>` : ""}</div>
        </div>
        <div class="quick-prompts">
          <button type="button" class="chip-btn" data-preset-months="6">6 мес.</button>
          <button type="button" class="chip-btn" data-preset-months="12">12 мес. (1 год)</button>
          <button type="button" class="chip-btn" data-preset-months="36">36 мес. (3 года)</button>
          <button type="button" class="chip-btn" data-preset-months="60">60 мес. (5 лет)</button>
          <button type="button" class="chip-btn ${g.months_unknown ? "current" : ""}" id="btn-months-unknown">Пока не знаю</button>
        </div>
      `;
    }
    if (g.step === 5) {
      return `
        <h2>5. Понадобится ли забрать деньги раньше срока?</h2>
        <p class="fund-meta">Обязательный шаг: если деньги нужны в любой момент, сильные просадки нежелательны.</p>
        ${stepErrHtml}
        <div class="choice-list">
          ${Object.entries(BOOT.liquidity_options).map(([k, label]) => `
            <button type="button" class="choice-btn ${g.liquidity === k ? "selected" : ""}" data-set-liquidity="${esc(k)}">
              <span>${esc(label)}</span>
              <span>${g.liquidity === k ? "Выбрано ✓" : "Выбрать →"}</span>
            </button>
          `).join("")}
        </div>
      `;
    }
    if (g.step === 6) {
      return `
        <h2>6. Как вы отнесётесь к временному снижению стоимости?</h2>
        <p class="fund-meta">Обязательный шаг. Вариант «Пока не знаю» сохраняет базовый консервативный ориентир и не повышает риск.</p>
        ${stepErrHtml}
        <div class="choice-list">
          ${Object.entries(BOOT.risk_options).map(([k, label]) => `
            <button type="button" class="choice-btn ${g.risk_tolerance === k ? "selected" : ""}" data-set-risk="${esc(k)}">
              <span>${esc(label)}</span>
              <span>${g.risk_tolerance === k ? "Выбрано ✓" : "Выбрать →"}</span>
            </button>
          `).join("")}
        </div>
      `;
    }
    return `
      <h2>7. Что для вас важнее и способ покупки <small style="font-weight:400;color:var(--muted);">(можно пропустить)</small></h2>
      <p class="fund-meta">Выберите приоритет сортировки и при желании уточните тип фонда или группу.</p>
      <div class="priority-switch">
        <button type="button" class="priority-btn" data-set-criterion="drawdown" aria-pressed="${state.criterion === "drawdown"}">
          Меньше историческая просадка
          <small>Снижение от пика за 36 мес.</small>
        </button>
        <button type="button" class="priority-btn" data-set-criterion="fee" aria-pressed="${state.criterion === "fee"}">
          Ниже расходы
          <small>Фактические расходы за год</small>
        </button>
      </div>
      <div class="grid-2">
        <div class="field-group">
          <label for="guide-kind">Способ покупки</label>
          <select id="guide-kind" class="select">
            <option value="all" ${g.kind_filter === "all" ? "selected" : ""}>Все (БПИФ и ОПИФ)</option>
            <option value="БПИФ" ${g.kind_filter === "БПИФ" ? "selected" : ""}>Биржевые БПИФ</option>
            <option value="ОПИФ" ${g.kind_filter === "ОПИФ" ? "selected" : ""}>Открытые ОПИФ</option>
          </select>
        </div>
        <div class="field-group">
          <label for="guide-group-override">Группа фондов</label>
          <select id="guide-group-override" class="select">
            <option value="" ${!g.group_override ? "selected" : ""}>Подбирать по моим ответам</option>
            ${Object.entries(BOOT.groups).map(([k, label]) => `
              <option value="${esc(k)}" ${g.group_override === k ? "selected" : ""}>${esc(label)}</option>
            `).join("")}
          </select>
        </div>
      </div>
    `;
  }

  function renderRateBanner(rate) {
    if (!rate) return "";
    if (rate.status === "ok" || rate.status === "overflow") {
      return `<div class="notice notice-info"><strong>Требуемый темп: ${esc(rate.cagr_display)} в год</strong><br>${esc(rate.explanation)}<br><small>${esc(rate.disclaimer)}</small></div>`;
    }
    return `<div class="notice ${rate.status === "invalid" ? "notice-err" : "notice-info"}">${esc(rate.explanation)}<br><small>${esc(rate.disclaimer)}</small></div>`;
  }

  function renderGuidePendingPanel(ev) {
    const rateHtml = ev && ev.rate ? renderRateBanner(ev.rate) : "";
    const errBanner = state.evalError
      ? `<div class="notice notice-err" role="alert">${esc(state.evalError)} <button type="button" class="btn btn-sm" id="btn-retry-eval" style="margin-top:6px;">Повторить расчёт</button></div>`
      : "";

    return `
      <section class="panel">
        <h2>Что предстоит в подборе</h2>
        ${errBanner}
        <p>
          Ответьте на 5 обязательных вопросов (цель, взнос, срок, ранний доступ, отношение к снижению) — после этого здесь появятся до трёх объяснённых вариантов из локального снимка (${BOOT.fund_count} фондов на ${esc(BOOT.snapshot_date)}) или честная причина, почему совпадений нет.
        </p>
        <ul>
          <li>Любой ответ можно изменить через плашки вверху или кнопку «← Предыдущий вопрос».</li>
          <li>Если сомневаетесь — выбирайте «Пока не знаю»: это не повышает риск автоматически.</li>
          <li>Сумма, цель и история диалога хранятся только в вашей сессии и не попадают в URL.</li>
        </ul>
        ${rateHtml ? `<h3>Предварительный расчёт цели (до подбора фондов)</h3>${rateHtml}` : ""}
        <div class="notice" style="margin-top:12px;">
          <strong>Хотите сразу посмотреть учебный пример?</strong><br>
          До завершения подбора можно открыть демонстрационное сравнение пары INFL и SUGB отдельно от вашей цели.
          <div style="margin-top:8px;">
            <button type="button" class="btn btn-sm" id="btn-demo-from-guide">Открыть пример сравнения INFL и SUGB</button>
          </div>
        </div>
      </section>
    `;
  }

  function renderEvaluationPanel(ev) {
    const errBanner = state.evalError
      ? `<div class="notice notice-err" role="alert">${esc(state.evalError)} <button type="button" class="btn btn-sm" id="btn-retry-eval" style="margin-top:6px;">Повторить расчёт</button></div>`
      : "";

    if (!guideReadyForResults() && (!ev || ev.status !== "invalid")) {
      return renderGuidePendingPanel(ev);
    }

    if (!ev) return `<div class="panel" role="status">${errBanner || "<p>Выполняется расчёт…</p>"}</div>`;
    const rateHtml = renderRateBanner(ev.rate);

    if (ev.status === "invalid") {
      return `<section class="panel"><h2>Расчёт цели и фонды</h2>${errBanner}${rateHtml}</section>`;
    }

    if (ev.status !== "matched") {
      const isBudgetCase = ev.status === "unconfirmed_budget";
      const adjHtml = ev.adjustments.map((adj, idx) => `
        <div class="tradeoff-item">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
            <div>
              <strong>${esc(adj.label)}</strong>
              <div class="fund-meta" style="margin:2px 0 0;">Новый требуемый темп: <strong>${esc(adj.preview_rate_text)}</strong> · ${esc(adj.reason)}</div>
            </div>
            <button type="button" class="btn btn-primary btn-sm" data-apply-adj="${idx}" aria-label="Применить: ${esc(adj.label)}">Применить</button>
          </div>
        </div>
      `).join("");

      const fundMinDetails = isBudgetCase && ev.educational_funds
        ? ev.educational_funds.map((f) => {
            const note = ev.fund_min_notes && ev.fund_min_notes[f.id] ? ev.fund_min_notes[f.id].text : "";
            return `<li><strong>${esc(f.label)}</strong>: ${esc(note)}</li>`;
          }).join("")
        : "";

      return `
        <section class="panel">
          <h2>Результат расчёта цели</h2>
          ${errBanner}
          ${rateHtml}
          <div class="notice notice-warn" role="status">
            <strong>${isBudgetCase ? "Доступность для вашего взноса не подтверждена" : "Подтверждённых совпадений в снимке нет"}</strong><br>
            ${esc(ev.blocking_reason)}
          </div>
          ${fundMinDetails ? `<div class="notice"><strong>Пороги входа по фондам группы «${esc(ev.educational_group_name)}»:</strong><ul style="margin:6px 0 0;padding-left:18px;">${fundMinDetails}</ul></div>` : ""}
          ${adjHtml ? `<h3>Что можно изменить (остальные ответы сохранятся):</h3>${adjHtml}` : ""}
          <div class="notice">
            <strong>Чего нельзя подтвердить по локальному снимку:</strong>
            <ul style="margin:6px 0 0;padding-left:18px;">
              ${ev.missing_data_notes.map((n) => `<li>${esc(n)}</li>`).join("")}
            </ul>
          </div>
          ${ev.educational_funds && ev.educational_funds.length ? `
            <div style="margin-top:14px;display:flex;flex-wrap:wrap;gap:8px;">
              <button type="button" class="btn btn-primary" id="btn-open-edu-compare">
                Открыть учебное сравнение (${esc(ev.educational_group_name)}) отдельно от ${isBudgetCase ? "бюджета" : "цели"}
              </button>
              <a href="/workspace/funds" class="btn" data-nav="/workspace/funds">Открыть каталог</a>
            </div>
          ` : `
            <div style="margin-top:14px;">
              <a href="/workspace/funds" class="btn" data-nav="/workspace/funds">Перейти в каталог фондов</a>
            </div>
          `}
        </section>
      `;
    }

    const cards = ev.ranked_funds.map((f) => renderFundCardHtml(f, {
      activeCriterion: ev.criterion,
      showCompareBtn: true,
      contextOrigin: "guide",
      minStatusNote: ev.fund_min_notes && ev.fund_min_notes[f.id] ? ev.fund_min_notes[f.id].text : "",
    })).join("");

    const tradeoffs = ev.tradeoffs.map((t) => `
      <div class="tradeoff-item">
        <h4>${esc(t.label)}</h4>
        <div class="tradeoff-row"><strong>Что получаю:</strong> ${esc(t.gain)}</div>
        <div class="tradeoff-row"><strong>Чем жертвую:</strong> ${esc(t.sacrifice)}</div>
        <div class="tradeoff-row fund-meta">${esc(t.min_note)}</div>
      </div>
    `).join("");

    return `
      <section class="panel">
        ${errBanner}
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
          <h2 style="margin:0;">Варианты для изучения: ${esc(ev.recommended_group_name)}</h2>
          <button type="button" class="btn btn-primary btn-sm" id="btn-compare-matched">Перейти к сравнению (${ev.ranked_funds.length})</button>
        </div>
        ${rateHtml}
        <div class="priority-switch" role="group" aria-label="Что для вас важнее?">
          <button type="button" class="priority-btn" data-set-criterion="drawdown" aria-pressed="${state.criterion === "drawdown"}">
            Меньше историческая просадка
            <small>Сортировка по 36 мес. на ${esc(ev.drawdown_date || "общую дату")}</small>
          </button>
          <button type="button" class="priority-btn" data-set-criterion="fee" aria-pressed="${state.criterion === "fee"}">
            Ниже расходы
            <small>Фактические расходы за год</small>
          </button>
        </div>
        <div class="notice">
          <strong>Почему показаны эти варианты:</strong>
          <ul style="margin:6px 0 0;padding-left:18px;">
            ${ev.rule_trace.map((r) => `<li>${esc(r)}</li>`).join("")}
          </ul>
        </div>
        ${cards}
        <p class="fund-meta">Показано до ${ev.ranked_funds.length} вариантов · сопоставимых в группе ${ev.comparable_count} из ${ev.considered_count}.</p>
        <h3>Что получаю / чем жертвую</h3>
        ${tradeoffs}
        <button type="button" class="btn btn-sm" id="btn-toggle-simple" aria-expanded="${state.simpleOpen}">
          ${state.simpleOpen ? "Скрыть «Объясни по-простому»" : "Объясни по-простому"}
        </button>
        ${state.simpleOpen ? `<div class="notice notice-info" id="simple-explanation">${esc(ev.simple_example).replace(/\n/g, "<br>")}</div>` : ""}
        <div class="notice" style="margin-top:12px;">
          <strong>Ограничения данных снимка:</strong>
          <ul style="margin:6px 0 0;padding-left:18px;">
            ${ev.missing_data_notes.map((n) => `<li>${esc(n)}</li>`).join("")}
          </ul>
        </div>
      </section>
    `;
  }

  function renderGuideFinishButton(ev) {
    if (!guideReadyForResults()) {
      return `<button type="button" class="btn btn-primary" id="btn-finish-guide">Показать подбор по ответам →</button>`;
    }
    if (!ev) {
      return `<button type="button" class="btn btn-primary" id="btn-refresh-guide">Показать результаты →</button>`;
    }
    if (ev && ev.status === "matched" && ev.ranked_funds && ev.ranked_funds.length >= 2) {
      return `<button type="button" class="btn btn-primary" id="btn-finish-guide">Открыть подробное сравнение (${ev.ranked_funds.length}) →</button>`;
    }
    if (ev && ev.educational_funds && ev.educational_funds.length >= 2) {
      return `<button type="button" class="btn btn-primary" id="btn-open-edu-compare">Открыть учебное сравнение →</button>`;
    }
    return `<a href="/workspace/funds" class="btn btn-primary" data-nav="/workspace/funds">Перейти в каталог →</a>`;
  }

  function renderGuide(ev) {
    const g = state.guide;
    const pct = Math.round((g.step / 7) * 100);
    const isOptional = g.step === 3 || g.step === 7;
    return `
      ${renderMobileSwitch()}
      <div class="workspace">
        <div class="panel ${state.mobilePane === "funds" ? "pane-hidden-mobile" : ""}">
          <div class="progress-wrap">
            <div class="progress-head">
              <strong>Подбор по цели · Шаг ${g.step} из 7</strong>
              <span>${pct}%</span>
            </div>
            <div class="progress-track" role="progressbar" aria-valuenow="${g.step}" aria-valuemin="1" aria-valuemax="7">
              <div class="progress-fill" style="width:${pct}%"></div>
            </div>
          </div>
          ${stepChipsHtml()}
          <div id="guide-question" tabindex="-1">${renderGuideStepBody(ev)}</div>
          <div class="step-nav">
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn" id="btn-prev-step" ${g.step <= 1 ? "disabled" : ""}>← Предыдущий вопрос</button>
              <a href="/" class="btn" data-nav="/">Выйти из подбора</a>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              ${isOptional ? `<button type="button" class="btn" id="btn-skip-step">Пропустить</button>` : ""}
              ${g.step < 7
                ? `<button type="button" class="btn btn-primary" id="btn-next-step">Дальше →</button>`
                : renderGuideFinishButton(ev)}
            </div>
          </div>
          ${renderDialogueBox()}
        </div>
        <div id="guide-results" class="${state.mobilePane === "chat" ? "pane-hidden-mobile" : ""}" tabindex="-1">
          ${renderEvaluationPanel(ev)}
        </div>
      </div>
    `;
  }

  function filteredCatalogFunds() {
    const { q, group, kind, sort } = state.catalog;
    const needle = q.trim().toLowerCase();
    let list = FUNDS.filter((f) => {
      if (group !== "all" && f.group !== group) return false;
      if (kind !== "all" && f.kind !== kind) return false;
      if (needle) {
        const hay = `${f.name} ${f.ticker} ${f.manager} ${f.group_name}`.toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      return true;
    });

    list = [...list].sort((a, b) => {
      if (sort === "fee") {
        const av = a.fee ?? 9999;
        const bv = b.fee ?? 9999;
        return av - bv || a.name.localeCompare(b.name, "ru");
      }
      if (sort === "drawdown") {
        const av = (a.drawdown !== null && a.drawdown_months === 36) ? a.drawdown : 9999;
        const bv = (b.drawdown !== null && b.drawdown_months === 36) ? b.drawdown : 9999;
        return av - bv || a.name.localeCompare(b.name, "ru");
      }
      if (sort === "return") {
        const av = a.annual_return ?? -9999;
        const bv = b.annual_return ?? -9999;
        return bv - av || a.name.localeCompare(b.name, "ru");
      }
      return a.name.localeCompare(b.name, "ru");
    });
    return list;
  }

  function renderCatalog() {
    const list = filteredCatalogFunds();
    const { q, group, kind, sort } = state.catalog;
    const sortLabels = {
      name: "По названию (А–Я)",
      fee: "Ниже фактические расходы",
      drawdown: "Меньше просадка за 36 мес.",
      return: "Выше доходность за 12 мес. (справочно)",
    };

    const activeTags = [];
    if (q) activeTags.push(`Запрос: «${q}»`);
    if (group !== "all") activeTags.push(`Группа: ${BOOT.groups[group]}`);
    if (kind !== "all") activeTags.push(`Тип: ${kind}`);
    activeTags.push(`Порядок: ${sortLabels[sort] || sortLabels.name}`);

    let bodyHtml = "";
    if (list.length === 0) {
      bodyHtml = `
        <div class="notice notice-warn" role="status">
          <strong>По текущим параметрам фонды в снимке не найдены.</strong><br>
          ${group !== "all" && q
            ? `Запрос «${esc(q)}» не дал совпадений внутри группы «${esc(BOOT.groups[group])}».`
            : "Попробуйте снять ограничивающий фильтр или изменить поисковый запрос."}
          <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;">
            ${q && (group !== "all" || kind !== "all") ? `
              <button type="button" class="btn btn-primary btn-sm" id="btn-search-all-groups">
                Искать «${esc(q)}» во всех группах
              </button>
            ` : ""}
            <button type="button" class="btn btn-sm" id="btn-reset-catalog">Сбросить все фильтры</button>
          </div>
        </div>
      `;
    } else {
      bodyHtml = list.map((f) => renderFundCardHtml(f, {
        activeCriterion: sort === "fee" || sort === "drawdown" ? sort : "",
        showCompareBtn: true,
        contextOrigin: "catalog",
      })).join("");
    }

    const trayHtml = state.selectedIds.length ? `
      <div class="sticky-tray" role="region" aria-label="Выбранные фонды для сравнения">
        <div>
          <strong>Выбрано для сравнения: ${state.selectedIds.length} из 5</strong>
          <div style="font-size:0.85rem;opacity:0.9;">
            ${state.selectedIds.map((id) => esc(BY_ID[id]?.label || id)).join(", ")}
            ${state.selectedIds.length < 2 ? " — выберите ещё хотя бы 1 фонд" : ""}
          </div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button type="button" class="btn btn-sm" id="btn-clear-compare">Очистить</button>
          <button type="button" class="btn btn-hero-light btn-sm" id="btn-open-compare" ${state.selectedIds.length < 2 ? "disabled" : ""}>
            Сравнить (${state.selectedIds.length})
          </button>
        </div>
      </div>
    ` : "";

    return `
      <section class="panel" style="margin-bottom:16px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:12px;">
          <div>
            <h1 style="margin:0;font-size:1.65rem;">Каталог фондов (снимок ${FUNDS.length} из ${BOOT.group_count} групп на ${esc(BOOT.snapshot_date)})</h1>
            <p class="fund-meta" style="margin:4px 0 0;">Ищите по тикеру, названию или УК, либо запустите пошаговый подбор.</p>
          </div>
          <a href="/workspace/guide" class="btn btn-primary" data-nav="/workspace/guide">Подобрать по моей цели</a>
        </div>

        <div class="catalog-toolbar">
          <div>
            <label for="cat-search" class="sr-only">Поиск фонда</label>
            <input id="cat-search" class="input" type="search" value="${esc(q)}" placeholder="Название, тикер (INFL, SUGB) или УК">
          </div>
          <div>
            <label for="cat-group" class="sr-only">Группа</label>
            <select id="cat-group" class="select">
              <option value="all" ${group === "all" ? "selected" : ""}>Все группы (${FUNDS.length})</option>
              ${Object.entries(BOOT.groups).map(([k, label]) => `
                <option value="${esc(k)}" ${group === k ? "selected" : ""}>${esc(label)}</option>
              `).join("")}
            </select>
          </div>
          <div>
            <label for="cat-kind" class="sr-only">Тип фонда</label>
            <select id="cat-kind" class="select">
              <option value="all" ${kind === "all" ? "selected" : ""}>Все типы</option>
              <option value="БПИФ" ${kind === "БПИФ" ? "selected" : ""}>БПИФ</option>
              <option value="ОПИФ" ${kind === "ОПИФ" ? "selected" : ""}>ОПИФ</option>
            </select>
          </div>
          <div>
            <label for="cat-sort" class="sr-only">Сортировка</label>
            <select id="cat-sort" class="select">
              <option value="name" ${sort === "name" ? "selected" : ""}>По названию</option>
              <option value="fee" ${sort === "fee" ? "selected" : ""}>Ниже расходы</option>
              <option value="drawdown" ${sort === "drawdown" ? "selected" : ""}>Меньше просадка (36 мес.)</option>
              <option value="return" ${sort === "return" ? "selected" : ""}>Доходность за 12 мес.</option>
            </select>
          </div>
        </div>

        <div class="quick-prompts" style="margin-bottom:10px;">
          <span class="fund-meta" style="align-self:center;margin:0 4px 0 0;">Быстрый пример:</span>
          <button type="button" class="chip-btn" data-cat-preset="INFL">INFL</button>
          <button type="button" class="chip-btn" data-cat-preset="SUGB">SUGB</button>
          <button type="button" class="chip-btn" data-cat-preset="Сберегательный">Сберегательный</button>
          <button type="button" class="chip-btn" data-cat-preset="Ингосстрах">УК Ингосстрах</button>
        </div>

        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <strong>Найдено: ${list.length} из ${FUNDS.length} фондов снимка</strong>
          <span class="fund-meta" style="margin:0;">${activeTags.map(esc).join(" · ")}</span>
        </div>
      </section>

      ${bodyHtml}
      ${trayHtml}
    `;
  }

  function renderCardDetail(fundId) {
    const fund = BY_ID[fundId];
    if (!fund) {
      return `
        <section class="panel">
          <h1>Фонд не найден в локальном снимке</h1>
          <p>В снимке ${FUNDS.length} фондов нет записи с ID «${esc(fundId)}».</p>
          <a href="/workspace/funds" class="btn btn-primary" data-nav="/workspace/funds">Весь каталог</a>
        </section>
      `;
    }

    const backUrl = state.returnContext.url || `/workspace/funds${catalogQueryString()}`;
    const inCompare = state.selectedIds.includes(fund.id);
    const minText = fund.min_amount_verified && fund.min_amount
      ? `От ${fund.min_amount} ₽ (проверено ${fund.min_amount_date})`
      : fund.min_amount
        ? `Ориентир ~${fund.min_amount} ₽ (${fund.min_amount_basis}). Не подтверждено прямой проверкой карточки.`
        : "Нет данных в локальном снимке — проверьте на странице фонда на ФинМаяке.";

    return `
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px;" aria-label="Навигация карточки">
        <button type="button" class="btn btn-primary" id="btn-back-results" data-back-url="${esc(backUrl)}" data-fund-id="${esc(fund.id)}">
          ← Назад к результатам
        </button>
        <button type="button" class="btn" id="btn-go-compare-from-card" data-fund-id="${esc(fund.id)}">
          К сравнению (${state.selectedIds.length || 1})
        </button>
        <a href="/workspace/funds" class="btn" id="btn-all-catalog">Весь каталог</a>
        <a href="${esc(fund.source)}" class="btn" target="_blank" rel="noopener noreferrer">Открыть оригинал на ФинМаяке ↗</a>
      </div>

      <article class="panel">
        <div class="fund-card-head">
          <div>
            <h1 style="margin:0 0 6px;font-size:1.6rem;">${esc(fund.name)}</h1>
            <p class="fund-meta">
              ID ${esc(fund.id)} · ${fund.ticker ? `Тикер: <strong>${esc(fund.ticker)}</strong> · ` : ""}${esc(fund.kind)} ·
              Группа: <a href="${esc(fund.group_source)}" target="_blank" rel="noopener noreferrer">${esc(fund.group_name)} ↗</a> ·
              УК: ${esc(fund.manager)}
            </p>
          </div>
          <button
            type="button"
            class="btn ${inCompare ? "btn-active" : "btn-primary"}"
            data-action="toggle-compare"
            data-fund-id="${esc(fund.id)}"
          >
            ${inCompare ? "В сравнении ✓" : "Добавить к сравнению"}
          </button>
        </div>

        <div class="table-scroll">
          <table class="cmp-table">
            <thead>
              <tr>
                <th>Показатель</th>
                <th>Значение</th>
                <th>Период и дата показателя</th>
                <th>Источник и дата сверки снимка</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><strong>Фактические расходы</strong><br><small>Уже учтены в стоимости пая</small></td>
                <td><strong>${esc(fund.fee_text)}</strong></td>
                <td>За год · карточка от ${esc(fund.card_date)}</td>
                <td><a href="${esc(fund.source)}" target="_blank" rel="noopener noreferrer">Карточка ${esc(fund.id)} ↗</a> · снимок ${esc(fund.checked_on)}</td>
              </tr>
              <tr>
                <td><strong>Максимальная просадка</strong><br><small>Историческое падение от пика</small></td>
                <td><strong>${esc(fund.drawdown_text)}</strong></td>
                <td>${fund.drawdown_months ? `${fund.drawdown_months} мес. до ${esc(fund.drawdown_date)}` : "Период не опубликован"}</td>
                <td><a href="${esc(fund.source)}" target="_blank" rel="noopener noreferrer">Карточка ${esc(fund.id)} ↗</a> · снимок ${esc(fund.checked_on)}</td>
              </tr>
              <tr>
                <td><strong>Доходность за 12 мес.</strong><br><small>Справочно, не прогноз</small></td>
                <td><strong>${esc(fund.annual_return_text)}</strong></td>
                <td>12 мес. на ${esc(fund.return_date)}</td>
                <td><a href="${esc(fund.source)}" target="_blank" rel="noopener noreferrer">Карточка ${esc(fund.id)} ↗</a> · снимок ${esc(fund.checked_on)}</td>
              </tr>
              <tr>
                <td><strong>Рейтинг ФинМаяка</strong><br><small>Сопоставим только внутри группы</small></td>
                <td><strong>${esc(fund.rating_text)}</strong></td>
                <td>${fund.rating_date ? `На ${esc(fund.rating_date)}` : "—"}</td>
                <td><a href="https://finmayak.com/workspace/methodology" target="_blank" rel="noopener noreferrer">Методология ↗</a></td>
              </tr>
              <tr>
                <td><strong>Минимальная сумма входа</strong><br><small>Полный заказ и комиссии зависят от сделки</small></td>
                <td colspan="2">${esc(minText)}</td>
                <td>Статус: ${fund.min_amount_verified ? "Подтверждено" : "Требует проверки"}</td>
              </tr>
            </tbody>
          </table>
        </div>

        ${fund.pending_verification ? `
          <div class="notice notice-warn" style="margin-top:14px;">
            <strong>Поля, требующие повторной сверки при доступности сайта:</strong> ${esc(fund.pending_verification)}
          </div>
        ` : ""}
      </article>
    `;
  }

  function renderAccessibleSvgChart(cmp) {
    const ordered = cmp.ordered || [];
    if (!ordered.length) return "";
    const hasDrawdown = ordered.some((f) => f.drawdown !== null);
    const hasFee = ordered.some((f) => f.fee !== null);
    if (!hasDrawdown && !hasFee) return "";

    const patterns = [
      { id: "pat-0", fill: "#08796c", symbol: "●" },
      { id: "pat-1", fill: "#1d4ed8", symbol: "▲" },
      { id: "pat-2", fill: "#9333ea", symbol: "■" },
      { id: "pat-3", fill: "#b45309", symbol: "◆" },
      { id: "pat-4", fill: "#475569", symbol: "★" },
    ];

    const ddValues = ordered.map((f) => (f.drawdown !== null ? f.drawdown : 0));
    const feeValues = ordered.map((f) => (f.fee !== null ? f.fee : 0));
    const maxVal = Math.max(5, ...ddValues, ...feeValues);

    const rowHeight = 28;
    const blockGap = 16;
    const metrics = [
      {
        title: `Просадка за 36 мес. (${cmp.drawdown_reference_date ? `на ${cmp.drawdown_reference_date}` : "сверяйте окна и даты"})`,
        items: ordered.map((f, i) => ({
          label: `${patterns[i % 5].symbol} ${f.label}`,
          val: f.drawdown,
          text: f.drawdown_text,
          pat: patterns[i % 5],
        })),
      },
      {
        title: `Фактические расходы за год (карточки ${ordered[0].card_date})`,
        items: ordered.map((f, i) => ({
          label: `${patterns[i % 5].symbol} ${f.label}`,
          val: f.fee,
          text: f.fee_text,
          pat: patterns[i % 5],
        })),
      },
    ];

    let y = 18;
    const svgParts = [];
    metrics.forEach((m) => {
      svgParts.push(`<text x="4" y="${y}" font-size="13" font-weight="700" fill="#173531">${esc(m.title)}</text>`);
      y += 14;
      m.items.forEach((it, idx) => {
        const barW = it.val === null ? 0 : Math.max(4, Math.round((it.val / maxVal) * 280));
        const patId = `stripe-${idx % 5}`;
        svgParts.push(`<text x="4" y="${y + 16}" font-size="12" fill="#173531">${esc(it.label)}</text>`);
        if (it.val !== null) {
          svgParts.push(`<rect x="132" y="${y + 4}" width="${barW}" height="16" rx="4" fill="url(#${patId})" stroke="${it.pat.fill}" stroke-width="1.5" />`);
        }
        svgParts.push(`<text x="${140 + barW}" y="${y + 16}" font-size="12" font-weight="700" fill="#173531">${esc(it.text)}</text>`);
        y += rowHeight;
      });
      y += blockGap;
    });

    const legend = ordered.map((f, i) => {
      const p = patterns[i % 5];
      return `<span class="legend-item"><span style="color:${p.fill}" aria-hidden="true">${p.symbol}</span> ${esc(f.label)}</span>`;
    }).join("");

    return `
      <div class="chart-card">
        <h3 style="margin:0 0 6px;">Сравнение известных значений на общей шкале</h3>
        <p class="fund-meta" style="margin:0 0 8px;">
          Исторические ряды дневных котировок отсутствуют в локальном снимке — показаны опубликованные показатели с единицами, периодами и датами. Значения подписаны символами и текстом без опоры только на цвет.
        </p>
        <div class="chart-legend">${legend}</div>
        <div style="overflow-x:auto;">
          <svg viewBox="0 0 540 ${y}" width="100%" style="max-width:560px;height:auto;display:block;" role="img" aria-label="Сравнение расходов и просадки выбранных фондов">
            <defs>
              <pattern id="stripe-0" width="8" height="8" patternUnits="userSpaceOnUse"><rect width="8" height="8" fill="#08796c"/></pattern>
              <pattern id="stripe-1" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="8" height="8" fill="#dbeafe"/><line x1="0" y1="0" x2="0" y2="8" stroke="#1d4ed8" stroke-width="4"/></pattern>
              <pattern id="stripe-2" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="#f3e8ff"/><circle cx="3" cy="3" r="1.8" fill="#9333ea"/></pattern>
              <pattern id="stripe-3" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)"><rect width="8" height="8" fill="#fef3c7"/><line x1="0" y1="0" x2="0" y2="8" stroke="#b45309" stroke-width="4"/></pattern>
              <pattern id="stripe-4" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="#475569"/></pattern>
            </defs>
            ${svgParts.join("")}
          </svg>
        </div>
      </div>
    `;
  }

  function renderCompare(cmp) {
    if (!state.selectedIds.length) {
      return `
        <section class="panel">
          <h1>Сравнение фондов</h1>
          <p>Выберите от 2 до 5 фондов в каталоге или пройдите подбор по цели. Также можно открыть готовое демо на паре INFL и SUGB.</p>
          <div style="display:flex;flex-wrap:wrap;gap:10px;">
            <a href="/workspace/guide" class="btn btn-primary" data-nav="/workspace/guide">Подобрать по моей цели</a>
            <a href="/workspace/funds" class="btn" data-nav="/workspace/funds">Открыть каталог</a>
            <button type="button" class="btn" id="btn-demo-from-compare">Демо: INFL и SUGB</button>
          </div>
        </section>
      `;
    }

    if (state.selectedIds.length === 1) {
      const only = BY_ID[state.selectedIds[0]];
      const peer = only ? FUNDS.find((f) => f.group === only.group && f.id !== only.id) : null;
      return `
        <section class="panel">
          <h1>Выбран один фонд для сравнения</h1>
          <p>Уже выбран: <strong>${esc(only ? only.name : state.selectedIds[0])}</strong>. Для сравнения нужен ещё хотя бы один фонд.</p>
          <div style="display:flex;flex-wrap:wrap;gap:10px;margin-bottom:14px;">
            ${peer ? `<button type="button" class="btn btn-primary" id="btn-add-peer" data-fund-id="${esc(peer.id)}">Добавить ${esc(peer.label)} из группы «${esc(only.group_name)}»</button>` : ""}
            <a href="/workspace/funds" class="btn" data-nav="/workspace/funds">Выбрать ещё в каталоге</a>
          </div>
          ${only ? renderFundCardHtml(only, { showCompareBtn: true, contextOrigin: "compare" }) : ""}
        </section>
      `;
    }

    const ordered = (cmp && cmp.ordered) || [];
    const warnings = (cmp && cmp.warnings) || [];
    const tradeoffs = (cmp && cmp.tradeoffs) || [];
    const cmpErrHtml = state.cmpError
      ? `<div class="notice notice-err" role="alert">${esc(state.cmpError)} <button type="button" class="btn btn-sm" id="btn-retry-compare" style="margin-top:6px;">Повторить сравнение</button></div>`
      : "";
    if (!cmp) {
      return `<section class="panel"><h1>Сравнение фондов (${state.selectedIds.length})</h1>
        ${cmpErrHtml || '<p role="status">Загружаем сравнение…</p>'}
        <a href="/workspace/funds" class="btn btn-sm" data-nav="/workspace/funds">Изменить набор в каталоге</a></section>`;
    }

    const rightPanel = `
      <section class="panel">
        ${cmpErrHtml}
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
          <h1 style="margin:0;font-size:1.5rem;">Сравнение выбранных фондов (${ordered.length})</h1>
          <a href="/workspace/funds" class="btn btn-sm" data-nav="/workspace/funds">Изменить набор в каталоге</a>
        </div>

        <p style="margin:10px 0 4px;"><strong>Что для вас важнее?</strong></p>
        <div class="priority-switch" role="group" aria-label="Что для вас важнее?">
          <button type="button" class="priority-btn" data-compare-criterion="drawdown" aria-pressed="${state.criterion === "drawdown"}">
            Меньше историческая просадка
            <small>Снижение от пика за 36 мес. на общую дату</small>
          </button>
          <button type="button" class="priority-btn" data-compare-criterion="fee" aria-pressed="${state.criterion === "fee"}">
            Ниже расходы
            <small>Фактические расходы за год</small>
          </button>
        </div>

        <div class="notice notice-info" role="status">
          <strong>${esc(cmp ? cmp.headline : "")}</strong>
        </div>

        ${warnings.map((w) => `<div class="notice notice-warn">${esc(w)}</div>`).join("")}

        <div style="margin:10px 0;">
          <button type="button" class="btn btn-sm" id="btn-toggle-simple" aria-expanded="${state.simpleOpen}">
            ${state.simpleOpen ? "Скрыть «Объясни по-простому»" : "Объясни по-простому"}
          </button>
          ${state.simpleOpen ? `<div class="notice notice-info" id="simple-explanation">${esc(cmp ? cmp.simple_example : "").replace(/\n/g, "<br>")}</div>` : ""}
        </div>

        <h3>Что получаю / чем жертвую</h3>
        ${tradeoffs.map((t) => `
          <div class="tradeoff-item">
            <h4>${esc(t.label)} <small style="font-weight:400;color:var(--muted);">(${esc(t.name)})</small></h4>
            <div class="tradeoff-row"><strong>Что получаю:</strong> ${esc(t.gain)}</div>
            <div class="tradeoff-row"><strong>Чем жертвую:</strong> ${esc(t.sacrifice)}</div>
            <div class="tradeoff-row fund-meta">${esc(t.min_note)}</div>
          </div>
        `).join("")}

        ${cmp ? renderAccessibleSvgChart(cmp) : ""}

        <div class="table-scroll">
          <table class="cmp-table">
            <thead>
              <tr>
                <th>Фонд</th>
                <th>Фактические расходы<small>За год · дата карточки</small></th>
                <th>Просадка<small>За 36 мес. · дата окна</small></th>
                <th>Доходность<small>За 12 мес. · справочно</small></th>
                <th>Рейтинг и действия</th>
              </tr>
            </thead>
            <tbody>
              ${ordered.map((f) => `
                <tr id="fund-row-${esc(f.id)}">
                  <td>
                    <strong>${esc(f.label)}</strong><br>
                    <small>${esc(f.name)}<br>${esc(f.kind)} · ${esc(f.group_name)}</small>
                  </td>
                  <td><strong>${esc(f.fee_text)}</strong><br><small>${esc(f.card_date)}</small></td>
                  <td><strong>${esc(f.drawdown_text)}</strong><br><small>${f.drawdown_date ? `${f.drawdown_months} мес., ${esc(f.drawdown_date)}` : "Нет данных"}</small></td>
                  <td><strong>${esc(f.annual_return_text)}</strong><br><small>${esc(f.return_date)}</small></td>
                  <td>
                    <small>${esc(f.rating_text)}</small><br>
                    <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;">
                      <a href="/workspace/funds/${esc(f.id)}" class="btn btn-sm" id="open-card-${esc(f.id)}" data-open-card="${esc(f.id)}" data-origin="compare">Карточка</a>
                      <a href="${esc(f.source)}" class="btn btn-sm" target="_blank" rel="noopener noreferrer">Источник ↗</a>
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </section>
    `;

    return `
      ${renderMobileSwitch()}
      <div class="workspace">
        <section class="panel ${state.mobilePane === "funds" ? "pane-hidden-mobile" : ""}">
          <h2 style="margin-top:0;">Вопросы и объяснения по набору</h2>
          <p class="fund-meta">Уточните приоритет в свободной форме или задайте вопрос о терминах и гарантиях.</p>
          ${renderDialogueBox()}
        </section>
        <div class="${state.mobilePane === "chat" ? "pane-hidden-mobile" : ""}">
          ${rightPanel}
        </div>
      </div>
    `;
  }

  function renderMethodology() {
    return `
      <article class="panel">
        <h1>Методология, формулы и происхождение данных</h1>
        <h2>1. Формула расчёта цели</h2>
        <p>
          При единственном взносе без пополнений требуемый среднегодовой темп роста рассчитывается по формуле:
          <code>(цель / взнос)^(12 / срок_в_месяцах) − 1</code>.
          Расчёт носит математический характер, не учитывает налоги, брокерские комиссии, спреды, надбавки/скидки и не гарантирует достижимость цели.
        </p>
        <h2>2. Правила сравнения фондов</h2>
        <ul>
          <li><strong>Сопоставимые группы:</strong> звёзды рейтинга рассчитаны внутри группы (облигации, акции и др.) и напрямую между разными группами не сопоставляются. Фондам денежного рынка «ФинМаяк» звёзды не назначает.</li>
          <li><strong>Единое окно и дата:</strong> просадка сравнивается только при совпадающем 36-месячном окне и одной дате окончания (в снимке — дата окна на карточке каждого фонда). Фонды без сопоставимого окна не участвуют в сортировке по просадке, а пропуски не подменяются нулями.</li>
          <li><strong>Фактические расходы:</strong> сравниваются фактические расходы за год (уже учтены в цене пая), а не предельная комиссия.</li>
          <li><strong>Статус «Пока не знаю»:</strong> не повышает уровень риска автоматически.</li>
        </ul>
        <h2>3. Покрытие локального снимка и сверка с сайтом</h2>
        <p>
          Снимок <a href="/api/snapshot.csv" download="funds.csv"><code>funds.csv</code></a> содержит <strong>${FUNDS.length} фондов</strong> из ${BOOT.group_count} групп (дата среза <strong>${esc(BOOT.snapshot_date)}</strong>).
          Полный каталог на сайте «ФинМаяка» шире и включает дополнительные группы и фонды.
        </p>
        <p>
          При недоступности прямой загрузки страниц сайта прототип продолжает работу на датированном снимке без смешивания дат. Неподтверждённые минимумы входа отмечены как требующие сверки и не засчитываются как подтверждённая доступность.
        </p>
        <h2>4. Официальные источники «ФинМаяка»</h2>
        <ul>
          <li><a href="https://finmayak.com/workspace/funds" target="_blank" rel="noopener noreferrer">Каталог фондов ↗</a></li>
          <li><a href="https://finmayak.com/groups" target="_blank" rel="noopener noreferrer">Группы сопоставимости ↗</a></li>
          <li><a href="https://finmayak.com/workspace/methodology" target="_blank" rel="noopener noreferrer">Методология ↗</a></li>
          <li><a href="https://finmayak.com/disclosure" target="_blank" rel="noopener noreferrer">Раскрытие источников ↗</a></li>
          <li><a href="https://finmayak.com/learn/kak-sravnivat-fondy" target="_blank" rel="noopener noreferrer">Как сравнивать фонды ↗</a> · <a href="https://finmayak.com/learn/raskhody" target="_blank" rel="noopener noreferrer">Расходы фондов ↗</a></li>
          <li>Демо-пара: <a href="https://finmayak.com/workspace/funds/191" target="_blank" rel="noopener noreferrer">INFL (191) ↗</a> · <a href="https://finmayak.com/workspace/funds/152" target="_blank" rel="noopener noreferrer">SUGB (152) ↗</a> · <a href="https://finmayak.com/workspace/compare?funds=152%2C191" target="_blank" rel="noopener noreferrer">Сравнение на сайте ↗</a></li>
        </ul>
      </article>
    `;
  }

  function validateCurrentGuideStep() {
    const g = state.guide;
    if (g.step === 1 && !g.goal_kind) {
      state.stepError = "Выберите задачу, чтобы перейти к следующему вопросу.";
      pendingFocusId = "";
      return { valid: false, focusSelector: "[data-set-goal]" };
    }
    if (g.step === 2 && !g.amount_unknown) {
      const val = Number(g.amount);
      if (String(g.amount).trim() === "" || !Number.isFinite(val) || val <= 0) {
        state.stepError = "Укажите сумму взноса больше нуля или нажмите «Пока не знаю».";
        return { valid: false, focusSelector: "#guide-amount" };
      }
    }
    if (g.step === 3 && !g.target_skipped) {
      const raw = String(g.target).trim();
      if (raw !== "") {
        const val = Number(raw);
        if (!Number.isFinite(val) || val <= 0) {
          state.stepError = "Укажите положительную целевую сумму или нажмите «Пропустить».";
          return { valid: false, focusSelector: "#guide-target" };
        }
      }
    }
    if (g.step === 4 && !g.months_unknown) {
      const raw = String(g.months).trim();
      if (!/^\d+$/.test(raw) || Number(raw) <= 0) {
        state.stepError = "Укажите срок целым числом месяцев больше нуля или нажмите «Пока не знаю».";
        return { valid: false, focusSelector: "#guide-months" };
      }
    }
    if (g.step === 5 && !g.liquidity) {
      state.stepError = "Выберите вариант раннего доступа или «Пока не знаю».";
      return { valid: false, focusSelector: "[data-set-liquidity]" };
    }
    if (g.step === 6 && !g.risk_tolerance) {
      state.stepError = "Выберите отношение к снижению или «Пока не знаю».";
      return { valid: false, focusSelector: "[data-set-risk]" };
    }
    state.stepError = "";
    return { valid: true, focusSelector: "" };
  }

  async function render({ syncFromUrl = false } = {}) {
    const myRenderSeq = ++renderSeq;
    const route = parseRoute();
    if (syncFromUrl) {
      syncUrlStateFromRoute(route);
    }
    updateHeaderNav(route.name);

    if (route.name === "guide") {
      await fetchEvaluation();
    } else if (route.name === "compare" && state.selectedIds.length >= 2) {
      await fetchComparison();
    }

    if (myRenderSeq !== renderSeq || parseRoute().name !== route.name) {
      return;
    }

    const root = document.getElementById("app-root");
    if (route.name === "guide") {
      root.innerHTML = renderGuide(currentEvaluation());
    } else if (route.name === "catalog") {
      root.innerHTML = renderCatalog();
    } else if (route.name === "card") {
      root.innerHTML = renderCardDetail(route.fundId);
    } else if (route.name === "compare") {
      root.innerHTML = renderCompare(currentComparison());
    } else if (route.name === "methodology") {
      root.innerHTML = renderMethodology();
    } else {
      root.innerHTML = renderHome();
    }

    const chatLog = document.getElementById("chat-log");
    if (chatLog) chatLog.scrollTop = chatLog.scrollHeight;

    if (pendingScrollFundId) {
      const row = document.getElementById(`fund-row-${pendingScrollFundId}`);
      if (row) {
        row.classList.add("is-highlighted");
        row.scrollIntoView({ block: "center", behavior: "auto" });
      }
      pendingScrollFundId = "";
    }
    if (pendingFocusId) {
      const el = document.getElementById(pendingFocusId);
      if (el) el.focus();
      pendingFocusId = "";
    }
  }

  function wireEvents() {
    const menuBtn = document.getElementById("menu-toggle");
    const nav = document.getElementById("main-nav");
    if (menuBtn && nav) {
      menuBtn.addEventListener("click", () => {
        const isOpen = nav.classList.toggle("open");
        menuBtn.setAttribute("aria-expanded", String(isOpen));
        menuBtn.textContent = isOpen ? "Закрыть меню" : "Открыть меню";
      });
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && nav.classList.contains("open")) {
          nav.classList.remove("open");
          menuBtn.setAttribute("aria-expanded", "false");
          menuBtn.textContent = "Открыть меню";
          menuBtn.focus();
        }
      });
    }

    document.addEventListener("click", async (e) => {
      const navLink = e.target.closest("[data-nav]");
      if (navLink) {
        e.preventDefault();
        if (nav && nav.classList.contains("open")) {
          nav.classList.remove("open");
          if (menuBtn) {
            menuBtn.setAttribute("aria-expanded", "false");
            menuBtn.textContent = "Открыть меню";
          }
        }
        const target = navLink.getAttribute("data-nav");
        const dest = target === "/workspace/compare"
          ? `/workspace/compare${compareQueryString()}`
          : target === "/workspace/funds"
            ? `/workspace/funds${catalogQueryString()}`
            : target;
        await navigate(dest, { syncFromUrl: false });
        return;
      }

      const openCard = e.target.closest("[data-open-card]");
      if (openCard) {
        e.preventDefault();
        const fid = openCard.getAttribute("data-open-card");
        const currentUrl = window.location.pathname + window.location.search;
        state.returnContext = { url: currentUrl, lastFundId: fid };
        saveState();
        await navigate(`/workspace/funds/${fid}`, { syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-back-results") {
        const backUrl = e.target.getAttribute("data-back-url") || `/workspace/funds${catalogQueryString()}`;
        const fid = e.target.getAttribute("data-fund-id") || "";
        await navigate(backUrl, { focusId: `open-card-${fid}`, scrollFundId: fid, syncFromUrl: true });
        return;
      }

      if (e.target.id === "btn-all-catalog") {
        e.preventDefault();
        state.catalog = { q: "", group: "all", kind: "all", sort: "name" };
        saveState();
        await navigate("/workspace/funds", { syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-go-compare-from-card") {
        const fid = e.target.getAttribute("data-fund-id");
        if (fid && !state.selectedIds.includes(fid) && state.selectedIds.length < 5) {
          state.selectedIds = [...state.selectedIds, fid];
          saveState();
        }
        await navigate(`/workspace/compare${compareQueryString()}`, { syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-start-demo" || e.target.id === "btn-start-demo-2" || e.target.id === "btn-demo-from-compare" || e.target.id === "btn-demo-from-guide") {
        startDemoPair();
        return;
      }

      const toggleBtn = e.target.closest("[data-action='toggle-compare']");
      if (toggleBtn) {
        const fid = toggleBtn.getAttribute("data-fund-id");
        if (state.selectedIds.includes(fid)) {
          state.selectedIds = state.selectedIds.filter((id) => id !== fid);
          announce(`Фонд ${BY_ID[fid]?.label || fid} убран из сравнения. Выбрано ${state.selectedIds.length}.`);
        } else if (state.selectedIds.length < 5) {
          state.selectedIds = [...state.selectedIds, fid];
          announce(`Фонд ${BY_ID[fid]?.label || fid} добавлен к сравнению. Выбрано ${state.selectedIds.length}.`);
        }
        saveState();
        syncCompareUrlIfActive();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-clear-compare") {
        state.selectedIds = [];
        saveState();
        syncCompareUrlIfActive();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-open-compare") {
        await navigate(`/workspace/compare${compareQueryString()}`, { syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-add-peer") {
        const pid = e.target.getAttribute("data-fund-id");
        if (pid && !state.selectedIds.includes(pid)) {
          state.selectedIds = [...state.selectedIds, pid];
          saveState();
          await navigate(`/workspace/compare${compareQueryString()}`, { replace: true, syncFromUrl: false });
        }
        return;
      }

      const paneBtn = e.target.closest("[data-pane]");
      if (paneBtn) {
        state.mobilePane = paneBtn.getAttribute("data-pane");
        saveState();
        await render({ syncFromUrl: false });
        document.querySelector(`[data-pane="${state.mobilePane}"]`)?.focus();
        return;
      }

      const jumpBtn = e.target.closest("[data-jump-step]");
      if (jumpBtn) {
        state.stepError = "";
        state.guide.step = Number(jumpBtn.getAttribute("data-jump-step"));
        pendingFocusId = "guide-question";
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-prev-step" && state.guide.step > 1) {
        state.stepError = "";
        state.guide.step -= 1;
        pendingFocusId = "guide-question";
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-next-step" && state.guide.step < 7) {
        const check = validateCurrentGuideStep();
        if (!check.valid) {
          saveState();
          await render({ syncFromUrl: false });
          if (check.focusSelector) {
            const el = document.querySelector(check.focusSelector);
            if (el) el.focus();
          }
          return;
        }
        state.guide.step += 1;
        pendingFocusId = "guide-question";
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-skip-step" && state.guide.step < 7) {
        state.stepError = "";
        if (state.guide.step === 3) {
          state.guide.target_skipped = true;
        }
        state.guide.step += 1;
        pendingFocusId = "guide-question";
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-refresh-guide") {
        state.mobilePane = "funds";
        pendingFocusId = "guide-results";
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-finish-guide" || e.target.id === "btn-compare-matched") {
        if (!guideReadyForResults()) {
          state.stepError = "Заполните обязательные шаги (1–6) или выберите «Пока не знаю».";
          await render({ syncFromUrl: false });
          return;
        }
        const evaluation = currentEvaluation();
        if (!evaluation) {
          state.mobilePane = "funds";
          pendingFocusId = "guide-results";
          saveState();
          await render({ syncFromUrl: false });
          return;
        }
        if (evaluation.status === "matched" && evaluation.ranked_funds.length >= 2) {
          state.selectedIds = evaluation.ranked_funds.map((f) => f.id);
          state.mobilePane = "funds";
          state.chatSession = {
            ...state.chatSession,
            group: evaluation.recommended_group || state.chatSession.group,
            criterion: state.criterion,
            demo: false,
          };
          saveState();
          await navigate(`/workspace/compare${compareQueryString()}`, { syncFromUrl: false });
        } else {
          state.mobilePane = "funds";
          pendingFocusId = "guide-results";
          saveState();
          await render({ syncFromUrl: false });
        }
        return;
      }

      if (e.target.id === "btn-open-edu-compare") {
        const evaluation = currentEvaluation();
        if (evaluation && evaluation.educational_funds.length >= 2) {
          state.selectedIds = evaluation.educational_funds.map((f) => f.id);
          state.mobilePane = "funds";
          state.chatSession = {
            ...state.chatSession,
            group: evaluation.educational_group || "",
            criterion: state.criterion,
            demo: false,
          };
          state.messages = [
            ...state.messages,
            {
              role: "assistant",
              text: `Открыто учебное сравнение в группе «${evaluation.educational_group_name}» отдельно от цели и бюджета. Показатели не подтверждают достижимость суммы.`,
            },
          ];
          saveState();
          await navigate(`/workspace/compare${compareQueryString()}`, { syncFromUrl: false });
        } else if (!evaluation) {
          await render({ syncFromUrl: false });
        }
        return;
      }

      if (e.target.id === "btn-retry-eval") {
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-retry-compare") {
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-retry-chat") {
        if (!failedChat) return;
        const result = await sendChat(failedChat);
        if (result.ok) {
          await render({ syncFromUrl: false });
          const inp = document.getElementById("chat-input");
          if (inp) inp.focus();
        } else {
          await render({ syncFromUrl: false });
        }
        return;
      }

      const goalBtn = e.target.closest("[data-set-goal]");
      if (goalBtn) {
        state.stepError = "";
        state.guide.goal_kind = goalBtn.getAttribute("data-set-goal");
        if (state.guide.step === 1) state.guide.step = 2;
        pendingFocusId = "guide-question";
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      const liqBtn = e.target.closest("[data-set-liquidity]");
      if (liqBtn) {
        state.stepError = "";
        state.guide.liquidity = liqBtn.getAttribute("data-set-liquidity");
        if (state.guide.step === 5) state.guide.step = 6;
        pendingFocusId = "guide-question";
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      const riskBtn = e.target.closest("[data-set-risk]");
      if (riskBtn) {
        state.stepError = "";
        state.guide.risk_tolerance = riskBtn.getAttribute("data-set-risk");
        if (state.guide.step === 6) state.guide.step = 7;
        pendingFocusId = "guide-question";
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.hasAttribute("data-preset-amount")) {
        state.stepError = "";
        state.guide.amount = e.target.getAttribute("data-preset-amount");
        state.guide.amount_unknown = false;
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-amount-unknown") {
        state.stepError = "";
        state.guide.amount_unknown = !state.guide.amount_unknown;
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.hasAttribute("data-preset-target")) {
        state.stepError = "";
        state.guide.target = e.target.getAttribute("data-preset-target");
        state.guide.target_skipped = false;
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-target-skip") {
        state.stepError = "";
        state.guide.target_skipped = !state.guide.target_skipped;
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.hasAttribute("data-preset-months")) {
        state.stepError = "";
        state.guide.months = e.target.getAttribute("data-preset-months");
        state.guide.months_unknown = false;
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-months-unknown") {
        state.stepError = "";
        state.guide.months_unknown = !state.guide.months_unknown;
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      const adjBtn = e.target.closest("[data-apply-adj]");
      if (adjBtn) {
        const adj = currentEvaluation()?.adjustments[Number(adjBtn.getAttribute("data-apply-adj"))];
        if (adj) {
          if (adj.field === "amount") {
            state.guide.amount = String(adj.new_value);
            state.guide.amount_unknown = false;
          } else if (adj.field === "target") {
            state.guide.target = String(adj.new_value);
            state.guide.target_skipped = false;
          } else if (adj.field === "months") {
            state.guide.months = String(adj.new_value);
            state.guide.months_unknown = false;
          } else if (adj.field === "risk_tolerance") {
            state.guide.risk_tolerance = String(adj.new_value);
          } else if (adj.field === "kind_filter") {
            state.guide.kind_filter = String(adj.new_value);
          }
          saveState();
          await render({ syncFromUrl: false });
        }
        return;
      }

      const critGuideBtn = e.target.closest("[data-set-criterion]");
      if (critGuideBtn) {
        state.criterion = critGuideBtn.getAttribute("data-set-criterion");
        saveState();
        await render({ syncFromUrl: false });
        return;
      }

      const critCmpBtn = e.target.closest("[data-compare-criterion]");
      if (critCmpBtn) {
        const nextCrit = critCmpBtn.getAttribute("data-compare-criterion");
        if (nextCrit !== state.criterion) {
          state.criterion = nextCrit;
          saveState();
          syncCompareUrlIfActive();
          await sendChat({
            intent: { criterion: nextCrit },
            userLabel: nextCrit === "fee" ? "Мне важнее: ниже расходы" : "Мне важнее: меньше просадка",
          });
          await render({ syncFromUrl: false });
        }
        return;
      }

      if (e.target.id === "btn-toggle-simple") {
        state.simpleOpen = !state.simpleOpen;
        saveState();
        await render({ syncFromUrl: false });
        const btn = document.getElementById("btn-toggle-simple");
        if (btn) btn.focus();
        return;
      }

      const quickChatBtn = e.target.closest("[data-quick-chat]");
      if (quickChatBtn) {
        const msg = quickChatBtn.getAttribute("data-quick-chat");
        await sendChat({ message: msg });
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-resume-chat") {
        state.chatSession.paused = false;
        await sendChat({
          intent: { group: state.chatSession.group, criterion: state.criterion },
          userLabel: "Продолжить учебное сравнение",
        });
        await render({ syncFromUrl: false });
        return;
      }

      const catPresetBtn = e.target.closest("[data-cat-preset]");
      if (catPresetBtn) {
        state.catalog.q = catPresetBtn.getAttribute("data-cat-preset");
        saveState();
        window.history.replaceState({}, "", `/workspace/funds${catalogQueryString()}`);
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-search-all-groups") {
        state.catalog.group = "all";
        state.catalog.kind = "all";
        saveState();
        window.history.replaceState({}, "", `/workspace/funds${catalogQueryString()}`);
        await render({ syncFromUrl: false });
        return;
      }

      if (e.target.id === "btn-reset-catalog") {
        state.catalog = { q: "", group: "all", kind: "all", sort: "name" };
        saveState();
        window.history.replaceState({}, "", "/workspace/funds");
        await render({ syncFromUrl: false });
      }
    });

    document.addEventListener("input", async (e) => {
      if (e.target.id === "chat-input") {
        state.chatDraft = e.target.value;
        saveState();
        return;
      }

      if (e.target.id === "guide-amount" || e.target.id === "guide-target" || e.target.id === "guide-months") {
        const key = e.target.id.replace("guide-", "");
        state.stepError = "";
        state.guide[key] = e.target.value;
        saveState();
        const res = await fetchEvaluation();
        if (res && (res.aborted || res.stale)) return;
        if (parseRoute().name !== "guide") return;

        const rightPane = document.querySelector(".workspace > div:last-child");
        const evaluation = currentEvaluation();
        if (rightPane) rightPane.innerHTML = renderEvaluationPanel(evaluation);
        const errs = evaluation?.rate.errors || {};
        e.target.classList.toggle("input-error", Boolean(errs[key]));
        const errBox = document.getElementById(`err-${key}`);
        if (errBox) {
          errBox.innerHTML = errs[key] ? `<div class="field-error" role="alert">${esc(errs[key])}</div>` : "";
        }
        const stepErrEl = document.getElementById("step-error");
        if (stepErrEl) stepErrEl.remove();
        return;
      }

      if (e.target.id === "cat-search") {
        const pos = e.target.selectionStart;
        state.catalog.q = e.target.value;
        saveState();
        window.history.replaceState({}, "", `/workspace/funds${catalogQueryString()}`);
        await render({ syncFromUrl: false });
        const restored = document.getElementById("cat-search");
        if (restored) {
          restored.focus();
          if (pos !== null) restored.setSelectionRange(pos, pos);
        }
      }
    });

    document.addEventListener("change", async (e) => {
      if (e.target.id === "guide-kind") {
        state.guide.kind_filter = e.target.value;
        saveState();
        await render({ syncFromUrl: false });
      } else if (e.target.id === "guide-group-override") {
        state.guide.group_override = e.target.value;
        saveState();
        await render({ syncFromUrl: false });
      } else if (e.target.id === "cat-group") {
        state.catalog.group = e.target.value;
        saveState();
        window.history.replaceState({}, "", `/workspace/funds${catalogQueryString()}`);
        await render({ syncFromUrl: false });
      } else if (e.target.id === "cat-kind") {
        state.catalog.kind = e.target.value;
        saveState();
        window.history.replaceState({}, "", `/workspace/funds${catalogQueryString()}`);
        await render({ syncFromUrl: false });
      } else if (e.target.id === "cat-sort") {
        state.catalog.sort = e.target.value;
        saveState();
        window.history.replaceState({}, "", `/workspace/funds${catalogQueryString()}`);
        await render({ syncFromUrl: false });
      }
    });

    document.addEventListener("submit", async (e) => {
      if (e.target.id === "chat-form") {
        e.preventDefault();
        const input = document.getElementById("chat-input");
        const msg = (input ? input.value : state.chatDraft).trim();
        if (!msg) return;
        state.chatDraft = msg;
        saveState();
        const result = await sendChat({ message: msg, fromDraft: true });
        if (result.stale) return;
        await render({ syncFromUrl: false });
        const restoredInput = document.getElementById("chat-input");
        if (restoredInput) restoredInput.focus();
      }
    });

    window.addEventListener("popstate", async () => {
      const route = parseRoute();
      const returnTo = new URL(state.returnContext.url, window.location.origin);
      const isReturnContext = returnTo.pathname === window.location.pathname && returnTo.search === window.location.search;
      if (isReturnContext && ["catalog", "compare", "guide"].includes(route.name) && state.returnContext.lastFundId) {
        pendingScrollFundId = state.returnContext.lastFundId;
        pendingFocusId = `open-card-${state.returnContext.lastFundId}`;
      }
      await render({ syncFromUrl: true });
    });
  }

  wireEvents();
  render({ syncFromUrl: true });
})();
