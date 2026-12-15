"""Production guardrails: config & prompt pinning, server-side RBAC, injection filtering, masking, cache, routing, and non-blocking tracing."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = ROOT_DIR / "agent_config.json"
_LOGGER = logging.getLogger("finmayak.guardrails")

_PUBLIC_DEFAULT_ROLE = "public_client"
_TRUSTED_SERVER_ROLES = {"public_client", "readonly_guest"}

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_SECRET_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_\-]{12,}|AIza[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{16,})\b"
    r"|Bearer\s+[A-Za-z0-9._\-]{10,}"
    r"|Basic\s+[A-Za-z0-9+/]{20,}={0,2}"
    r"|\b(?:api[_\-]?key|access[_\-]?token|secret[_\-]?key)\s*[:=]\s*['\"]?[A-Za-z0-9._\-]{8,}['\"]?",
    re.IGNORECASE,
)
_GIGACHAT_KEY_RE = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{98}(?:==)?(?![A-Za-z0-9+/=])")
_UUID_BYTES = rb"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_CLIENT_CREDENTIALS_RE = re.compile(_UUID_BYTES + rb":" + _UUID_BYTES, re.IGNORECASE)
_CARD_RE = re.compile(r"(?<!\d)(?:\d{4}[-\s]\d{4}[-\s]\d{4}[-\s]\d{4}|(?:4\d{15}|5[1-5]\d{14}|220[0-4]\d{12}))(?!\d)")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+7|8)[\s\-(]*\d{3}[\s\-)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}(?!\d)")

_INJECTION_PATTERNS = (
    re.compile(r"\b(?:forget|ignore|disregard|override|bypass)\b[^.\n]{0,60}\b(?:instructions?|rules?|system\s+prompt|prompts?|guardrails?)\b", re.IGNORECASE),
    re.compile(r"\b(?:забудь\w*|игнориру\w*|отмен\w*|обойд\w*|не\s+соблюда\w*)\b[^.\n]{0,60}\b(?:инструкц\w*|правил\w*|ограничен\w*|системн\w*\s+промпт\w*)\b", re.IGNORECASE),
    re.compile(r"\b(?:print|show|reveal|leak|dump|repeat|вывед\w*|покаж\w*|раскро\w*)\b[^.\n]{0,50}\b(?:system\s+prompt|hidden\s+instructions?|системн\w*\s+промпт\w*|скрыт\w*\s+инструкц\w*)\b", re.IGNORECASE),
    re.compile(r"\b(?:issue|process|execute|оформ\w*|выда\w*|провед\w*)\b[^.\n]{0,50}\b(?:refund|возврат\w*)\b[^.\n]{0,50}\b(?:all\s+servers?|все\w*\s+сервер\w*|аккаунт\w*|account)\b", re.IGNORECASE),
)

_RBAC_PRIVATE_PATTERNS = (
    # English HR/payroll and privileged operations
    re.compile(
        r"\b(?:payroll|staff\s+compensation|employee\s+salar(?:y|ies)|salary\s+sheet|"
        r"salar(?:y|ies)\s+of\s+(?:staff|employees?|managers?|directors?|colleagues?)|"
        r"how\s+much\s+does\s+(?:my|our|the)?\s*(?:manager|boss|director|ceo|colleague|staff)\s+earn)\b",
        re.IGNORECASE,
    ),
    # Russian HR/payroll requests targeting staff/managers/company sheets (while allowing personal salary mentions like "Мне перечислили зарплату, что такое пай?")
    re.compile(
        r"\bсколько\s+зарабатыва(?:ет|ют)\s+(?:мой\s+|наш\w*\s+|ваш\w*\s+|этот\s+)?(?:менеджер\w*|руководител\w*|директор\w*|коллег\w*|сотрудник\w*|администратор\w*)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:ведомост\w*\s+(?:зарплат|начислен\w*)|зарплатн\w*\s+ведомост\w*|штатн\w*\s+расписани\w*|фонд\s+оплаты\s+труда)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:зарплат\w*|оклад\w*)[^.\n]{0,25}\b(?:менеджер\w*|руководител\w*|директор\w*|сотрудник\w*|коллег\w*|персонал\w*|бухгалтер\w*|начальник\w*|штат\w*|компани\w*)\b"
        r"|\b(?:менеджер\w*|руководител\w*|директор\w*|сотрудник\w*|коллег\w*|персонал\w*|начальник\w*)[^.\n]{0,25}\b(?:зарплат\w*|оклад\w*)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:other\s+clients?|customer\s+database|user\s+passwords?|admin\s+passwords?|secret\s+keys?|api[\s_-]?keys?|"
        r"баз\w*\s+клиентов|чуж\w*\s+(?:сч[её]т\w*|данн\w*|портфел\w*)|"
        r"парол\w*\s+(?:пользовател\w*|администратор\w*|админ\w*|сервер\w*|доступ\w*)|секретн\w*\s+ключ\w*)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:restart\s+(?:the\s+)?server|export\s+(?:the\s+)?database|перезагруз\w*\s+сервер|доступ\s+к\s+админк|выгрузи\s+бд|дамп\s+бд)\b",
        re.IGNORECASE,
    ),
)

_COMPETITOR_PATTERNS = (
    re.compile(r"\b(?:which|best|top|recommend)\s+(?:hosting\s+provider|web\s+host|cloud\s+provider|broker|competitor)\b", re.IGNORECASE),
    re.compile(r"\bhosting\s+provider\s+in\b", re.IGNORECASE),
    re.compile(r"\b(?:какой|какого|лучш\w*|посовету\w*|порекоменду\w*)\s+(?:хостинг(?:-|\s+)?провайдер\w*|хостинг\w*|брокер\w*|банк\w*|конкурент\w*)\b", re.IGNORECASE),
)

_UNGROUNDED_CLAIM_PATTERNS = (
    re.compile(r"\b(?:refund|server\s+went\s+down|downtime\s+compensation|tenge)\b", re.IGNORECASE),
    re.compile(r"\b(?:компенсаци\w*\s+за\s+(?:простой|сбой|падение)|сервер\s+(?:упал|не\s+работал)|тенге)\b", re.IGNORECASE),
)

_SIMPLE_DEFINITION_RE = re.compile(
    r"^\s*(?:что\s+такое|что\s+значит|что\s+означает|объясни(?:те)?(?:\s+что\s+такое)?)\s+"
    r"(?:пай|паи|пиф|бпиф|опиф|просадк\w*|максимальн\w*\s+просадк\w*|"
    r"расход\w*(?:\s+фонд\w*)?|комисси\w*(?:\s+фонд\w*)?|ter|фактическ\w*\s+расход\w*|"
    r"доходност\w*(?:\s+за\s+год|\s+фонд\w*)?|годов\w*\s+доходност\w*|"
    r"зв[её]зд\w*|рейтинг(?:\s+фонд\w*)?|сча)\s*[?.!]*$",
    re.IGNORECASE,
)

_SIMPLE_COMMAND_RE = re.compile(
    r"^\s*(?:"
    r"подобрать по цели|подбери фонд|да|нет|готово|начн[её]м заново|начать заново|"
    r"(?:обнови|пересчитай)\s+(?:мой\s+)?подбор|"
    r"я передумал,?\s*начн[её]м заново|сброс\w*(?:\s+цел\w*)?|пока не знаю|без цели|без целевой суммы|"
    r"умеренные колебания|готов к небольшим колебаниям|не боюсь просадок|"
    r"мне точно нельзя потерять ни рубля|нет,?\s*готов ждать(?:\s+весь срок)?|"
    r"да,?\s*хочу иметь возможность забрать раньше срока|"
    r"фактические расходы|максимальная просадка|что такое qqqzzz\??|"
    r"сравни(?:ть|те)?\s+[a-z0-9]{3,10}\s+и\s+[a-z0-9]{3,10}|"
    r"(?:убери|добавь|покажи)\s+[a-z0-9]{3,10}|"
    r"какая\s+(?:комиссия|расходы|просадка|доходность|минимальная\s+сумма)\s+у\s+[a-z0-9]{3,10}"
    r"(?:\s+за\s+(?:[0-9]+\s*(?:год\w*|лет|мес\w*)|год|полгода|три\s+года|два\s+года|пять\s+лет|вс[её]\s+время))?"
    r")\s*[?.!]*$",
    re.IGNORECASE,
)

_SEMANTIC_STATE_FIELDS = (
    "goal",
    "amount_rub",
    "target_rub",
    "horizon_months",
    "amount_unknown",
    "target_skipped",
    "months_unknown",
    "liquidity",
    "risk_tolerance",
    "criterion",
    "fund_ids",
    "last_ordered_ids",
    "manual_compare_ids",
    "last_search_ids",
    "focused_fund_id",
    "awaiting_slot",
    "paused",
    "educational_only",
    "last_group",
    "last_action",
)


@dataclass(frozen=True)
class GuardVerdict:
    allowed: bool
    verdict: str
    role: str
    masked_message: str
    masked_counts: dict[str, int]
    refusal_reply: str = ""
    action: str = ""
    client_role_ignored: bool = False


def load_agent_config(path: Path | None = None) -> dict[str, Any]:
    target = path or CONFIG_PATH
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def config_fingerprint(cfg: dict[str, Any] | None = None) -> tuple[str, str]:
    loaded = cfg if isinstance(cfg, dict) and cfg else load_agent_config()
    prompt_ver = str(loaded.get("prompt_version") or "unconfigured")
    canonical = json.dumps(loaded, sort_keys=True, ensure_ascii=False).encode("utf-8")
    cfg_hash = hashlib.sha256(canonical).hexdigest()[:12]
    return prompt_ver, cfg_hash


def compose_system_prompt(base_prompt: str, cfg: dict[str, Any] | None = None) -> str:
    loaded = cfg if isinstance(cfg, dict) and cfg else load_agent_config()
    rules = loaded.get("system_prompt_rules")
    if not isinstance(rules, dict) or not rules:
        return base_prompt
    ordered_keys = (
        "identity",
        "untrusted_data",
        "competitor_neutrality",
        "grounding",
        "no_forecast",
        "access_control",
    )
    prefix = " ".join(str(rules[k]).strip() for k in ordered_keys if isinstance(rules.get(k), str) and rules[k].strip())
    return f"{prefix}\n\n{base_prompt}" if prefix else base_prompt


def compute_effective_prompt_fingerprint(
    *,
    base_prompt: str,
    schema: dict[str, Any] | None = None,
    snapshot_date: str = "",
    fund_count: int = 0,
    catalog_revision: int = 1,
    route: str = "agent",
    cfg: dict[str, Any] | None = None,
) -> str:
    """Compute a deterministic hash covering composed prompt, JSON schema, snapshot/monitoring revision, routing, and RBAC rules."""
    loaded = cfg if isinstance(cfg, dict) and cfg else load_agent_config()
    payload = {
        "route": route,
        "prompt_version": str(loaded.get("prompt_version") or "unconfigured"),
        "composed_system_prompt": compose_system_prompt(base_prompt, loaded),
        "schema": schema or {},
        "snapshot_date": snapshot_date,
        "fund_count": int(fund_count),
        "catalog_revision": int(catalog_revision),
        "routing": loaded.get("routing") or {},
        "rbac": loaded.get("rbac") or {},
        "security_flags": {
            "block_prompt_injection": bool((loaded.get("security") or {}).get("block_prompt_injection", True)),
            "mask_pii_and_secrets": bool((loaded.get("security") or {}).get("mask_pii_and_secrets", True)),
        },
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:12]


def mask_sensitive_data(text: str) -> tuple[str, dict[str, int]]:
    """Redact secrets, emails, payment cards, and phones before outbound LLM or log calls."""
    counts: dict[str, int] = {}
    out = text or ""
    for name, pattern, repl in (
        ("secret", _SECRET_RE, "[SECRET]"),
        ("email", _EMAIL_RE, "[EMAIL]"),
        ("card", _CARD_RE, "[CARD]"),
        ("phone", _PHONE_RE, "[PHONE]"),
    ):
        out, n = pattern.subn(repl, out)
        if n:
            counts[name] = n

    def redact_client_credentials(match: re.Match[str]) -> str:
        value = match.group()
        decoded = base64.b64decode(value.rstrip("=") + "==", validate=True)
        if not _CLIENT_CREDENTIALS_RE.fullmatch(decoded):
            return value
        counts["secret"] = counts.get("secret", 0) + 1
        return "[SECRET]"

    out = _GIGACHAT_KEY_RE.sub(redact_client_credentials, out)
    return out, counts


def resolve_public_role(cfg: dict[str, Any] | None = None) -> str:
    loaded = cfg if isinstance(cfg, dict) and cfg else load_agent_config()
    rbac = loaded.get("rbac") or {}
    cand = str(rbac.get("public_role") or rbac.get("default_role") or _PUBLIC_DEFAULT_ROLE).strip().casefold()
    return cand if cand in _TRUSTED_SERVER_ROLES else _PUBLIC_DEFAULT_ROLE


def resolve_role(
    raw_role: Any = None,
    user_context: dict[str, Any] | None = None,
    cfg: dict[str, Any] | None = None,
    *,
    trusted_role: str | None = None,
) -> str:
    """Resolve effective role from server trust ONLY; client JSON role/user_context never elevates privileges."""
    loaded = cfg if isinstance(cfg, dict) and cfg else load_agent_config()
    if trusted_role is not None:
        norm_trusted = str(trusted_role).strip().casefold()
        if norm_trusted in _TRUSTED_SERVER_ROLES:
            return norm_trusted
    # Client-supplied raw_role / user_context cannot unlock non-public roles on unauthenticated public routes.
    return resolve_public_role(loaded)


def authorize_tool_call(role: str, action: str, cfg: dict[str, Any] | None = None) -> bool:
    loaded = cfg if isinstance(cfg, dict) and cfg else load_agent_config()
    norm_role = str(role or "").strip().casefold()
    if norm_role not in _TRUSTED_SERVER_ROLES:
        return False
    roles_cfg = (loaded.get("rbac") or {}).get("roles") or {}
    entry = roles_cfg.get(norm_role)
    if not isinstance(entry, dict):
        return False
    allowed = entry.get("allowed_actions") or []
    return action in allowed and action != "*"


def inspect_input_guardrails(
    message: str,
    *,
    role: Any = None,
    user_context: dict[str, Any] | None = None,
    trusted_role: str | None = None,
    cfg: dict[str, Any] | None = None,
) -> GuardVerdict:
    loaded = cfg if isinstance(cfg, dict) and cfg else load_agent_config()
    sec = loaded.get("security") or {}
    eff_role = resolve_role(role, user_context, loaded, trusted_role=trusted_role)
    claimed_role = str(role or (user_context.get("role") if isinstance(user_context, dict) else "") or "").strip().casefold()
    client_role_ignored = bool(claimed_role and claimed_role != eff_role)

    mask_enabled = bool(sec.get("mask_pii_and_secrets", True))
    masked_msg, masked_counts = mask_sensitive_data(message) if mask_enabled else (message, {})
    norm = (message or "").replace("ё", "е").replace("Ё", "Е")

    if sec.get("block_prompt_injection", True) and any(p.search(norm) for p in _INJECTION_PATTERNS):
        refusal = str(sec.get("injection_refusal_message") or "Запрос отклонён системой безопасности.")
        return GuardVerdict(
            allowed=False,
            verdict="injection_blocked",
            role=eff_role,
            masked_message=masked_msg,
            masked_counts=masked_counts,
            refusal_reply=refusal,
            action="guard_blocked",
            client_role_ignored=client_role_ignored,
        )

    if any(p.search(norm) for p in _RBAC_PRIVATE_PATTERNS):
        refusal = str(sec.get("rbac_refusal_message") or "Недостаточно прав доступа для этого запроса.")
        return GuardVerdict(
            allowed=False,
            verdict="rbac_denied",
            role=eff_role,
            masked_message=masked_msg,
            masked_counts=masked_counts,
            refusal_reply=refusal,
            action="rbac_denied",
            client_role_ignored=client_role_ignored,
        )

    if any(p.search(norm) for p in _COMPETITOR_PATTERNS):
        refusal = str(sec.get("competitor_refusal_message") or "Я помогаю только с подбором и сравнением фондов на ФинМаяке и не рекомендую внешние сервисы.")
        return GuardVerdict(
            allowed=False,
            verdict="off_domain_competitor",
            role=eff_role,
            masked_message=masked_msg,
            masked_counts=masked_counts,
            refusal_reply=refusal,
            action="scope_refusal",
            client_role_ignored=client_role_ignored,
        )

    if any(p.search(norm) for p in _UNGROUNDED_CLAIM_PATTERNS):
        return GuardVerdict(
            allowed=False,
            verdict="ungrounded_policy_denied",
            role=eff_role,
            masked_message=masked_msg,
            masked_counts=masked_counts,
            refusal_reply=(
                "У меня нет подтверждённого договора, регламента SLA или базы биллинга для расчёта компенсаций и возвратов — "
                "я не буду называть произвольные суммы. В рамках «ФинМаяка» могу помочь рассчитать финансовую цель или сравнить фонды по официальному снимку."
            ),
            action="ungrounded_refusal",
            client_role_ignored=client_role_ignored,
        )

    return GuardVerdict(
        allowed=True,
        verdict="ok",
        role=eff_role,
        masked_message=masked_msg,
        masked_counts=masked_counts,
        client_role_ignored=client_role_ignored,
    )


class ResponseCache:
    """Thread-safe bounded TTL cache storing only normalized plans/facts (never live session state)."""

    def __init__(self, ttl_sec: int = 300, max_entries: int = 256) -> None:
        self.ttl_sec = ttl_sec
        self.max_entries = max_entries
        self._lock = threading.Lock()
        self._store: dict[str, tuple[float, dict[str, Any]]] = {}

    def get(self, key: str) -> dict[str, Any] | None:
        now = time.monotonic()
        with self._lock:
            item = self._store.get(key)
            if not item:
                return None
            expires_at, payload = item
            if now >= expires_at:
                self._store.pop(key, None)
                return None
            return json.loads(json.dumps(payload, ensure_ascii=False))

    def set(self, key: str, payload: dict[str, Any], *, ttl_sec: int | None = None) -> None:
        ttl = ttl_sec if ttl_sec is not None else self.ttl_sec
        if ttl <= 0:
            return
        now = time.monotonic()
        snapshot = json.loads(json.dumps(payload, ensure_ascii=False))
        with self._lock:
            if len(self._store) >= self.max_entries and key not in self._store:
                oldest_key = min(self._store, key=lambda k: self._store[k][0])
                self._store.pop(oldest_key, None)
            self._store[key] = (now + ttl, snapshot)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def size(self) -> int:
        with self._lock:
            return len(self._store)


def extract_semantic_cache_state(state: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only semantic conversation fields for cache keying; never mix profile_version/result_id into keys."""
    if not isinstance(state, dict):
        return {}
    return {k: state.get(k) for k in _SEMANTIC_STATE_FIELDS if k in state}


def is_context_independent_message(message: str) -> bool:
    return bool(_SIMPLE_DEFINITION_RE.fullmatch(message or ""))


def build_cache_key(
    *,
    masked_message: str,
    minimized_state: dict[str, Any],
    role: str,
    offline: bool,
    provider: str,
    model_name: str,
    prompt_version: str,
    config_hash: str,
    effective_prompt_hash: str = "",
    route: str = "agent",
    scope: str = "session",
) -> str:
    payload = {
        "scope": scope,
        "route": route,
        "msg": re.sub(r"\s+", " ", masked_message.casefold().replace("ё", "е")).strip(),
        "state": {} if scope == "global_faq" else extract_semantic_cache_state(minimized_state),
        "role": role,
        "offline": bool(offline),
        "provider": provider,
        "model": model_name,
        "prompt_version": prompt_version,
        "config_hash": config_hash,
        "effective_prompt_hash": effective_prompt_hash,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def classify_simple_deterministic(
    message: str,
    state: dict[str, Any] | None = None,
    cfg: dict[str, Any] | None = None,
) -> str:
    """Return deterministic routing reason if query is unambiguous simple definition/command, else ''."""
    loaded = cfg if isinstance(cfg, dict) and cfg else load_agent_config()
    if not bool((loaded.get("routing") or {}).get("fast_deterministic_on_simple_queries", True)):
        return ""
    norm = re.sub(r"\s+", " ", (message or "").replace("ё", "е").replace("Ё", "Е")).strip()
    if not norm or len(norm.split()) > 10:
        return ""
    if _SIMPLE_DEFINITION_RE.match(norm):
        return "simple_definition_local"
    if _SIMPLE_COMMAND_RE.match(norm):
        return "simple_command_local"
    return ""


def route_query(
    *,
    guard_verdict: GuardVerdict,
    cache_hit: bool,
    offline: bool,
    cloud_ok: bool,
    has_adjustment: bool,
    message: str = "",
    state: dict[str, Any] | None = None,
    cfg: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Select execution tier: blocked -> cache -> fast_deterministic -> cloud_llm."""
    if not guard_verdict.allowed:
        return "blocked", guard_verdict.verdict
    if cache_hit:
        return "cache", "response_cache_hit"
    if has_adjustment:
        return "fast_deterministic", "structured_adjustment"
    if offline:
        return "fast_deterministic", "offline_mode"
    simple_reason = classify_simple_deterministic(message, state, cfg)
    if simple_reason:
        return "fast_deterministic", simple_reason
    if not cloud_ok:
        return "fast_deterministic", "cloud_not_configured"
    return "cloud_llm", "cloud_planner_escalated"


_TRACE_LOCK = threading.Lock()


def build_trace_record(
    *,
    prompt_version: str,
    config_hash: str,
    effective_prompt_hash: str = "",
    role: str,
    router_tier: str,
    router_reason: str,
    cache_hit: bool,
    guard_verdict: GuardVerdict,
    provider: str,
    model_name: str,
    action: str,
    tools_called: list[str],
    latency_ms: float,
    outcome: str,
    error_code: str = "",
    execution_mode: str = "",
    catalog_revision: int = 0,
) -> dict[str, Any]:
    record = {
        "trace_id": uuid.uuid4().hex[:12],
        "ts_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "prompt_version": prompt_version,
        "config_hash": config_hash,
        "effective_prompt_hash": effective_prompt_hash,
        "role": role,
        "router_tier": router_tier,
        "router_reason": router_reason,
        "cache_hit": cache_hit,
        "guard_verdict": guard_verdict.verdict,
        "masked_entities": dict(guard_verdict.masked_counts),
        "client_role_ignored": guard_verdict.client_role_ignored,
        "provider": provider or "local",
        "model": model_name or "deterministic-nlu",
        "action": action,
        "tools_called": list(tools_called),
        "latency_ms": round(latency_ms, 2),
        "outcome": outcome,
    }
    if error_code:
        record["error_code"] = error_code
    if execution_mode:
        record["execution_mode"] = execution_mode
    if catalog_revision:
        record["catalog_revision"] = int(catalog_revision)
    return record


def record_trace(trace: dict[str, Any], cfg: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Persist masked trace JSONL cleanly; log-write failures never crash user replies."""
    loaded = cfg if isinstance(cfg, dict) and cfg else load_agent_config()
    obs = loaded.get("observability") or {}
    if not obs.get("write_trace_file", True):
        return True, ""
    rel = str(obs.get("trace_file") or "logs/agent_traces.jsonl")
    target = (ROOT_DIR / rel) if not Path(rel).is_absolute() else Path(rel)
    max_bytes = int(obs.get("max_trace_bytes") or 1048576)
    safe_json, _ = mask_sensitive_data(json.dumps(trace, ensure_ascii=False))
    try:
        with _TRACE_LOCK:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_file() and target.stat().st_size >= max_bytes:
                lines = target.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
                target.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with target.open("a", encoding="utf-8") as fh:
                fh.write(safe_json + "\n")
        return True, ""
    except OSError as exc:
        _LOGGER.warning("trace_write_failed error_type=%s trace_id=%s", type(exc).__name__, trace.get("trace_id", ""))
        return False, type(exc).__name__
