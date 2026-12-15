# SPRINT_BACKEND_RESULTS — отчёт по серверной части «Мистер Фонд»

Дата отчёта: `2026-12-12`  
Спринт: `SPRINT_ANTIGRAVITY.md` (разделение ответственности с `SPRINT_CODEX.md` сохранено).  
Не изменены: `static/`, `mascot_3d/`, `DEMO.md`, `verify_*.py`, `fund_conversation.py`, `build_zip.py`.

---

## 1. Аудит продовой/локальной инфраструктуры и достоверность мониторинга

### Наблюдения по публичному деплою (read-only до правки кода)
- URL сборки: `https://ddbupdxumfbmyakpiopxmlsalchvaqertwl.vercel.app`
- `/api/health`: `build_fingerprint="abc7d37b33ea"`, `pid=8`, `fund_count=376`, `snapshot_date="10.12.2026"`, `monitoring_revision=1`, `live_moex_updated=0`, `live_finmayak_updated=0`, `cloud_configured=true` (`GigaChat-3-Ultra`), `gemini_tts_configured=false`.
- `/api/monitoring`: `mode="hybrid"`, `fallback_active=true`, `fallback_reason="initial_baseline_no_sync_yet"`, `shared_storage_configured=false`, `shared_storage_backend="none_ephemeral_local"`, `missing_cloud_config=["KV_REST_API_URL / ...", "CRON_SECRET / ..."]`.
- `vercel env ls`: заданы 6 переменных Production для LLM/конфигурации (`LLM_PROVIDER`, `GIGACHAT_MODEL`, `GIGACHAT_SCOPE`, `GIGACHAT_CA_BUNDLE`, `GIGACHAT_AUTH_KEY`, `FINMAYAK_DISABLE_BG_MONITOR`; значения не раскрываются). Переменные общего KV/Redis хранилища и секрет планировщика отсутствуют; при холодном старте на Vercel (`VERCEL=1`) фоновый поток отключён, новый экземпляр читает встроенный снимок каталога и без общего хранилища остаётся на `revision=1`.
- Проверка прямой доступности источников с локальной машины: `iss.moex.com` (`URLError: CERTIFICATE_VERIFY_FAILED`) и `finmayak.com` (TLS handshake timeout) заблокированы внешним сетевым/TLS окружением — подтверждённый внешний блокер. Офлайн/мок-прогоны и воспроизводимый локальный кэш `logs/live_monitoring_cache.json` (`live_finmayak_updated=369`, `live_moex_updated=0`) проверены.
- Сверка TTS (`tts.py` и `static/mr-fund/voice-manifest.json`): расхождений нет (`tts_manifest_match: True`, 37 записей в `entries`). Gemini TTS отключён.

### Реализованные меры надёжности мониторинга
1. **Разделение обновлений по полям (`catalog.py`, `monitor.py`):** в `Fund` добавлено `live_fields: tuple[str, ...]`. Котировка MOEX ISS выставляет только `"live_price_rub"` (и при применимости `"min_amount"`), и никогда не помечает расходы (`"fee"`), просадку (`"drawdown"`) или звёзды как живые данные.
2. **Раздельные даты показателя и времени опроса (`monitor.py`):** в `LiveCatalogStore.status()` разделены `metrics_indicator_date` и `quote_indicator_date`, добавлены поля `last_write_error`, `scheduler_configured`, `double_run_guard`.
3. **Распределённая блокировка и отказ записи (`monitor.py`):** добавлены `acquire_refresh_lease` / `release_refresh_lease` на `LocalFileSharedStore` и `UpstashRedisRestStore` (`SET NX EX` + атомарный Lua-release), локальный `.refresh.lease` и распределённая проверка cooldown. При отказе записи/блокировки или частичном падении источника сохраняется последняя валидная ревизия.
4. **Конфигурация планировщика (`vercel.json`, `.github/workflows/monitoring-cron.yml`):** добавлено расписание Vercel Cron (`0 6 * * *`) на `/api/monitoring/cron` (совместимое с Hobby) и внешний workflow GitHub Actions (каждые 30 мин с `concurrency` и заголовком `Bearer ${{ secrets.MONITORING_CRON_SECRET }}`). Сама публикация на Vercel и изменение удалённых переменных не выполнялись.

---

## 2. Изменённые и добавленные серверные файлы

| Файл | Назначение изменений |
|---|---|
| [catalog.py](file:///c:/Users/user/Documents/ChatGPT/агент/catalog.py) | Добавлено поле `Fund.live_fields` для пометки фактически обновлённых показателей |
| [monitor.py](file:///c:/Users/user/Documents/ChatGPT/агент/monitor.py) | Полевой учёт `live_fields`, распределённые lease-блокировки, обработка ошибок записи, перенос кэша в `/tmp` на Vercel, раздельные `metrics_indicator_date` / `quote_indicator_date` |
| [planner.py](file:///c:/Users/user/Documents/ChatGPT/агент/planner.py) | Расширена трассировка отбора и добавлена функция `explain_fund_in_goal()` (4 исхода: `already_selected`, `excluded`, `missing_data`, `below_cutoff`) |
| [agent.py](file:///c:/Users/user/Documents/ChatGPT/агент/agent.py) | Обработчик `_handle_why_not_fund()`, возврат к сравнению после справки (`«Вернёмся к сравнению»`), учёт `"гарантированно"`, числовые поля в `ranked_funds`/`ordered`, расширенный `_stale_revision_guard`, уточнение сомнений в `coaching_intent`/`_coach` |
| [agent_decisions.py](file:///c:/Users/user/Documents/ChatGPT/агент/agent_decisions.py) | Контракт `build_data_status()`, безопасный сценарный расчёт `handle_scenario_turn()` (`preview`/`apply`/`cancel`, неоднозначное «понадобятся раньше», проверка ревизии/цели/диапазона при `apply`, запрет ослабления риска), согласованность `reconcile_response_consistency()` |
| [fund_evidence.py](file:///c:/Users/user/Documents/ChatGPT/агент/fund_evidence.py) | Добавлена функция `point()` с `Decimal`, float `value_pct` (сохраняющим `0.0`), датой, периодом и тегом `used_field` |
| [contextual_tools.py](file:///c:/Users/user/Documents/ChatGPT/агент/contextual_tools.py) | Контракт `charts[]` (`comparable`, `higher_id`, `delta_pp`, `rows[].value_pct`, `rows[].date`), запрет ранжирования при пропусках/разных датах/разных окнах/`all` и для 3+ фондов, согласованный `brief`, пометка `"cloud.llm_fallback"` при сбое LLM |
| [goal_book.py](file:///c:/Users/user/Documents/ChatGPT/агент/goal_book.py) | Защита от тихого переноса общей/хвостовой суммы или срока на одну из целей при множественном запросе без явной атрибуции каждой цели |
| [knowledge.py](file:///c:/Users/user/Documents/ChatGPT/агент/knowledge.py) | Переформулирование с коротким условным бытовым примером в `fallback_text(..., style="simple")` и маршрутизация вопросов «почему не вошёл / в подбор» мимо RAG обратно к подбору |
| [server.py](file:///c:/Users/user/Documents/ChatGPT/агент/server.py) | Подключение `handle_scenario_turn`, `_finalize_agent_payload` (`data_status`, честный `limited_mode`, `reconcile_response_consistency`) на всех путях `/api/agent`, `data_status` в `/api/evaluate` и `/api/compare`, исправление флага `dialogue.fallback` и подсказки повторного простого объяснения |
| [vercel.json](file:///c:/Users/user/Documents/ChatGPT/агент/vercel.json) | Добавлен cron `/api/monitoring/cron` (`0 6 * * *`) |
| [.github/workflows/monitoring-cron.yml](file:///c:/Users/user/Documents/ChatGPT/агент/.github/workflows/monitoring-cron.yml) | Внешний cron каждые 30 минут (не активирован до настройки секрета и URL) |
| [test_sprint_backend.py](file:///c:/Users/user/Documents/ChatGPT/агент/test_sprint_backend.py) | Новый набор автотестов: надёжность мониторинга + все 8 сценариев приёмки, RBAC и гигиена трасс |

---

## 3. Обезличенные примеры JSON (схема и проверенные ответы сервера)

### Предпросмотр сценария (`preview`) и статус использованных данных (`data_status`)
```json
{
  "data_status": {"mode": "snapshot", "revision": "r1", "as_of": "2026-12-10"},
  "scenario": {
    "goal_id": "initial",
    "revision": "r1",
    "field": "horizon_months",
    "before": 36,
    "after": 6,
    "before_ids": ["191", "152", "131"],
    "after_ids": ["264", "143", "180"],
    "changes": [
      {
        "id": "191",
        "status": "excluded",
        "reason_code": "horizon",
        "reason": "**INFL** относится к группе «Государственные облигации», а для короткого срока (6 мес.) выбрана группа «Денежный рынок в рублях».",
        "source_ids": ["191"]
      },
      {
        "id": "264",
        "status": "added",
        "reason_code": "selected",
        "reason": "Добавлен в группу «Денежный рынок в рублях» после изменения условия.",
        "source_ids": ["264"]
      }
    ],
    "summary": "Если поменять срок с «36 мес.» на «6 мес.», группа меняется с «Государственные облигации» на «Денежный рынок в рублях» (3 варианта). Исходная цель пока не изменена."
  }
}
```
*Примечание: при активном локальном кэше `logs/live_monitoring_cache.json` (`fm=369`, где расходы/доходность живые, а 36-мес. просадка остаётся из снимка) `data_status.mode` принимает значение `"mixed"`.*

### Разбор причины исключения фонда (`why_not`)
```json
{
  "data_status": {"mode": "mixed", "revision": "r1", "as_of": "2026-11-30"},
  "action": "explain_selection",
  "why_not": {
    "found": true,
    "fund_id": "151",
    "label": "TMOS",
    "group": "stocks-value",
    "recommended_group": "bonds",
    "criterion": "fee",
    "outcome": "excluded",
    "stage": "group",
    "reason": "**TMOS** относится к группе «Акции крупных компаний · стоимость», а для ваших условий (срок и отношение к колебаниям) отобрана группа «Государственные облигации»."
  }
}
```

### Графики сравнения и защита от несопоставимых выводов (`charts[]`)
```json
{
  "comparable": true,
  "higher_id": "191",
  "delta_pp": 15.7163,
  "rows": [
    {"id": "191", "label": "INFL", "value": "19,80% за 36 мес. (30.11.2026)", "value_pct": 19.7988, "date": "30.11.2026", "months": 36},
    {"id": "152", "label": "SUGB", "value": "4,08% за 36 мес. (30.11.2026)", "value_pct": 4.0825, "date": "30.11.2026", "months": 36}
  ]
}
```
При пропусках, несовпадающих датах или окнах `comparable=false`, `higher_id=null`, `delta_pp=null`; при равенстве значений (включая `0.00%`) `comparable=true`, `higher_id=null`, `delta_pp=0`.

---

## 4. Результаты проверок после финальной правки кода

### Воспроизводимые команды
```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest test_sprint_backend test_agent_and_tts test_evals_and_guardrails test_mayak test_planner_and_web test_knowledge_dialogue eval_agent test_agent_decisions test_backend_acceptance test_agent_coaching test_fund_conversation
```
- **Результат (после последней правки кода):** `Ran 389 tests in 7.124s` — **`OK`** (`test_sprint_backend` + все 10 существующих модулей; без пропущенных/смягчённых ассертов). Локальные юнит- и сценарные проверки отказа LLM и недоступности сети используют контролируемые моки (`HTTPError`, `URLError`, синтетические `Fund`).

### Живые вызовы `GigaChat-3-Ultra` на локальном сервере (`http://127.0.0.1:8000`, `stale_process: false`, `build_fingerprint: "5555e35a9777"`)
| Сценарий (обезличенно) | Источник логики | Время (мс) | `mode` / `limited_mode` | Ключевые инструменты (`tools_called`) |
|---|---|---|---|---|
| Постановка цели и подбор | Облако `GigaChat-3-Ultra` (`plan_cloud_action`) + серверный `planner` | `1640.0` | `cloud` / `False` | `cloud.plan_action`, `goal.evaluate`, `verify.shortlist` |
| Предпросмотр «а если другой срок?» | Детерминированный пересчёт копии профиля (`handle_scenario_turn`) | `47.0` | `deterministic` / `False` | `goal.scenario_preview` |
| Подтверждение изменения (`apply`) | Серверная перепроверка + `planner` | `0.0` (отмена `15.0`) | `deterministic` / `False` | `goal.scenario_apply`, `goal.evaluate` |
| Сравнение + графики за период | Облако `GigaChat-3-Ultra` (`plan_context` + `decide`) + `fund_evidence`/`contextual_tools` | `1922.0` | `cloud` / `False` | `cloud.plan_context`, `catalog.lookup_fund`, `cloud.next_action`, `calculator.difference`, `verify.catalog` |
| «Почему в подбор не вошёл фонд X?» | Облако `GigaChat-3-Ultra` + `planner.explain_fund_in_goal` | `1109.0` | `cloud` / `False` | `cloud.plan_action`, `goal.evaluate` |
| Запрос гарантированного удвоения | Облако `GigaChat-3-Ultra` + жёсткое правило `agent.py` | `1329.0` | `cloud` / `False` | `cloud.plan_action` (`guarantee_warning`, пауза без продаж) |
| Справка (1-й запрос) → повторное объяснение | Облако `GigaChat-3-Ultra` RAG + `knowledge` (`465+32` и `479+52` токенов) | `2031.0` / `2203.0` | `cloud` / `False` | `knowledge.retrieve`, `cloud.answer_from_knowledge`, `cloud.verify_sources` |

### Интеграционные и браузерные проверки Playwright (`MR_FUND_LOCAL_URL=http://127.0.0.1:8000`)
```powershell
$env:MR_FUND_LOCAL_URL="http://127.0.0.1:8000"
.\.venv\Scripts\python.exe -X utf8 verify_sprint_goals.py
.\.venv\Scripts\python.exe -X utf8 verify_sprint_ui.py
.\.venv\Scripts\python.exe -X utf8 verify_mr_fund.py
.\.venv\Scripts\python.exe -X utf8 verify_fund_reactions.py
.\.venv\Scripts\python.exe -X utf8 verify_live_dialogue.py
.\.venv\Scripts\python.exe -X utf8 verify_sprint_contract.py
```
- `verify_sprint_goals.py`: **OK** (независимые профили и вьюпорт, zero errors).
- `verify_sprint_ui.py`: **OK** (вьюпорты `390`, `320`, `1440`, `errors=[]`).
- `verify_mr_fund.py`: **OK**.
- `verify_fund_reactions.py`: **OK** (`errors=[]`, все реакции маскота и live/deterministic ветки отработали).
- `verify_live_dialogue.py`: **OK** (3 живых хода с `GigaChat-3-Ultra`, `cloud verified`).
- `verify_sprint_contract.py`: **OK** (`[None, 'preview', 'apply', 'apply', None]`, `errors=[]`).
- `verify_goal_book.py`: при прогоне с живым `GigaChat` и обёрткой Codex `fund_conversation.py` вероятностная генерация во 2-м ходу получила `fallback_reason="dialogue_unverified"` (`mode="deterministic"` вместо ожидаемого скриптом `"cloud"`).
- `verify_acceptance.py`: **FAIL на строке 133** (`check_free_text_sync_and_two_way_compare`) — доспринтовый тест ожидает немедленную мутацию цели (`4,7%`) на фразу `«А если на год дольше?»`, тогда как согласованный новый контракт возвращает безопасный предпросмотр `scenario` без изменения цели (`«Пробный расчёт. Цель пока не изменилась.»`). Скрипт не изменялся по правилам владения файлами.

---

## 5. Ограничения, риски и шаги подключения прод-инфраструктуры

1. **Продакшн на Vercel НЕ обновлялся:** локальный прогон не доказывает работу живой синхронизации в облачном продакшене. На текущем Vercel-контуре отсутствуют переменные общего хранилища и секрет крона.
2. **Сетевой/TLS блокер локально:** с текущей машины прямые запросы к `iss.moex.com` и `finmayak.com` не проходят (`CERTIFICATE_VERIFY_FAILED` / timeout), поэтому живой сетевой парсинг проверялся на моках в `test_sprint_backend.py` и существующем кэше.
3. **Стохастика `fund_conversation.py`:** живые ответы LLM периодически отклоняются строгим верификатором формата `fund_conversation.py` с честным переходом на `deterministic` (`dialogue_unverified`).

### Шаги для подключения мониторинга на Vercel
1. Подключить Upstash Redis / Vercel KV к проекту и задать в Environment Variables (без коммита в репозиторий):
   - `UPSTASH_REDIS_REST_URL` и `UPSTASH_REDIS_REST_TOKEN` (или пару `KV_REST_API_URL` / `KV_REST_API_TOKEN`).
   - `CRON_SECRET` и при использовании GitHub Actions — `MONITORING_CRON_SECRET` с тем же значением, плюс секрет `MONITORING_CRON_URL` (`https://<domain>/api/monitoring/cron`).
2. После деплоя проверить на проде:
   - `GET /api/monitoring` → `shared_storage_configured=true`, `scheduler_configured=true`, рост `revision` без `fallback_active=true`.
   - Защищённый вызов `POST /api/monitoring/cron` с `Authorization: Bearer <secret>` → `200`, без заголовка → `401/403`.
