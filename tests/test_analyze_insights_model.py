"""The Codex fallback model matches the weekly workflow default."""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import analyze_insights  # noqa: E402


def test_codex_default_model_is_gpt_6_3_astra(monkeypatch):
    for name in (
        "INSIGHTS_OPENAI_API_KEY",
        "SENTINEL_CODEX_API_KEY",
        "INSIGHTS_OPENAI_BASE_URL",
        "OPENAI_BASE_URL",
        "LLM_BASE_URL",
        "INSIGHTS_OPENAI_MODEL",
        "OPENAI_MODEL",
        "LLM_MODEL",
        "INSIGHTS_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SENTINEL_CODEX_API_KEY", "kly-proxy-test")

    config = analyze_insights.detect_api_config()

    assert analyze_insights.DEFAULT_CODEX_MODEL == "gpt-6.3-astra"
    assert config["model"] == "gpt-6.3-astra"


def test_weekly_workflow_and_shell_defaults_match_gpt_6_3_astra():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "weekly-insights.yml").read_text(encoding="utf-8"))
    env = wf["jobs"]["generate"]["env"]
    assert env["INSIGHTS_OPENAI_MODEL"] == "gpt-6.3-astra"
    assert env["OPENAI_MODEL"] == "gpt-6.3-astra"

    shell = (ROOT / "run_weekly.sh").read_text(encoding="utf-8")
    assert ': "${INSIGHTS_OPENAI_MODEL:=gpt-6.3-astra}"' in shell
    assert ': "${OPENAI_MODEL:=gpt-6.3-astra}"' in shell
