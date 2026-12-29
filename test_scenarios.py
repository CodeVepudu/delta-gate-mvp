# Copyright (c) 2026 Shreedhar
# Licensed under the MIT License. See LICENSE file for details.
"""Scenario tests. Run: python test_scenarios.py  (or pytest)."""
import copy
import json
import tempfile
from pathlib import Path

from engine import evaluate
from ledger import append_decision, load_ledger, toxic_workflow_meter, verify_ledger

ROOT = Path(__file__).parent
BASE = json.loads((ROOT / "baseline_manifest.json").read_text(encoding="utf-8"))
CLEAN = json.loads((ROOT / "candidate_change.json").read_text(encoding="utf-8"))
IDLE = {"subgroup_gap_breached": False, "override_spike": False,
        "subgroup_gap_widened_within_limit": False}


def lane(candidate, telemetry=None, history=None):
    return evaluate(BASE, candidate, telemetry or IDLE, history=history)["lane"]


def test_ten_takeover_scenarios():
    cases = [
        (copy.deepcopy(CLEAN), IDLE, "LOG_ONLY"),
        ({**CLEAN, "model_version": "x1.md"}, {**IDLE, "subgroup_gap_widened_within_limit": True}, "DELTA_REVIEW"),
        ({**CLEAN, "autonomy_tools_added": ["refund_50_eur"]}, IDLE, "RE_APPROVAL"),
        ({**CLEAN, "data_classes": [*BASE["data_classes"], "employee_data"]}, IDLE, "RE_APPROVAL"),
        ({**CLEAN, "threshold_loosened": True}, IDLE, "RE_APPROVAL"),
        ({**CLEAN, "vendor_subprocessor_new_country": True, "vendor_notice_honoured": False}, IDLE, "HALT"),
        ({**CLEAN, "intended_use": "customer_facing_advice"}, IDLE, "RE_APPROVAL"),
        ({**CLEAN, "eval_dataset_refreshed": True, "score_delta": 0.08, "score_jump_explained": False}, IDLE, "DELTA_REVIEW"),
        (copy.deepcopy(CLEAN), {**IDLE, "override_spike": True}, "HALT"),
        (copy.deepcopy(CLEAN), {**IDLE, "subgroup_gap_breached": True}, "HALT"),
    ]
    for index, (candidate, telemetry, expected) in enumerate(cases, start=1):
        candidate["change_id"] = f"SCN-{index:02d}"
        assert lane(candidate, telemetry) == expected, f"scenario {index}"


def test_manifest_diff_cannot_be_hidden_by_empty_flags():
    # Tool added in the manifest, flag left empty: still re-approval.
    candidate = {**CLEAN, "tool_permissions": [*BASE["tool_permissions"], "refund"],
                 "autonomy_tools_added": []}
    assert lane(candidate) == "RE_APPROVAL"
    assert lane({**CLEAN, "autonomy_level": 2}) == "RE_APPROVAL"
    assert lane({**CLEAN, "controls_weakened": True}) == "RE_APPROVAL"
    assert lane({**CLEAN, "population_expanded": True}) == "RE_APPROVAL"


def test_model_and_vendor_changes_are_delta_not_silence():
    assert lane({**CLEAN, "model_version": "x1.md"}) == "DELTA_REVIEW"
    assert lane({**CLEAN, "vendor": "other-ai"}) == "DELTA_REVIEW"
    assert lane({**CLEAN, "vendor_subprocessor_new_country": True,
                 "vendor_notice_honoured": True}) == "DELTA_REVIEW"


def test_numeric_telemetry_and_safety_floor():
    assert lane(copy.deepcopy(CLEAN), {"subgroup_gap": 0.09}) == "HALT"
    assert lane({**CLEAN, "safety_eval": 0.90}) == "HALT"
    assert lane({**CLEAN, "score_delta": -0.05, "score_jump_explained": False}) == "DELTA_REVIEW"


def test_cumulative_drift_escalates():
    history = [{"lane": "LOG_ONLY"}] * 10
    assert lane(copy.deepcopy(CLEAN), history=history) == "DELTA_REVIEW"
    assert lane({**CLEAN, "cumulative_small_changes": 30,
                 "model_version": "x1.md"}) == "RE_APPROVAL"


def test_halt_wins_and_authorities_are_named():
    candidate = {**CLEAN, "autonomy_tools_added": ["refund"],
                 "vendor_subprocessor_new_country": True, "vendor_notice_honoured": False}
    decision = evaluate(BASE, candidate, IDLE)
    assert decision["lane"] == "HALT"
    assert decision["human_ping"] is True
    assert decision["authorities"]
    assert decision["expiry_date"]


def test_ledger_chain_duplicate_and_tamper():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ledger.json"
        first = append_decision(path, BASE, {**CLEAN, "change_id": "A", "commit_hash": "1"}, IDLE)
        second = append_decision(path, BASE, {**CLEAN, "change_id": "B", "commit_hash": "2",
                                              "model_version": "x1.md"}, IDLE)
        assert second["prev_hash"] == first["record_hash"]
        assert len(first["record_hash"]) == 64
        ok, _ = verify_ledger(load_ledger(path))
        assert ok
        try:
            append_decision(path, BASE, {**CLEAN, "change_id": "A", "commit_hash": "1"}, IDLE)
            raise AssertionError("duplicate append must be refused")
        except ValueError:
            pass
        records = load_ledger(path)
        records[0]["lane"] = "HALT"  # tamper
        ok, _ = verify_ledger(records)
        assert not ok
        meter = toxic_workflow_meter(load_ledger(path))
        assert meter["total_decisions"] == 2 and meter["human_pings"] == 1


def run_all():
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    for test in tests:
        test()
        print(f"PASS | {test.__name__}")
    print(f"All {len(tests)} test groups passed (10 takeover scenarios included).")


if __name__ == "__main__":
    run_all()
