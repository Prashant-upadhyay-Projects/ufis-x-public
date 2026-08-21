"""
Test the unified UFIS CLI (P7) — it runs end-to-end and writes the audit artifacts.
Assumes pytest runs from the repo root (where data/ and artifacts/ live).
"""
import json

from src.__main__ import main


def test_cli_runs_and_writes_artifacts():
    out = main(["--no-thesis", "--mode", "snapshot"])

    assert (out / "briefing.json").exists()
    assert (out / "tempo_plan.json").exists()

    briefing = json.loads((out / "briefing.json").read_text(encoding="utf-8"))
    assert briefing["regime"] == "carry_unwind"
    assert briefing["tempo_plan"]["tier"] == "DEEP"
    assert len(briefing["pillars"]) == 5
