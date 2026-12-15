const SESSION_KEY = "finmayak.contest.v2";
const SELECTION_KEY = "compare.funds.v1";
export const CONTEXT_EVENT = "finmayak:context-updated";

// Keep both limitations visible even when the explanation is collapsed.
export const riskNotice = `<details class="fm-risk">
  <summary>
    <svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
      <path d="M12 2.8 3.8 6v5.1c0 4.7 3.4 8.3 8.2 10.1 4.8-1.8 8.2-5.4 8.2-10.1V6z"/>
      <path d="M12 11v4m0-7.3v.2"/>
    </svg>
    <span><strong>Мистер Тренд не гарантирует доход.</strong> Не является инвестиционной рекомендацией.</span>
    <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="m4 6 4 4 4-4"/></svg>
  </summary>
  <div>Ответы и расчёты носят справочный характер и не являются индивидуальной инвестиционной рекомендацией. Стоимость пая может снизиться. Прошлая доходность фондов не гарантирует будущую.</div>
</details>`;

const PRIORITIES = {
  drawdown: "Меньше историческая просадка",
  fee: "Меньше расходы",
};
const PLURAL = new Intl.PluralRules("ru-RU");
const FUND_FORMS = { one: "фонд", few: "фонда", many: "фондов", other: "фонда" };

export function pluralFunds(count) {
  return FUND_FORMS[PLURAL.select(Number(count) || 0)] || "фондов";
}

export function escapeHTML(value) {
  const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  return String(value ?? "").replace(/[&<>"']/g, char => entities[char]);
}

export function shortFundLabel(fund) {
  const raw = String(fund?.label || fund?.name || fund || "").trim();
  if (!raw) return "";
  const stripped = raw
    .replace(/^(?:ОПИФ|БПИФ)\s+(?:рыночных\s+финансовых\s+инструментов\s+)?/i, "")
    .replace(/^«(.+)»$/u, "$1")
    .replace(/^"(.+)"$/u, "$1")
    .trim();
  return stripped || raw;
}

// A local illustration. Never write the example amount to the profile or share link.
const rubles = new Intl.NumberFormat("ru-RU", {maximumFractionDigits:2});
export function lossExample(funds, initialAmount) {
  const first = funds[0];
  if (!first?.drawdown_date || !Number.isInteger(first.drawdown_months) || first.drawdown_months <= 0 ||
      funds.length < 2 || new Set(funds.map(f => String(f.id))).size !== funds.length ||
      !funds.every(f => f.drawdown_date === first.drawdown_date && f.drawdown_months === first.drawdown_months &&
        Number.isFinite(f.drawdown) && f.drawdown >= 0 && f.drawdown <= 100)) return "";
  const zero = funds.every(f => f.drawdown === 0);
  const amount = Number(initialAmount);
  const base = Number.isFinite(amount) && amount >= 1 && amount <= 1e12 ? amount : 100000;
  const rows = zero ? [] : funds.map(f => [shortFundLabel(f), f.drawdown]);
  return `<details class="fm-loss">
    <summary><span aria-hidden="true">₽</span>${zero ? "А если цена снизится?" : "Сколько это в рублях?"}</summary>
    <div class="fm-loss-body">
      <label>Сумма на пике, ₽<input type="text" inputmode="decimal" autocomplete="off" maxlength="24"
        value="${rubles.format(base)}" data-loss-base></label>
      ${zero ? `<label class="fm-dip">Условное падение <b data-dip-label>1%</b>
        <input aria-label="Условное падение в процентах" type="range" min="1" max="30" value="1" step="1" data-dip></label>` : ""}
      <div aria-live="polite" aria-atomic="true" class="fm-loss-results">
        ${zero ? '<div><span>Снижение суммы</span><strong data-loss-pct="1"></strong></div>' :
          rows.map(([name,pct]) => `<div><span>${escapeHTML(name)}</span><strong data-loss-pct="${pct}"></strong></div>`).join("")}
      </div>
      <small role="alert" hidden>Введите сумму от 1 до 1 000 000 000 000 ₽, до двух знаков после запятой.</small>
      <small>${zero ? "Пример для любой суммы. Процент задаёте вы. Это не прогноз и не данные фондов." :
        "Пример по прошлым просадкам за " + first.drawdown_months + " мес. на " + escapeHTML(first.drawdown_date) +
        ". Умножаем сумму на процент до округления. Это не прогноз."}</small>
    </div>
  </details>`;
}

function updateLossExample(panel) {
  const input = panel.querySelector("[data-loss-base]");
  const raw = input.value.trim().replace(/[\u00a0\u202f ]/g, "").replace(",", ".");
  const amount = Number(raw);
  const valid = /^\d+(?:\.\d{1,2})?$/.test(raw) && amount >= 1 && amount <= 1e12;
  const dip = panel.querySelector("[data-dip]");
  if (dip) panel.querySelector("[data-dip-label]").textContent = dip.value + "%";
  input.setAttribute("aria-invalid", String(!valid));
  panel.querySelector("[role=alert]").hidden = valid;
  panel.querySelector(".fm-loss-results").hidden = !valid;
  for (const out of panel.querySelectorAll("[data-loss-pct]")) {
    const loss = amount * Number(dip?.value ?? out.dataset.lossPct) / 100;
    out.textContent = !valid ? "" : loss === 0 ? "0 ₽" : loss < .01 ? "менее 0,01 ₽" : "−" + rubles.format(loss) + " ₽";
  }
}
document.addEventListener("toggle", event => {
  if (event.target.matches?.("details.fm-loss[open]")) updateLossExample(event.target);
}, true);
document.addEventListener("input", event => {
  const panel = event.target.closest?.(".fm-loss");
  if (panel) updateLossExample(panel);
});

function parseMetricPct(text) {
  if (!text || /нет\s*данн|^—$/i.test(String(text).trim())) return null;
  const normalized = String(text).replace(/\s+/g, "").replace("%", "").replace(",", ".").replace("+", "");
  const num = Number(normalized);
  return Number.isFinite(num) ? num : null;
}

export function buildMetricChartsHtml(funds, criterion = "drawdown", { compact = false } = {}) {
  if (!Array.isArray(funds) || funds.length < 2) return "";
  const items = funds.slice(0, 5);
  const rows = items.map(f => ({
    label: shortFundLabel(f),
    stars: f.stars,
    feeText: f.fee_text || "Нет данных",
    feeNum: parseMetricPct(f.fee_text),
    ddText: f.drawdown_text || "Нет данных",
    ddNum: parseMetricPct(f.drawdown_text),
    ddMonths: f.drawdown_months,
    retText: f.annual_return_text || "Нет данных",
    retNum: parseMetricPct(f.annual_return_text),
  }));

  const validFees = rows.map(r => r.feeNum).filter(v => v !== null && v >= 0);
  const validDds = rows.map(r => r.ddNum).filter(v => v !== null && v >= 0);
  const maxFee = validFees.length ? Math.max(...validFees, 0.2) : 1;
  const maxDd = validDds.length ? Math.max(...validDds, 1) : 1;
  const bestFee = validFees.length ? Math.min(...validFees) : null;
  const bestDd = validDds.length ? Math.min(...validDds) : null;

  const feeBars = rows.map(r => {
    if (r.feeNum === null || r.feeNum < 0) {
      return `<div class="contest-bar-row is-missing"><span class="contest-bar-name" title="${escapeHTML(r.label)}">${escapeHTML(r.label)}</span><span class="contest-bar-track"></span><span class="contest-bar-val">нет данных</span></div>`;
    }
    const pct = 100 * r.feeNum / maxFee;
    const isBest = bestFee !== null && r.feeNum === bestFee;
    return `<div class="contest-bar-row${isBest ? " is-best" : ""}">
      <span class="contest-bar-name" title="${escapeHTML(r.label)}">${escapeHTML(r.label)}</span>
      <span class="contest-bar-track" aria-hidden="true"><span class="contest-bar-fill" style="--bar-pct:${pct}%"></span></span>
      <strong class="contest-bar-val">${escapeHTML(r.feeText)}</strong>
    </div>`;
  }).join("");

  const hasNon36 = rows.some(r => r.ddMonths !== 36);
  const zeroOnly = rows.every(r => r.ddNum === 0);
  const ddBars = rows.map(r => {
    if (r.ddNum === null || r.ddNum < 0) {
      return `<div class="contest-bar-row is-missing"><span class="contest-bar-name" title="${escapeHTML(r.label)}">${escapeHTML(r.label)}</span><span class="contest-bar-track"></span><span class="contest-bar-val">нет данных</span></div>`;
    }
    const pct = 100 * r.ddNum / maxDd;
    const isBest = !hasNon36 && validDds.some(n => n > bestDd) && r.ddNum === bestDd &&
      items.every(f => f.drawdown_date && f.drawdown_date === items[0].drawdown_date);
    const winTag = r.ddMonths && r.ddMonths !== 36 ? ` (${r.ddMonths}м)` : "";
    return `<div class="contest-bar-row${isBest ? " is-best" : ""}">
      <span class="contest-bar-name" title="${escapeHTML(r.label)}">${escapeHTML(r.label)}</span>
      ${zeroOnly ? "<span></span>" : `<span class="contest-bar-track" aria-hidden="true"><span class="contest-bar-fill is-risk" style="--bar-pct:${pct}%"></span></span>`}
      <strong class="contest-bar-val">${escapeHTML(r.ddText + winTag)}</strong>
    </div>`;
  }).join("");

  const validRets = rows.map(r => r.retNum).filter(v => v !== null);
  let retSection = "";
  if (!compact && validRets.length >= 2) {
    const maxRet = Math.max(...validRets.map(Math.abs), 1);
    const bestRet = Math.max(...validRets);
    const retBars = rows.map(r => {
      if (r.retNum === null) {
        return `<div class="contest-bar-row is-missing"><span class="contest-bar-name">${escapeHTML(r.label)}</span><span class="contest-bar-track"></span><span class="contest-bar-val">нет данных</span></div>`;
      }
      const pct = Math.max(8, Math.round((Math.abs(r.retNum) / maxRet) * 100));
      const isBest = r.retNum === bestRet && r.retNum > 0;
      return `<div class="contest-bar-row${isBest ? " is-best" : ""}">
        <span class="contest-bar-name" title="${escapeHTML(r.label)}">${escapeHTML(r.label)}</span>
        <span class="contest-bar-track" aria-hidden="true"><span class="contest-bar-fill${r.retNum >= 0 ? " is-return" : " is-risk"}" style="--bar-pct:${pct}%"></span></span>
        <strong class="contest-bar-val">${escapeHTML(r.retText)}</strong>
      </div>`;
    }).join("");
    retSection = `
      <section class="contest-chart-box contest-chart-wide">
        <header class="contest-chart-head">
          <strong>Доходность за 12 мес.</strong>
          <span>факт прошлого, не прогноз</span>
        </header>
        <div class="contest-bars">${retBars}</div>
      </section>`;
  }

  return `<div class="contest-charts${compact ? " is-compact" : ""}" role="group" aria-label="Визуальное сравнение фондов">
    <section class="contest-chart-box${criterion === "fee" ? " is-priority" : ""}">
      <header class="contest-chart-head">
        <strong>Комиссия за год</strong>
        <span>меньше — выгоднее</span>
      </header>
      <div class="contest-bars">${feeBars}</div>
    </section>
    <section class="contest-chart-box${criterion !== "fee" ? " is-priority" : ""}">
      <header class="contest-chart-head">
        <strong>Макс. падение</strong>
        <span>По итогам месяцев${hasNon36 ? "" : " за 36 мес."}</span>
      </header>
      <div class="contest-bars">${ddBars}</div>
      ${zeroOnly ? '<p class="contest-muted">Внутри месяца цена могла падать. Риск потерь остаётся.</p>' : ""}
      ${lossExample(items)}
    </section>
    ${retSection}
  </div>`;
}

export function readSession() {
  try {
    return JSON.parse(sessionStorage.getItem(SESSION_KEY)) || {};
  } catch {
    return {};
  }
}

export function saveSession(fields) {
  try {
    sessionStorage.setItem(SESSION_KEY, JSON.stringify({ ...readSession(), ...fields }));
  } catch {
    // The form still works when browser storage is unavailable.
  }
}

let internalSelectionDepth = 0;

export function setSelection(ids) {
  internalSelectionDepth += 1;
  try {
    localStorage.setItem(SELECTION_KEY, JSON.stringify([...new Set(ids.map(String))].slice(0, 5)));
    window.dispatchEvent(new Event("compare-selection"));
  } catch {
    // The comparison URL carries the selected IDs.
  } finally {
    internalSelectionDepth -= 1;
  }
}

window.addEventListener("compare-selection", () => {
  if (internalSelectionDepth > 0) return;
  try {
    const raw = JSON.parse(localStorage.getItem(SELECTION_KEY) || "[]");
    if (!Array.isArray(raw)) return;
    const clean = [...new Set(raw.map(String).filter(Boolean))].slice(0, 5);
    const saved = readSession();
    const prevState = saved.agentState || {};
    saveSession({
      agentState: { ...prevState, manual_compare_ids: clean },
    });
  } catch {
    // Ignore storage read issues.
  }
});

export function comparisonURL(ids, criterion, { edu = false } = {}) {
  const query = new URLSearchParams({ funds: ids.join(","), criterion });
  if (edu && ids.length >= 2) query.set("edu", "1");
  return "/compare?" + query;
}

export function isEducationalComparison(options = {}) {
  if (typeof options.educationalOnly === "boolean") return options.educationalOnly;
  const saved = readSession();
  const st = saved.agentState || {};
  const pay = saved.lastAgentPayload || {};
  const explicitlyRelaxed = Boolean(
    st.paused === false &&
    st.educational_only === false &&
    st.risk_tolerance &&
    st.risk_tolerance !== "none"
  );
  const urlEdu = new URLSearchParams(location.search).get("edu") === "1";
  return Boolean(
    st.educational_only ||
    st.paused ||
    st.risk_tolerance === "none" ||
    st.last_action === "guarantee_warning" ||
    pay.educational_only ||
    pay.action === "guarantee_warning" ||
    saved.compareEducational ||
    (urlEdu && !explicitlyRelaxed)
  );
}

export function resetGoalSession({ source = "guide-reset" } = {}) {
  const saved = readSession();
  const prevState = saved.agentState || {};
  const prevPayload = saved.lastAgentPayload || {};
  const nextVer = Math.max(Number(prevState.profile_version || 1), Number(prevPayload.profile_version || 1)) + 1;
  const resId = `reset-${nextVer}`;
  const rawCrit = prevState.criterion || saved.criterion;
  const crit = Object.hasOwn(PRIORITIES, rawCrit) ? rawCrit : "drawdown";
  const manualIds = Array.isArray(prevState.manual_compare_ids)
    ? [...new Set(prevState.manual_compare_ids.map(String).filter(Boolean))].slice(0, 5)
    : [];

  const nextAgentState = {
    goal: "",
    amount_rub: null,
    target_rub: null,
    horizon_months: null,
    amount_unknown: false,
    target_skipped: false,
    months_unknown: false,
    liquidity: "",
    risk_tolerance: "",
    criterion: crit,
    fund_ids: [],
    last_ordered_ids: [],
    manual_compare_ids: manualIds,
    snapshot_date: prevState.snapshot_date || "",
    paused: false,
    educational_only: false,
    preliminary: false,
    awaiting_slot: "horizon",
    pending_action: {},
    last_rate_pct: null,
    last_group: "",
    last_action: "reset_goal",
    last_turn_diff: { reset: true },
    profile_version: nextVer,
    result_id: resId,
  };

  const nextPayload = {
    action: "reset_goal",
    evaluation: null,
    comparison: null,
    fund: null,
    educational_only: false,
    saved_manual_compare: manualIds.map(id => ({ id, label: id })),
    result_id: resId,
    profile_version: nextVer,
    mode: prevPayload.mode || "deterministic",
    model_failed: false,
    fallback_reason: "",
  };

  setSelection(manualIds);
  saveSession({
    criterion: crit,
    compareEducational: false,
    agentState: nextAgentState,
    lastAgentPayload: nextPayload,
    guide: { step: 0, answers: { criterion: crit, kind_filter: "all" } },
  });
  window.dispatchEvent(new CustomEvent(CONTEXT_EVENT, { detail: { source, agentState: nextAgentState } }));
  return nextAgentState;
}

export function getCriterion() {
  const value = new URLSearchParams(location.search).get("criterion") || readSession().criterion || readSession().agentState?.criterion;
  return Object.hasOwn(PRIORITIES, value) ? value : "fee";
}

let cachedOptionsPromise = null;
export function getContestOptions() {
  if (!cachedOptionsPromise) {
    const initData = window.Telegram?.WebApp?.initData || "";
    const headers = initData ? { "X-Telegram-Init-Data": initData } : {};
    cachedOptionsPromise = fetch("/api/guide/options", { headers })
      .then(r => { if (!r.ok) throw Error(); return r.json(); })
      .catch(() => { cachedOptionsPromise = null; return {}; });
  }
  return cachedOptionsPromise;
}

export function shouldUseCloud(options) {
  const sess = readSession();
  if (sess.forceOffline === true) return false;
  return options?.cloud_configured !== false;
}

export function responseLabel(data) {
  if (data.answer_source === "generated" || data.answer_source === "knowledge" && data.mode === "cloud")
    return data.dialogue_model || data.provider_trace?.model || "Ответ ИИ";
  if (data.dialogue_status === "unverified") return "Ответ ИИ не прошёл проверку · справка сервиса";
  if (data.model_failed || data.dialogue_status) return "ИИ не ответил · справка сервиса";
  if (data.mode === "cache") return "Сохранённый ответ";
  if (data.mode === "cloud") return "ИИ разобрал запрос · расчёт сервиса";
  return "Ответ сервиса";
}

export function answerSources(sources, answerSource) {
  const links = Array.isArray(sources) ? sources.filter(source =>
    typeof source?.title === "string" && /^https:\/\/finmayak\.com\/[a-z\d/-]+$/.test(source?.url || "")
  ) : [];
  if (!links.length) return "";
  const unique = [...new Map(links.map(item => [item.url, item])).values()];
  return `<small class="contest-answer-sources">${answerSource === "reference" ? "Справочный ответ · " : ""}Источники: ${unique.map(item =>
    `<a href="${escapeHTML(item.url)}" target="_blank" rel="noopener noreferrer">${escapeHTML(item.title)}</a>`
  ).join(" · ")}</small>`;
}

export function syncContextFromAgent(agentState, payload = null, { source = "agent" } = {}) {
  if (!agentState || typeof agentState !== "object") return;
  const saved = readSession();
  const prevGuide = saved.guide || {};
  const prevAnswers = prevGuide.answers || {};
  const nextAnswers = { ...prevAnswers };
  const isReset = agentState.last_action === "reset_goal" || payload?.action === "reset_goal";
  const isGuarantee = agentState.last_action === "guarantee_warning" || payload?.action === "guarantee_warning";
  const isRestricted = Boolean(agentState.risk_tolerance === "none" || agentState.paused || isGuarantee);

  if (isReset) {
    delete nextAnswers.goal_kind;
    delete nextAnswers.amount;
    delete nextAnswers.target;
    delete nextAnswers.months;
    delete nextAnswers.liquidity;
    delete nextAnswers.risk_tolerance;
    nextAnswers.amount_unknown = false;
    nextAnswers.target_skipped = false;
    nextAnswers.months_unknown = false;
    if (agentState.criterion) nextAnswers.criterion = agentState.criterion;
  } else {
    if (agentState.goal) nextAnswers.goal_kind = agentState.goal;
    if (agentState.amount_rub != null) {
      nextAnswers.amount = String(agentState.amount_rub);
      nextAnswers.amount_unknown = false;
    } else if (agentState.amount_unknown) {
      delete nextAnswers.amount;
      nextAnswers.amount_unknown = true;
    }
    if (agentState.target_rub != null) {
      nextAnswers.target = String(agentState.target_rub);
      nextAnswers.target_skipped = false;
    } else if (agentState.target_skipped) {
      delete nextAnswers.target;
      nextAnswers.target_skipped = true;
    }
    if (agentState.horizon_months != null) {
      nextAnswers.months = String(agentState.horizon_months);
      nextAnswers.months_unknown = false;
    } else if (agentState.months_unknown) {
      delete nextAnswers.months;
      nextAnswers.months_unknown = true;
    }
    if (agentState.liquidity) nextAnswers.liquidity = agentState.liquidity;
    if (agentState.risk_tolerance) nextAnswers.risk_tolerance = agentState.risk_tolerance;
    if (agentState.criterion) nextAnswers.criterion = agentState.criterion;
  }

  const manualIds = Array.isArray(agentState.manual_compare_ids)
    ? [...new Set(agentState.manual_compare_ids.map(String).filter(Boolean))].slice(0, 5)
    : [];
  if (isReset || isGuarantee) {
    setSelection(manualIds);
  } else if (agentState.last_action === "compare_updated" || agentState.last_action === "compare_cleared" || agentState.last_action === "compare_funds") {
    setSelection(Array.isArray(agentState.fund_ids) ? agentState.fund_ids.map(String) : []);
  } else if (Array.isArray(agentState.fund_ids) && agentState.fund_ids.length) {
    setSelection(agentState.fund_ids.map(String));
  }

  const checks = [
    Boolean(nextAnswers.goal_kind),
    Boolean(nextAnswers.amount || nextAnswers.amount_unknown),
    Boolean(nextAnswers.target || nextAnswers.target_skipped),
    Boolean(nextAnswers.months || nextAnswers.months_unknown),
    Boolean(nextAnswers.liquidity),
    Boolean(nextAnswers.risk_tolerance),
    Boolean(nextAnswers.criterion),
  ];
  const firstMissing = checks.indexOf(false);
  const nextStep = isReset ? 0 : (firstMissing === -1 ? 7 : Math.max(prevGuide.step || 0, firstMissing));

  const prevPayload = saved.lastAgentPayload || {};
  const payloadVersion = payload?.profile_version || agentState.profile_version || prevPayload.profile_version || 1;
  const payloadResultId = payload?.result_id || agentState.result_id || "";
  let nextPayload = prevPayload;
  if (payload && typeof payload === "object") {
    if (isReset) {
      nextPayload = {
        action: "reset_goal",
        evaluation: null,
        comparison: null,
        fund: null,
        educational_only: false,
        saved_manual_compare: payload.saved_manual_compare || [],
        result_id: payloadResultId,
        profile_version: payloadVersion,
        mode: payload.mode || "deterministic",
        model_failed: Boolean(payload.model_failed),
        fallback_reason: payload.fallback_reason || "",
      };
    } else if (isGuarantee) {
      nextPayload = {
        ...prevPayload,
        action: "guarantee_warning",
        evaluation: null,
        comparison: null,
        fund: null,
        educational_only: true,
        saved_manual_compare: payload.saved_manual_compare || [],
        result_id: payloadResultId,
        profile_version: payloadVersion,
        mode: payload.mode || "deterministic",
        model_failed: Boolean(payload.model_failed),
        fallback_reason: payload.fallback_reason || "",
      };
    } else if (payload.evaluation) {
      nextPayload = {
        ...prevPayload,
        action: payload.action,
        evaluation: isRestricted ? null : payload.evaluation,
        comparison: payload.comparison || null,
        fund: null,
        educational_only: Boolean(payload.educational_only || isRestricted),
        saved_manual_compare: payload.evaluation?.saved_manual_compare || payload.saved_manual_compare || prevPayload.saved_manual_compare || [],
        result_id: payloadResultId,
        profile_version: payloadVersion,
        mode: payload.mode || "deterministic",
        model_failed: Boolean(payload.model_failed),
        fallback_reason: payload.fallback_reason || "",
      };
    } else if (payload.comparison) {
      nextPayload = {
        ...prevPayload,
        action: payload.action,
        comparison: payload.comparison,
        evaluation: isRestricted ? null : (prevPayload.evaluation || null),
        educational_only: Boolean(payload.educational_only || isRestricted),
        result_id: payloadResultId,
        profile_version: payloadVersion,
        mode: payload.mode || "deterministic",
        model_failed: Boolean(payload.model_failed),
        fallback_reason: payload.fallback_reason || "",
      };
    } else if (payload.action === "compare_updated" || payload.action === "compare_cleared") {
      nextPayload = {
        ...prevPayload,
        action: payload.action,
        comparison: null,
        evaluation: isRestricted ? null : (prevPayload.evaluation || null),
        educational_only: Boolean(payload.educational_only || isRestricted),
        result_id: payloadResultId,
        profile_version: payloadVersion,
        mode: payload.mode || "deterministic",
        model_failed: Boolean(payload.model_failed),
        fallback_reason: payload.fallback_reason || "",
      };
    } else if (payload.fund || payload.action === "ticker_not_found") {
      nextPayload = {
        ...prevPayload,
        action: payload.action,
        fund: payload.fund || null,
        return_evidence: payload.return_evidence || null,
        unknown_tickers: payload.unknown_tickers || [],
        evaluation: isRestricted ? null : (prevPayload.evaluation || null),
        educational_only: Boolean(payload.educational_only || isRestricted),
        result_id: payloadResultId,
        profile_version: payloadVersion,
        mode: payload.mode || "deterministic",
        model_failed: Boolean(payload.model_failed),
        fallback_reason: payload.fallback_reason || "",
      };
    } else {
      const evalStale = Boolean(
        isRestricted ||
        (prevPayload.evaluation?.result_id && payloadResultId && prevPayload.evaluation.result_id !== payloadResultId)
      );
      nextPayload = {
        ...prevPayload,
        action: payload.action || prevPayload.action,
        search: payload.action === "search_funds" ? payload.search : prevPayload.search,
        evaluation: evalStale ? null : (prevPayload.evaluation || null),
        educational_only: Boolean(payload.educational_only || isRestricted),
        result_id: payloadResultId || prevPayload.result_id || "",
        profile_version: payloadVersion,
        mode: payload.mode || prevPayload.mode || "deterministic",
        model_failed: Boolean(payload.model_failed),
        fallback_reason: payload.fallback_reason || "",
      };
    }
  }

  saveSession({
    agentState,
    criterion: agentState.criterion || saved.criterion,
    ...(isReset ? { compareEducational: false } : payload?.action === "compare_funds" ? { compareEducational: Boolean(payload.educational_only || isRestricted) } : {}),
    lastAgentPayload: nextPayload,
    guide: { ...prevGuide, ...(nextStep != null ? { step: nextStep } : {}), answers: nextAnswers },
  });
  window.dispatchEvent(new CustomEvent(CONTEXT_EVENT, { detail: { source, agentState } }));
}

export function syncContextFromGuide(answers, step, evaluation = null) {
  const saved = readSession();
  const prevState = saved.agentState || {};
  const amtNum = !answers.amount_unknown && Number(answers.amount) > 0 ? Number(answers.amount) : null;
  const tgtNum = !answers.target_skipped && Number(answers.target) > 0 ? Number(answers.target) : null;
  const monNum = !answers.months_unknown && Number(answers.months) > 0 ? Math.round(Number(answers.months)) : null;
  const crit = Object.hasOwn(PRIORITIES, answers.criterion) ? answers.criterion : (prevState.criterion || "drawdown");

  const nextVer = Number(prevState.profile_version || 1) + 1;
  const isNoLoss = answers.risk_tolerance === "none";
  const isExplicitRisk = ["low", "moderate", "high"].includes(answers.risk_tolerance);
  const nextState = {
    ...prevState,
    goal: answers.goal_kind || prevState.goal || "",
    amount_rub: amtNum,
    amount_unknown: Boolean(answers.amount_unknown),
    target_rub: tgtNum,
    target_skipped: Boolean(answers.target_skipped),
    horizon_months: monNum,
    months_unknown: Boolean(answers.months_unknown),
    liquidity: answers.liquidity || prevState.liquidity || "",
    risk_tolerance: answers.risk_tolerance || prevState.risk_tolerance || "",
    criterion: crit,
    ...(isNoLoss ? { paused: true, educational_only: true } : isExplicitRisk ? { paused: false, educational_only: false } : {}),
    profile_version: nextVer,
  };

  let nextPayload = saved.lastAgentPayload || null;
  // A changed questionnaire supersedes the last automatic shortlist. Keep
  // manually selected funds separate so they can be restored for comparison.
  const manual = Array.isArray(prevState.manual_compare_ids) ? prevState.manual_compare_ids.map(String).slice(0, 5) : [];
  const wasGuide = String(prevState.result_id || "").startsWith("guide-");
  if (!evaluation && wasGuide) {
    Object.assign(nextState, {
      result_id: "", last_action: "", last_rate_pct: null, last_group: "",
      fund_ids: [], last_ordered_ids: [], focused_fund_id: "", last_search_ids: [],
    });
    nextPayload = null;
    setSelection(manual);
  }
  if (evaluation && step === 7) {
    const ranked = (nextState.paused ? [] : evaluation.ranked_funds || []).map(f => ({
      id: String(f.id),
      label: f.label,
      name: f.name,
      ticker: f.ticker,
      fee: f.fee,
      drawdown: f.drawdown,
      fee_text: f.fee_text,
      fee_date: f.fee_date,
      drawdown_text: f.drawdown_text,
      drawdown_months: f.drawdown_months,
      drawdown_date: f.drawdown_date,
      source: f.source,
      min_note: evaluation.fund_min_notes?.[f.id]?.text || "",
    }));
    const rids = ranked.map(f => f.id);
    if (rids.length && !nextState.paused && nextState.risk_tolerance !== "none") {
      nextState.fund_ids = rids;
      nextState.last_ordered_ids = rids;
      setSelection(rids);
    } else if (!rids.length) {
      nextState.fund_ids = [];
      nextState.last_ordered_ids = [];
      setSelection(manual);
    }
    const resId = `guide-${nextVer}`;
    nextState.result_id = resId;
    nextState.last_rate_pct = evaluation.rate?.cagr_percent ?? null;
    nextState.last_group = evaluation.recommended_group || "";
    nextState.last_action = "evaluate_goal";
    nextState.last_search_ids = [];
    nextState.focused_fund_id = "";
    nextPayload = {
      action: "evaluate_goal",
      educational_only: Boolean(nextState.educational_only),
      comparison: null,
      fund: null,
      result_id: resId,
      profile_version: nextVer,
      evaluation: {
        result_id: resId,
        profile_version: nextVer,
        status: evaluation.status,
        budget_rub: evaluation.budget_rub ?? amtNum,
        budget_availability_status: evaluation.budget_availability_status,
        preliminary: !amtNum || !monNum || !isExplicitRisk,
        rate_display: evaluation.rate?.cagr_display || "",
        rate_percent: evaluation.rate?.cagr_percent ?? null,
        rate_explanation: evaluation.rate?.explanation || "",
        recommended_group: evaluation.recommended_group,
        recommended_group_name: evaluation.recommended_group_name,
        criterion: evaluation.criterion,
        ranked_funds: ranked,
        considered_count: evaluation.considered_count,
        blocking_reason: evaluation.blocking_reason,
        adjustments: evaluation.adjustments || [],
      },
    };
  }

  saveSession({
    criterion: crit,
    agentState: nextState,
    lastAgentPayload: nextPayload,
    ...(isExplicitRisk || isNoLoss ? { compareEducational: isNoLoss } : {}),
  });
  window.dispatchEvent(new CustomEvent(CONTEXT_EVENT, { detail: { source: "guide", agentState: nextState } }));
}

export function syncContextFromCompare(
  fundIds,
  orderedIds,
  nextCriterion,
  comparisonData = null,
  { manual = true, educationalOnly = null } = {},
) {
  const saved = readSession();
  const prevState = saved.agentState || {};
  const cleanIds = [...new Set((fundIds || []).map(String).filter(Boolean))].slice(0, 5);
  const cleanOrdered = [...new Set((orderedIds || cleanIds).map(String).filter(Boolean))].slice(0, 5);
  const crit = Object.hasOwn(PRIORITIES, nextCriterion) ? nextCriterion : (prevState.criterion || "fee");
  const eduMode = typeof educationalOnly === "boolean"
    ? educationalOnly
    : isEducationalComparison();

  const nextState = {
    ...prevState,
    criterion: crit,
    fund_ids: cleanIds,
    last_ordered_ids: cleanOrdered,
    last_search_ids: [],
    focused_fund_id: "",
    ...(manual ? { manual_compare_ids: cleanIds } : {}),
    educational_only: Boolean(eduMode || prevState.paused || prevState.risk_tolerance === "none"),
    last_action: cleanIds.length >= 2 ? "compare_funds" : "compare_updated",
  };
  const prevGuide = saved.guide || {};
  const nextAnswers = { ...(prevGuide.answers || {}), criterion: crit };

  let nextPayload = saved.lastAgentPayload ? { ...saved.lastAgentPayload } : {};
  if (comparisonData && Array.isArray(comparisonData.ordered) && comparisonData.ordered.length >= 2) {
    nextPayload = {
      ...nextPayload,
      action: "compare_funds",
      educational_only: nextState.educational_only,
      comparison: {
        criterion: crit,
        ordered: comparisonData.ordered.map(f => ({
          id: String(f.id),
          label: f.label,
          name: f.name,
          fee_text: f.fee_text,
          fee_date: f.fee_date,
          drawdown_text: f.drawdown_text,
          drawdown_months: f.drawdown_months,
          drawdown_date: f.drawdown_date,
          source: f.source,
        })),
        headline: comparisonData.headline || "",
        tradeoffs: comparisonData.tradeoffs || [],
      },
    };
  } else if (cleanIds.length < 2) {
    nextPayload = {
      ...nextPayload,
      action: "compare_updated",
      educational_only: nextState.educational_only,
      comparison: null,
    };
  }

  setSelection(cleanIds);
  saveSession({
    criterion: crit,
    compareEducational: nextState.educational_only,
    agentState: nextState,
    lastAgentPayload: nextPayload,
    guide: { ...prevGuide, answers: nextAnswers },
  });
  window.dispatchEvent(new CustomEvent(CONTEXT_EVENT, {
    detail: { source: "compare", criterion: crit, fundIds: cleanIds, orderedIds: cleanOrdered, educationalOnly: nextState.educational_only },
  }));
}

export async function postJSON(path, body, signal) {
  const initData = window.Telegram?.WebApp?.initData || "";
  const response = await fetch(path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(initData ? { "X-Telegram-Init-Data": initData } : {}),
    },
    body: JSON.stringify(body),
    signal,
  });
  const data = await response.json();
  if (!response.ok && response.status !== 422) throw new Error(data.error || "Запрос не выполнен.");
  return data;
}

export function mountComparison(container, ids, {
  updateURL, initialCriterion = getCriterion(), mascot = false, chartFor, chatChart, summarize, onChatStatus, educationalOnly, manual = true,
} = {}) {
  let criterion = initialCriterion;
  let pending;
  let chatPendingCtrl = null;
  let chatSeq = 0;
  let displayedIds = ids;
  let explicitEdu = typeof educationalOnly === "boolean" ? educationalOnly : null;
  const resolveEdu = () => (explicitEdu !== null ? explicitEdu : isEducationalComparison());
  const chatKey = mascot ? `mr-fund-compare:${[...ids].sort().join(",")}` : "comparison";
  const inputId = mascot ? "mr-fund-comparison-question" : "contest-chat-input";
  let chat = readSession().chats?.[chatKey] || { messages: [] };
  const buttons = Object.entries(PRIORITIES).map(([id, label]) =>
    `<button class="contest-control" type="button" data-priority="${id}" aria-label="${label}" aria-pressed="false">${mascot ? (id === "fee" ? "Расходы" : "Просадка") : label}</button>`
  ).join("");
  container.innerHTML = `
    ${mascot ? "" : riskNotice}
    <div class="contest-edu-badge" data-educational-badge role="note"${resolveEdu() ? "" : " hidden"}>
      <strong>Учебное сравнение</strong>
      <span>Без рекомендации · Справочный разбор при ограничении риска</span>
    </div>
    ${mascot ? "" : `<div class="contest-mobile-jump" role="group" aria-label="Быстрый переход">
      <button class="contest-control" type="button" data-jump="funds">Фонды (${ids.length})</button>
      <button class="contest-control" type="button" data-jump="chat">Диалог</button>
    </div>`}
    <div class="contest-options" role="group" aria-label="Что для вас важнее">${buttons}</div>
    <div class="contest-columns">
      <div>
        <h3 data-section="funds" tabindex="-1">Что получаю и чем жертвую</h3>
        ${mascot ? '<button type="button" class="mf-jump" data-jump="chat">Задать вопрос ↓</button>' : ""}
        <div data-comparison-result aria-live="polite"></div>
        <details class="contest-share">
          <summary>Поделиться сравнением</summary>
          <p data-share-preview></p>
          <small>Только фонды и настройки сравнения. Без сумм, целей и переписки. При открытии показатели могут обновиться.</small>
          <button type="button" class="contest-control" data-copy disabled>Скопировать ссылку с настройками</button>
        </details>
        <span data-copy-status role="status"></span>
      </div>
      <div>
        <h3 data-section="chat" tabindex="-1">Вопросы о фондах</h3>
        ${mascot ? '<button type="button" class="mf-jump" data-jump="funds">К графику ↑</button>' : ""}
        <div class="contest-messages" data-messages role="log" aria-live="polite"></div>
        <div class="contest-options" data-followups hidden></div>
        <div class="contest-options">
          <button type="button" class="contest-control" data-message="Мне важнее расходы">Мне важнее расходы</button>
          <button type="button" class="contest-control" data-message="Что такое просадка?">Что такое просадка?</button>
        </div>
        <form class="contest-chat-form">
          <label for="${inputId}">Спросите о выбранных фондах</label>
          <div class="contest-chat-controls">
            <input id="${inputId}" name="question" maxlength="400" autocomplete="off">
            <button type="submit" class="contest-control">Отправить</button>
          </div>
        </form>
        <div data-chat-status role="status"></div>
      </div>
    </div>`;
  const eduBadge = container.querySelector("[data-educational-badge]");
  const result = container.querySelector("[data-comparison-result]");
  const messages = container.querySelector("[data-messages]");
  const form = container.querySelector("form");
  const status = container.querySelector("[data-chat-status]");
  const draftKey = mascot ? "mrFundComparisonDraft" : "chatDraft";
  form.elements.question.value = readSession()[draftKey] || "";

  function renderChat() {
    messages.innerHTML = chat.messages.map(({ role, message, brief, charts, sources, answerSource, origin }) => {
      const byline = origin ? `<small class="mf-source">${escapeHTML(origin)}</small>` : "";
      if (!mascot) return `<p><strong>${role === "user" ? "Вы" : "Мистер Тренд"}</strong> ${escapeHTML((brief || message).replaceAll("**",""))}${byline}${answerSources(sources, answerSource)}</p>${brief && brief !== message ? `<details><summary>Подробнее</summary>${escapeHTML(message)}</details>` : ""}`;
      const short = brief && brief !== message;
      return `<div class="contest-turn" data-role="${role === "user" ? "user" : "agent"}">
        <strong>${role === "user" ? "Вы" : mascot ? "Мистер Тренд" : "ФинМаяк"}</strong>
        ${escapeHTML((short ? brief : message).replaceAll("**",""))}
        ${mascot && charts?.length && chatChart ? chatChart(charts) : ""}
        ${short ? `<details><summary>Подробнее</summary>${escapeHTML(message.replaceAll("**",""))}</details>` : ""}
        ${byline}${answerSources(sources, answerSource)}</div>`;
    }).join("");
    if (!chat.messages.length) messages.textContent = "Спросите, чем различаются эти фонды или что означает показатель.";
    const choices = container.querySelector("[data-followups]");
    const items = chat.messages.at(-1)?.choices;
    choices.hidden = !Array.isArray(items) || !items.length;
    choices.innerHTML = choices.hidden ? "" : items.map(item =>
      `<button type="button" class="contest-control" data-message="${escapeHTML(item.message)}">${escapeHTML(item.label)}</button>`
    ).join("");
    messages.scrollTop = messages.scrollHeight;
  }

  let shareURL;
  const copy = container.querySelector("[data-copy]");
  const description = container.querySelector("[data-share-preview]");
  async function renderComparison(next, changeURL = false) {
    copy.disabled = true;
    description.textContent = "Проверяю данные…";
    container.querySelector("[data-copy-status]").textContent = "";
    criterion = next;
    for (const button of container.querySelectorAll("[data-priority]")) {
      button.setAttribute("aria-pressed", String(button.dataset.priority === criterion));
    }
    saveSession({ criterion });
    pending?.abort();
    const request = new AbortController();
    pending = request;
    result.setAttribute("aria-busy", "true");
    try {
      const data = await postJSON("/api/compare", { fund_ids: ids, criterion: next }, request.signal);
      if (request.signal.aborted) return;
      displayedIds = data.ordered.map(fund => fund.id);
      const eduNow = resolveEdu();
      if (eduBadge) eduBadge.hidden = !eduNow;
      syncContextFromCompare(ids, displayedIds, next, data, { manual, educationalOnly: eduNow });

      const comparable = new Set(data.comparable_ids);
      const firstTradeoff = data.tradeoffs.find(item => comparable.has(item.id));
      const tradeoffsById = new Map(data.tradeoffs.map(item => [item.id, item]));
      const minText = fund => fund.min_amount_verified && fund.min_amount != null
        ? `От ${fund.min_amount} ₽ (подтверждено)`
        : fund.min_amount != null
          ? `~${fund.min_amount} ₽ (ориентир 1 пая)`
          : "Нет данных";
      const plot = chartFor?.(data.ordered, next);
      result.innerHTML = `
        ${eduNow ? '<p class="contest-edu-inline"><strong>Учебное сравнение · Без рекомендации к покупке.</strong> Порядок зависит только от выбранного показателя.</p>' : ""}
        ${plot || buildMetricChartsHtml(data.ordered, next)}
        ${plot ? '<details class="contest-extra-details"><summary>Условия входа и различия фондов</summary>' : ""}
        <div class="contest-mini-matrix">
          <ul class="contest-fund-list">${data.ordered.map(fund => {
            const tr = tradeoffsById.get(fund.id);
            const starBadge = fund.stars ? `<span class="mr-fund-stars">${Number(fund.stars)}★</span>` : "";
            return `<li>
              <div style="display:flex;justify-content:space-between;gap:8px;align-items:baseline;flex-wrap:wrap;">
                <span>${plot ? escapeHTML(shortFundLabel(fund)) : `<a href="/funds/${escapeHTML(fund.id)}" title="${escapeHTML(fund.label)}">${escapeHTML(shortFundLabel(fund))}</a>`} ${starBadge}</span>
                <small>${escapeHTML(fund.kind)} · вход ${escapeHTML(minText(fund))}</small>
              </div>
              ${tr ? `<small class="contest-tradeoff-line">${escapeHTML(tr.gain)} ${escapeHTML(tr.sacrifice)}</small>` : ""}
              ${comparable.has(fund.id) ? "" : "<small>Недостаточно сопоставимых данных за 36 мес.</small>"}
            </li>`;
          }).join("")}</ul>
        </div>
        ${plot ? "</details>" : ""}
        ${!firstTradeoff ? `<p>${escapeHTML(data.headline)}</p>` : ""}
        <details class="contest-extra-details"><summary>Даты расчёта и точные цифры</summary>
          <ul class="contest-fund-list">${data.ordered.map(fund => `<li>
            <strong>${escapeHTML(shortFundLabel(fund))}</strong>: расходы ${escapeHTML(fund.fee_text)}${fund.fee_date ? ` (${escapeHTML(fund.fee_date)})` : ""} · просадка ${escapeHTML(fund.drawdown_text)}${fund.drawdown_date ? ` (${fund.drawdown_months} мес., ${escapeHTML(fund.drawdown_date)})` : ""}
          </li>`).join("")}</ul>
        </details>
        ${data.simple_example ? `<details class="contest-inline"><summary>Объясни по-простому</summary><p>${escapeHTML(data.simple_example)}</p></details>` : ""}
        ${data.warnings.map(warning => `<p class="contest-muted">${escapeHTML(warning)}</p>`).join("")}`;
      if (changeURL) updateURL?.(displayedIds, next);
      const periods = {"1y":"1 год","3y":"3 года","5y":"5 лет","all":"Вся история"};
      const period = new URLSearchParams(location.search).get("period") || readSession().period;
      if (displayedIds.every(id=>/^\d+$/.test(id)) && Object.hasOwn(PRIORITIES,next)) {
        shareURL = new URL(comparisonURL(displayedIds,next,{edu:eduNow}),location.origin);
        if (Object.hasOwn(periods,period)) shareURL.searchParams.set("period",period);
        description.textContent = [data.ordered.map(shortFundLabel).join(" и "),PRIORITIES[next],
          Object.hasOwn(periods,period) ? periods[period] : "",eduNow?"Учебный режим":""].filter(Boolean).join(" · ");
        copy.disabled = false;
      }
    } catch (error) {
      if (request.signal.aborted) return;
      result.replaceChildren();
      const retry = document.createElement("button");
      retry.className = "contest-control";
      retry.type = "button";
      retry.textContent = "Повторить сравнение";
      retry.onclick = () => renderComparison(next, changeURL);
      result.append("Данные сравнения временно недоступны. ", retry);
    } finally {
      if (pending === request) result.setAttribute("aria-busy", "false");
    }
  }

  async function sendMessage(text) {
    if (!text) return;
    chatPendingCtrl?.abort();
    const ctrl = new AbortController();
    chatPendingCtrl = ctrl;
    const seq = ++chatSeq;
    saveSession({ [draftKey]: form.elements.question.value });
    status.textContent = "Готовим ответ…";
    onChatStatus?.("pending");
    try {
      const options = await getContestOptions();
      const sessState = readSession().agentState || {};
      const sentVer = Number(sessState.profile_version || 1);
      const wasEdu = resolveEdu();
      const data = await postJSON("/api/agent", {
        message: text,
        state: {
          ...sessState,
          criterion,
          fund_ids: ids,
          last_ordered_ids: displayedIds,
          last_search_ids: [],
          last_action: "compare_funds",
        },
        offline: !shouldUseCloud(options),
        conversational: true,
        previous_answer: chat.messages.at(-1)?.brief || "",
        knowledge_ref: chat.messages.at(-1)?.knowledgeRef || "",
      }, ctrl.signal);
      if (ctrl.signal.aborted || seq !== chatSeq) return;
      const nextAgentState = data.state || {};
      if (nextAgentState.profile_version != null && Number(nextAgentState.profile_version) < sentVer) return;
      explicitEdu = null;
      syncContextFromAgent(nextAgentState, data, { source: "compare-chat" });
      chat = {
        context: { criterion: nextAgentState.criterion || criterion },
        messages: [...chat.messages, { role: "user", message: text }, {
          role: "agent", message: data.reply, brief: data.brief || summarize?.(data), origin: responseLabel(data), charts: data.charts, sources: data.sources,
          answerSource: data.answer_source, knowledgeRef: data.knowledge_ref, choices: data.quick_replies,
        }].slice(-30),
      };
      saveSession({ chats: { ...readSession().chats, [chatKey]: chat } });
      if (form.elements.question.value.trim() === text) {
        form.reset();
        saveSession({ [draftKey]: "" });
      }
      renderChat();
      onChatStatus?.("reply", summarize?.(data) || data.reply);
      status.textContent = "";
      const postEdu = isEducationalComparison();
      if (eduBadge) eduBadge.hidden = !postEdu;
      if ((nextAgentState.criterion && nextAgentState.criterion !== criterion) || wasEdu !== postEdu) {
        renderComparison(nextAgentState.criterion || criterion, true);
      }
    } catch {
      if (ctrl.signal.aborted || seq !== chatSeq) return;
      status.textContent = "Ответ временно недоступен. Повторите отправку.";
      onChatStatus?.("error");
    }
  }

  const onExternalSync = event => {
    if (!container.isConnected) {
      window.removeEventListener(CONTEXT_EVENT, onExternalSync);
      return;
    }
    if (event.detail?.source === "compare") return;
    explicitEdu = null;
    if (eduBadge) eduBadge.hidden = !resolveEdu();
    const nextCrit = event.detail?.agentState?.criterion;
    if (nextCrit && nextCrit !== criterion) {
      renderComparison(nextCrit, true);
    }
  };
  window.addEventListener(CONTEXT_EVENT, onExternalSync);

  container.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (button?.dataset.jump) {
      const heading = container.querySelector(`[data-section="${button.dataset.jump}"]`);
      heading?.focus({preventScroll:true});
      heading?.scrollIntoView({block:"start"});
    }
    if (button?.dataset.priority) renderComparison(button.dataset.priority, true);
    if (button?.dataset.message) {
      form.elements.question.value = button.dataset.message;
      sendMessage(button.dataset.message);
    }
    if (button?.hasAttribute("data-copy")) {
      if (!shareURL || copy.disabled) return;
      const url = shareURL;
      const label = container.querySelector("[data-copy-status]");
      (navigator.clipboard?.writeText(url.href) || Promise.reject()).then(() => {
        label.textContent = " Ссылка скопирована";
      }).catch(() => {
        label.textContent = " " + url.href;
      });
    }
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    sendMessage(form.elements.question.value.trim());
  });
  form.addEventListener("input", () => saveSession({ [draftKey]: form.elements.question.value }));
  renderChat();
  renderComparison(criterion);
}
