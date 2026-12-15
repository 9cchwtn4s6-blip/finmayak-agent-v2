import {
  CONTEXT_EVENT,
  answerSources,
  comparisonURL,
  escapeHTML,
  getContestOptions,
  getCriterion,
  isEducationalComparison,
  lossExample,
  mountComparison,
  pluralFunds,
  postJSON,
  readSession,
  responseLabel,
  riskNotice,
  saveSession,
  setSelection,
  shortFundLabel,
  shouldUseCloud,
  syncContextFromAgent,
  syncContextFromCompare,
} from "/static/finmayak-contest.js?v=20261213-telegram";

const ASSETS = "/static/mr-fund/";
const MAX_FUNDS = 5;
const TITLES = {
  start: "Выбор фонда",
  goal: "Подбор по цели",
  compare: "Сравнение фондов",
  explain: "Объясни по-простому",
  fund: "Фонд на этой странице",
};
const PRESENTER = {
  start: "На что вы копите? Помогу разобраться, какие фонды стоит сравнить",
  goal: "Начнём с ваших планов. Сумму и срок можно указать позже.",
  compare: "Выберите от двух до пяти фондов. Покажу, чем они отличаются.",
  explain: "Что хотите узнать о фондах? Можно спросить своими словами.",
  fund: "Покажу, что означают цифры из карточки фонда.",
};
const FIXED_RECORDINGS = {
  start: "Здравствуйте! Я помогу найти варианты в каталоге, понять цифры и сравнить фонды.",
  "question-1": "Какая у вас задача?",
  "question-2": "Сколько готовы вложить?",
  "question-3": "Какую сумму хотите получить?",
  "question-4": "На какой срок вкладываете?",
  "question-5": "Могут понадобиться деньги раньше срока?",
  "question-6": "Как отнесётесь к временному снижению стоимости?",
  "question-7": "Что для вас важнее?",
  offer: "Вот варианты, которые можно сравнить по вашим ответам.",
  no_match: "Для такой суммы и срока нужен слишком высокий темп роста. Попробуем пересчитать цель.",
};
const CHEVRON = '<span class="mr-fund-chevron" aria-hidden="true">›</span>';
const SHORTCUTS = ["Что такое пай?", "Что такое просадка?", "Как считаются расходы?", "Что означают звёзды?"];
const HINTS = [
  { text: "Есть цель и срок? Помогу найти фонды, которые стоит сравнить",
    label: "Подобрать фонд", target: "goal", gesture: "offer" },
  { text: "Два фонда на примете? Сравним их расходы и прошлые снижения цены.",
    label: "Сравнить фонды", target: "compare", gesture: "explain" },
  { text: "Что такое пай или просадка? Объясню на примере из каталога.",
    label: "Объясни по-простому", target: "explain", gesture: "explain" },
];
const FUND_HINT = { text: "Хотите понять, что значат цифры в этой карточке?",
  label: "Разобрать этот фонд", target: "fund", gesture: "explain" };
const motion = matchMedia("(prefers-reduced-motion: reduce)");
// Times in ms. A single flight starts immediately. Let the action list enter
// while the actor is landing, then keep the scene still during each question.
const timing = Object.freeze({flight:410, panel:160, page:215, line:175, shift:235, detailDelay:75});

// Decorative elements stay separate from the transparent, pre-rendered actor.
// The ribbons are scenery, never a plot of catalogue data.
const studio = `<div class="mf-studio" aria-hidden="true">
  <div class="mf-tint"></div><div class="mf-tint mf-mint"></div>
  <div class="mf-tint mf-blue"></div><div class="mf-tint mf-lilac"></div>
  <div class="mf-ribbons"></div>
  <div class="mf-light"></div>
</div>
<div class="mf-set" aria-hidden="true">
  <div class="mf-beacon"></div>
  <span class="mf-medal"></span><span class="mf-medal"></span>
  <i class="mf-glint"></i><i class="mf-glint"></i><i class="mf-glint"></i>
  <div class="mf-plinth"></div>
</div>`;

// Decode lightweight, pre-rendered stage layers off the click path.
if (!navigator.connection?.saveData) {
  for (const layer of ["amber","halo","floor","rub","pct","silk","mint","blue","lilac"]) {
    const img = new Image();
    img.fetchPriority = "low";
    img.src = ASSETS + "set-" + layer + ".webp";
    img.decode?.().catch(() => {});
  }
}
const root = document.createElement("div");
root.className = "mr-fund";
root.dataset.contestSlot = "mr-fund";
root.innerHTML = `
  <div class="mr-fund-dock">
  <button class="mr-fund-launcher" type="button" aria-label="Мистер Тренд" aria-haspopup="dialog" aria-controls="mr-fund-dialog" aria-expanded="false">
    <span class="mr-fund-actor" data-idle-mode="${motion.matches ? "static" : "animated"}" aria-hidden="true">
      <img alt="" src="${ASSETS}${motion.matches ? "standing.webp" : "idle.webp"}" width="240" height="240" loading="eager" decoding="async">
      <video playsinline muted preload="none" tabindex="-1" hidden></video>
    </span>
  </button>
  <aside class="mr-fund-bubble" aria-label="Подсказка Мистера Фонда" hidden>
    <p></p>
    <button class="mr-fund-bubble-action" type="button" aria-haspopup="dialog" aria-controls="mr-fund-dialog"></button>
    <button class="mr-fund-bubble-close" type="button" aria-label="Скрыть подсказки Мистера Фонда">
      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
        <path d="m6 6 12 12M18 6 6 18"/>
      </svg>
    </button>
  </aside>
  </div>
  <audio preload="none"></audio>
  <dialog class="mr-fund-dialog" id="mr-fund-dialog" aria-labelledby="mr-fund-name">
    <div class="mr-fund-panel">
    <header class="mr-fund-header">
      <div class="mr-fund-heading"><h2 id="mr-fund-name">Мистер Тренд</h2><p>Помощник по фондам ФинМаяка</p>
        <button type="button" class="mf-stage-toggle" aria-controls="mf-presenter" aria-expanded="true" aria-label="Свернуть персонажа" hidden>
          <svg width="14" height="14" aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m3 6 5 5 5-5"/></svg>
        </button>
      </div>
      <button class="mr-fund-voice" type="button" data-voice aria-pressed="false" aria-label="Озвучка ответов" aria-description="Также включает звук постукивания по стеклу">
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
          <path d="M11 5 6 9H3v6h3l5 4V5m4 5a3 3 0 0 1 0 4m3-7a7 7 0 0 1 0 10"/>
        </svg><i class="mf-wave" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></i><span>Озвучить</span>
      </button>
      <button type="button" class="mf-repeat" hidden data-repeat aria-label="Повторить озвучку">↻</button>
      <button class="mr-fund-close" type="button" data-close aria-label="Закрыть диалог">
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
          <path d="m6 6 12 12M18 6 6 18"/>
        </svg>
      </button>
    </header>
    <small class="mf-voice-status" role="status"></small>
    <div class="mr-fund-workspace">
      <div class="mr-fund-presenter" id="mf-presenter" data-state="ready">
        <div class="mf-scene-art">${studio}</div>
        <div class="mr-fund-stage"></div>
        <p class="mr-fund-presenter-text"></p>
      </div>
      <div class="mr-fund-main">
        <div class="mr-fund-toolbar" hidden>
          <button type="button" data-mode="start"><span aria-hidden="true">←</span> Все действия</button>
          <button type="button" data-switch-view hidden></button>
          <button type="button" data-edit-condition hidden></button>
        </div>
        <div class="mr-fund-scroll">
          <section class="mr-fund-content" aria-labelledby="mr-fund-mode-title"></section>
        </div>
        <div class="mr-fund-composer" hidden></div>
      </div>
    </div>
    <footer>${riskNotice}</footer>
    </div>
  </dialog>`;
document.body.append(root);

const dialog = root.querySelector("dialog");
let firstEntrance = true;
// Sample actual cadence instead of guessing from the phone's user agent.
// Only decorative movement is optional. Inputs and the actor remain live.
function sampleCadence() {
  if (motion.matches || document.hidden) return;
  const deltas = [];
  let prev;
  function sample(t) {
    if (motion.matches || document.hidden) return;
    if (prev) deltas.push(t-prev);
    prev = t;
    if (deltas.length < 16) return requestAnimationFrame(sample);
    const slow = deltas.filter(ms => ms > 24).length >= 6;
    if (!document.hidden) dialog.toggleAttribute("data-light", slow || !!navigator.connection?.saveData);
  }
  requestAnimationFrame(sample);
}
sampleCadence();
const risk = dialog.querySelector(".fm-risk");
const dock = root.querySelector(".mr-fund-dock");
const launcher = root.querySelector(".mr-fund-launcher");
const bubble = root.querySelector(".mr-fund-bubble");
const bubbleText = bubble.querySelector("p");
const bubbleAction = bubble.querySelector(".mr-fund-bubble-action");
const scroll = root.querySelector(".mr-fund-scroll");
const toolbar = root.querySelector(".mr-fund-toolbar");
const switchView = toolbar.querySelector("[data-switch-view]");
let chatScrollTop = null;
let chatController;
const content = root.querySelector(".mr-fund-content");
const composer = root.querySelector(".mr-fund-composer");
const actor = root.querySelector(".mr-fund-actor");
const presenter = root.querySelector(".mr-fund-presenter");
const stage = presenter.querySelector(".mr-fund-stage");
const stageToggle = dialog.querySelector(".mf-stage-toggle");
const panel = dialog.querySelector(".mr-fund-panel");
const stageArt = presenter.querySelector(".mf-set");
const presenterText = presenter.querySelector(".mr-fund-presenter-text");
let video = root.querySelector("video");
let stagedTablet = null;
const voiceButton = root.querySelector("[data-voice]");
const synth = window.speechSynthesis;
const audio = root.querySelector("audio");

let voiceEnabled = false;
let voiceSequence = 0;
let ttsController = null;
let ttsObjectUrl = null;
let currentLine = null;
let videoSequence = 0;
let catalogRequest;
let mode = "start";
let ids = [];
let criterion = getCriterion();
let compareOrigin = "manual";
let compareEducationalOverride = null;
let explainResetHandler = null;
let goalChanged = false;
let outcome;
let fundsById;
let hintsDismissed = readSession().mrFundHintsDismissed === true;
let hintIndex = 0;
let hintTimer;
let hintEndTimer;
let idleTimer;
const TAP_AFTER_IDLE = 12000;
const TAP_INTERVAL = 23000;
let lastActivity = performance.now();
let lastTap = -TAP_INTERVAL;
let activeClip = "";
let lastGesture = -Infinity;
let lastTyping = -Infinity;
const prefersWebpClips = (() => {
  const ua = navigator.userAgent || "";
  const isMobileUa = /iP(?:hone|ad|od)|Android|Mobile|Silk|Kindle/i.test(ua);
  const isAppleTouch = navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
  const isSafariOnly = /Safari/i.test(ua) && !/Chrome|Chromium|Edg|OPR|Firefox|FxiOS/i.test(ua);
  return matchMedia("(pointer: coarse)").matches || isMobileUa || isAppleTouch || isSafariOnly;
})();
const CLIP_DURATIONS = {
  inspect: 2000,
  reflect: 2250,
  bounce: 1626,
  celebrate: 2400,
  explain: 2400,
  guide: 2001,
  listen: 1876,
  nod: 1751,
  offer: 2600,
  question: 2200,
  "tablet-in": 1133,
  tablet: 3066,
  tap: 2274,
  think: 2400,
  wave: 2400,
  weigh: 2751,
  welcome: 2001,
};
let webpTimer = 0;
const webpPreload = new Map();
let lastInteractionKeyboard = false;
window.addEventListener("keydown", event => {
  if (!event.metaKey && !event.ctrlKey && !event.altKey) {
    lastInteractionKeyboard = true;
    root.removeAttribute("data-pointer-mode");
  }
}, { capture: true });
window.addEventListener("pointerdown", event => {
  lastInteractionKeyboard = false;
  if (event.pointerType !== "mouse") root.setAttribute("data-pointer-mode", "touch");
  else root.removeAttribute("data-pointer-mode");
}, { capture: true, passive: true });
window.addEventListener("touchstart", () => {
  lastInteractionKeyboard = false;
  root.setAttribute("data-pointer-mode", "touch");
}, { capture: true, passive: true });

let rotation = 0;
const gestureCycles = {
  dock: ["listen", "welcome", "bounce", "wave", "nod"],
  start: ["listen", "nod", "wave", "welcome"],
  goal: ["listen", "tablet", "nod", "guide", "tablet"],
  compare: ["weigh", "listen", "guide", "tablet"],
  explain: ["listen", "nod", "tablet", "guide"],
  fund: ["guide", "listen", "nod"],
};
let hintPath = location.pathname;
let serverOptions = {};

getContestOptions().then(opts => {
  serverOptions = opts || {};
  if (serverOptions.build_fingerprint) {
    root.dataset.buildFingerprint = serverOptions.build_fingerprint;
  }
});

function currentFund() {
  return location.pathname.match(/^\/funds\/(\d+)\/?$/)?.[1];
}

function currentReturnUrl() {
  return location.pathname + location.search;
}

function storedSelection() {
  const routeIds = location.pathname === "/compare" ? new URLSearchParams(location.search).get("funds") : null;
  try {
    const sess = readSession();
    const sessIds = sess.agentState?.manual_compare_ids?.length
      ? sess.agentState.manual_compare_ids
      : sess.agentState?.fund_ids;
    const lsRaw = localStorage.getItem("compare.funds.v1");
    const lsIds = lsRaw !== null ? JSON.parse(lsRaw) : null;
    const savedIds = routeIds !== null
      ? routeIds.split(",").filter(Boolean)
      : (Array.isArray(lsIds) ? lsIds : (sessIds || []));
    return Array.isArray(savedIds) ? [...new Set(savedIds.map(String))].slice(0, MAX_FUNDS) : [];
  } catch {
    return [];
  }
}

function loadCatalog() {
  if (!catalogRequest) {
    const request = fetch("/api/funds", { cache: "no-store" }).then(response => {
      if (!response.ok) throw new Error();
      return response.json();
    }).then(data => {
      if (request !== catalogRequest) return loadCatalog();
      fundsById = new Map(data.funds.map(fund => [String(fund.id), fund]));
      return data;
    }).catch(error => {
      if (request === catalogRequest) catalogRequest = null;
      throw error;
    });
    catalogRequest = request;
  }
  return catalogRequest;
}

window.addEventListener("finmayak:catalog-updated", () => {
  catalogRequest = null;
  if (!dialog.open || !["compare", "fund"].includes(mode)) return;
  const refresh = document.createElement("button");
  refresh.className = "mr-fund-link";
  refresh.type = "button";
  refresh.dataset.mode = mode;
  refresh.dataset.refreshCatalog = "";
  refresh.textContent = "Данные обновились. Показать свежие показатели";
  if (!content.querySelector("[data-refresh-catalog]")) content.prepend(refresh);
});

const sprite = actor.querySelector("img");

function syncIdleSprite() {
  if (!sprite) return;
  const still = motion.matches || document.hidden;
  const nextSrc = ASSETS + (still ? "standing.webp" : "idle.webp");
  if (sprite.getAttribute("src") !== nextSrc) sprite.src = nextSrc;
  actor.dataset.idleMode = still ? "static" : "animated";
}

function decodeWebpUrl(url) {
  let cached = webpPreload.get(url);
  if (!cached) {
    cached = new Promise(resolve => {
      const pre = new Image();
      pre.src = url;
      const done = () => resolve(true);
      if (typeof pre.decode === "function") pre.decode().then(done, () => pre.complete ? done() : resolve(false));
      else {
        pre.onload = done;
        pre.onerror = () => resolve(false);
      }
    });
    webpPreload.set(url, cached);
  }
  return cached;
}

if (prefersWebpClips && !motion.matches && !navigator.connection?.saveData) {
  decodeWebpUrl(ASSETS + "welcome.webp");
  decodeWebpUrl(ASSETS + "tablet-in.webp");
}

function waitVideoFrame(v, sequence) {
  return new Promise(resolve => {
    if (sequence !== videoSequence) return resolve(false);
    if (typeof v.requestVideoFrameCallback === "function") {
      let settled = false;
      const finish = ok => {
        if (settled) return;
        settled = true;
        resolve(ok && sequence === videoSequence);
      };
      v.requestVideoFrameCallback(() => finish(true));
      setTimeout(() => finish(v.readyState >= 2), 180);
    } else {
      requestAnimationFrame(() => resolve(sequence === videoSequence && v.readyState >= 2));
    }
  });
}

function stopAnimation(preserveFrame = false) {
  videoSequence += 1;
  clearTimeout(webpTimer);
  webpTimer = 0;
  activeClip = "";
  stagedTablet?.pause();
  stagedTablet = null;
  if (preserveFrame) {
    video.pause();
    return;
  }
  delete actor.dataset.clip;
  actor.classList.remove("is-playing");
  video.pause();
  video.hidden = true;
  syncIdleSprite();
}

async function animate(clip, loop = false) {
  if (motion.matches || document.hidden || !clip) return stopAnimation();
  if (clip === activeClip && clip !== "tap") return;
  stopAnimation(true);
  const sequence = videoSequence;
  activeClip = clip;
  lastGesture = performance.now();
  if (prefersWebpClips && sprite) {
    const webpUrl = ASSETS + clip + ".webp";
    const ok = await decodeWebpUrl(webpUrl);
    if (!ok || videoSequence !== sequence || motion.matches || document.hidden) {
      if (videoSequence === sequence) stopAnimation();
      return;
    }
    sprite.src = webpUrl;
    actor.dataset.clip = clip;
    if (clip === "tablet-in" && !loop) {
      webpTimer = setTimeout(() => {
        if (videoSequence === sequence && usesTablet()) animate("tablet", true);
        else if (videoSequence === sequence) stopAnimation();
      }, CLIP_DURATIONS["tablet-in"]);
    } else if (!loop) {
      webpTimer = setTimeout(() => {
        if (videoSequence === sequence) stopAnimation();
      }, CLIP_DURATIONS[clip] || 2200);
    }
    return;
  }
  const url = ASSETS + clip + ".webm";
  // Keep the previous pose until the next clip has decoded a frame.
  const current = video;
  const next = current.hidden ? current : document.createElement("video");
  next.playsInline = true;
  next.tabIndex = -1;
  next.defaultMuted = true;
  next.loop = loop;
  next.muted = clip !== "tap" || !voiceEnabled;
  next.volume = clip === "tap" ? .55 : 1;
  if (next.getAttribute("src") !== url) next.src = url;
  else next.currentTime = 0;
  try {
    try {
      await next.play();
    } catch (error) {
      if (sequence !== videoSequence || next.muted || error.name !== "NotAllowedError") throw error;
      next.muted = true;
      await next.play();
    }
    const ready = await waitVideoFrame(next, sequence);
    if (sequence !== videoSequence) {
      if (next !== video) next.pause();
      return;
    }
    if (!ready) return stopAnimation();
    if (next !== current) {
      current.replaceWith(next);
      video = next;
      bindActorVideo(next);
    }
    video.hidden = false;
    actor.dataset.clip = clip;
    actor.classList.add("is-playing");
  } catch {
    if (videoSequence === sequence) stopAnimation();
  }
}

function usesTablet() {
  return dialog.open ? ["goal", "compare", "explain"].includes(mode) : location.pathname === "/guide";
}

function playTablet() {
  if (!usesTablet() || activeClip === "tablet" || activeClip === "tablet-in" || motion.matches || document.hidden) return;
  animate("tablet-in");
  if (prefersWebpClips) {
    decodeWebpUrl(ASSETS + "tablet.webp");
    return;
  }
  // Decode the loop alongside the reveal. The outgoing frame stays on screen until the loop can play.
  stagedTablet = document.createElement("video");
  stagedTablet.playsInline = true;
  stagedTablet.defaultMuted = true;
  stagedTablet.muted = true;
  stagedTablet.loop = true;
  stagedTablet.tabIndex = -1;
  stagedTablet.preload = "auto";
  stagedTablet.src = ASSETS + "tablet.webm";
}

function speakWithMotion(clip) {
  if (mode === "goal" && clip === "question") { playTablet(); return; }
  if (mode === "compare" && clip === "explain") return animate("weigh");
  if (mode === "explain" && presenter.dataset.state === "ready" && clip === "explain") return playTablet();
  if (mode === "start") return animate("welcome");
  if (activeClip === "tablet-in" && presenter.dataset.state === "ready") return;
  animate(clip === "question" ? "listen" : clip);
}

// A voice line can end before the performer returns to the resting pose.
function finishSpeechMotion() {
  if (video.loop && activeClip !== "tablet") video.loop = false;
}

function bindActorVideo(current) {
  current.addEventListener("ended", async () => {
    if (video !== current) return;
    if (activeClip !== "tablet-in" || !usesTablet() || !stagedTablet) {
      stopAnimation();
      return;
    }
    const sequence = videoSequence;
    const next = stagedTablet;
    try {
      await next.play();
      await waitVideoFrame(next, sequence);
      if (sequence !== videoSequence || !usesTablet()) {
        next.pause();
        return;
      }
      current.replaceWith(next);
      video = next;
      stagedTablet = null;
      activeClip = "tablet";
      actor.dataset.clip = "tablet";
      bindActorVideo(next);
    } catch {
      if (sequence === videoSequence) stopAnimation();
    }
  });
  current.addEventListener("error", () => {
    if (video === current) stopAnimation();
  });
}

bindActorVideo(video);
motion.addEventListener("change", () => {
  syncIdleSprite();
  if (motion.matches) stopAnimation();
});
syncIdleSprite();

let activeAudioCancel = null;

function clearAudioElement() {
  const prevCancel = activeAudioCancel;
  activeAudioCancel = null;
  if (!audio.paused) audio.pause();
  audio.onended = null;
  audio.onerror = null;
  audio.removeAttribute("src");
  if (ttsObjectUrl) {
    URL.revokeObjectURL(ttsObjectUrl);
    ttsObjectUrl = null;
  }
  prevCancel?.();
}

const voiceStatus = dialog.querySelector(".mf-voice-status");
const repeatVoice = dialog.querySelector("[data-repeat]");
function showPlayback(playing, sequence) {
  if (sequence !== voiceSequence) return;
  const active = voiceEnabled && playing;
  voiceButton.toggleAttribute("data-playing", active);
  voiceButton.querySelector("span").textContent = active ? "Стоп" : voiceEnabled ? "Звук вкл." : "Озвучить";
  voiceButton.title = voiceEnabled ? "Выключить озвучку" : "Включить озвучку";
}
repeatVoice.onclick = () => { if (currentLine) speak(currentLine.text,currentLine); };
async function localVoice(text, sequence) {
  if (sequence !== voiceSequence || !voiceEnabled) return false;
  const played = await playBrowserSpeech(text,sequence);
  if (!played && sequence === voiceSequence) voiceStatus.textContent = "Доступен только текст";
  return played;
}
function stopVoice() {
  voiceStatus.textContent = "";
  repeatVoice.hidden = true;
  voiceSequence += 1;
  showPlayback(false, voiceSequence);
  ttsController?.abort();
  ttsController = null;
  clearAudioElement();
  if (synth?.speaking || synth?.pending) synth.cancel();
}

function stageState(state, text) {
  presenter.dataset.state = state;
  if (presenterText.textContent === text) return;
  presenterText.textContent = text;
  replayEnter(presenterText);
}

function waitForReply() {
  stopVoice();
  if (usesTablet()) playTablet();
  else animate("think", true);
  stageState("listening", "Проверяю данные…");
}

function playAudioUrl(url, sequence) {
  return new Promise(resolve => {
    if (voiceSequence !== sequence || !voiceEnabled) return resolve(false);
    let settled = false;
    const finish = ok => {
      if (settled) return;
      settled = true;
      audio.onplaying = audio.onwaiting = null;
      showPlayback(false, sequence);
      if (activeAudioCancel === cancelFn) activeAudioCancel = null;
      resolve(ok);
    };
    const cancelFn = () => finish(false);
    activeAudioCancel = cancelFn;
    audio.src = url;
    audio.onplaying = () => showPlayback(true, sequence);
    audio.onwaiting = () => showPlayback(false, sequence);
    audio.onended = () => finish(true);
    audio.onerror = () => finish(false);
    audio.play().catch(() => finish(false));
  });
}

function playBrowserSpeech(text, sequence) {
  return new Promise(resolve => {
    const voices = voiceEnabled && synth
      ? synth.getVoices().filter(voice => voice.localService && /^ru(?:-|$)/i.test(voice.lang))
      : [];
    if (!text || !voices.length) return resolve(false);
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "ru-RU";
    utterance.voice = voices.find(voice => /pavel/i.test(voice.name)) || voices[0];
    utterance.onstart = () => showPlayback(true, sequence);
    utterance.onend = () => { showPlayback(false, sequence); resolve(true); };
    utterance.onerror = () => { showPlayback(false, sequence); resolve(false); };
    synth.speak(utterance);
  });
}

function splitTtsSegments(text, maxLen = 1800) {
  const clean = String(text ?? "").trim();
  if (!clean) return [];
  if (clean.length <= 2990) return [clean];
  const paragraphs = clean.split(/\n+/).map(s => s.trim()).filter(Boolean);
  const units = [];
  for (const para of paragraphs) {
    if (para.length <= maxLen) {
      units.push(para);
      continue;
    }
    const sentences = para.split(/(?<=[.!?…])\s+/).filter(Boolean);
    for (const s of sentences) {
      if (s.length <= maxLen) {
        units.push(s);
      } else {
        const words = s.split(/\s+/).filter(Boolean);
        let buf = "";
        for (const w of words) {
          const cand = buf ? `${buf} ${w}` : w;
          if (cand.length <= maxLen) buf = cand;
          else {
            if (buf) units.push(buf);
            buf = w.length > maxLen ? w.slice(0, maxLen) : w;
            if (w.length > maxLen) {
              for (let off = maxLen; off < w.length; off += maxLen) {
                units.push(w.slice(off, off + maxLen));
              }
              buf = "";
            }
          }
        }
        if (buf) units.push(buf);
      }
    }
  }
  const segments = [];
  let acc = "";
  for (const u of units) {
    const cand = acc ? `${acc} ${u}` : u;
    if (cand.length <= maxLen) acc = cand;
    else {
      if (acc) segments.push(acc);
      acc = u;
    }
  }
  if (acc) segments.push(acc);
  return segments;
}

async function speak(text, { clip = "explain", exactId = null } = {}) {
  stopVoice();
  const cleanText = String(text ?? "").replaceAll("**", "").trim();
  currentLine = { text: cleanText, clip, exactId };
  const sequence = voiceSequence;

  if (!voiceEnabled) {
    speakWithMotion(clip);
    return;
  }

  repeatVoice.hidden = !cleanText;
  // Static MP3 shortcut ONLY for its exact fixed prompt text
  if (exactId && FIXED_RECORDINGS[exactId] && cleanText === FIXED_RECORDINGS[exactId]) {
    speakWithMotion(clip, true);
    if (!await playAudioUrl(`${ASSETS}voice-${exactId}.mp3`, sequence)) await localVoice(cleanText,sequence);
    if (voiceSequence === sequence) finishSpeechMotion();
    return;
  }

  if (!cleanText) {
    speakWithMotion(clip);
    return;
  }

  // Full text <= 2990 chars checks manifest 1:1 in one call; longer replies segment sequentially with ZERO silent truncation!
  const segments = splitTtsSegments(cleanText, 1800);
  speakWithMotion(clip, true);
  for (const segText of segments) {
    if (voiceSequence !== sequence || !voiceEnabled) break;
    const ctrl = new AbortController();
    ttsController = ctrl;
    const timeout = setTimeout(()=>ctrl.abort(),12000);
    try {
      const resp = await fetch("/api/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: segText }),
        signal: ctrl.signal,
      });
      if (voiceSequence !== sequence || ctrl.signal.aborted || !voiceEnabled) break;
      const ct = resp.headers.get("content-type") || "";
      if (resp.ok && ct.includes("audio/")) {
        const blob = await resp.blob();
        if (voiceSequence !== sequence || !voiceEnabled) break;
        clearAudioElement();
        ttsObjectUrl = URL.createObjectURL(blob);
        if (!await playAudioUrl(ttsObjectUrl, sequence)) await localVoice(segText,sequence);
        if (voiceSequence === sequence) clearAudioElement();
        continue;
      }
      if (resp.ok) {
        const meta = await resp.json();
        if (voiceSequence !== sequence || !voiceEnabled) break;
        if (meta.available && meta.url) {
          if (!await playAudioUrl(meta.url, sequence)) await localVoice(segText,sequence);
          continue;
        }
      }
      if (!await localVoice(segText,sequence)) break;
    } catch {
      if (!await localVoice(segText,sequence)) break;
    } finally {
      clearTimeout(timeout);
      if (ttsController === ctrl) ttsController = null;
    }
  }
  if (voiceSequence === sequence) finishSpeechMotion();
}

voiceButton.addEventListener("click", () => {
  voiceEnabled = !voiceEnabled;
  voiceButton.setAttribute("aria-pressed", String(voiceEnabled));
  showPlayback(false, voiceSequence);
  if (!voiceEnabled) {
    stopVoice();
    finishSpeechMotion();
    return;
  }
  if (currentLine) speak(currentLine.text, currentLine);
});

function scheduleHint(delay) {
  clearTimeout(hintTimer);
  if (!hintsDismissed && !document.hidden && !dialog.open) hintTimer = setTimeout(showHint, delay);
}

let lastWave = -16000;
function triggerHoverWave() {
  if (dialog.open || usesTablet() || document.hidden || motion.matches || !bubble.hidden || activeClip) return;
  const now = performance.now();
  if (now - lastWave < 16000) return;
  lastWave = now;
  animate("wave");
}
// Touch and a quick mouse click should not start a wave just before the flight.
let hoverTimer;
launcher.addEventListener("pointerenter", event => {
  if (event.pointerType === "mouse") hoverTimer = setTimeout(triggerHoverWave, 160);
}, { passive: true });
launcher.addEventListener("pointerleave", () => clearTimeout(hoverTimer));

// A single scheduler owns idle gestures. The breathing sprite covers the rests between clips.
function scheduleIdleMotion() {
  clearTimeout(idleTimer);
  if (document.hidden || motion.matches) return;
  idleTimer = setTimeout(() => {
    if (document.hidden || motion.matches) return;
    const time = performance.now();
    const resting = !activeClip && bubble.hidden;
    if (resting && !dialog.open && !usesTablet() && time - lastActivity >= TAP_AFTER_IDLE &&
        time - lastTap >= TAP_INTERVAL && !launcher.matches(":hover, :focus-visible")) {
      lastTap = time;
      animate("tap");
    } else if (resting && time - lastGesture > (dialog.open ? 4900 : 6500)) {
      const scene = dialog.open ? mode : usesTablet() ? "goal" : "dock";
      const cycle = gestureCycles[scene] || gestureCycles.dock;
      const waiting = dialog.open && presenter.dataset.state === "listening";
      const next = waiting ? "tablet" : cycle[rotation++ % cycle.length];
      if (next === "tablet") playTablet();
      else animate(next);
    }
    scheduleIdleMotion();
  }, 850);
}

dialog.addEventListener("input", event => {
  const now = performance.now();
  if (event.target.matches("input") && now - lastTyping > 2500 && presenter.dataset.state !== "listening") {
    lastTyping = now;
    if (mode === "goal") playTablet();
    else if (!activeClip) animate("listen");
  }
});
dialog.addEventListener("click", event => {
  const option = event.target.closest("[data-plot]");
  if (option) {
    const graph = option.closest(".mf-graph");
    selectPlot(graph, option.dataset.plot);
    if (!dialog.hasAttribute("data-compact")) animate("inspect");
    return;
  }
  if (event.target.closest(".fm-risk")) return;
  if (event.target.closest(".fm-loss summary") && !dialog.hasAttribute("data-compact")) animate("inspect");
  else if (event.target.closest("[data-priority], [data-chart-metric]")) animate("weigh");
  else if (event.target.closest("summary") && !activeClip) animate("guide");
});

function hideHint() {
  clearTimeout(hintEndTimer);
  bubble.hidden = true;
}

function finishHint() {
  if (bubble.matches(":hover") || bubble.contains(document.activeElement)) {
    hintEndTimer = setTimeout(finishHint, 2000);
    return;
  }
  hideHint();
  scheduleHint(14000);
}

function showHint() {
  if (hintsDismissed || dialog.open || usesTablet() || document.hidden) return;
  const queue = currentFund() ? [FUND_HINT, ...HINTS] : HINTS;
  const hint = queue[hintIndex];
  if (!hint) return;
  if (activeClip === "tap") {
    scheduleHint(2100);
    return;
  }
  if (bubble.matches(":hover") || bubble.contains(document.activeElement)) {
    scheduleHint(2000);
    return;
  }
  bubbleText.textContent = hint.text;
  bubbleAction.textContent = hint.label;
  bubbleAction.dataset.mode = hint.target;
  bubble.hidden = false;
  animate(hint.gesture);
  hintIndex += 1;
  hintEndTimer = setTimeout(finishHint, 8000);
}

function dismissHints() {
  if (hintsDismissed) return;
  hintsDismissed = true;
  clearTimeout(hintTimer);
  hideHint();
  saveSession({ mrFundHintsDismissed: true });
}

scheduleHint(850);
scheduleIdleMotion();
playTablet();
for (const event of ["pointermove", "pointerdown", "keydown", "scroll"]) {
  window.addEventListener(event, () => { lastActivity = performance.now(); }, { passive: true, capture: true });
}
motion.addEventListener("change", () => {
  scheduleIdleMotion();
  if (!motion.matches) playTablet();
});
document.addEventListener("visibilitychange", () => {
  syncIdleSprite();
  if (document.hidden) {
    stopVoice();
    clearTimeout(hintTimer);
    clearTimeout(idleTimer);
    hideHint();
    stopAnimation();
  } else {
    lastActivity = performance.now();
    scheduleHint(1600);
    scheduleIdleMotion();
    playTablet();
  }
});
bubble.querySelector(".mr-fund-bubble-close").addEventListener("click", () => {
  dismissHints();
  stopAnimation();
  if (lastInteractionKeyboard) launcher.focus({ preventScroll: true });
  else {
    if (document.activeElement === launcher) launcher.blur();
    requestAnimationFrame(() => {
      if (!lastInteractionKeyboard && document.activeElement === launcher) launcher.blur();
    });
  }
});
bubbleAction.addEventListener("click", () => openDialog(bubbleAction.dataset.mode));

const ACTION_ICONS = {
  goal: `<defs>
    <linearGradient id="mf-coral" x2=".8" y2="1"><stop stop-color="#ff9d73"/><stop offset=".48" stop-color="#ff5742"/><stop offset="1" stop-color="#cf241f"/></linearGradient>
    <linearGradient id="mf-ivory" x2=".5" y2="1"><stop stop-color="white"/><stop offset="1" stop-color="#ffd4bc"/></linearGradient></defs>
    <g transform="rotate(-13 25 26)"><ellipse cx="22" cy="28" rx="18" ry="20" fill="#b83222"/>
      <ellipse cx="25" cy="27" rx="18" ry="20" fill="url(#mf-coral)"/>
      <ellipse cx="25" cy="27" rx="14" ry="15.7" fill="url(#mf-ivory)"/>
      <ellipse cx="25" cy="27" rx="10" ry="11" fill="url(#mf-coral)"/>
      <ellipse cx="25" cy="27" rx="6" ry="6.8" fill="url(#mf-ivory)"/>
      <ellipse cx="25" cy="27" rx="3" ry="3.3" fill="#cf3526"/></g>
    <path d="M25 27 42 10" stroke="#812417" stroke-width="3.6" stroke-linecap="round"/>
    <path d="M25 26 42 9" stroke="#ffcb67" stroke-width="2.2" stroke-linecap="round"/>
    <path d="M37 14V8l7-6v6l6 1-7 6z" fill="#f3a229"/><path d="M37 14V8l7-6v6z" fill="#ffe59a"/>`,
  compare: `<defs><linearGradient id="mf-blue" x2=".84" y2="1"><stop stop-color="#91dfff"/><stop offset=".45" stop-color="#549cf6"/><stop offset="1" stop-color="#4352cd"/></linearGradient></defs>
    <path d="m3 38 27-9 19 8-27 11z" fill="#c6d9fc" stroke="#b3ccef" stroke-linejoin="round"/>
    <g fill="url(#mf-blue)">
    ${[[7,21,17],[20,12,30],[33,4,33]].map(([x,y,h]) => `<g transform="translate(${x} ${y})">
      <path d="M0 3 6 0 12 3v${h}l-6 3-6-3z"/><path d="M6 6 12 3v${h}l-6 3z" fill="#21319b" opacity=".44"/>
      <path d="M0 3 6 0 12 3 6 6z" fill="#a2e3ff"/><path d="M6 6v${h}" stroke="#c9f3ff" opacity=".5"/></g>`).join("")}</g>`,
  explain: `<defs><linearGradient id="mf-lilac" x2=".7" y2="1"><stop stop-color="#f8beff"/><stop offset=".45" stop-color="#bc85fc"/><stop offset="1" stop-color="#7845ca"/></linearGradient></defs>
    <g transform="rotate(8 33 33)"><rect x="15" y="12" width="32" height="27" rx="10" fill="#7843c7"/>
      <path d="m32 38 10 7-1-11" fill="#7843c7"/></g>
    <g transform="rotate(-9 22 22)"><rect x="4" y="7" width="36" height="29" rx="12" fill="url(#mf-lilac)"/>
      <path d="m12 32-2 10 12-8" fill="#9561dd"/>
      <path d="M7 17Q9 9 17 9h11" stroke="white" opacity=".45" stroke-width="2" stroke-linecap="round"/>
      <g fill="white"><circle cx="14" cy="22" r="2.5"/><circle cx="22" cy="22" r="2.5"/><circle cx="30" cy="22" r="2.5"/></g></g>`,
  fund: '<rect x="9" y="6" width="32" height="40" rx="7" fill="#ffb751"/><path d="M16 17h18M16 24h18M16 31h9" stroke="white" stroke-width="3" stroke-linecap="round"/>',
};
function action(label, copy, target) {
  return `<button class="mr-fund-action" type="button" data-mode="${target}">
    <span class="mf-symbol"><svg viewBox="0 0 52 52" fill="none" aria-hidden="true">${ACTION_ICONS[target]}</svg></span>
    <span><strong>${label}</strong><small>${copy}</small></span>${CHEVRON}</button>`;
}

function selectionEvidence(evaluation) {
  const steps = evaluation.rule_trace || [];
  const notes = evaluation.missing_data_notes || [];
  const alt = evaluation.selection_explanation?.closest_alternative;
  const alternative = alt?.why_not ? `<details class="mr-fund-evidence"><summary>Почему не ${escapeHTML(alt.label)}?</summary>
    <p>${escapeHTML(alt.why_not)}</p>${/^\d+$/.test(alt.id) ? `<a href="/funds/${alt.id}">Проверить карточку</a>` : ""}</details>` : "";
  if (!steps.length && !notes.length) return alternative;
  return `${alternative}<details class="mr-fund-evidence">
    <summary>Как получился подбор</summary>
    ${evaluation.snapshot_date ? `<p>Снимок каталога ФинМаяка от ${escapeHTML(evaluation.snapshot_date)}.</p>` : ""}
    ${steps.length ? `<ol>${steps.map(step => `<li>${escapeHTML(step)}</li>`).join("")}</ol>` : ""}
    ${notes.length ? `<ul>${notes.map(note => `<li>${escapeHTML(note)}</li>`).join("")}</ul>` : ""}
  </details>`;
}

function fundEvidence(fund, returnEvidence) {
  const metrics = [
    ["Фактические расходы за год", fund.fee_text, fund.fee_date],
    [fund.drawdown_months ? `Историческая просадка за ${Number(fund.drawdown_months)} мес.` : "Историческая просадка", fund.drawdown_text, fund.drawdown_date],
    returnEvidence
      ? [returnEvidence.label, returnEvidence.text, returnEvidence.date]
      : ["Историческая доходность за 12 мес.", fund.annual_return_text, fund.return_date],
  ];
  return `<div class="mr-fund-result-summary" data-fund-evidence>
    <strong>${escapeHTML(fund.label)}</strong>
    <dl class="mr-fund-figures">
      ${metrics.map(([label, value, date]) => `<div><dt>${escapeHTML(label)}</dt><dd>${escapeHTML(value || "Нет данных")}${date && value !== "Нет данных" ? `<small>На ${escapeHTML(date)}</small>` : ""}</dd></div>`).join("")}
    </dl>
    <a class="mr-fund-link" href="/funds/${encodeURIComponent(fund.id)}">Сверить в карточке фонда</a>
  </div>`;
}

function showStart() {
  content.insertAdjacentHTML("beforeend", `
    <p class="mf-welcome">С чего начнём?</p>
    <form class="mr-fund-chat mr-fund-start-form" data-start-chat>
      <div>
        <input id="mr-fund-start-question" aria-label="Ваш вопрос о фондах" name="question" maxlength="400" autocomplete="off" placeholder="Задайте свой вопрос" enterkeyhint="send">
        <button class="mr-fund-primary" type="submit">Спросить</button>
      </div>
    </form>
    <button type="button" class="mf-example" data-example>Коплю на квартиру, деньги могут понадобиться раньше</button>
    <div class="mr-fund-actions">
      ${action("Подобрать по цели", "7 вопросов о ваших планах и риске", "goal")}
      ${action("Сравнить фонды", "Расходы фонда и падения цены пая", "compare")}
      <button type="button" class="mr-fund-action" data-mode="compare">
        <span class="mf-symbol"><svg viewBox="0 0 52 52" fill="none" aria-hidden="true" focusable="false">
          <g stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4.5 31h13l-1.8 15h-9.4z" fill="#e9f3ff"/><path d="M7.2 31c.4 3.4 1.8 5.1 3.8 5.1s3.4-1.7 3.8-5.1"/>
            <path d="M19.5 25h13l-1.8 21h-9.4z" fill="#f0e9ff"/><path d="M22.2 25c.4 3.4 1.8 5.1 3.8 5.1s3.4-1.7 3.8-5.1"/>
            <path d="M34.5 31h13l-1.8 15h-9.4z" fill="#e8f7ef"/><path d="M37.2 31c.4 3.4 1.8 5.1 3.8 5.1s3.4-1.7 3.8-5.1"/>
          </g>
          <g fill="#fff8e8" stroke="#d89a42" stroke-width="1.5">
            <ellipse cx="11" cy="23" rx="3.5" ry="5"/><ellipse cx="26" cy="16" rx="3.5" ry="5"/><ellipse cx="41" cy="23" rx="3.5" ry="5"/>
          </g>
          <path d="m6 11 3 3 6-7M21 5l3 3 6-6M36 11l3 3 6-7" stroke="#3a9b68" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
        </svg></span>
        <span><strong>Собрать портфель из двух и более фондов</strong><small>Диверсификация инвестиций</small></span>${CHEVRON}
      </button>
      ${action("Объясни по-простому", "Что такое пай, просадка и рейтинг", "explain")}
      <a class="mr-fund-action mf-telegram-action" href="https://t.me/share/url?url=${encodeURIComponent(location.href)}&text=${encodeURIComponent("Хочу обсудить подбор фондов в ФинМаяке")}" target="_blank" rel="noopener noreferrer">
        <span class="mf-symbol" aria-hidden="true">✈</span><span><strong>Общение в Telegram</strong><small>Поделиться ФинМаяком и начать обсуждение</small></span>${CHEVRON}
      </a>
      ${currentFund() ? action("Разобрать этот фонд", "Показатели карточки и что они значат", "fund") : ""}
    </div>
    <details class="mr-fund-evidence mr-fund-method">
      <summary>На чём основан подбор</summary>
      <ol>
        <li>Уточняю срок, готовность к колебаниям и нужен ли доступ к деньгам раньше.</li>
        <li>По этим условиям проверяю, какие группы фондов можно рассмотреть и что известно о минимальной сумме.</li>
        <li>Учитываю расходы, прошлые снижения цены, рейтинг и управляющую компанию. Выбранные варианты сортирую по вашему приоритету.</li>
      </ol>
      <p>ИИ разбирает вопрос. Фильтры, порядок фондов и цифры проверяет сервер.</p>
    </details>`);
  const startForm = content.querySelector("[data-start-chat]");
  content.querySelector("[data-example]").onclick = event => {
    startForm.elements.question.value = event.currentTarget.textContent;
    startForm.elements.question.focus();
    startForm.elements.question.setSelectionRange(0,0);
  };
  startForm.onsubmit = event => {
    event.preventDefault();
    const text = startForm.elements.question.value.trim();
    if (!text) return;
    saveSession({ mrFundDraft: text });
    show("explain", { initialMessage: text });
  };
}

// Fetch the guide module during a quiet moment, without starting an evaluation.
const prepareGuide = () => import("/static/finmayak-guide.js");
if (!navigator.connection?.saveData) {
  const warm = () => { if (!document.hidden) prepareGuide().catch(() => {}); };
  if (window.requestIdleCallback) requestIdleCallback(warm);
  else setTimeout(warm, 1200);
}
function showGoal() {
  const guide = document.createElement("finmayak-goal");
  guide.setAttribute("embedded", "");
  content.append(guide);
  prepareGuide().catch(() => {
    if (guide.isConnected) guide.textContent = "Диалог подбора временно недоступен. Откройте самостоятельную анкету ниже.";
  });
  content.insertAdjacentHTML("beforeend", '<a class="mr-fund-link" href="/guide">Открыть анкету на отдельной странице</a>');
}

function fundTitle(fund) {
  return escapeHTML(fund.label);
}

// All plotted values come from the same API turn as the answer. Preserve missing data and signs.
function overviewCharts(funds, criterion) {
  // Older shortlist payloads include only formatted values. Join the numeric catalogue
  // only if both the display value and its observation date agree exactly.
  funds = funds.map(f => {
    const row = {...f};
    const source = fundsById?.get(String(f.id));
    if (source) for (const [field,date] of [["fee","fee_date"],["drawdown","drawdown_date"],["annual_return","return_date"]]) {
      if (!(field in f) && f[date] && f[date] === source[date] && f[field+"_text"] === source[field+"_text"] &&
          (field !== "drawdown" || f.drawdown_months === source.drawdown_months)) row[field] = source[field];
    }
    return row;
  });
  const columns = [
    ["fee", "Расходы", "fee_text", "fee_date"],
    ["drawdown", "Просадка", "drawdown_text", "drawdown_date"],
    ["return", "Доходность", "annual_return_text", "return_date"],
  ];
  return columns.filter(([, , field]) => funds.some(f => f[field]?.includes("%")))
    .sort(([a],[b]) => Number(b === criterion) - Number(a === criterion))
    .map(([metric, title, field, date]) => ({ metric, title,
      comparable: funds.length > 1 && !!funds[0][date] && funds.every(f => f[date] === funds[0][date]) &&
        (metric !== "drawdown" || !!funds[0].drawdown_months && funds.every(f=>f.drawdown_months === funds[0].drawdown_months)),
      rows: funds.map(f => ({id: f.id, label: shortFundLabel(f), value: f[field], date: f[date],
        ...(metric in f || metric === "return" && "annual_return" in f ? {value_pct: f[metric === "return" ? "annual_return" : metric]} : {}), months: metric === "drawdown" ? f.drawdown_months : null}))
    }));
}

function selectPlot(graph, index) {
  const panel = [...graph.querySelectorAll("[data-series]")].find(p => p.dataset.series === String(index));
  if (!panel) return;
  for (const p of graph.querySelectorAll("[data-series]")) p.hidden = p !== panel;
  for (const tab of graph.querySelectorAll("[data-plot]")) {
    const isMetric = tab.hasAttribute("data-kind");
    tab.setAttribute("aria-pressed", String(isMetric ? tab.dataset.kind === panel.dataset.kind : tab.dataset.plot === String(index)));
    if (isMetric && tab.dataset.kind === panel.dataset.kind) tab.dataset.plot = index;
  }
  for (const row of graph.querySelectorAll("[data-periods]")) row.hidden = row.dataset.periods !== panel.dataset.kind;
}

function canCompare(chart) {
  const rows = chart.rows;
  if (chart.comparable !== true || rows.length < 2 || !rows.every(r => Number.isFinite(r.value_pct))) return false;
  if (rows.some(r => r.date !== rows[0].date || r.months !== rows[0].months)) return false;
  if (rows.length === 2) {
    const [a,b] = rows;
    const gap = Math.abs(a.value_pct - b.value_pct);
    if (chart.delta_pp != null && (!Number.isFinite(chart.delta_pp) || Math.abs(gap-chart.delta_pp) > .011)) return false;
    if (chart.higher_id != null && (!gap || String(chart.higher_id) !== String(a.value_pct>b.value_pct?a.id:b.id))) return false;
  }
  return new Set(rows.map(r => String(r.id))).size === rows.length;
}

function graphHtml(series, amount) {
  if (!Array.isArray(series) || !series.length) return "";
  const captions = { fee: "Расходы", drawdown: "Просадка", return: "Доходность" };
  const metrics = [...new Set(series.map(c => c.metric))];
  const tabs = metrics.map((m,i) => `<button type="button" aria-pressed="${!i}" data-kind="${i}" data-plot="${series.findIndex(s=>s.metric===m)}">${escapeHTML(captions[m] || m)}</button>`).join("");
  const periods = metrics.map((m,i) => {
    const options = series.map((s,k) => s.metric === m ? `<button type="button" aria-pressed="${!k}" data-plot="${k}">${escapeHTML(s.period || s.title)}</button>` : "").filter(Boolean);
    return options.length > 1 ? `<div class="mf-choices" role="group" aria-label="Период" data-periods="${i}" ${i?"hidden":""}>${options.join("")}</div>` : "";
  }).join("");
  const panels = series.map((chart, i) => {
    const {metric, rows, period} = chart;
    const points = rows.map(r => {
      const n = r.value_pct;
      const print = Number.isFinite(n) ? n.toLocaleString("ru-RU",{minimumFractionDigits:2,maximumFractionDigits:4})+"%" :
        "value_pct" in r ? "нет данных" : r.value || "нет данных";
      return {...r, n, print};
    });
    const good = points.filter(r => Number.isFinite(r.n));
    const sameDate = points[0]?.date && points.every(r => r.date === points[0].date);
    const sameWindow = metric !== "drawdown" || (points[0]?.months && points.every(r => r.months === points[0].months));
    const comparable = canCompare(chart);
    const min = Math.min(0,...good.map(r => r.n));
    const span = Math.max(0,...good.map(r => r.n)) - min || 1;
    const origin = -100 * min / span;
    const windowText = !period ? "за 12 мес." : /^с начала/i.test(period) ? period : "за " + period;
    const hint = metric === "fee" ? "Расходы фонда за год"
      : metric === "return" ? "Доходность " + windowText
      : "Максимальная просадка по итогам месяцев" + (sameWindow && good.length ? " за " + good[0].months + " мес." : "");
    const allZero = metric === "drawdown" && comparable && sameDate && sameWindow && points.every(r => r.n === 0);
    const diff = chart.delta_pp;
    const note = allZero ? "На конец каждого месяца снижения от пика не было. Внутри месяца цена могла падать. Риск потерь остаётся."
      : !comparable && rows.length > 1 ? "Отдельные значения. Сопоставимость не подтверждена."
      : comparable && rows.length === 2 && Number.isFinite(diff) && diff >= 0
      ? diff === 0 ? "Значения равны." : "Разница " + diff.toLocaleString("ru-RU",{maximumFractionDigits:4}) + " п. п." : "";
    const lines = points.map(r => {
      const label = escapeHTML(shortFundLabel(r));
      const name = fundsById?.get(String(r.id))?.name;
      const subtitle = name && shortFundLabel({name}) !== shortFundLabel(r) ? `<small>${escapeHTML(shortFundLabel({name}))}</small>` : "";
      const link = /^\d{1,10}$/.test(r.id) ? `<a href="/funds/${r.id}" title="${label}">${label}</a>${subtitle}` : label;
      const isValue = Number.isFinite(r.n);
      const extra = (!sameDate && r.date ? r.date : "") + (!sameWindow && r.months ? " · " + r.months + " мес." : "");
      const zero = comparable && isValue && !allZero ? `<span class="mf-track" aria-hidden="true" style="--zero:${origin}%"><i style="left:${origin+100*Math.min(0,r.n)/span}%;width:${100*Math.abs(r.n)/span}%" class="${r.n<0?"mf-loss":""}"></i></span>` : "";
      return `<div class="mf-point"><span>${link}</span><b>${escapeHTML(r.print)}</b>${zero}${extra ? `<small>${escapeHTML(extra)}</small>` : ""}</div>`;
    }).join("");
    return `<div class="mf-plot" data-kind="${metrics.indexOf(metric)}" data-metric="${metric === "return" ? "return" : "cost"}" data-series="${i}" ${i ? "hidden" : ""}>
      <div class="mf-caption">${escapeHTML(hint)}</div>${lines}
      ${note ? `<div class="mf-note">${escapeHTML(note)}</div>` : ""}
      ${sameDate ? `<small>Данные на ${escapeHTML(points[0].date)}</small>` : ""}
      ${metric === "drawdown" && comparable ? lossExample(points.map(r => ({
        id:r.id, label:r.label, drawdown:r.n, drawdown_date:r.date, drawdown_months:r.months
      })), amount) : ""}
    </div>`;
  }).join("");
  return `<div class="mf-graph" role="group" aria-label="Показатели фондов">
    ${metrics.length > 1 ? `<div class="mf-choices" role="group" aria-label="Показатель">${tabs}</div>` : ""}${periods}
    <div aria-live="polite">${panels}</div></div>`;
}

// Describe a change of order only when the server has actually validated both differences.
function periodTakeaway(charts) {
  const returns = charts.filter(c => c.metric === "return" && c.rows.length === 2 &&
    c.period && canCompare(c) && Number.isFinite(c.delta_pp) && c.delta_pp > 0 && c.higher_id != null);
  if (returns.length !== 2 || !returns[0].rows.every(r=>returns[1].rows.some(b=>b.id===r.id))) return "";
  const periods = returns.map(c => {
    const winner = c.rows.find(r => String(r.id) === String(c.higher_id));
    return winner && { name: shortFundLabel(winner), period: c.period };
  });
  const [a,b] = periods;
  if (!a || !b || a.name === b.name || a.period === b.period ||
      [a,b].some(p => p.name.length > 24 || !/^\d/.test(p.period))) return "";
  return `За ${a.period} доходность была выше у ${a.name}, а за ${b.period} — у ${b.name}.`;
}

function compactAnswer(data) {
  if (data.brief) return data.brief;
  if (data.chart_only && data.charts?.length === 1 && data.charts[0].rows.length === 1 && !data.chart_question)
    return "Вот данные по фонду " + data.charts[0].rows[0].label + ".";
  if (data.chart_only) return data.chart_question || periodTakeaway(data.charts) || (data.charts.length > 1
    ? "Переключайте показатели, чтобы сравнить фонды." : "Вот данные из карточек фондов.");
  if (data.action === "compare_funds" && data.comparison?.ordered?.length && !data.educational_only)
    return data.reply.split(/\n\n/)[0];
  if (data.charts?.length && !data.chart_only) {
    // Mixed requests keep non-chart facts such as manager names in the lead.
    return data.reply.split(/\n\n/).filter(part =>
      !data.charts.some(chart => part.split("\n")[0] === chart.title)).join("\n\n");
  }
  return "";
}

function splitAgentMessage(rawText, hasCard) {
  const clean = String(rawText ?? "").replaceAll("**", "").trim();
  if (!clean) return { lead: "", extra: "" };
  const parts = clean.split(/\n{2,}/).map(s => s.trim()).filter(Boolean);
  if (parts.length <= 1) return { lead: clean, extra: "" };
  const leadParts = [];
  const extraParts = [];
  for (let i = 0; i < parts.length; i += 1) {
    const p = parts[i];
    const isDenseDetail = /^(?:Варианты:|Этапы отбора:|Исключения|Ближайшая альтернатива:|Компромиссы|Доступные варианты пересчёта:|Кроме того,)/i.test(p)
      || (hasCard && i >= 2);
    if (extraParts.length || (leadParts.length >= 1 && isDenseDetail)) {
      extraParts.push(p);
    } else if (!hasCard && leadParts.length < 2 && clean.length <= 420) {
      leadParts.push(p);
    } else if (hasCard && leadParts.length >= 2) {
      extraParts.push(p);
    } else {
      leadParts.push(p);
    }
  }
  return {
    lead: leadParts.join("\n\n"),
    extra: extraParts.join("\n\n"),
  };
}

const reveals = new WeakMap();
function replayEnter(el) {
  if (!el) return;
  reveals.get(el)?.cancel();
  if (motion.matches || !el.animate || document.hidden) return;
  const page = el === content;
  const first = page ? (el.dataset.direction === "back" ? -14 : 14) : 0;
  const entering = page && dialog.hasAttribute("data-arriving");
  const animation = el.animate([
    { opacity:0, transform:`translate3d(${entering ? 0 : first}px,${page && !entering ? 0 : 7}px,0)` },
    { opacity:1, transform:"translate3d(0,0,0)" }
  ], { duration:page ? timing.page : timing.line, delay:entering ? timing.detailDelay : 0,
    fill:"backwards", easing:"cubic-bezier(.2,.78,.26,1)" });
  reveals.set(el, animation);
}

function scrollToBottom() {
  const lastAgent = scroll.querySelector('[role="log"] p[data-role="agent"]:last-of-type');
  const cardVisible = lastAgent === scroll.querySelector('[role="log"]')?.lastElementChild;
  if (lastAgent && cardVisible) {
    const relTop = lastAgent.getBoundingClientRect().top - scroll.getBoundingClientRect().top + scroll.scrollTop;
    if (scroll.scrollHeight - relTop > scroll.clientHeight - 12) {
      scroll.scrollTo({ top: Math.max(0, relTop - 8), behavior: motion.matches ? "auto" : "smooth" });
      return;
    }
  }
  scroll.scrollTo({ top: scroll.scrollHeight, behavior: motion.matches ? "auto" : "smooth" });
}

function fullComparisonURL(fundIds, priority, eduOverride = null) {
  const edu = typeof eduOverride === "boolean"
    ? eduOverride
    : typeof compareEducationalOverride === "boolean"
      ? compareEducationalOverride
      : isEducationalComparison();
  const url = new URL(comparisonURL(fundIds, priority, { edu }), location.origin);
  const period = new URLSearchParams(location.search).get("period") || readSession().period;
  if (period) url.searchParams.set("period", period);
  return url.pathname + url.search;
}

function normalized(value) {
  return String(value ?? "").toLocaleLowerCase("ru").replaceAll("ё", "е").trim();
}

async function showComparison() {
  content.insertAdjacentHTML("beforeend", `
    <div class="mr-fund-picker">
      <ul class="mr-fund-selection" aria-label="Выбранные фонды"></ul>
      <label for="mr-fund-search">Найти фонд</label>
      <input id="mr-fund-search" type="search" placeholder="Например, SUGB или Ингосстрах" autocomplete="off" disabled>
      <p class="mr-fund-hint" data-picker-status role="status">Загружаю каталог…</p>
      <ul class="mr-fund-search-results" aria-label="Результаты поиска"></ul>
    </div>
    <div class="mr-fund-comparison" hidden>
      <div class="contest-inline" data-comparison></div>
      <a class="mr-fund-link" data-full-comparison>Открыть полное сравнение с графиком</a>
    </div>`);
  const picker = content.querySelector(".mr-fund-picker");
  const selection = picker.querySelector(".mr-fund-selection");
  const input = picker.querySelector("input");
  const status = picker.querySelector("[data-picker-status]");
  const results = picker.querySelector(".mr-fund-search-results");
  const comparison = content.querySelector(".mr-fund-comparison");
  const full = comparison.querySelector("[data-full-comparison]");
  try {
    await loadCatalog();
  } catch {
    if (picker.isConnected) status.innerHTML = 'Каталог временно недоступен. <button class="mr-fund-link" type="button" data-mode="compare">Повторить</button>';
    return;
  }
  if (!picker.isConnected) return;
  ids = ids.filter(id => fundsById.has(id));
  input.disabled = false;

  function renderSearch() {
    results.replaceChildren();
    if (ids.length >= MAX_FUNDS) {
      status.textContent = "В сравнении пять фондов. Уберите один, чтобы добавить другой.";
      return;
    }
    const query = normalized(input.value);
    if (!query) {
      status.textContent = ids.length >= 2 ? "" : ids.length === 1 ? "Добавьте ещё один фонд, чтобы сравнить." : "Введите название, тикер или управляющую компанию.";
      return;
    }
    const match = [...fundsById.values()].filter(fund => !ids.includes(String(fund.id)) &&
      [fund.name, fund.ticker, fund.manager].some(value => normalized(value).includes(query)));
    match.sort((a, b) => Number(normalized(b.ticker) === query) - Number(normalized(a.ticker) === query));
    status.textContent = match.length > 6 ? "Первые шесть результатов. Уточните запрос, чтобы сузить список." :
      match.length ? "Выберите фонд из результатов." : "Совпадений нет. Попробуйте другое название или тикер.";
    results.innerHTML = match.slice(0, 6).map(fund => `<li><button type="button" data-add="${escapeHTML(fund.id)}">
      <span><strong>${fundTitle(fund)}</strong><small>${escapeHTML(fund.group_name)}</small></span>
      <span aria-hidden="true">+</span></button></li>`).join("");
  }

  function renderSelection() {
    stageState("ready", comparisonGreeting());
    selection.innerHTML = ids.map(id => `<li><button type="button" data-remove="${escapeHTML(id)}"
      aria-label="Убрать из сравнения: ${fundTitle(fundsById.get(id))}">
      <span>${fundTitle(fundsById.get(id))}</span><span aria-hidden="true">×</span></button></li>`).join("");
    input.disabled = ids.length >= MAX_FUNDS;
    picker.classList.toggle("has-comparison", ids.length >= 2);
    input.placeholder = ids.length >= 2 ? "Добавить фонд по названию или тикеру" : "Например, SUGB или Ингосстрах";
    comparison.hidden = ids.length < 2;
    const previous = comparison.querySelector("[data-comparison]");
    const view = previous.cloneNode(false);
    previous.replaceWith(view);
    if (ids.length > 1) {
      const manualMode = compareOrigin === "manual";
      const eduNow = typeof compareEducationalOverride === "boolean" ? compareEducationalOverride : isEducationalComparison();
      full.href = fullComparisonURL(ids, criterion, eduNow);
      mountComparison(view, ids, {
        mascot: true,
        chartFor: (items, key) => graphHtml(overviewCharts(items, key).filter(s => s.metric === key), readSession().agentState?.amount_rub),
        chatChart: graphHtml,
        summarize: compactAnswer,
        initialCriterion: criterion,
        educationalOnly: eduNow,
        manual: manualMode,
        onChatStatus: (state, reply) => {
          if (!view.isConnected) return;
          if (state === "pending") waitForReply();
          if (state === "reply") {
            stageState("answer", "Ответ о выбранных фондах");
            speak(reply, { clip: "explain" });
          }
          if (state === "error") stageState("ready", PRESENTER.compare);
        },
        updateURL(ordered, nextCriterion) {
          if (!view.isConnected) return;
          criterion = nextCriterion;
          const eduAfter = isEducationalComparison();
          compareEducationalOverride = eduAfter ? eduAfter : null;
          const titleEl = content.querySelector("#mr-fund-mode-title");
          if (titleEl) titleEl.textContent = eduAfter ? "Учебное сравнение фондов" : TITLES.compare;
          full.href = fullComparisonURL(ordered, criterion, eduAfter);
        },
      });
    } else {
      full.removeAttribute("href");
      syncContextFromCompare(ids, ids, criterion, null, {
        manual: compareOrigin === "manual",
        educationalOnly: typeof compareEducationalOverride === "boolean" ? compareEducationalOverride : isEducationalComparison(),
      });
    }
    renderSearch();
  }

  picker.addEventListener("click", event => {
    const data = event.target.closest("button")?.dataset;
    if (data?.add && ids.length < MAX_FUNDS) {
      ids = [...ids, data.add];
      input.value = "";
      renderSelection();
      if (input.disabled) selection.querySelector("li:last-child button")?.focus();
      else input.focus();
    }
    if (data?.remove) {
      ids = ids.filter(id => id !== data.remove);
      renderSelection();
      input.focus();
    }
  });
  input.addEventListener("input", renderSearch);
  renderSelection();
}

function comparisonGreeting() {
  return ids.length >= 2 ? "Фонды уже выбраны. Сравните расходы и просадку по итогам месяцев." : PRESENTER.compare;
}

function updateViewSwitch() {
  switchView.hidden = mode !== "compare" && (mode !== "explain" || !ids.length);
  switchView.dataset.mode = mode === "compare" ? "explain" : "compare";
  switchView.textContent = mode === "compare" ? "К диалогу" : `Сравнение · ${ids.length}`;
}

// An explicit local snapshot, never the chat history or the actual fund figures.
const BOOKMARK_KEY = "finmayak.mrFund.bookmark.v1";
const goalNames = new Map(Object.entries({
  initial: "Первая цель", reserve: "Подушка", home: "Жильё", education: "Образование", pension: "Пенсия",
  trip: "Отпуск", car: "Автомобиль", growth: "Рост капитала"
}));
function bookmarkState(raw, profileOnly = false) {
  const clean = {};
  for (const [field, values] of Object.entries({
    goal: ["save", "grow", "explore", "cushion"],
    liquidity: ["anytime", "rare", "locked", "unknown"],
    risk_tolerance: ["none", "low", "moderate", "high", "unknown"],
    criterion: ["fee", "drawdown"],
    awaiting_slot: ["goal", "amount", "horizon", "liquidity", "risk_tolerance"],
  })) if (values.includes(raw[field])) clean[field] = raw[field];
  for (const field of ["amount_rub", "target_rub", "horizon_months", "catalog_revision"]) {
    if (Number.isFinite(raw[field]) && raw[field] > 0) clean[field] = raw[field];
  }
  for (const field of ["target_skipped", "months_unknown", "amount_unknown", "paused", "educational_only"]) {
    if (raw[field] === true) clean[field] = true;
  }
  if (profileOnly) return clean;
  if (["simple", "detail"].includes(raw.speech)) clean.speech = raw.speech;
  if (goalNames.has(raw.active_goal) && raw.goals?.[raw.active_goal]) {
    clean.active_goal = raw.active_goal;
    clean.goals = Object.fromEntries(Object.entries(raw.goals)
      .filter(([id, value]) => goalNames.has(id) && value && typeof value === "object")
      .slice(0, 4).map(([id, value]) => [id, bookmarkState(value, true)]));
  }
  const validIds = list => Array.isArray(list)
    ? [...new Set(list.filter(x => typeof x === "string" && /^\d{1,10}$/.test(x)))].slice(0, 5) : [];
  const pool = [raw.last_search_ids, raw.last_ordered_ids, raw.fund_ids, [raw.focused_fund_id]]
    .map(validIds).find(list => list.length);
  if (pool && clean.catalog_revision) {
    clean.fund_ids = clean.last_ordered_ids = pool;
    const d = raw.dialogue;
    if (d && JSON.stringify(pool) === JSON.stringify(d.pool)) {
      const topics = list => Array.isArray(list) ? list.filter(x => typeof x === "string" &&
        /^(fee|drawdown|return|minimum|unit-price|stars|manager|fund-types|group|fund-nav|payouts|source)$/.test(x)) : [];
      clean.dialogue = { pool, focus: validIds(d.focus).filter(id => pool.includes(id)),
        recent: topics(d.recent).slice(-5),
        period: typeof d.period === "string" && /^(?:[1-9]\d?[my]|all|ytd)$/.test(d.period) ? d.period : "",
        pending: ["fund", "metric", "period"].includes(d.pending) ? d.pending : "" };
      if (clean.dialogue.pending && d.task) clean.dialogue.task = {
        metrics: topics(d.task.metrics).slice(0, 3), difference: d.task.difference === true, explain: d.task.explain === true
      };
    }
  }
  return clean;
}

function readBookmark() {
  try {
    const item = JSON.parse(localStorage.getItem(BOOKMARK_KEY));
    if (!item) return null;
    const age = Date.now() - item.time;
    if (Number.isSafeInteger(item.time) && age >= 0 && age < 30 * 86400000 && item.state)
      return { time: item.time, state: bookmarkState(item.state) };
    localStorage.removeItem(BOOKMARK_KEY);
  } catch { /* Device storage may be disabled. */ }
  return null;
}

const scenarioValues = { anytime:"В любой момент", rare:"Могу подождать", locked:"До конца срока",
  unknown:"Доступ не уточнён", fee:"Расходы", drawdown:"Просадка" };
function condition(value, field) {
  return field === "horizon_months" && value ? value + " мес." : scenarioValues[value] || "Не указано";
}
function scenarioView(s) {
  const name = id => shortFundLabel(fundsById?.get(String(id)) || ("Фонд №" + id));
  const column = (label,value,ids) => `<div><small>${label}</small><strong>${escapeHTML(condition(value,s.field))}</strong>
    <span>${escapeHTML(ids?.map(name).join(" · ") || "Нет подборки")}</span></div>`;
  const reason = s.changes?.find(c=>c.reason && c.status !== "retained");
  return `<section class="mf-preview" aria-label="Предварительный расчёт">
    <strong>Если изменить ${({horizon_months:"срок",liquidity:"доступ к деньгам",criterion:"приоритет"})[s.field]}</strong>
    <div class="mf-split">${column("Сейчас",s.before,s.before_ids)}${column("После изменения",s.after,s.after_ids)}</div>
    <p>${escapeHTML(s.summary || "Проверьте условия перед применением.")}</p>
    ${reason ? `<p>${escapeHTML(name(reason.id))} · ${escapeHTML(reason.reason)}</p>` : ""}
    <div><button class="mr-fund-primary" data-apply-preview>Применить</button>
    <button class="mr-fund-link" data-cancel-preview>Отменить</button></div></section>`;
}
function sourceLine(data) {
  const status = data.data_status;
  const modeName = {snapshot:"Снимок каталога",mixed:"Часть данных обновлена",live:"Обновлённые данные"}[status?.mode] || "Каталог";
  const date = status ? status.as_of : data.state?.snapshot_date;
  return modeName + " · " + (date || "дата неизвестна");
}
function showExplain(initialMessage = "") {
  chatController = new AbortController();
  loadCatalog().catch(()=>{});
  const sess = readSession();
  const chat = sess.mrFundChat || [];
  let agentState = sess.agentState || { criterion, fund_ids: ids };
  let lastPayload = sess.lastAgentPayload || null;
  let preview = null;
  let hasScenarios = !!sess.mrFundDataStatus;
  let revision = sess.mrFundDataStatus?.revision ?? agentState.catalog_revision;
  const goalControl = dialog.querySelector("[data-edit-condition]");
  const editor = document.createElement("div");
  editor.className = "mf-editor";
  editor.hidden = true;
  toolbar.after(editor);
  chatController.signal.addEventListener("abort",()=>{editor.remove();goalControl.hidden=true;goalControl.onclick=null;});
  goalControl.onclick = () => {
    if (!editor.hidden) { editor.hidden = true; return; }
    showConditions();
  };
  function showConditions(prompt = "Что изменится?") {
    const choice = (field,value) => `<button class="mr-fund-chip" data-field="${field}" data-new="${value}" ${agentState[field]===value?"disabled":""}>${condition(value,field)}</button>`;
    editor.innerHTML = `<strong>${prompt}</strong>
      <div>Срок ${[6,12,36,60].map(v=>choice("horizon_months",v)).join("")}</div>
      <div>Доступ ${["anytime","rare","locked"].map(v=>choice("liquidity",v)).join("")}</div>
      <div>Приоритет ${["fee","drawdown"].map(v=>choice("criterion",v)).join("")}</div>
      <button class="mr-fund-link" data-why>Почему фонд не вошёл?</button>`;
    editor.hidden = false;
  };
  editor.onclick = event => {
    const button = event.target.closest("button");
    if (!button || queueRunning) return;
    editor.hidden = true;
    if (button.hasAttribute("data-why")) {
      editor.innerHTML = `<label>Какой фонд проверить?
        <input type="search" data-check-name autocomplete="off" placeholder="Например, INFL"></label>
        <div data-check-results></div><p role="status"></p>
        <button class="mr-fund-link" data-finish-check>Закрыть проверку</button>`;
      editor.hidden = false;
      const search = editor.querySelector("input");
      const result = editor.querySelector("[data-check-results]");
      const info = editor.querySelector("p");
      search.oninput = () => {
        const q = normalized(search.value);
        const matches = q ? [...(fundsById?.values() || [])].filter(f=>[f.ticker,f.name].some(v=>normalized(v).includes(q))).slice(0,5) : [];
        result.innerHTML = matches.map(f=>`<button class="mr-fund-chip" data-check-id="${escapeHTML(f.id)}">${escapeHTML(shortFundLabel(f))}</button>`).join("");
        info.textContent = q && !matches.length ? "Не нашёл фонд. Проверьте название." : "";
      };
      search.focus();
      return;
    }
    if (button.hasAttribute("data-finish-check")) return;
    if (button.dataset.checkId) {
      const id = button.dataset.checkId;
      const fund = fundsById?.get(id);
      if (!fund) return;
      if (hasScenarios) {
        send("Почему в подбор не вошёл фонд " + shortFundLabel(fund) + "?");
        return;
      }
      const ev = lastPayload?.evaluation;
      const alt = ev?.selection_explanation?.closest_alternative;
      const info = editor.querySelector("p");
      editor.hidden = false;
      const current = ev && ev.result_id === agentState.result_id && !agentState.paused;
      const reason = !current ? "Сначала обновите подбор для этой цели." :
        ev.ranked_funds?.some(f=>String(f.id)===id) ? "Есть в текущей подборке." :
        String(alt?.id)===id && alt.why_not ? alt.why_not :
        ev.recommended_group && fund.group && ev.recommended_group !== fund.group ?
          "Фонд относится к другой группе. Для этой цели отобрана группа «" + ev.recommended_group_name + "»." :
        "В подборке его нет. По доступным данным точную причину установить нельзя.";
      info.textContent = shortFundLabel(fund) + " · " + reason;
      info.scrollIntoView({block:"nearest"});
      return;
    }
    const field = button.dataset.field;
    const after = field==="horizon_months" ? Number(button.dataset.new) : button.dataset.new;
    const action = {op:"preview",field,before:agentState[field],after,goal_id:agentState.active_goal || "initial",
      revision};
    const question = field === "horizon_months" ? "А если деньги понадобятся через " + after + " мес.?" :
      field === "criterion" ? "А если важнее " + (after === "fee" ? "расходы" : "просадка") + "?" :
      ({anytime:"А если деньги нужны в любой момент?",rare:"А если я могу подождать?",locked:"А если деньги не понадобятся до конца срока?"})[after];
    send(question,{scenario:action});
  };

  // FIFO turn queue ensures dependent rapid turns ("100k..." -> "на год дольше") preserve causal state,
  // while explicit cancel marks turn "Отменён" and prevents stale state restoration.
  const turnQueue = [];
  const cancelledTurns = new Set();
  let queueRunning = false;
  let turnCounter = 0;
  let latestAppliedTurnId = 0;
  let activeCtrl = null;
  let activeTurnId = null;
  let resetEpoch = 0;
  chatController.signal.addEventListener("abort", () => activeCtrl?.abort(), { once: true });

  explainResetHandler = nextState => {
    resetEpoch += 1;
    activeCtrl?.abort();
    agentState = nextState;
    preview = null;
    editor.hidden = true;
    lastPayload = readSession().lastAgentPayload || null;
    if (profileBar.isConnected) renderProfileBar();
    if (agentCard.isConnected) renderAgentCard(lastPayload);
    if (quickRepliesBox.isConnected) renderQuickReplies([]);
  };

  content.insertAdjacentHTML("beforeend", `
    <div class="mr-fund-profile-bar" data-profile-bar></div>
    <div class="mr-fund-prompts" aria-label="Примеры вопросов">
      ${SHORTCUTS.map(message => `<button type="button" data-question="${escapeHTML(message)}">${escapeHTML(message)}</button>`).join("")}
    </div>
    <div class="mr-fund-messages" role="log" aria-label="Переписка с Мистером Фондом"></div>
    <div class="mr-fund-agent-card" data-agent-card hidden></div>
    <div class="mr-fund-quick-replies" data-quick-replies hidden></div>`);

  composer.innerHTML = `
    <form class="mr-fund-chat">
      <div>
        <input id="mr-fund-question" aria-label="Ваш вопрос" name="question" maxlength="400" autocomplete="off" placeholder="Ваш вопрос">
        <button class="mr-fund-primary" type="submit">Отправить</button>
      </div>
    </form>
    <p class="mr-fund-hint" data-chat-status role="status"></p>`;
  composer.hidden = false;

  const form = composer.querySelector("form");
  const input = form.elements.question;
  const log = content.querySelector("[role=log]");
  const profileBar = content.querySelector("[data-profile-bar]");
  const quickRepliesBox = content.querySelector("[data-quick-replies]");
  const agentCard = content.querySelector("[data-agent-card]");
  const status = composer.querySelector("[data-chat-status]");
  const prompts = content.querySelectorAll("[data-question]");
  input.value = sess.mrFundDraft || "";

  function renderProfileBar() {
    const parts = [];
    const title = goalNames.get(agentState.active_goal) || ({save:"Сохранить",grow:"Рост",cushion:"Подушка"})[agentState.goal] || "Цель";
    goalControl.hidden = !agentState.horizon_months && !agentState.goal;
    goalControl.textContent = [title, condition(agentState.horizon_months,"horizon_months"),condition(agentState.liquidity || "unknown","liquidity")].join(" · ") + "  ›";
    goalControl.setAttribute("aria-label","Изменить условия. " + goalControl.textContent);
    const goals = Object.keys(agentState.goals || {}).filter(id => goalNames.has(id));
    const goalTabs = goals.length ? '<div class="mr-goal-tabs" role="group" aria-label="Мои цели">' +
      goals.map(id => '<button type="button" class="mr-fund-chip" data-switch-goal="' + id +
        '" aria-pressed="' + (agentState.active_goal === id) + '"' +
        (agentState.active_goal === id ? " disabled" : "") + '>' + goalNames.get(id) + '</button>').join("") + '</div>' : "";
    if (agentState.horizon_months) parts.push(`${agentState.horizon_months} мес.`);
    if (agentState.amount_rub) parts.push(`взнос ${Number(agentState.amount_rub).toLocaleString("ru-RU")} ₽`);
    if (agentState.target_rub) parts.push(`цель ${Number(agentState.target_rub).toLocaleString("ru-RU")} ₽`);
    else if (agentState.target_skipped) parts.push("без цели");
    if (agentState.risk_tolerance === "none") parts.push("без потерь");

    const hasGoalState = Boolean(
      agentState.horizon_months ||
      agentState.amount_rub ||
      agentState.target_rub ||
      agentState.target_skipped ||
      agentState.risk_tolerance
    );
    const resetHtml = hasGoalState || goals.length
      ? '<button type="button" class="mr-fund-chip mr-fund-reset-btn" data-reset-goal>' + (goals.length ? "Сбросить все цели" : "Начать заново") + '</button>'
      : "";
    if (hasGoalState || ids.length) {
      parts.push(agentState.criterion === "fee" ? "по расходам" : "по просадке");
    }
    const toggleHtml = serverOptions.cloud_configured
      ? `<button type="button" class="mr-fund-chip" data-toggle-offline aria-pressed="${shouldUseCloud(serverOptions)}">${shouldUseCloud(serverOptions) ? "ИИ включён" : "Включить ИИ"}</button>`
      : "";

    const saved = readBookmark();
    const snapshot = bookmarkState(agentState);
    const canSave = !Object.keys(agentState.pending_action || {}).length && (hasGoalState || snapshot.goal || snapshot.fund_ids?.length);
    const canLoad = saved && !canSave && !agentState.paused && !agentState.awaiting_slot && !chat.some(t => t.role === "user");
    const memoryHtml = canSave || saved ? `
      <details class="mr-fund-memory">
        <summary class="mr-fund-chip">Память${saved ? " · 1" : ""}</summary>
        <p>Одна закладка на 30 дней в этом браузере. В неё войдут все цели, условия, суммы, фонды и этап диалога без переписки. Доступна всем, кто пользуется этим браузером.</p>
        ${saved ? `<p>Сохранено ${new Date(saved.time).toLocaleDateString("ru-RU")}. ${canLoad ? "" : "Чтобы вернуться, откройте сайт в новой сессии без подбора."}</p>` : ""}
        ${canSave ? `<button class="mr-fund-chip" data-memory="save">${saved ? "Заменить закладку" : "Сохранить подбор"}</button>` : ""}
        ${canLoad ? '<button class="mr-fund-chip" data-memory="load">Восстановить подбор</button>' : ""}
        ${saved ? '<button class="mr-fund-chip" data-memory="remove">Удалить закладку</button>' : ""}
      </details>` : "";
    profileBar.hidden = !parts.length && !toggleHtml && !memoryHtml;
    profileBar.innerHTML = goalTabs + `<span class="mr-fund-profile-summary">${escapeHTML(parts.join(" · "))}</span>` +
      `<span class="mr-fund-profile-controls">${resetHtml}${toggleHtml}</span>${memoryHtml}`;
  }

  function renderQuickReplies(items) {
    if (!Array.isArray(items) || !items.length) {
      quickRepliesBox.hidden = true;
      quickRepliesBox.replaceChildren();
      return;
    }
    quickRepliesBox.hidden = false;
    quickRepliesBox.innerHTML = items.map(item =>
      `<button type="button" class="mr-fund-chip-btn" data-quick-reply="${escapeHTML(item.message)}">${escapeHTML(item.label)}</button>`
    ).join("");
    replayEnter(quickRepliesBox);
  }

  function formatBudgetBanner(ev) {
    if (ev.budget_rub == null) return "";
    const bStr = `${Number(ev.budget_rub).toLocaleString("ru-RU")} ₽`;
    if (ev.budget_availability_status === "confirmed") {
      return `<p class="mr-fund-card-sub">Бюджет ${escapeHTML(bStr)} учтён · критерий: ${agentState.criterion === "fee" ? "расходы" : "просадка"}</p>`;
    }
    if (ev.budget_availability_status === "unverified_only") {
      return `<p class="mr-fund-card-sub">Бюджет ${escapeHTML(bStr)} · порог входа уточняйте у брокера</p>`;
    }
    const statusMap = {
      unconfirmed_budget: `Бюджет ${bStr}: в этой группе пока нет подтверждённых вариантов входа.`,
    };
    const msg = statusMap[ev.budget_availability_status] || `Бюджет ${bStr}`;
    return `<div class="mr-fund-avail-box"><strong>${escapeHTML(msg)}</strong></div>`;
  }

  function renderAgentCard(data) {
    if (!data || data.action === "reset_goal") {
      agentCard.hidden = true;
      agentCard.replaceChildren();
      return;
    }
    const riskLocked = Boolean(
      agentState.risk_tolerance === "none" ||
      agentState.paused ||
      agentState.last_action === "guarantee_warning" ||
      data.action === "guarantee_warning"
    );
    const evalMatchesVersion = !data.evaluation?.result_id || !agentState.result_id || data.evaluation.result_id === agentState.result_id;
    const showSearch = agentState.last_search_ids?.length > 0 && data.search?.matches?.length > 0;
    const searchTurn = data.action === "search_funds";
    const blocks = [];
    if (!riskLocked && !searchTurn && !showSearch && !data.comparison?.ordered?.length && evalMatchesVersion && data.evaluation && !data.fund) {
      const ev = data.evaluation;
      const availHtml = formatBudgetBanner(ev);
      if (ev.ranked_funds?.length) {
        const fids = ev.ranked_funds.map(f => f.id);
        const count = fids.length;
        const badge = ev.preliminary || ev.budget_rub == null
          ? '<span class="mr-fund-card-tag">Предварительно</span>'
          : '<span class="mr-fund-card-tag">Подбор по условиям</span>';
        const charts = overviewCharts(ev.ranked_funds, agentState.criterion);
        const funds = ev.ranked_funds.map(f => `<li><a href="/funds/${encodeURIComponent(f.id)}">${escapeHTML(shortFundLabel(f))}</a></li>`).join("");
        const compareBtn = count >= 2
          ? `<button type="button" class="mr-fund-primary" data-mr-compare="${escapeHTML(fids.join(","))}" data-criterion="${escapeHTML(agentState.criterion)}" data-compare-origin="goal">
              Сравнить ${count} ${pluralFunds(count)}
            </button>`
          : "";
        blocks.push(`
          <div class="mr-fund-result-summary">
            <div class="mr-fund-card-head">
              <strong>${escapeHTML(ev.recommended_group_name)}</strong>
              ${badge}
            </div>
            ${charts.length ? graphHtml(charts, data.state?.amount_rub) : `<ul class="mr-fund-card-funds">${funds}</ul>`}
            ${compareBtn}
            ${availHtml}
            ${selectionEvidence(ev)}
          </div>`);
      } else if (["no_match", "unconfirmed_budget", "incomplete", "no_match_filter"].includes(ev.status)) {
        const adjItems = (ev.adjustments || []).filter(a => !a.still_unrealistic && a.field !== "amount").map(a => `
          <div class="mr-fund-adj-item">
            <button type="button" class="mr-fund-chip-btn"
              data-adj-field="${escapeHTML(a.field)}"
              data-adj-value="${escapeHTML(JSON.stringify(a.new_value))}"
              data-adj-label="${escapeHTML(a.label)}">${escapeHTML(a.label)}</button>
            <small>Для этого нужен рост на ${escapeHTML(a.preview_rate_text)} в год.</small>
          </div>`).join("");
        const eduFunds = ev.educational_funds || [];
        const eduCompare = eduFunds.length >= 2
          ? `<button type="button" class="mr-fund-chip-btn" data-mr-compare="${escapeHTML(eduFunds.map(f => f.id).slice(0, 3).join(","))}" data-criterion="${escapeHTML(agentState.criterion)}" data-compare-origin="edu" data-mr-educational="true">
              Учебное сравнение (${Math.min(3, eduFunds.length)} ${pluralFunds(Math.min(3, eduFunds.length))}, без рекомендации)
            </button>`
          : "";
        const savedManual = ev.saved_manual_compare?.length >= 2
          ? `<p class="mr-fund-hint">Сохранённое ранее сравнение: <button type="button" class="mr-fund-link" data-mr-compare="${escapeHTML(ev.saved_manual_compare.map(f => f.id).join(","))}" data-criterion="${escapeHTML(agentState.criterion)}" data-compare-origin="manual">${ev.saved_manual_compare.map(f => escapeHTML(shortFundLabel(f))).join(" и ")}</button></p>`
          : "";
        blocks.push(`
          <div class="mr-fund-result-summary">
            <strong>${ev.status === "no_match" ? "Невозможно подобрать фонд на заданных условиях" : "Нужно уточнение параметров или суммы"}</strong>
            ${availHtml}
            ${adjItems ? `<div class="mr-fund-adj-list">${adjItems}</div>` : ""}
            <div class="mr-fund-card-actions">
              ${eduCompare}
              <button type="button" class="mr-fund-link" data-mode="goal">Изменить условия в анкете</button>
            </div>
            ${savedManual}
            ${selectionEvidence(ev)}
          </div>`);
      }
    }
    if (riskLocked && !data.comparison?.ordered?.length) {
      const manualCompare = data.saved_manual_compare || data.evaluation?.saved_manual_compare || [];
      const manualHtml = manualCompare.length >= 2
        ? `<p class="mr-fund-hint">Сохранённое сравнение (учебный режим): <button type="button" class="mr-fund-link" data-mr-compare="${escapeHTML(manualCompare.map(f => f.id).join(","))}" data-criterion="${escapeHTML(agentState.criterion)}" data-compare-origin="manual" data-mr-educational="true">${manualCompare.map(f => escapeHTML(shortFundLabel(f))).join(" и ")}</button></p>`
        : "";
      blocks.push(`
        <div class="mr-fund-result-summary" data-guarantee-card>
          <div class="mr-fund-card-head">
            <strong>Подбор на паузе: условие «без потерь»</strong>
            <span class="mr-fund-card-tag">Учебный режим</span>
          </div>
          <p class="mr-fund-hint">Прошлая выдача снята. Можно изучить учебное сравнение или вернуться к подбору, допустив колебания.</p>
          <div class="mr-fund-card-actions">
            <button type="button" class="mr-fund-chip-btn" data-quick-reply="Покажи учебное сравнение">Показать учебное сравнение</button>
            <button type="button" class="mr-fund-chip-btn" data-quick-reply="Готов к небольшим колебаниям">Допустить колебания</button>
          </div>
          ${manualHtml}
        </div>`);
    }
    if (!searchTurn && !showSearch && data.comparison?.ordered?.length >= 2) {
      const fids = data.comparison.ordered.map(f => f.id);
      const count = fids.length;
      const isEdu = Boolean(data.educational_only || riskLocked);
      const prefix = isEdu ? "Учебное сравнение: " : "Сравнение: ";
      const eduBadge = isEdu ? '<span class="mr-fund-card-tag">Учебный режим</span>' : "";
      const manualMatch = Array.isArray(agentState.manual_compare_ids)
        && agentState.manual_compare_ids.length === fids.length
        && fids.every(id => agentState.manual_compare_ids.includes(String(id)));
      const cmpOrigin = manualMatch ? "manual" : (isEdu ? "edu" : "goal");
      const fundItems = data.comparison.ordered.map(f => `<li>
        <div class="mr-fund-card-row">
          <span class="mr-fund-card-title">
            <a href="/funds/${escapeHTML(f.id)}" title="${escapeHTML(f.label)}">${escapeHTML(shortFundLabel(f))}</a>
            ${f.stars ? `<span class="mr-fund-stars">${Number(f.stars)}★</span>` : ""}
          </span>
          <small>${escapeHTML(f.kind || "")}</small>
        </div>
      </li>`).join("");
      blocks.push(`
        <div class="mr-fund-result-summary">
          <div class="mr-fund-card-head">
            <strong>${prefix}${data.comparison.ordered.map(f => escapeHTML(shortFundLabel(f))).join(" и ")}</strong>
            ${eduBadge}
          </div>
          ${graphHtml(overviewCharts(data.comparison.ordered, agentState.criterion), data.state?.amount_rub) || `<ul class="mr-fund-card-funds">${fundItems}</ul>`}
          <button type="button" class="mr-fund-primary" data-mr-compare="${escapeHTML(fids.join(","))}" data-criterion="${escapeHTML(agentState.criterion)}" data-compare-origin="${cmpOrigin}"${isEdu ? ' data-mr-educational="true"' : ""}>
            ${isEdu ? `Открыть учебное сравнение (${count})` : `Сравнить ${count} ${pluralFunds(count)} в таблице`}
          </button>
        </div>`);
    }
    if (data.action === "get_fund_details" && data.fund?.found && data.fund.id) {
      blocks.unshift(fundEvidence(data.fund, data.return_evidence));
    }
    if (showSearch) {
      const links = data.search.matches.map(fund =>
        `<li><a href="/funds/${encodeURIComponent(fund.id)}" title="${escapeHTML(fund.label)}">${escapeHTML(shortFundLabel(fund))}</a></li>`
      ).join("");
      blocks.push(`<div class="mr-fund-result-summary">
        <strong>Результаты поиска</strong>
        <ul class="mr-fund-card-funds">${links}</ul>
      </div>`);
    }
    if (data.action === "ticker_not_found") {
      blocks.push(`
        <div class="mr-fund-result-summary">
          <strong>Тикер не найден в локальном снимке</strong>
          <button type="button" class="mr-fund-link" data-mode="compare">Найти фонд в каталоге</button>
        </div>`);
    }
    if (blocks.length) {
      agentCard.hidden = false;
      agentCard.innerHTML = blocks.join("");
      replayEnter(agentCard);
    } else {
      agentCard.hidden = true;
      agentCard.replaceChildren();
    }
  }

  function appendMessage(turn, statusText = "", replacing = null) {
    const message = document.createElement("p");
    message.dataset.role = turn.role;
    if (turn.turnId) message.dataset.turnId = String(turn.turnId);
    const speaker = document.createElement("strong");
    speaker.textContent = turn.role === "user" ? "Вы" : "Мистер Тренд";
    if (turn.role === "agent") {
      const { lead, extra } = turn.brief && turn.brief !== turn.text
        ? { lead: turn.brief.replaceAll("**",""), extra: turn.text.replaceAll("**","") }
        : splitAgentMessage(turn.text, Boolean(turn.hasCard));
      message.append(speaker, document.createTextNode(lead));
      if (turn.charts?.length) message.insertAdjacentHTML("beforeend", graphHtml(turn.charts, turn.exampleBase));
      if (extra) {
        const more = document.createElement("details");
        more.className = "mr-fund-msg-more";
        const sum = document.createElement("summary");
        sum.textContent = turn.charts?.length ? "Объяснение и расчёты" : "Подробнее";
        const bodyDiv = document.createElement("div");
        bodyDiv.className = "mr-fund-msg-more-body";
        bodyDiv.textContent = extra;
        more.append(sum, bodyDiv);
        message.append(more);
      }
    } else {
      message.append(speaker, document.createTextNode(turn.text.replaceAll("**", "")));
    }
    if (turn.role === "agent") message.insertAdjacentHTML("beforeend", answerSources(turn.sources, turn.answerSource));
    if (turn.sourceLine) {
      const line = document.createElement("small");
      line.className = "mf-source";
      line.textContent = turn.sourceLine;
      message.append(line);
    }
    if (turn.retry && turn === chat.at(-1)) {
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "mr-fund-link mr-fund-retry";
      retry.textContent = "Повторить с ИИ";
      retry.hidden = !shouldUseCloud(serverOptions);
      retry.onclick = () => {
        if (queueRunning || turn !== chat.at(-1)) return;
        retry.disabled = true;
        if (turn.retry.version != null && turn.retry.version !== agentState.profile_version) {
          status.textContent = "Условия изменились. Задайте вопрос заново.";
          return;
        }
        turnQueue.push({ id: ++turnCounter, text: turn.retry.text, knowledgeRef: turn.retry.knowledgeRef,
          originalState: turn.retry.originalState, replacing: message, retry });
        processQueue();
      };
      message.append(retry);
    }
    let badge = null;
    if (statusText) {
      badge = document.createElement("small");
      badge.className = "mr-fund-turn-state";
      badge.textContent = statusText;
      message.append(badge);
    }
    if (replacing) replacing.replaceWith(message);
    else log.append(message);
    compactHeader();
    scrollToBottom();
    return { message, badge };
  }

  // Older servers only understand structured adjustments. Recompute both sides on copies,
  // never publish a tentative profile to session storage or other views.
  async function calculate(body, action, signal) {
    if (!action || hasScenarios) return postJSON("/api/agent", body, signal);
    if (action.goal_id !== (body.state.active_goal || "initial") || action.before !== body.state[action.field]) throw Error("Profile changed");
    const run = value => {
      const field = action.field === "horizon_months" ? "months" : action.field;
      const state = {...body.state, [action.field]:value};
      if (state.active_goal && state.goals?.[state.active_goal]) {
        state.goals = {...state.goals,[state.active_goal]:{...state.goals[state.active_goal],[action.field]:value}};
      }
      return postJSON("/api/agent", {offline:true,state,message:"Пересчитай подбор",
        ...(field==="liquidity"?{}:{adjustment:{field,new_value:value}})},signal);
    };
    const before = await run(action.before);
    const after = await run(action.after);
    if (!before.evaluation || !after.evaluation || after.state[action.field] !== action.after ||
        before.catalog_revision == null || before.catalog_revision !== after.catalog_revision ||
        ["amount_rub","target_rub","risk_tolerance","goal","active_goal","horizon_months","criterion","liquidity"]
          .some(k=>k!==action.field && (after.state[k]??"") !== (body.state[k]??""))) throw Error("Inconsistent preview");
    const list = result => (result.evaluation.ranked_funds || []).map(f=>String(f.id));
    const a = list(before), b = list(after);
    if (action.op==="apply" && action.revision === after.catalog_revision &&
        action.before === body.state[action.field] && action.goal_id === (body.state.active_goal || "initial") &&
        JSON.stringify(a) === JSON.stringify(preview?.before_ids) && JSON.stringify(b) === JSON.stringify(preview?.after_ids)) return after;
    const same = a.join()===b.join();
    const group = after.evaluation.recommended_group_name;
    const summary = !b.length ? "Нет готовой подборки. Уточните условия в чате." :
      same ? "Список и порядок сохранились." + (group ? " Для обоих условий отобрана группа «" + group + "»." : "") : group && group !== before.evaluation.recommended_group_name ?
        "Группа изменилась. Теперь это «" + group + "»." : "При этом условии изменился список или порядок фондов.";
    return {state:body.state,reply:summary,scenario:{...action,revision:after.catalog_revision,before_ids:a,after_ids:b,summary}};
  }

  async function processQueue() {
    if (queueRunning) return;
    queueRunning = true;
    while (turnQueue.length) {
      const item = turnQueue.shift();
      if (!form.isConnected) break;
      if (cancelledTurns.has(item.id)) {
        if (item.badge) item.badge.textContent = "Отменён";
        continue;
      }
      activeTurnId = item.id;
      const ctrl = new AbortController();
      activeCtrl = ctrl;
      if (item.badge) item.badge.textContent = "Ожидает ответа…";
      status.innerHTML = `<span class="mr-fund-typing" aria-hidden="true"><i></i><i></i><i></i></span> Подбираю ответ… <button type="button" class="mr-fund-link" data-cancel-turn="${item.id}">Отменить</button>`;
      renderQuickReplies([]);
      waitForReply();

      try {
        const options = await getContestOptions();
        serverOptions = options || {};
        if (serverOptions.build_fingerprint) root.dataset.buildFingerprint = serverOptions.build_fingerprint;
        const reqResetEpoch = resetEpoch;
        const sentVersion = Number(agentState.profile_version || 1);
        const body = {
          message: item.text,
          state: item.originalState || agentState,
          offline: !shouldUseCloud(serverOptions),
          conversational: true,
          previous_answer: [...chat].reverse().find(t => t.role === "agent" && !t.retry)?.brief || "",
          knowledge_ref: item.knowledgeRef ?? agentState.dialogue?.recent?.at(-1) ?? "",
        };
        if (item.adjustment) body.adjustment = item.adjustment;
        if (item.scenario) body.scenario_action = item.scenario;
        const data = await calculate(body, item.scenario, ctrl.signal);
        if (
          !form.isConnected ||
          cancelledTurns.has(item.id) ||
          ctrl.signal.aborted ||
          item.id < latestAppliedTurnId ||
          reqResetEpoch !== resetEpoch ||
          (data.state?.profile_version != null && Number(data.state.profile_version) < sentVersion)
        ) {
          if (item.badge) item.badge.textContent = "Отменён";
          continue;
        }
        latestAppliedTurnId = item.id;
        if (data.data_status) {
          hasScenarios = true;
          revision = data.data_status.revision;
          saveSession({mrFundDataStatus:data.data_status});
        }
        if (data.scenario && !item.scenario) hasScenarios = true;
        if (data.scenario) {
          const s = data.scenario;
          if (!["criterion","liquidity","horizon_months"].includes(s.field) ||
              agentState.active_goal && s.goal_id !== agentState.active_goal ||
              !Array.isArray(s.before_ids) || !Array.isArray(s.after_ids) ||
              data.data_status && s.revision !== data.data_status.revision) throw Error("Inconsistent scenario");
          preview = s;
          item.badge?.remove();
          const response = {role:"agent",preview:true,text:data.reply && data.reply !== preview.summary ? data.reply : "Пробный расчёт. Цель пока не изменилась.",brief:"Пробный расчёт. Цель пока не изменилась.",sourceLine:sourceLine(data),sources:data.sources};
          chat.push(response);
          saveSession({mrFundChat:chat.slice(-20)});
          appendMessage(response);
          agentCard.innerHTML = scenarioView(preview);
          agentCard.hidden = false;
          stageState("answer","Проверьте разницу и решите, сохранить ли изменение.");
          status.textContent = "";
          speak(preview.summary || response.text,{clip:"weigh"});
          scroll.scrollTo({top:scroll.scrollHeight,behavior:motion.matches?"instant":"smooth"});
          continue;
        }
        if (item.scenario && (item.scenario.op !== "apply" ||
            (agentState.active_goal && data.state?.active_goal !== agentState.active_goal) ||
            data.state?.[item.scenario.field] !== item.scenario.after)) throw Error("No preview");
        preview = null;
        agentState = data.state || agentState;
        syncContextFromAgent(agentState, data, { source: "agent" });
        lastPayload = readSession().lastAgentPayload || data;
        item.badge?.remove();
        renderProfileBar();
        renderQuickReplies(data.quick_replies || []);
        // The current turn decides what to show. A saved shortlist belongs to its own question.
        const hasStructuredCard = Boolean(data.evaluation || data.comparison || data.search || data.fund ||
          ["ticker_not_found", "guarantee_warning"].includes(data.action)) && !data.charts?.length;
        renderAgentCard(hasStructuredCard ? data : null);
        const reply = {
          role: "agent", text: data.reply, brief: compactAnswer(data), charts: data.charts, sources: data.sources, hasCard: hasStructuredCard,
          exampleBase: data.charts?.some(c => c.metric === "drawdown") ? agentState.amount_rub : undefined,
          sourceLine: (data.charts?.length || data.evaluation || data.comparison) ? sourceLine(data) : "",
          answerSource: data.answer_source, knowledgeRef: data.knowledge_ref, choices: data.quick_replies,
          profileVersion: data.profile_version, resultId: data.result_id,
        };
        const fallback = data.model_failed && !item.scenario && !item.adjustment && !body.offline;
        reply.sourceLine = [responseLabel(data),reply.sourceLine].filter(Boolean).join(" · ");
        if (fallback && data.retryable !== false) {
          reply.retry = { text: item.text, knowledgeRef: body.knowledge_ref,
            originalState: body.state, version: agentState.profile_version };
        }
        if (item.replacing) chat.pop();
        chat.push(reply);
        saveSession({ mrFundChat: chat.slice(-20) });
        appendMessage(reply, "", item.replacing);
        status.textContent = "";
        goalChanged = true;
        const nextStateAttr = data.gesture === "offer" ? "offer" : "answer";
        const labels = {
          compare_funds: "Сравним, чем отличаются эти фонды?",
          evaluate_goal: "Можно изменить срок или сумму и пересчитать результат.",
          explain_metric: "Если осталось непонятно, попросите привести пример.",
        };
        const presenterLabel = fallback
          ? "ИИ не ответил. Показываю справку по теме."
          : data.next_question === "period" ? "Покажу данные за выбранный период."
          : data.charts?.length ? "Нажмите на название фонда, чтобы открыть его карточку."
          : data.gesture === "question" ? "Можно выбрать ответ или написать своими словами."
          : labels[data.action] || "Можете уточнить свой вопрос.";
        stageState(nextStateAttr, data.has_teaching_example && !fallback
          ? "Для расчёта я использовал условные цифры."
          : presenterLabel);
        const chosenClip = item.scenario?.op === "apply" ? "nod"
          : /сомнева|не уверен|не соглас/i.test(item.text) ? "reflect"
          : data.charts?.length || data.comparison?.ordered?.length ? "weigh"
          : data.gesture === "offer" && data.evaluation?.ranked_funds?.length ? "guide"
          : data.gesture === "question" ? "listen"
          : data.action === "evaluate_goal" && !data.evaluation?.blocking_reason ? "nod"
          : "explain";
        speak(reply.brief || data.reply, { clip: chosenClip });
        scrollToBottom();
      } catch {
        if (cancelledTurns.has(item.id) || ctrl.signal.aborted) {
          if (item.badge) item.badge.textContent = "Отменён";
          continue;
        }
        if (!form.isConnected) break;
        if (item.replacing) {
          status.textContent = "Повторить пока не удалось. Справочный ответ сохранён.";
          stageState("ready", PRESENTER.explain);
          continue;
        }
        if (item.badge) item.badge.textContent = "Ошибка отправки";
        if (chat[chat.length - 1] === item.turn) {
          chat.pop();
          saveSession({ mrFundChat: chat.slice(-20) });
        }
        item.msgEl?.remove();
        if (item.scenario) {
          status.textContent = "Не удалось проверить изменение. Исходная цель сохранена.";
          if (preview) { agentCard.innerHTML = scenarioView(preview); agentCard.hidden = false; }
          else renderAgentCard(lastPayload);
          stageState("ready", PRESENTER.explain);
          continue;
        }
        input.value = item.text;
        saveSession({ mrFundDraft: item.text });
        status.innerHTML = 'Ответ временно недоступен. <button type="button" class="mr-fund-link" data-retry-chat>Повторить</button>';
        if (form.isConnected) stageState("ready", PRESENTER.explain);
      } finally {
        if (item.retry) item.retry.disabled = false;
        if (activeCtrl === ctrl) {
          activeCtrl = null;
          activeTurnId = null;
        }
      }
    }
    queueRunning = false;
  }

  function send(text, opts = {}) {
    if (!text || log.querySelector(".mr-fund-retry:disabled")) return;
    if (!hasScenarios && !opts.scenario && agentState.horizon_months && !queueRunning) {
      // Only resolve unambiguous single-condition prompts on pre-scenario builds.
      const phrase = text.trim().toLowerCase().replace(/[?.!]+$/,"");
      if (/^(а )?если (деньги )?(могут )?понадобятся раньше$/.test(phrase)) {
        showConditions("Изменить срок цели или оставить его и предусмотреть ранний доступ?");
        input.value = "";
        saveSession({mrFundDraft:""});
        input.blur();
        animate("reflect");
        return;
      }
      const term = phrase.match(/^(?:а )?если (?:деньги понадобятся )?(?:через |на )(полгода|год|\d{1,3} мес(?:яц(?:а|ев)?)?)$/);
      if (term) {
        const after = term[1]==="полгода" ? 6 : term[1]==="год" ? 12 : parseInt(term[1],10);
        if (after > 0) opts.scenario = {op:"preview",field:"horizon_months",before:agentState.horizon_months,
          after,goal_id:agentState.active_goal || "initial",revision};
      }
    }
    log.querySelector(".mr-fund-retry")?.remove();
    editor.hidden = true;
    if (opts.scenario?.op !== "apply") preview = null;
    const id = ++turnCounter;
    renderAgentCard(null);
    const turn = { role: "user", text, turnId: id };
    const initBadge = queueRunning ? "В очереди…" : "Ожидает ответа…";
    const { message: msgEl, badge } = appendMessage(turn, initBadge);
    chat.push(turn);
    const clearDraft = input.value.trim() === text;
    saveSession({ mrFundChat: chat.slice(-20), mrFundDraft: clearDraft ? "" : input.value });
    if (clearDraft) {
      input.value = "";
    }
    turnQueue.push({ id, text, scenario:opts.scenario, adjustment: opts.adjustment || null, turn, msgEl, badge });
    processQueue();
  }

  getContestOptions().then(opts => {
    serverOptions = opts || {};
    if (serverOptions.build_fingerprint) root.dataset.buildFingerprint = serverOptions.build_fingerprint;
    if (profileBar.isConnected) {
      renderProfileBar();
      const retry = log.querySelector(".mr-fund-retry");
      if (retry) retry.hidden = !shouldUseCloud(serverOptions);
    }
  });
  renderProfileBar();
  for (const turn of chat) appendMessage(turn);
  const lastTurn = chat.at(-1);
  if (lastTurn?.role === "agent" && lastTurn.profileVersion === agentState.profile_version &&
      lastTurn.resultId === agentState.result_id && agentState.last_action !== "reset_goal") {
    renderQuickReplies(lastTurn.choices);
  }
  renderAgentCard(lastTurn?.hasCard === false ? null : lastPayload);
  for (const prompt of prompts) prompt.onclick = () => send(prompt.dataset.question);
  content.addEventListener("click", event => {
    if (preview && event.target.closest("[data-cancel-preview]")) {
      preview = null;
      if (chat.at(-1)?.preview) {
        chat.splice(-2);
        log.lastElementChild?.remove();
        log.lastElementChild?.remove();
        saveSession({mrFundChat:chat.slice(-20)});
      }
      renderAgentCard(lastPayload);
      stopVoice();
      stageState("ready","Оставил прежние условия.");
      status.textContent = "Изменение отменено.";
      renderQuickReplies(lastPayload?.quick_replies || []);
      return;
    }
    if (preview && event.target.closest("[data-apply-preview]") && !queueRunning) {
      const {field,before,after,revision,goal_id} = preview;
      send("Применить изменение",{scenario:{op:"apply",field,before,after,revision,goal_id}});
      return;
    }
    const goalButton = event.target.closest("[data-switch-goal]");
    if (goalButton) {
      const name = goalNames.get(goalButton.dataset.switchGoal);
      if (name && !queueRunning && !turnQueue.length) send("Перейдём к цели " + name);
      return;
    }
    const memoryButton = event.target.closest("[data-memory]");
    if (memoryButton) {
      if (queueRunning || turnQueue.length) {
        status.textContent = "Сначала дождитесь ответа.";
        return;
      }
      try {
        const action = memoryButton.dataset.memory;
        if (action === "save") {
          localStorage.setItem(BOOKMARK_KEY, JSON.stringify({ time: Date.now(), state: bookmarkState(agentState) }));
          status.textContent = "Подбор сохранён на этом устройстве.";
        } else if (action === "remove") {
          localStorage.removeItem(BOOKMARK_KEY);
          status.textContent = "Закладка удалена. Текущий диалог остался открыт.";
        } else if (action === "load") {
          const saved = readBookmark();
          if (!saved) throw Error();
          agentState = { ...saved.state, profile_version: Number(agentState.profile_version || 1) + 1 };
          lastPayload = null;
          saveSession({ lastAgentPayload: null });
          syncContextFromAgent(agentState, null, { source: "bookmark" });
          renderAgentCard(null);
          renderQuickReplies([]);
          const pending = agentState.dialogue?.pending;
          status.textContent = "Подбор восстановлен. " + (pending === "period" ? "За какой срок показать доходность?"
            : pending === "fund" ? "Уточните номер фонда." : "Задайте вопрос о подборе.");
          if (agentState.dialogue?.task) renderQuickReplies([{ label: "Продолжить сравнение", message: "Продолжим" }]);
          else if (agentState.goal && !agentState.paused) renderQuickReplies([{ label: "Обновить подбор", message: "Пересчитай подбор" }]);
        }
      } catch {
        status.textContent = "Закладка недоступна. Проверьте настройки хранения данных браузера.";
      }
      renderProfileBar();
      return;
    }
    const adjBtn = event.target.closest("[data-adj-field]");
    if (adjBtn) {
      let parsedVal = adjBtn.dataset.adjValue;
      try { parsedVal = JSON.parse(parsedVal); } catch {}
      send(adjBtn.dataset.adjLabel, { adjustment: { field: adjBtn.dataset.adjField, new_value: parsedVal } });
      return;
    }
    const qr = event.target.closest("[data-quick-reply]");
    if (qr) {
      send(qr.dataset.quickReply);
      return;
    }
    if (event.target.closest("[data-reset-goal]")) {
      send("Я передумал, начнём заново", { adjustment: { field: "reset" } });
      return;
    }
    if (event.target.closest("[data-toggle-offline]")) {
      const nextForce = shouldUseCloud(serverOptions);
      saveSession({ forceOffline: nextForce });
      const retry = log.querySelector(".mr-fund-retry");
      if (retry) retry.hidden = nextForce;
      renderProfileBar();
    }
  }, { signal: chatController.signal });
  status.addEventListener("click", event => {
    const cancelBtn = event.target.closest("[data-cancel-turn]");
    if (cancelBtn) {
      const tid = Number(cancelBtn.dataset.cancelTurn);
      cancelledTurns.add(tid);
      if (activeTurnId === tid) activeCtrl?.abort();
      status.textContent = "Запрос отменён.";
      return;
    }
    if (event.target.closest("[data-retry-chat]")) send(input.value.trim());
  });
  input.oninput = () => saveSession({ mrFundDraft: input.value });
  form.onsubmit = event => {
    event.preventDefault();
    send(input.value.trim());
  };
  if (initialMessage) send(initialMessage);
}

async function showFund() {
  const subject = currentFund();
  const details = document.createElement("div");
  details.setAttribute("aria-live", "polite");
  details.textContent = "Загружаю данные фонда…";
  content.append(details);
  try {
    await loadCatalog();
    if (!details.isConnected) return;
    const fund = fundsById.get(subject);
    if (!fund) throw new Error();
    details.innerHTML = `
      <h4>${fundTitle(fund)}</h4><p class="mr-fund-hint">${escapeHTML(fund.group_name)}</p>
      <dl class="mr-fund-figures">
        <div><dt>Расходы фонда</dt><dd>${escapeHTML(fund.fee_text)}<small>${escapeHTML(fund.fee_date)}</small></dd></div>
        <div><dt>Историческая просадка</dt><dd>${escapeHTML(fund.drawdown_text)}<small>${fund.drawdown_date ?
          `${fund.drawdown_months} мес. · ${escapeHTML(fund.drawdown_date)}` : ""}</small></dd></div>
        <div><dt>Доходность за год</dt><dd>${escapeHTML(fund.annual_return_text)}<small>${escapeHTML(fund.return_date)}</small></dd></div>
      </dl>
      <p>Просадка показывает, насколько сильно в прошлом дешевел пай после предыдущего максимума. Расходы фонда уже учтены в стоимости пая.</p>
      <div class="mr-fund-prompts">
        <button type="button" data-mr-compare="${escapeHTML(fund.id)}">Сравнить с другими</button>
        <button type="button" data-mode="explain">Задать вопрос</button>
      </div>`;
  } catch {
    details.innerHTML = 'Данные этого фонда временно недоступны. <button class="mr-fund-link" type="button" data-mode="fund">Повторить</button>';
  }
}

function syncGuide() {
  if (!goalChanged) return;
  goalChanged = false;
  document.querySelector("#app finmayak-goal")?.restore();
}

// The feet in the transparent renders sit at 82% of the square frame.
// Layout offsets deliberately ignore the animated flight transform.
function fitStudio() {
  if (!dialog.open || !actor.offsetWidth || dialog.hasAttribute("data-compact")) return;
  const size = actor.offsetWidth;
  stageArt.style.setProperty("--diameter", size * .87 + "px");
  stageArt.style.setProperty("--center", stage.offsetLeft + actor.offsetLeft + size / 2 + "px");
  stageArt.style.setProperty("--floor", stage.offsetTop + actor.offsetTop + size * .82 + "px");
}
if (typeof ResizeObserver === "function") {
  const studioResize = new ResizeObserver(fitStudio);
  for (const node of [actor,stage,presenter,presenterText]) studioResize.observe(node);
}
const beacon = stageArt.querySelector(".mf-beacon");
let parallaxFrame = 0, pointerX, pointerY;
panel.addEventListener("pointermove", e => {
  if (motion.matches || e.pointerType !== "mouse" || dialog.hasAttribute("data-light") || dialog.hasAttribute("data-compact") || stageMove) return;
  pointerX = e.clientX;
  pointerY = e.clientY;
  if (!parallaxFrame) parallaxFrame = requestAnimationFrame(() => {
    parallaxFrame = 0;
    if (!dialog.open || motion.matches) return;
    const rect = panel.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    beacon.style.translate = `${Math.round(16*((pointerX-rect.left)/rect.width-.5))}px ${Math.round(10*((pointerY-rect.top)/rect.height-.5))}px`;
  });
}, {passive:true});

// Each trip uses the same actor. A rapid click cancels the previous entrance.
let stageMove = null;
let flightFrame = 0;
let stageResize = null;
let entranceEffects = [];
function clearEntrance() {
  dialog.removeAttribute("data-flight");
  dialog.removeAttribute("data-warming");
  for (const effect of entranceEffects) effect.cancel();
  entranceEffects = [];
  dialog.querySelectorAll(".mf-trail").forEach(s => s.remove());
}
function settleStage() {
  cancelAnimationFrame(flightFrame);
  clearEntrance();
  stageMove?.cancel();
  stageMove = null;
  stageResize?.cancel();
  stageResize = null;
}
function arrive(from, end) {
  const warm = firstEntrance && prefersWebpClips;
  firstEntrance = false;
  dialog.toggleAttribute("data-warming",warm);
  const bounds = panel.getBoundingClientRect();
  const dx = from.left + from.width/2 - end.left - end.width/2;
  const dy = from.top + from.height/2 - end.top - end.height/2;
  const scale = from.width/end.width;
  const x = from.left + from.width/2 - bounds.left;
  const y = from.top + from.height/2 - bounds.top;
  const distance = Math.hypot(dx,dy);
  const duration = timing.flight;
  const ease = "cubic-bezier(.23,.72,.24,1)";
  dialog.setAttribute("data-flight","");
  if (!warm) entranceEffects.push(panel.animate([{opacity:.32},{opacity:1}],{duration:timing.panel,easing:"ease-out"}));
  const path = t => ({
    x:dx*(1-t) - Math.sin(Math.PI*t)*Math.min(72,distance*.15),
    y:dy*(1-t) - Math.sin(Math.PI*t)*Math.min(35,distance*.08)
  });
  const frames = Array.from({length:17}, (_,i) => {
    const t = i/16, pos = path(t);
    // Account for the 83% transform origin of the rendered actor.
    const k = scale + (1-scale)*t + .07*Math.sin(Math.PI*t);
    const shift = (1-k)*end.height*.33;
    return {translate:`${pos.x}px ${pos.y-shift}px`, scale:String(k)};
  });
  const flight = actor.animate(frames,{duration,easing:ease});
  stageMove = flight;
  // First paints can stall while a phone prepares its graphics pipeline.
  // Bound progress to one 30 Hz frame so the actor cannot jump to the end.
  // On subsequent openings the compositor drives the animation directly.
  if (warm) {
    flight.pause();
    let last = null, elapsed = 0;
    const advance = now => {
      if (stageMove !== flight) return;
      if (document.hidden || motion.matches || !dialog.open) return settleStage();
      if (last !== null) elapsed += Math.min(34, now-last);
      last = now;
      if (elapsed >= duration) return flight.finish();
      flight.currentTime = elapsed;
      flightFrame = requestAnimationFrame(advance);
    };
    flightFrame = requestAnimationFrame(advance);
  }
  const sparks = warm || dialog.hasAttribute("data-light") ? 0 : 4;
  for (let i=0;i<sparks;i++) {
    const t = (i+1)/5;
    const pos = path(t);
    const dot = document.createElement("i");
    dot.className = "mf-trail";
    dot.setAttribute("aria-hidden","true");
    const sign = i%2 ? 1 : -1;
    dot.style.left = x + pos.x-dx + sign*(14+i*4) + "px";
    dot.style.top = y + pos.y-dy + "px";
    dot.style.backgroundColor = ["#ee4935","#ffb65f","#ff876e"][i%3];
    panel.append(dot);
    entranceEffects.push(dot.animate([
      {transform:"scale(0) rotate(0)",opacity:0},
      {transform:"scale(1) rotate(45deg)",opacity:.9,offset:.28},
      {transform:`translate(${sign*24}px,26px) scale(.1) rotate(115deg)`,opacity:0}
    ], {duration:duration*.54,delay:duration*(.06+i*.09),fill:"both"}));
  }
  flight.onfinish = () => {
    if (stageMove !== flight) return;
    stageMove = null;
    clearEntrance();
  };
}
function enterStage(previous, opening = false) {
  settleStage();
  fitStudio();
  if (motion.matches || document.hidden || !stage.animate || !previous?.width || dialog.hasAttribute("data-keyboard")) return;
  const end = actor.getBoundingClientRect();
  if (!end.width) return;
  const small = dialog.hasAttribute("data-compact");
  if (opening && !small && CSS.supports("translate","1px")) {
    arrive(previous,end);
  }
  if (!small && opening && !dialog.matches("[data-light],[data-warming]")) {
    entranceEffects.push(presenter.querySelector(".mf-light").animate(
      [{transform:"translateX(-70%)"},{transform:"translateX(80%)"}],{duration:400,easing:"ease-out"}));
  }
  if (stageMove) return;
  const ratio = previous.width / end.width;
  const dx = previous.left + previous.width / 2 - end.left - end.width / 2;
  const dy = previous.top + previous.height * .83 - end.top - end.height * .83;
  if (Math.abs(dx) + Math.abs(dy) < 1 && Math.abs(1-ratio) < .01) return;
  const compactChange = ratio > 1.65 || ratio < .6;
  const move = actor.animate([
    { translate:compactChange ? "0 0" : `${dx}px ${dy}px`, scale:compactChange ? .91 : ratio, opacity:compactChange ? .25 : 1 },
    { translate:"0 0", scale:1, opacity:1 }
  ], { duration:timing.shift, easing:"cubic-bezier(.2,.78,.26,1)" });
  stageMove = move;
  move.onfinish = () => { if (stageMove === move) stageMove = null; };
}
motion.addEventListener("change", settleStage);

let stageExpanded = null;
function compactHeader() {
  const small = matchMedia("(max-width:700px), (max-height:490px) and (pointer:coarse)").matches;
  const keyboard = dialog.hasAttribute("data-keyboard");
  const mobileChat = small && mode === "explain";
  const short = matchMedia("(max-height:490px)").matches;
  const compact = mobileChat && (keyboard || short || (stageExpanded === null
    ? scroll.scrollTop > 18 || !!content.querySelector('[data-role=agent]') : !stageExpanded));
  dialog.toggleAttribute("data-compact", compact);
  stageToggle.hidden = !mobileChat || keyboard || short;
  stageToggle.setAttribute("aria-expanded", String(!compact));
  stageToggle.setAttribute("aria-label", compact ? "Развернуть персонажа" : "Свернуть персонажа");
}
stageToggle.addEventListener("click", () => {
  const from = actor.getBoundingClientRect();
  const before = toolbar.getBoundingClientRect().top;
  const atBottom = scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop < 8;
  stageExpanded = dialog.hasAttribute("data-compact");
  compactHeader();
  enterStage(from);
  const after = toolbar.getBoundingClientRect().top;
  if (atBottom) scroll.scrollTo({top:scroll.scrollHeight,behavior:"instant"});
  if (!motion.matches && toolbar.animate && before !== after) {
    // Animate the toolbar only. The log stays anchored and input never moves.
    stageResize = toolbar.animate([{transform:`translateY(${before-after}px)`,opacity:.25},
      {transform:"translateY(0)",opacity:1}], {duration:210,easing:"cubic-bezier(.2,.78,.26,1)"});
  }
  if (stageExpanded && !activeClip) animate("nod");
});
scroll.addEventListener("scroll",compactHeader,{passive:true});
function leaveChat() {
  if (mode !== "explain" || !chatController) return;
  chatScrollTop = scroll.scrollTop;
  chatController.abort();
  chatController = null;
  explainResetHandler = null;
}

// One interruptible entrance on the live content, with no document snapshots.
function show(next, opts = {}) {
  dialog.toggleAttribute("data-arriving", !!opts.launchRect);
  const from = opts.launchRect || actor.getBoundingClientRect();
  content.dataset.direction = next === "start" || (next === "explain" && mode === "compare") ? "back" : "forward";
  stageExpanded = null;
  risk.open = false;
  leaveChat();
  stopVoice();
  const keepTablet = (activeClip === "tablet" || activeClip === "tablet-in") &&
    (next === "goal" || next === "explain" && opts.initialMessage);
  if (!keepTablet) stopAnimation(true);
  if (mode === "goal" && next !== "goal") syncGuide();
  mode = next === "fund" && !currentFund() ? "start" : next;
  if (mode !== "explain") explainResetHandler = null;
  if (mode === "compare") {
    compareOrigin = opts.origin || compareOrigin || "manual";
    if (typeof opts.educational === "boolean") compareEducationalOverride = opts.educational;
    else if (!opts.preserveOverride) compareEducationalOverride = isEducationalComparison() ? true : null;
  } else {
    compareOrigin = "manual";
    compareEducationalOverride = null;
  }
  stageState("ready", mode === "compare" ? comparisonGreeting() : PRESENTER[mode]);
  dialog.dataset.mode = mode;
  dialog.removeAttribute("data-compact");
  toolbar.hidden = mode === "start";
  updateViewSwitch();
  composer.replaceChildren();
  composer.hidden = true;
  outcome = null;
  const headingText = mode === "compare" && (compareEducationalOverride === true || isEducationalComparison())
    ? "Учебное сравнение фондов"
    : TITLES[mode];
  content.innerHTML = `<h3 id="mr-fund-mode-title" tabindex="-1">${headingText}</h3>`;
  if (mode === "start") showStart();
  if (mode === "goal") showGoal();
  if (mode === "compare") showComparison();
  if (mode === "explain") showExplain(opts.initialMessage || "");
  if (mode === "fund") showFund();
  // Let showModal measure the finished panel once, with the correct initial focus.
  if (opts.launchRect) {
    dialog.toggleAttribute("data-warming", firstEntrance && prefersWebpClips && !motion.matches);
    content.firstElementChild.setAttribute("autofocus", "");
    if (typeof dialog.showModal === "function") dialog.showModal();
    else {
      dialog.classList.add("mr-fund-dialog-fallback");
      dialog.setAttribute("role", "dialog");
      dialog.setAttribute("open", "");
    }
  }
  replayEnter(content);
  if ((mode === "goal" && content.querySelector("finmayak-goal")?.step !== 7) || opts.initialMessage) playTablet();
  if (document.activeElement !== content.firstElementChild) content.firstElementChild.focus({ preventScroll: true });
  const restoreChat = mode === "explain" && !opts.initialMessage;
  const back = readSession().mrFundReturn;
  if (restoreChat && back?.url === currentReturnUrl()) {
    chatScrollTop = back.top;
    content.querySelectorAll(".mf-graph").forEach((g,i)=>selectPlot(g,back.plots?.[i]));
    saveSession({mrFundReturn:null});
  }
  scroll.scrollTo({ top: restoreChat ? chatScrollTop ?? scroll.scrollHeight : 0, behavior: "instant" });
  compactHeader();
  enterStage(from, !!opts.launchRect);
  if (mode === "goal" || opts.initialMessage) currentLine = null;
  else if (mode === "start") speak(FIXED_RECORDINGS.start, { clip: "offer", exactId: "start" });
  else speak(mode === "compare" ? comparisonGreeting() : PRESENTER[mode], { clip: "explain" });
}

const viewport = window.visualViewport;

function fitDialogToViewport() {
  if (!viewport) return;
  const keyboard = window.innerHeight - viewport.height > 120 && viewport.scale === 1;
  if (keyboard && (stageMove || stageResize)) settleStage();
  const followReply = dialog.open && mode === "explain" && keyboard &&
    composer.contains(document.activeElement) && scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop < 8;
  dialog.toggleAttribute("data-keyboard", keyboard);
  compactHeader();
  root.style.setProperty("--mr-viewport-height", `${viewport.height}px`);
  root.style.setProperty("--mr-viewport-top", `${viewport.offsetTop}px`);
  if (followReply) scroll.scrollTo({top:scroll.scrollHeight,behavior:"instant"});
}

function openDialog(next = mode) {
  if (dialog.hasAttribute("open")) return;
  const launchRect = actor.getBoundingClientRect();
  ids = storedSelection();
  criterion = getCriterion();
  clearTimeout(hintTimer);
  clearTimeout(idleTimer);
  hideHint();
  clearTimeout(hoverTimer);
  fitDialogToViewport();
  stage.append(actor);
  dock.hidden = true;
  launcher.setAttribute("aria-expanded", "true");
  show(next, {launchRect});
  rotation = 0;
  sampleCadence();
  scheduleIdleMotion();
}

launcher.addEventListener("click", () => openDialog(readSession().mrFundReturn?.url === currentReturnUrl() ? "explain" : mode));
window.addEventListener("finmayak:open-agent", event => {
  const nextMode = event.detail?.mode === "goal" ? "goal" : "start";
  openDialog(nextMode);
});
const telegramStartMode = new URLSearchParams(location.search).get("mini") ||
  window.Telegram?.WebApp?.initDataUnsafe?.start_param || "";
if (["start", "goal", "compare", "explain"].includes(telegramStartMode)) {
  setTimeout(() => openDialog(telegramStartMode), 120);
}
function resumeAfterCard() {
  if (readSession().mrFundReturn?.url === currentReturnUrl() && !dialog.open) openDialog("explain");
}
window.addEventListener("pageshow",resumeAfterCard);
setTimeout(resumeAfterCard,0);
let viewportFrame = 0;
function queueViewport() {
  if (viewportFrame || !dialog.open) return;
  viewportFrame = requestAnimationFrame(() => {
    viewportFrame = 0;
    if (dialog.open) fitDialogToViewport();
  });
}
viewport?.addEventListener("resize", queueViewport);
viewport?.addEventListener("scroll", queueViewport);

function closeDialog() {
  if (typeof dialog.close === "function") {
    dialog.close();
  } else {
    dialog.removeAttribute("open");
    dialog.dispatchEvent(new Event("close"));
  }
}

dialog.addEventListener("close", () => {
  if (dialog.open) return;
  settleStage();
  leaveChat();
  stopVoice();
  stopAnimation();
  launcher.prepend(actor);
  syncGuide();
  content.replaceChildren();
  composer.replaceChildren();
  composer.hidden = true;
  dock.hidden = false;
  launcher.setAttribute("aria-expanded", "false");
  if (lastInteractionKeyboard) launcher.focus({ preventScroll: true });
  else {
    if (document.activeElement === launcher) launcher.blur();
    requestAnimationFrame(() => {
      if (!lastInteractionKeyboard && document.activeElement === launcher) launcher.blur();
    });
  }
  scheduleHint(18000);
  lastActivity = performance.now();
  scheduleIdleMotion();
  playTablet();
});

dialog.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (event.target === dialog || button?.hasAttribute("data-close")) closeDialog();
  if (button?.dataset.mode && Object.hasOwn(TITLES, button.dataset.mode)) {
    if (button.dataset.mode === "compare") {
      saveSession({ compareEducational: isEducationalComparison() });
    }
    show(button.dataset.mode);
  }
  if (button?.dataset.mrCompare) {
    const choices = button.dataset.mrCompare.split(",").filter(Boolean);
    ids = (choices.length === 1 ? [...new Set([...choices, ...ids])] : choices).slice(0, MAX_FUNDS);
    criterion = button.dataset.criterion || criterion;
    const isEduBtn = button.dataset.mrEducational === "true" || isEducationalComparison();
    const origin = button.dataset.compareOrigin || (isEduBtn ? "edu" : "manual");
    saveSession({ compareEducational: isEduBtn });
    if (origin === "manual") setSelection(ids);
    show("compare", { origin, educational: isEduBtn, preserveOverride: true });
  }
  const link = event.target.closest("a[href]");
  if (link?.matches("[data-full-comparison]")) setSelection(new URL(link.href).searchParams.get("funds").split(","));
  const subject = link?.pathname.match(/^\/funds\/(\d+)$/)?.[1];
  if (subject) {
    if (mode === "explain") saveSession({mrFundReturn:{url:currentReturnUrl(),top:scroll.scrollTop,
      plots:[...content.querySelectorAll(".mf-graph")].map(g=>g.querySelector("[data-series]:not([hidden])")?.dataset.series)}});
    const returnUrl = mode === "compare" ? fullComparisonURL(ids, criterion) : currentReturnUrl();
    saveSession({ fundReturn: { fundId: subject, url: returnUrl } });
  }
});

dialog.addEventListener("finmayak:guide-saved", () => { goalChanged = true; });
dialog.addEventListener("finmayak:guide-question", event => {
  outcome = null;
  stageState("question", event.detail.hint || PRESENTER.goal);
  speak(event.detail.title, { clip: "question", exactId: "question-" + event.detail.number });
});
dialog.addEventListener("finmayak:goal-result", event => {
  if (!dialog.open || mode !== "goal") return;
  const next = event.detail.outcome;
  const key = next + "|" + event.detail.message;
  const changed = key !== outcome;
  outcome = key;
  if (changed && event.detail.completed) {
    const offer = next === "offer";
    const line = event.detail.message || (offer ? FIXED_RECORDINGS.offer : "Давайте проверим ваши условия.");
    stageState(offer ? "offer" : "answer", line);
    speak(line, { clip: offer ? "guide" : "explain", exactId: offer ? "offer" : "no_match" });
  }
  if (event.detail.completed && changed) event.target.querySelector("[data-goal-result] h2")?.focus();
});

window.addEventListener(CONTEXT_EVENT, event => {
  if (event.detail?.agentState) {
    if (event.detail.agentState.criterion) criterion = event.detail.agentState.criterion;
    if (Array.isArray(event.detail.agentState.fund_ids)) {
      ids = event.detail.agentState.fund_ids.map(String);
    }
    if (event.detail.source === "guide-reset" && explainResetHandler) {
      explainResetHandler(event.detail.agentState);
    }
  } else if (event.detail?.source === "compare") {
    if (event.detail.criterion) criterion = event.detail.criterion;
    if (Array.isArray(event.detail.fundIds)) ids = event.detail.fundIds.map(String);
  }
  updateViewSwitch();
});

document.addEventListener("inertia:navigate", () => {
  if (dialog.open) return;
  mode = "start";
  if (location.pathname === hintPath) return;
  hintPath = location.pathname;
  hintIndex = 0;
  clearTimeout(hintTimer);
  hideHint();
  stopAnimation();
  lastActivity = performance.now();
  scheduleIdleMotion();
  playTablet();
  scheduleHint(850);
});
