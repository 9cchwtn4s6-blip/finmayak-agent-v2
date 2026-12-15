import { CONTEXT_EVENT, comparisonURL, escapeHTML, getCriterion, isEducationalComparison, mountComparison, readSession, saveSession, setSelection, syncContextFromCompare } from "/static/finmayak-contest.js?v=20261213-telegram";

const boot = document.querySelector('script[data-page="app"]');
const app = document.getElementById("app");
const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
let page = JSON.parse(boot.textContent);
let scheduled = false;
let monitorStatus = null;
let checkingMonitor = false;
let lastMonitorPoll = 0;
const liveComponents = new Set(["main", "funds/index", "funds/show", "funds/compare", "contest/goal"]);

function refreshLabelText(status) {
  if (!status || status.fallback_active) {
    return status?.snapshot_date ? `Сохранённый каталог от ${status.snapshot_date}` : "";
  }
  const updated = [
    status.live_finmayak_updated ? "показатели ФинМаяка" : "",
    status.live_moex_updated ? "цены Мосбиржи" : "",
  ].filter(Boolean);
  return `${status.degraded ? "Последние доступные данные" : "Обновляемые данные"} · ${updated.join(" и ")}`;
}

function renderMonitorStatus() {
  const label = app.querySelector("[data-catalog-refresh-status]");
  const text = refreshLabelText(monitorStatus);
  if (label && label.textContent !== text) {
    label.textContent = text;
    label.hidden = !text;
  }
}

async function pollMonitor() {
  if (checkingMonitor || document.hidden || !liveComponents.has(page.component) || Date.now() - lastMonitorPoll < 1000) return;
  checkingMonitor = true;
  lastMonitorPoll = Date.now();
  const visibleURL = location.href;
  try {
    const activeIds = page.component === "funds/show" ? String(page.props.fund?.id || "")
      : page.component === "funds/compare" ? new URL(location.href).searchParams.get("funds") || "" : "";
    const query = activeIds ? `?funds=${encodeURIComponent(activeIds)}` : "";
    const initData = window.Telegram?.WebApp?.initData || "";
    const headers = initData ? { "X-Telegram-Init-Data": initData } : {};
    const response = await fetch(`/api/monitoring${query}`, { cache: "no-store", headers, signal: AbortSignal.timeout(6000) });
    if (!response.ok) return;
    monitorStatus = await response.json();
    renderMonitorStatus();
    if (location.href !== visibleURL || page.props.monitoringRevision === monitorStatus.revision) return;
    const entry = document.querySelector("script[data-finmayak-entry]").src;
    const { en: router } = await import(entry);
    if (location.href !== visibleURL) return;
    if (page.component === "contest/goal") {
      page = { ...page, props: { ...page.props, monitoringRevision: monitorStatus.revision } };
    } else {
      await new Promise(resolve => router.reload({ onFinish: resolve }));
    }
    window.dispatchEvent(new CustomEvent("finmayak:catalog-updated", { detail: monitorStatus }));
  } catch {
    // Keep the current screen if the local service is unavailable.
  } finally {
    checkingMonitor = false;
  }
}

function slot(key, tag = "div") {
  const node = document.createElement(tag);
  node.dataset.contestSlot = key;
  return node;
}

function guideLink() {
  const link = document.createElement("a");
  link.className = "contest-control contest-guide-link";
  link.href = "/guide";
  link.textContent = "Подобрать по моей цели";
  link.dataset.openAgentGoal = "";
  link.addEventListener("click", event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    window.dispatchEvent(new CustomEvent("finmayak:open-agent", { detail: { mode: "goal" } }));
  });
  return link;
}

const RETURN_LABELS = {
  "/compare": "Вернуться к сравнению",
  "/funds": "Вернуться к рейтингу",
  "/guide": "Вернуться к подбору",
  "/": "Вернуться на главную",
};

function createReturnLink(fundId) {
  const context = readSession().fundReturn;
  if (!context || context.fundId !== String(fundId)) return null;
  const target = new URL(context.url, location.origin);
  if (target.origin !== location.origin || !Object.hasOwn(RETURN_LABELS, target.pathname)) return null;
  const link = document.createElement("a");
  link.className = "contest-control contest-fund-return";
  link.href = target.pathname + target.search;
  link.textContent = RETURN_LABELS[target.pathname];
  link.addEventListener("click", event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const timeline = window.navigation;
    const previous = timeline?.entries().find(entry => entry.index === timeline.currentEntry?.index - 1);
    if (previous?.url === target.href) {
      event.preventDefault();
      history.back();
    }
  });
  return link;
}

function explainFund(props, key) {
  const content = slot(key);
  const panel = document.createElement("details");
  panel.className = "contest-inline";
  const fund = props.fund;
  const returnLink = createReturnLink(fund.id);
  if (returnLink) content.append(returnLink);
  if (props.monitoringQuote) content.append(marketPrice(props.monitoringQuote));
  content.append(panel);
  const group = (fund.rating_group || "").toLowerCase();
  const description = group.includes("облигац") ?
    "Внутри фонда облигации. Покупая пай, вы получаете долю в наборе долговых бумаг, цена которых может меняться." :
    group.includes("акций") ? "Пай даёт долю в портфеле акций. Результат зависит от того, как меняется стоимость компаний в портфеле." :
    group.includes("денежн") ? "Фонд размещает деньги на короткие сроки. Его результат зависит от краткосрочных ставок." :
    "Пай — доля в наборе активов фонда. Его стоимость меняется вместе со стоимостью активов.";
  const fee = fund.actual_ter_pct;
  const feeDate = fund.actual_ter_through;
  const drawdown = props.analytics?.windows?.["36"]?.max_drawdown;
  const date = props.analytics?.as_of;
  const annual = fund.returns?.find(item => item.period === "1y" && Number.isFinite(item.return_fraction));
  panel.innerHTML = `
    <summary>Объясни по-простому</summary>
    <div class="contest-explanation">
      <p>${description}</p>
      ${Number.isFinite(fee) ? `<p><strong>Фактические расходы ${number.format(fee)}% за год.</strong>
        Около ${number.format(fee * 1000)} ₽ на условные 100 000 ₽ при неизменной стоимости.
        Эти расходы уже отражены в стоимости пая.${feeDate ? ` Данные на ${escapeHTML(feeDate)}.` : ""}</p>` : ""}
      ${Number.isFinite(drawdown) && date ? `<p><strong>Историческая просадка ${number.format(drawdown * 100)}%.</strong>
        Это самое глубокое снижение от предыдущей вершины за 36 месяцев к ${escapeHTML(date)}.
        В будущем снижение может быть другим.</p>` : ""}
      ${annual ? `<p><strong>Доходность за год ${number.format(100 * annual.return_fraction)}%.</strong>
        Показатель описывает результат за 12 месяцев к ${escapeHTML(annual.as_of_date)}.
        На будущий результат повлияет изменение стоимости активов.</p>` : ""}
    </div>`;
  panel.lastElementChild.append(guideLink());
  return content;
}

function marketPrice(quote) {
  const section = document.createElement("section");
  section.className = "contest-market-price";
  section.dataset.monitoringQuote = "";
  const heading = document.createElement("h2");
  heading.textContent = quote.kind === "close" ? "Цена закрытия предыдущей сессии" : "Последняя доступная биржевая цена";
  const price = document.createElement("strong");
  price.textContent = `${number.format(quote.price)} ₽`;
  const source = document.createElement("small");
  source.textContent = `Мосбиржа · ${quote.as_of}`;
  section.append(heading, price, source);
  const history = (quote.history || []).filter(point => Number.isFinite(point.price));
  if (history.length > 1) {
    const low = Math.min(...history.map(point => point.price));
    const high = Math.max(...history.map(point => point.price));
    const chart = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    chart.setAttribute("viewBox", "0 0 360 70");
    chart.setAttribute("role", "img");
    chart.setAttribute("aria-label", `Динамика биржевой цены с ${history[0].as_of_date} по ${history.at(-1).as_of_date}`);
    const line = document.createElementNS(chart.namespaceURI, "polyline");
    line.setAttribute("points", history.map((point, index) =>
      `${4 + 352 * index / (history.length - 1)},${high === low ? 35 : 66 - 62 * (point.price - low) / (high - low)}`
    ).join(" "));
    line.setAttribute("fill", "none");
    line.setAttribute("stroke", "currentColor");
    line.setAttribute("stroke-width", "2");
    line.setAttribute("vector-effect", "non-scaling-stroke");
    chart.append(line);
    const range = document.createElement("small");
    range.textContent = `${history[0].as_of_date} — ${history.at(-1).as_of_date} · ${number.format(low)}–${number.format(high)} ₽`;
    section.append(chart, range);
  }
  return section;
}

function comparisonSlot(funds, key) {
  const section = slot(key);
  section.className = "contest-compare-slot";
  const params = new URLSearchParams(location.search);
  const isEdu = isEducationalComparison();
  const eduBanner = document.createElement("div");
  eduBanner.className = "contest-edu-badge";
  eduBanner.dataset.pageEducationalBadge = "";
  eduBanner.setAttribute("role", "note");
  eduBanner.hidden = !isEdu;
  eduBanner.innerHTML = "<strong>Учебное сравнение</strong> <span>Без рекомендации к покупке · Справочный разбор при ограничении риска</span>";
  section.append(eduBanner);

  const panel = document.createElement("details");
  panel.className = "contest-inline";
  panel.open = params.has("criterion") || params.get("edu") === "1" || isEdu;
  panel.innerHTML = '<summary>Объясни по-простому · сравнение и диалог</summary><div class="contest-card contest-comparison"></div>';
  section.append(panel);
  if (funds.length === 1) {
    syncContextFromCompare([String(funds[0].id)], [String(funds[0].id)], getCriterion(), null, { manual: true, educationalOnly: isEdu });
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "contest-control contest-last-fund";
    remove.textContent = "Убрать оставшийся фонд";
    remove.onclick = () => {
      syncContextFromCompare([], [], getCriterion(), null, { manual: true, educationalOnly: isEducationalComparison() });
      changeComparison([], "");
    };
    section.append(remove);
  }
  let mounted = false;
  function show() {
    if (!panel.open || mounted) return;
    mounted = true;
    mountComparison(panel.lastElementChild, funds.map(fund => fund.id), { updateURL: changeComparison, educationalOnly: isEducationalComparison() });
  }
  const onSync = () => {
    if (!section.isConnected) {
      window.removeEventListener(CONTEXT_EVENT, onSync);
      return;
    }
    eduBanner.hidden = !isEducationalComparison();
  };
  window.addEventListener(CONTEXT_EVENT, onSync);
  panel.addEventListener("toggle", show);
  show();
  return section;
}

async function changeComparison(ids, criterion) {
  const next = new URL(ids.length ? comparisonURL(ids, criterion, { edu: isEducationalComparison() }) : "/compare", location.href);
  const period = new URLSearchParams(location.search).get("period");
  if (period && ids.length) next.searchParams.set("period", period);
  setSelection(ids);
  if (next.href === location.href) return;
  const entry = document.querySelector("script[data-finmayak-entry]").src;
  try {
    const { en: router } = await import(entry);
    router.get(next.pathname + next.search, {}, { preserveScroll: true, preserveState: true, replace: true });
  } catch {
    location.assign(next);
  }
}

const PERIODS = { "1 год": "1y", "3 года": "3y", "5 лет": "5y", "Вся история": "all" };

function restorePeriod() {
  const query = new URLSearchParams(location.search);
  const value = query.get("period") || new URL(page.url, location.href).searchParams.get("period") || readSession().period;
  if (!Object.values(PERIODS).includes(value)) return;
  const button = [...app.querySelectorAll("main button[aria-pressed]")].find(node => PERIODS[node.textContent.trim()] === value);
  button?.click();
}

function update() {
  scheduled = false;
  const main = app.querySelector("main");
  const heading = main?.querySelector("h1");
  if (!heading) return;
  const compareIds = page.props.funds?.length > 0 && page.component === "funds/compare" ?
    page.props.funds.map(fund => String(fund.id)).sort().join(",") : "";
  const baseKey = page.component === "funds/compare" ? "compare:" + compareIds : new URL(page.url, location.href).pathname;
  const key = `${baseKey}:${page.props.monitoringRevision ?? 0}`;
  const active = main.querySelector("[data-contest-slot]");
  if (active?.dataset.contestSlot === key) {
    renderMonitorStatus();
    return;
  }
  const existingPanelOpen = active?.dataset.contestSlot?.startsWith(baseKey + ":") && active.querySelector("details")?.open;
  active?.remove();

  if (page.component === "main" || page.component === "funds/index") {
    const container = slot(key);
    container.className = "contest-guide-entry";
    container.append(guideLink());
    const catalogLink = page.component === "main" && main.querySelector('a[href="/funds"]');
    if (catalogLink) {
      container.classList.add("contest-home-entry");
      container.firstElementChild.insertAdjacentHTML("afterbegin", '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="13" r="9"/><circle cx="11" cy="13" r="4.5"/><path d="M11 13 21 3m-4 0v4h4"/></svg>');
      catalogLink.after(container);
    }
    else heading.after(container);
  }
  if (page.component === "funds/show" && page.props.fund) heading.after(explainFund(page.props, key));
  if (page.component === "funds/compare" && compareIds) {
    heading.parentElement.after(comparisonSlot(page.props.funds, key));
    restorePeriod();
  }
  const inserted = main.querySelector("[data-contest-slot]");
  if (inserted && liveComponents.has(page.component)) {
    const label = document.createElement("small");
    label.dataset.catalogRefreshStatus = "";
    label.className = "contest-catalog-status";
    label.hidden = true;
    inserted.prepend(label);
    if (existingPanelOpen && inserted.querySelector("details")) inserted.querySelector("details").open = true;
    renderMonitorStatus();
  }
}

function schedule() {
  if (scheduled) return;
  scheduled = true;
  requestAnimationFrame(update);
}

app.addEventListener("click", event => {
  const link = event.target.closest("a[href]");
  const source = new URL(location.href);
  if (link && Object.hasOwn(RETURN_LABELS, source.pathname)) {
    const target = new URL(link.href, source);
    const fundId = target.pathname.match(/^\/funds\/(\d+)$/)?.[1];
    if (target.origin === source.origin && fundId) {
      saveSession({ fundReturn: { fundId, url: source.pathname + source.search } });
    }
  }
  if (page.component !== "funds/compare") return;
  const label = event.target.closest("button")?.textContent.trim();
  if (!Object.hasOwn(PERIODS, label)) return;
  const url = new URL(location.href);
  url.searchParams.set("period", PERIODS[label]);
  saveSession({ period: PERIODS[label] });
  history.replaceState(history.state, "", url);
});
function syncPage(event) {
  page = event.detail.page;
  schedule();
  pollMonitor();
}

document.addEventListener("inertia:navigate", syncPage);
document.addEventListener("inertia:success", syncPage);
new MutationObserver(schedule).observe(app, { childList: true, subtree: true });
schedule();
pollMonitor();
setInterval(pollMonitor, 20000);
document.addEventListener("visibilitychange", pollMonitor);
