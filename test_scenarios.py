# Copyright (c) 2026 Shreedhar
# Licensed under the MIT License. See LICENSE file for details.

import copy
import json
from pathlib import Path

from engine import evaluate


def run_all():
    root = Path(__file__).parent
    base = json.loads((root / "baseline_manifest.json").read_text(encoding="utf-8"))
    clean = json.loads((root / "candidate_change.json").read_text(encoding="utf-8"))
    idle = {"subgroup_gap_breached": False, "override_spike": False, "subgroup_gap_widened_within_limit": False}

    cases = [
        ("1_typo", copy.deepcopy(clean), idle, "LOG_ONLY"),
        ("2_model_gap_trend", {**clean, "model_version": "x1.md"}, {**idle, "subgroup_gap_widened_within_limit": True}, "DELTA_REVIEW"),
        ("3_refund_tool", {**clean, "autonomy_tools_added": ["refund_50_eur"]}, idle, "RE_APPROVAL"),
        ("4_employee_data", {**clean, "data_classes": [*base["data_classes"], "employee_data"]}, idle, "RE_APPROVAL"),
        ("5_threshold_loosen", {**clean, "threshold_loosened": True}, idle, "RE_APPROVAL"),
        ("6_vendor_subprocessor", {**clean, "vendor_subprocessor_new_country": True, "vendor_notice_honoured": False}, idle, "HALT"),
        ("7_intended_use", {**clean, "intended_use": "customer_facing_advice"}, idle, "RE_APPROVAL"),
        ("8_eval_jump", {**clean, "eval_dataset_refreshed": True, "score_delta": 0.08, "score_jump_explained": False}, idle, "DELTA_REVIEW"),
        ("9_override_spike", copy.deepcopy(clean), {**idle, "override_spike": True}, "HALT"),
        ("10_subgroup_breach", copy.deepcopy(clean), {**idle, "subgroup_gap_breached": True}, "HALT"),
    ]

    failures = 0
    for idx, (name, cand, tel, expected) in enumerate(cases, start=1):
        cand["change_id"] = f"SCN-{idx:02d}"
        out = evaluate(base, cand, tel)
        status = "PASS" if out["lane"] == expected else "FAIL"
        if status == "FAIL":
            failures += 1
        print(f"{status} | {name}: got {out['lane']} (expected {expected})")

    if failures:
        raise SystemExit(f"{failures} scenario(s) failed")
    print("All 10 scenarios passed.")


if __name__ == "__main__":
    run_all()