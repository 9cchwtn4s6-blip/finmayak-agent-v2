"""Package the local contest build with its directory structure intact."""

from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile
import json
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
FILES = (
    ".env.example",
    ".streamlit/config.toml",
    "static/replica/logo.svg",
    "static/finmayak-addon.css",
    "static/finmayak-addon.js",
    "static/finmayak-contest.js",
    "static/finmayak-guide.js",
    "static/mr-fund.css",
    "static/mr-fund.js",
    "static/mr-fund/standing.webp",
    "static/mr-fund/idle.webp",
    "static/mr-fund/idle.webm",
    "static/mr-fund/listen.webm",
    "static/mr-fund/nod.webm",
    "static/mr-fund/weigh.webm",
    "static/mr-fund/guide.webm",
    "static/mr-fund/welcome.webm",
    "static/mr-fund/bounce.webm",
    "static/mr-fund/wave.webm",
    "static/mr-fund/think.webm",
    "static/mr-fund/celebrate.webm",
    "static/mr-fund/tap.webm",
    "static/mr-fund/tablet-in.webm",
    "static/mr-fund/tablet.webm",
    "static/mr-fund/explain.webm",
    "static/mr-fund/question.webm",
    "static/mr-fund/offer.webm",
    "static/mr-fund/voice-manifest.json",
    "agent.py",
    "guardrails.py",
    "agent_config.json",
    "monitor.py",
    "eval_agent.py",
    "test_evals_and_guardrails.py",
    "app.py",
    "build_zip.py",
    "capture_finmayak.py",
    "catalog.py",
    "contest_catalog.py",
    "dialogue.py",
    "knowledge.py",
    "contextual_tools.py",
    "goal_book.py",
    "agent_decisions.py",
    "fund_conversation.py",
    "fund_evidence.py",
    "test_knowledge_dialogue.py",
    "test_agent_decisions.py",
    "test_agent_coaching.py",
    "knowledge_index.py",
    "funds.csv",
    "model.py",
    "planner.py",
    "questionnaire.py",
    "requirements.txt",
    "server.py",
    "tts.py",
    "finmayak_snapshot.py",
    "import_finmayak_snapshot.py",
    "test_mayak.py",
    "test_planner_and_web.py",
    "test_agent_and_tts.py",
    "README.md",
    "AGENT_INSTRUCTIONS.md",
    "DEMO.md",
    "TODO.md",
    "FINAL_ACCEPTANCE_REPORT.md",
    "ИССЛЕДОВАНИЕ.md",
    "ПЛАН.md",
    "DESIGN.md",
    "reference/qa/visual-comparison.json",
    "reference/qa/http-routes.json",
    "reference/qa/route-contracts.json",
    "reference/qa/release-visual.json",
    "reference/qa/workflow-results.json",
    "reference/qa/native-guide-desktop.png",
    "reference/qa/native-guide-mobile.png",
    "reference/qa/native-compare-desktop.png",
    "reference/qa/native-goal-extreme.png",
    "reference/qa/mr-fund-desktop.png",
    "reference/qa/mr-fund-launcher.png",
    "reference/qa/mr-fund-hint-mobile.png",
    "reference/qa/mr-fund-offer.png",
    "reference/qa/mr-fund-question.png",
    "reference/qa/mr-fund-chat.png",
    "reference/qa/mr-fund-mobile.png",
    "reference/qa/mr-fund-no-match.png",
    "reference/qa/acceptance-start-desktop.png",
    "reference/qa/acceptance-start-mobile.png",
    "reference/qa/acceptance-result-desktop.png",
    "reference/qa/acceptance-result-mobile.png",
    "reference/qa/acceptance-compare-desktop.png",
    "reference/qa/acceptance-compare-mobile.png",
    "reference/qa/acceptance-edu-widget-mobile.png",
    "reference/qa/acceptance-edu-compare-mobile.png",
    "reference/qa/acceptance-manual-compare-desktop.png",
    "verify_finmayak_replica.py",
    "verify_mr_fund.py",
    "verify_fund_reactions.py",
    "verify_acceptance.py",
)


def main() -> None:
    subprocess.run([sys.executable, "eval_agent.py"], cwd=ROOT, check=True)
    destination = ROOT / "finmayak_replica_local.zip"
    with NamedTemporaryFile(dir=ROOT, suffix=".zip", delete=False) as temporary:
        temp_path = Path(temporary.name)
    try:
        with ZipFile(temp_path, "w", compression=ZIP_DEFLATED) as archive:
            archived = set()
            for name in FILES:
                path = ROOT / name
                if path.is_file() and name not in archived:
                    archive.write(path, arcname=name)
                    archived.add(name)
            manifest_path = ROOT / "static" / "mr-fund" / "voice-manifest.json"
            if manifest_path.is_file():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                for entry in manifest.get("entries", []):
                    if entry.get("status") not in {"ready_local", "ready_gemini_tts"}:
                        continue
                    rel = str(entry.get("file") or "").lstrip("/")
                    audio_path = ROOT / rel
                    if rel and audio_path.is_file() and rel not in archived:
                        archive.write(audio_path, arcname=rel)
                        archived.add(rel)
            for pattern in ("voice-*.mp3", "voice-*.wav"):
                for path in sorted((ROOT / "static" / "mr-fund").glob(pattern)):
                    rel = path.relative_to(ROOT).as_posix()
                    if rel not in archived and path.is_file():
                        archive.write(path, arcname=rel)
                        archived.add(rel)
            for path in (ROOT / "static" / "finmayak").rglob("*"):
                name = path.relative_to(ROOT).as_posix()
                if path.is_file() and name not in archived:
                    archive.write(path, arcname=name)
                    archived.add(name)
            for path in (ROOT / "docs" / "replica").glob("*"):
                if path.is_file():
                    rel = path.relative_to(ROOT).as_posix()
                    if rel not in archived:
                        archive.write(path, arcname=rel)
                        archived.add(rel)
        temp_path.replace(destination)
    finally:
        temp_path.unlink(missing_ok=True)
    print(destination)


if __name__ == "__main__":
    main()
