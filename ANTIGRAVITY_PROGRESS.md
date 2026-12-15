# ANTIGRAVITY_PROGRESS

Дата финальной итерации: 2026-12-11
Базовый снимок каталога: `10.12.2026`, `376` фондов (`118` БПИФ + `258` ОПИФ).
Текущий отпечаток кода (`build_fingerprint` / `STARTUP_BUILD_FINGERPRINT`): `64ccf8f00e50` (`stale_process=false`, `prompt_version=2026-12-11.v3`, `config_hash=f7dda6aeb5f5`, `effective_prompt_hash=d38658f7e003`, `chat_prompt_hash=751e2dcb3782`).

## Реализованный гибридный мониторинг (`monitor.py` + `server.py`)

1. **`LiveCatalogStore` и потокобезопасная горячая замена (`monitor.py`):** стартует мгновенно на базовом наборе `376` фондов, объединяет:
   - **MOEX ISS API (`iss.moex.com`):** массовые JSON-запросы по биржевым доскам `TQTF` и `TQIF` для `118` БПИФ (`live_price_rub`, `live_price_at`, ориентир цены пая).
   - **Публичные страницы ФинМаяка (`finmayak.com/funds`, `/compare`):** обновление всех `376` фондов (`118` БПИФ + `258` ОПИФ — рейтинги, `TER`, 36-мес. просадка, доходности `1m`–`4y`, пороги входа).
2. **Инвалидация кеша и отказоустойчивость:** при поступлении новых данных инкрементируется `CATALOG_STORE.revision`, обновляются `effective_prompt_hash` и кеш-слой `logs/live_monitoring_cache.json` (исключён из Git и ZIP), а `ResponseCache` сбрасывается автоматически; при сбоях сети/TLS каталог сохраняет все `376` фондов и фиксирует `source_status` без выдумывания значений.
3. **Эндпоинты и расписание:** добавлены `GET /api/monitoring`, `POST /api/monitoring/refresh` (с cooldown и запретом клиентских URL от SSRF), CLI `python monitor.py --once` и фоновый цикл в `server.py` (`lifespan`, `refresh_interval_sec: 3600` в `agent_config.json`).

## Верификация (рабочий каталог и чистая распаковка ZIP)

- `.\.venv\Scripts\python.exe eval_agent.py`: **18 / 18 tests OK**.
- `.\.venv\Scripts\python.exe -m unittest discover -v`: **54 / 54 tests OK**.
- `.\.venv\Scripts\python.exe verify_mr_fund.py`: **OK** (`127.0.0.1:8000`).
- `.\.venv\Scripts\python.exe verify_acceptance.py`: **ALL ACCEPTANCE BROWSER CHECKS PASSED** (`FINGERPRINT_OK: 64ccf8f00e50`, `4.34 s`, включая `check_hardening_followup_e2e`).
- Релизный архив `finmayak_replica_local.zip`: **`229` файлов** (с `monitor.py`), **`SHA-256: 5d10a37ebea6bbb6e33893ec3d8535c669fe807ba211fcb7b4f6007a34912f27`**, проверено отсутствие `.env`, `logs/`, `*.jsonl`, `.tts_cache`.
- Чистая распаковка во временную папку (`127.0.0.1:8012`, без `.env` и `logs/`): `UNPACKED_EVAL_RC=0` (`18` evals OK), `UNPACKED_UNITTEST_RC=0` (`54` tests OK), `UNPACKED_HEALTH` (`build_fingerprint=64ccf8f00e50 == disk_fingerprint`, `stale_process=false`, `effective_prompt_hash=d38658f7e003`, `monitoring_mode=hybrid`, `fund_count=376`, `snapshot_date=10.12.2026`), `UNPACKED_VERIFY_MR_FUND_RC=0`, `UNPACKED_VERIFY_ACCEPTANCE_RC=0` (`ALL ACCEPTANCE BROWSER CHECKS PASSED`, `4.81 s`).
