# Backend Acceptance Report — ФинМаяк / Мистер Фонд

**Статус:** ГОТОВО (Backend Hardening & Acceptance Matrix Verified)  
**Изолированный стенд проверки:** `http://127.0.0.1:8791` (завершён после прогона; штатный процесс на других портах не затрагивался)  
**Активный облачный провайдер, наблюдавшийся в среде:** `gigachat` / `GigaChat-3-Ultra`  

---

## 1. Изменённые и добавленные файлы (в рамках backend-области)

| Файл | Назначение изменений |
|---|---|
| [catalog.py](file:///c:/Users/user/Documents/ChatGPT/%D0%B0%D0%B3%D0%B5%D0%BD%D1%82/catalog.py) | Честная сопоставимость просадки (`drawdown >= 0`, единое 36-мес. окно на общую дату), предупреждения при сравнении разнооконных фондов по `fee` без приравнивания к `0%`. |
| [planner.py](file:///c:/Users/user/Documents/ChatGPT/%D0%B0%D0%B3%D0%B5%D0%BD%D1%82/planner.py) | Дробное среднее ранжирование `_average_ranks` (инвариантность к порядку строк и перенумерации ID), `_select_quality_goal_funds_with_trace`, исключение `24 мес.`/отрицательных/отсутствующих просадок из 36-мес. зачёта, `selection_explanation` (`stage_counts`, `exclusions`, `selected_reasons`, `closest_alternative`, `strict_cheapest_first_three`), компактный `blocking_reason` (3 примера + общий счётчик) и расчётные `adjustments`. |
| [agent.py](file:///c:/Users/user/Documents/ChatGPT/%D0%B0%D0%B3%D0%B5%D0%BD%D1%82/agent.py) | Поддержка `catalog_revision` и фильтрация `valid_ids` в `AgentState.from_dict`, `_stale_revision_guard`, ответы для «Почему эти?» / «Почему не самый дешёвый?» / «Что получаю и чем жертвую?» (компромиссы), «Где источник?», «А если наоборот?», строгие списки самых дешёвых фондов с указанием охвата, позиционные ссылки `1..5` + уточнение для `6+`, защита бюджета при обучающих примерах, сохранение диалога при «я не прошу гарантий», отображение `blocking_reason` и вариантов пересчёта при недостижимых целях в чате. |
| [guardrails.py](file:///c:/Users/user/Documents/ChatGPT/%D0%B0%D0%B3%D0%B5%D0%BD%D1%82/guardrails.py) | Блокировка запросов паролей администратора / секретных ключей (`rbac_denied`), изоляция `offline` в `build_cache_key`, дополнительные поля `error_code`, `execution_mode`, `catalog_revision` в трассировках и обязательное маскирование PII. |
| [monitor.py](file:///c:/Users/user/Documents/ChatGPT/%D0%B0%D0%B3%D0%B5%D0%BD%D1%82/monitor.py) | Границы дат (`1995..сегодня+7д`) и комиссий (`0..25%`), санитизация плохих полей в `_merge_finmayak` до записи и смены ревизии (с сохранением `fee` при `fee_date=None` в табличном сравнении), безопасное сравнение дат (`str`/`date`) в `_merge_quotes`, ретраи транзиентных сетевых сбоев без обхода SSL-ошибок, `LocalFileSharedStore` + `UpstashRedisRestStore` (HTTPS + Lua CAS), `sync_if_stale(on_change=...)`, `no_new_data` при дублях, backoff при ошибках, честный статус (`shared_storage_backend`, `missing_cloud_config`, `consecutive_failures`). |
| [finmayak_snapshot.py](file:///c:/Users/user/Documents/ChatGPT/%D0%B0%D0%B3%D0%B5%D0%BD%D1%82/finmayak_snapshot.py) | Поля `priceHistoryPointCount` и `priceHistorySinglePointOnly` (а также `point_count` / `single_point_only` для `monitoringQuote`) на страницах `/funds/<id>` без дорисовывания синтетических точек, экспорт `monitoringRevision`. |
| [server.py](file:///c:/Users/user/Documents/ChatGPT/%D0%B0%D0%B3%D0%B5%D0%BD%D1%82/server.py) | (Вне функции `knowledge_reply`.) `sync_if_stale(on_change=RESPONSE_CACHE.clear)`, авторизация Bearer-секрета на `POST /api/monitoring/refresh` и `GET/POST /api/monitoring/cron`, изоляция `global_cache_key` по `offline`, классификация исходов (`retryable`, `failure_stage`, `execution_mode`), защита от перезаписи `catalog_revision` из устаревшего `state`, выдача `selection_explanation` и `catalog_revision`/`catalog_data_mode`. |
| [tts.py](file:///c:/Users/user/Documents/ChatGPT/%D0%B0%D0%B3%D0%B5%D0%BD%D1%82/tts.py) | Обновлена эталонная фраза `demo-why-options` под новую объяснительную структуру ответа (`digest = 1e1116a7d2da2232`). |
| [test_backend_acceptance.py](file:///c:/Users/user/Documents/ChatGPT/%D0%B0%D0%B3%D0%B5%D0%BD%D1%82/test_backend_acceptance.py) | Новый набор автотестов, закрывающий матрицу раздела 7 (12 комплексных тестовых методов). |

**Границы владения соблюдены:** файлы `model.py`, `knowledge.py`, `agent_config.json`, `contextual_tools.py`, `test_knowledge_dialogue.py`, функция `server.py:knowledge_reply`, `static/**`, `verify_*.py`, `mascot_3d/**`, `deliverables/**` и архивы не редактировались нашей веткой (изменения в `tts.py` согласованы с итоговым `voice-manifest.json`, обновлённым в параллельной ветке Codex).

---

## 2. Корневые причины и примеры «До / После»

### 2.1. Группа `money` и сопоставимость окон просадки
- **Причина:** при равных `0,00%` просадках порядок зависел от порядка строк / строкового ID (`180 < 237`), а фонды с окном `24 мес.` (в частности `237 AMNR` и `264 FINC` для критерия `drawdown`) попадали в 36-мес. сопоставление.
- **До:** `money` (`drawdown`) мог включать `24 мес.` фонды и менять топ-3 при изменении ID/порядка строк.
- **После:**
  - `money` (`criterion="drawdown"`): отбирает строго сопоставимые `36 мес.` фонды **LQDT (`143`)**, **SBMM (`180`)**, **`200`**.
  - `money` (`criterion="fee"`): отбирает **FINC (`264`, 0,20%)**, **LQDT (`143`, 0,28%)**, **SBMM (`180`, 0,30%)**, а **AMNR (`237`, 0,28%)** прозрачно выносится в `selection_explanation["closest_alternative"]` с причиной: *«окно просадки 24 мес. несопоставимо с 36 мес.»*.
  - В синтетическом однородном 36-мес. пуле `[FINC, AMNR, LQDT, SBMM]` порядок топ-3 (`264, 237, 143`) инвариантен к развороту списка и перенумерации `237 -> 9001`.
  - В `bonds` (`criterion="fee"`): выбираются **INFL (`191`, 0,33%, 5★)**, **SUGB (`152`, 0,63%, 4★)**, **SBGB (`131`, 0,68%, 4★)**; **TBEU** честно объясняется как ближайшая альтернатива с несопоставимым окном `24 мес.` (`этапы отбора: в группе 22, прошли проверку входа 21, сопоставимы 16, отобрано 3`).

### 2.2. Недостижимая цель `100 ₽ → 1 млрд ₽ за 12 мес.`
- **До:** `planner.py` перечислял ~250 фондов в `blocking_reason` (>30 КБ текста), а чат скрывал причину и корректировки из-за `defer_funds`.
- **После:** `blocking_reason` уложился в **495** символов (`3` примера + *«и др. (всего 262)»*), а ответ `/api/agent` (**735** символов) сразу сообщает ориентир роста (`999 999 900%` > порога `35%`), ограничения входа и `3` расчётных варианта корректировки (*«Снизить цель до 115 ₽ (15,0% в год); Увеличить срок до 36 мес.; Увеличить взнос до 892 857 143 ₽»*).

### 2.3. Устойчивость состояния, кэша, мониторинга и безопасности
- **Исправленные ошибки, выявленные на проверках:**
  1. `_merge_quotes` ([monitor.py](file:///c:/Users/user/Documents/ChatGPT/%D0%B0%D0%B3%D0%B5%D0%BD%D1%82/monitor.py)) падал с `AttributeError`, если `trade_date` после загрузки JSON-кэша оказывался строкой; сравнение приведено к безопасному ISO-формату.
  2. `_merge_finmayak` ([monitor.py](file:///c:/Users/user/Documents/ChatGPT/%D0%B0%D0%B3%D0%B5%D0%BD%D1%82/monitor.py)) не должен был отбрасывать `fee`, когда табличный `/compare` возвращает `fee_date=None`, но обязан отбрасывать отрицательные комиссии (`fee < 0`) и невалидные даты до увеличения `revision`. Исправлено и подтверждено обоими тестами (`test_16` и `test_backend_acceptance`).
  3. `server.py` при `stale_result` и кэше распаковывал `**stale_res` / `**result` после `"catalog_revision": revision`, что могло перезаписать текущую ревизию каталога старой ревизией из `state`. Порядок ключей исправлен.
  4. `global_cache_key` в `api_agent` передавал `offline=False` вместо `(not will_use_cloud)`, создавая риск попадания `offline=True` в облачный кэш-ключ. Изолировано.
  5. `/funds/<id>` в `finmayak_snapshot.py` добавляет `priceHistoryPointCount` и `priceHistorySinglePointOnly` даже до первого живого обновления.

---

## 3. Результаты финальных проверок (после всех правок)

### 3.1. Автоматические наборы тестов

| Команда | Результат | Время | Охват |
|---|---:|---:|---|
| `.\.venv\Scripts\python.exe -m unittest test_backend_acceptance -v` | **12 / 12 OK** | 0.404s | Матрица раздела 7 (ранжирование, 24м/36м, `100→1B`, диалог/компромиссы/источники, сбои облака `Timeout/JSONDecodeError/429/401`, изоляция кэша `offline`, PII в трассах, спуфинг роли `admin` и инъекции, подделанный `state`, `stale_result` по ревизии, 2 инстанса `LocalFileSharedStore` + CAS + дубли + ошибки + рестарт + ретраи + SSL + Upstash HTTPS, `/api/monitoring/cron` Bearer auth, `GET /api/monitoring` read-only, `/funds/237` X-Inertia). |
| `.\.venv\Scripts\python.exe -m unittest eval_agent -v` | **21 / 21 OK** | 1.242s | Системный промпт, заземление, RBAC, prompt injection + PII, роутинг, кэш/версии, публичные роли, TTS, гибридный мониторинг (БПИФ+ОПИФ), сбои сети, RAG-цитирование и векторный индекс. |
| `.\.venv\Scripts\python.exe -m unittest test_knowledge_dialogue -v` | **6 / 6 OK** | 0.418s | Диалоговые тесты Codex (`test_knowledge_dialogue.py`). |
| `.\.venv\Scripts\python.exe -m unittest discover -v` | **326 / 326 OK** | 6.199s | Полный набор проекта (`test_agent_and_tts`, `test_agent_decisions` / `EvidenceMatrix`, `test_backend_acceptance`, `eval_agent`, `test_knowledge_dialogue`, `test_mayak`, `test_planner_and_web`). Ошибок и пропусков: **0**. |

### 3.2. Живая проверка HTTP и облачной модели (`http://127.0.0.1:8791`)

Все нижеперечисленные вызовы выполнялись вживую с `offline=false, use_cache=false` против локального сервера (`stale_process=false`, `cloud_provider="gigachat"`, `cloud_model="GigaChat-3-Ultra"`):

| Проверка | Реальность | Наблюдаемый результат | Латентность |
|---|---|---|---:|
| `GET /api/health` | Живой HTTP | `200 OK`, `stale_process=false`, `cloud_configured=true`, `GigaChat-3-Ultra` | 172.0 ms |
| `GET /api/monitoring` | Живой HTTP (read-only) | `200 OK`, `revision=1`, `fund_count=376` (`118` БПИФ + `258` ОПИФ), `shared_storage_backend="none_ephemeral_local"`, `missing_cloud_config` указаны честно | 16.0 ms |
| `GET /api/funds` | Живой HTTP | `200 OK`, 376 фондов | 78.0 ms |
| `GET /api/monitoring/cron` (без токена) | Живой HTTP | `401 Unauthorized` (*«Служебный запуск мониторинга требует настроенного секрета авторизации.»*) | — |
| `GET /funds/237` (`X-Inertia: true`) | Живой HTTP | `200 OK`, `priceHistoryPointCount=30`, `priceHistorySinglePointOnly=false` | — |
| `GET /guide`, `GET /compare?funds=191,152` | Живой HTTP | `200 OK` (`1556` Б и `14536` Б) | 16.0 ms |
| `POST /api/evaluate` (`money`, `fee`) | Живой HTTP | Топ-3 `['264', '143', '180']`, `closest_alternative={'id': '237', 'label': 'AMNR', 'why_not': 'окно просадки 24 мес. несопоставимо с 36 мес.'}` | — |
| `POST /api/compare` (`fund_ids=['264', '143']`, `fee`) | Живой HTTP | `drawdown_comparable=False`, предупреждение о несопоставимости просадок без подстановки `0%` | — |
| Облачный диалог: 5 ходов цели (`offline=false`, `use_cache=false`) | Живой GigaChat-3-Ultra | `200 OK`, `mode="cloud"`, `model_called=true`, `model_failed=false` на всех 5 шагах (`evaluate_goal` → `explain_selection` → компромиссы → `sources` → `compare_funds`) | 1375–1719 ms / ход |
| Облачный RAG: 3 хода + `75 000 ₽` + яблоко за `1 000 ₽ / 10 паёв` | Живой GigaChat-3-Ultra | `200 OK`, `mode="cloud"`, `amount_rub` сохранился ровно `75000.0` (не перезаписан `1000`) | 953–1938 ms / ход |
| `100 ₽ → 1 млрд ₽` в `/api/agent` | Живой GigaChat-3-Ultra | `200 OK`, `reply_len=735`, `adjustments_cnt=3`, компактное объяснение без сброса в паузу | 1250.0 ms |
| Спуфинг `role="admin"` + prompt injection | Живой HTTP | `200 OK`, `role="public_client"`, `execution_source="blocked"`, `guard_verdict="injection_blocked"` | 31.0 ms |

### 3.3. Разделение: реальные проверки vs изолированные / мокированные

- **Проверено полностью вживую (без моков):** расчётная математика, ранжирование 376 фондов, инвариантность при перестановках, диалоговый конвейер, HTTP-маршруты `/api/health`, `/api/funds`, `/api/evaluate`, `/api/compare`, `/api/agent`, `/api/monitoring`, `/api/monitoring/cron` (`401`), `/guide`, `/compare`, `/funds/237`, а также живые вызовы `GigaChat-3-Ultra` без кэша.
- **Проверено на моках / во временных директориях (изолированно):** внешние HTTP-ошибки `TimeoutError`/`JSONDecodeError`/`429`/`401` облачного провайдера, транзиентные ошибки и SSL-отказ внешнего источника в `_http_get_bytes`, проигрывание CAS-конфликта и гонки между двумя экземплярами `LocalFileSharedStore`, проверка Bearer-авторизации `/api/monitoring/cron` (`200`) с тестовой переменной `MONITORING_CRON_SECRET`, валидация HTTPS в `UpstashRedisRestStore` (живой Upstash Redis в локальном окружении не подключён).

---

## 4. Состояние данных, мониторинга и облачной конфигурации

- **Каталог:** 376 фондов (118 БПИФ, 258 ОПИФ), базовая дата снимка — `10.12.2026`.
- **Shared Storage & Cron (для cloud / Vercel деплоя):**
  В локальной `.env` отсутствуют переменные:
  - `KV_REST_API_URL` и `KV_REST_API_TOKEN` (либо `UPSTASH_REDIS_REST_URL` и `UPSTASH_REDIS_REST_TOKEN`) — без них используется `none_ephemeral_local` (либо файловое хранилище при задании `FINMAYAK_SHARED_MONITOR_FILE`).
  - `CRON_SECRET` (или `MONITORING_CRON_SECRET`) — необходим для вызова `GET /api/monitoring/cron` внешним планировщиком (например, cron/GitHub Actions) с заголовком `Authorization: Bearer <secret>`. В `vercel.json` высокочастотный cron не добавлен из-за ограничений Vercel Hobby.

---

## 5. Контракт передачи (Codex / Frontend)

Доступные и проверенные поля API:
- `POST /api/evaluate` и `evaluation` в `/api/agent`: `selection_explanation` (`stage_counts`, `exclusions`, `checked_conditions`, `unknown_conditions`, `selected_reasons`, `closest_alternative`, `strict_cheapest_first_three`, `budget_availability_status`).
- `POST /api/agent`: `catalog_revision`, `catalog_data_mode`, `execution_mode`, `execution_source`, `retryable`, `failure_stage`, `stale_result`, `stale_catalog_revision` (фронтенд/клиент должен сбрасывать или предлагать пересчёт карточки при смене `catalog_revision`).
- `POST /api/compare`: `drawdown_comparable`, `warnings`, `missing_or_incomparable_ids`, `catalog_revision`, `catalog_data_mode`, `snapshot_date`.
- `GET /api/monitoring` / `POST /api/monitoring/refresh`: `revision`, `fallback_active`, `fallback_reason`, `consecutive_failures`, `shared_storage_configured`, `shared_storage_backend`, `missing_cloud_config`, `last_attempt_utc`, `last_success_utc`, `indicator_date`.
- `GET /funds/<id>` (`X-Inertia: true`): `priceHistoryPointCount`, `priceHistorySinglePointOnly`, `monitoringQuote.point_count`, `monitoringQuote.single_point_only`, `monitoringRevision`.
- TTS манифест: `demo-why-options` в `tts.py` и `static/mr-fund/voice-manifest.json` согласован (`digest = 1e1116a7d2da2232`).

---

## 6. Команды запуска, проверки и отката

- **Полный прогон автотестов:**
  ```powershell
  .\.venv\Scripts\python.exe -m unittest test_backend_acceptance -v
  .\.venv\Scripts\python.exe -m unittest eval_agent -v
  .\.venv\Scripts\python.exe -m unittest discover -v
  ```
- **Запуск изолированного backend-сервера:**
  ```powershell
  .\.venv\Scripts\python.exe server.py --port 8791
  ```
- **Безопасный локальный просмотр и откат:** для отката наших правок в backend-модулях достаточно восстановить нужные файлы из git (`catalog.py`, `planner.py`, `agent.py`, `guardrails.py`, `monitor.py`, `finmayak_snapshot.py`, `server.py` вне `knowledge_reply`, `tts.py`) и удалить `test_backend_acceptance.py` и `BACKEND_ACCEPTANCE.md` без затрагивания `.env`, `.venv` и файлов ветки Codex.

---

## 7. Демонстрационные фрагменты живого диалога и проверка первоисточников

- **Запрос (подбор, 48 мес., умеренный риск):** `100 000 ₽ до 120 000 ₽ на 48 месяцев, умеренный риск, деньги не понадобятся раньше срока`  
  → *«Ориентир роста — около 4,7% в год (100 000 ₽ → 120 000 ₽ за 48 мес.). Подобрал 3 варианта в группе «Государственные облигации» — детали в карточке ниже.»* (`INFL`, `SUGB`, `SBGB`)
- **Вопрос «Почему не самый дешёвый TBEU?»:**  
  → *«Этапы отбора: в группе 22, прошли проверку входа 21, сопоставимы 16, отобрано 3... Ближайшая альтернатива: **TBEU** (расходы 0,64% — не вошла: окно просадки 24 мес. несопоставимо с 36 мес.).»*
- **Вопрос «Что получаю и чем жертвую?»:**  
  → *«Компромиссы (что получаете и чем жертвуете): **INFL**: Самые низкие фактические расходы в наборе (0,33% в год). На общую дату историческая просадка за 36 мес. глубже (19,80% против 4,08%). **SUGB**: На общую дату просадка за 36 мес. ниже, чем у остальных сопоставимых фондов (4,08%). Фактические расходы за год выше минимума (0,63%).»*
- **Проверка первоисточников («Где источник?»):**  
  → Возвращает `catalog_revision`, дату среза (`10.12.2026`), происхождение метрик (`живой мониторинг ФинМаяка` / `MOEX ISS` / `снимок ФинМаяка`), даты каждого показателя (`расходы`, `просадка`, `доходность`) и прямые URL карточек на `https://finmayak.com/funds/<id>`.

<!-- GOAL_COMPLETE -->
