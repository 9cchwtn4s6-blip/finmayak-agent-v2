"""Run identical synthetic Mr. Fund dialogues against hosted model providers.

This is an opt-in comparison utility, not an automated quality judge. It stores
the model's validated action plan and the deterministic server response so a
human can compare intent recognition, context handling, and factual output.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import model
import server
from agent import AgentState, run_agent_turn


DIALOGUES: dict[str, list[str]] = {
    "contextual_comparison": [
        "Сравни SUGB и INFL по расходам.",
        "А у второго какая просадка за три года?",
        "Почему ты поставил их в таком порядке?",
    ],
    "catalog_search": [
        "Покажи фонды с золотом.",
        "А у самого подходящего какие расходы?",
    ],
    "simple_explanation": [
        "Объясни простыми словами, что такое просадка у фонда.",
    ],
}


def _run_provider(provider: str) -> dict[str, Any]:
    os.environ["LLM_PROVIDER"] = provider
    if model.active_cloud_provider() != provider:
        raise RuntimeError(f"Провайдер {provider} не настроен: проверьте его ключ в .env")

    conversations: dict[str, Any] = {}
    for dialogue_name, messages in DIALOGUES.items():
        state = AgentState()
        turns: list[dict[str, Any]] = []
        for message in messages:
            state_before = asdict(state)
            started = time.monotonic()
            plan, trace = model.plan_cloud_action(message, state_before)
            state, result = run_agent_turn(message, state, server.FUNDS, cloud_plan=plan)
            turns.append({
                "user": message,
                "plan": plan,
                "action": result.get("action"),
                "reply": result.get("reply", ""),
                "selected_fund_ids": list(state.last_ordered_ids),
                "state_after": asdict(state),
                "provider_latency_ms": trace.get("latency_ms"),
                "turn_wall_time_ms": round((time.monotonic() - started) * 1000),
            })
        conversations[dialogue_name] = {"turns": turns}

    return {
        "provider": provider,
        "model": model.active_cloud_model(),
        "conversations": conversations,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--providers",
        default="gigachat,geekwo",
        help="Comma-separated providers; defaults to gigachat,geekwo (DeepSeek through Geekwo).",
    )
    parser.add_argument(
        "--output",
        default="logs/model-comparison.json",
        help="Where to write the side-by-side JSON transcript (default: logs/model-comparison.json).",
    )
    args = parser.parse_args()
    server._load_local_env()
    providers = [item.strip().casefold() for item in args.providers.split(",") if item.strip()]
    if not providers or len(providers) != len(set(providers)):
        parser.error("Укажите непустой список уникальных провайдеров")
    configured = {
        "gigachat": model.gigachat_configured(),
        "geekwo": model.geekwo_configured(),
        "yandex": model.yandex_configured(),
        "gemini": model.gemini_agent_configured(),
    }
    missing = [provider for provider in providers if not configured.get(provider, False)]
    if missing:
        print("Сравнение не запущено: не настроены провайдеры " + ", ".join(missing) + ". Проверьте ключи в .env.")
        return 2

    results: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    for provider in providers:
        try:
            results.append(_run_provider(provider))
        except Exception as exc:  # Keep a partial report if a provider is unavailable.
            failures.append({"provider": provider, "error_type": type(exc).__name__})
            # Do not spend the other provider's quota if the first side cannot be compared.
            break

    disagreements: list[dict[str, Any]] = []
    if len(results) >= 2:
        first, second = results[0], results[1]
        for dialogue_name in DIALOGUES:
            a = first["conversations"][dialogue_name]["turns"]
            b = second["conversations"][dialogue_name]["turns"]
            for index, (turn_a, turn_b) in enumerate(zip(a, b), start=1):
                disagreements.append({
                    "dialogue": dialogue_name,
                    "turn": index,
                    "same_action": turn_a["plan"]["action"] == turn_b["plan"]["action"],
                    "same_plan": turn_a["plan"] == turn_b["plan"],
                    "same_selected_fund_ids": turn_a["selected_fund_ids"] == turn_b["selected_fund_ids"],
                })

    report = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "catalog_snapshot_date": server.day_text(max(f.checked_on for f in server.FUNDS)),
        "fund_count": len(server.FUNDS),
        "method": "Identical synthetic user messages; each provider receives its own evolving session state; this directly benchmarks action planning (bypassing the fast deterministic router); server computes all fund data and replies.",
        "dialogues": DIALOGUES,
        "results": results,
        "pairwise_agreement": disagreements,
        "failures": failures,
        "human_review_note": "Agreement is not a quality score. Review each plan for intent/context and each server reply against the dated fund catalog.",
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Сравнение записано: {output.resolve()}")
    for result in results:
        print(f"{result['provider']} / {result['model']}: OK")
    for failure in failures:
        print(f"{failure['provider']}: ошибка {failure['error_type']} (подробности намеренно не записаны)")
    if not results:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
