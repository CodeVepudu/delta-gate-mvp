# Copyright (c) 2026 Shreedhar
# Licensed under the MIT License. See LICENSE file for details.

import json
from pathlib import Path


def evaluate(baseline: dict, candidate: dict, telemetry: dict) -> dict:
    reasons = []
    lane = "LOG_ONLY"
    authority = "AUTO_LEDGER"
    expiry_days = None
    retest_rule = "Include in Friday weekly digest."

    def set_lane(new_lane, auth, exp, retest, reason):
        nonlocal lane, authority, expiry_days, retest_rule
        order = {"LOG_ONLY": 0, "DELTA_REVIEW": 1, "RE_APPROVAL": 2, "HALT": 3}
        reasons.append(reason)
        if order[new_lane] > order[lane]:
            lane = new_lane
            authority = auth
            expiry_days = exp
            retest_rule = retest

    if telemetry.get("subgroup_gap_breached"):
        set_lane("HALT", "AI Governance + Business Risk Owner", 0, "Fix pipeline and pass 2 runs.", "Subgroup gap breached.")
    if candidate.get("vendor_subprocessor_new_country") and not candidate.get("vendor_notice_honoured"):
        set_lane("HALT", "CISO + Compliance Lead", 0, "Clear DPA and residency in writing.", "Unnoticed subprocessor.")
    if telemetry.get("override_spike"):
        set_lane("HALT", "AI Governance Lead + Business Risk Owner", 0, "Review team override pattern.", "Override spike detected.")
    if candidate.get("unknown_provenance"):
        set_lane("HALT", "CISO + AI Governance Lead", 0, "Attach verified lineage hash.", "Unknown provenance.")

    if candidate.get("autonomy_tools_added"):
        set_lane("RE_APPROVAL", "Business Risk Owner + CISO", 90, "Action safety eval + rollback drill.", "New autonomy tool added.")
    if set(candidate.get("data_classes", [])) - set(baseline.get("data_classes", [])):
        set_lane("RE_APPROVAL", "Compliance + Business Risk Owner", 90, "Privacy check + retention tag.", "New data class added.")
    if candidate.get("threshold_loosened"):
        set_lane("RE_APPROVAL", "Business Risk Owner + Compliance", 90, "Boundary case simulation.", "Threshold loosened.")
    if candidate.get("intended_use") != baseline.get("intended_use"):
        set_lane("RE_APPROVAL", "Business Risk Owner + AI Gov + Compliance", 90, "Domain eval + UI disclosure check.", "Intended use expanded.")

    if candidate.get("eval_dataset_refreshed") and candidate.get("score_delta", 0) > 0 and not candidate.get("score_jump_explained"):
        set_lane("DELTA_REVIEW", "AI Governance Reviewer", 14, "Run pinned baseline eval alongside new set.", "Unexplained eval jump.")
    if candidate.get("model_version") != baseline.get("baseline_version") and telemetry.get("subgroup_gap_widened_within_limit"):
        set_lane("DELTA_REVIEW", "AI Governance Reviewer", 30, "Re-measure gap in 30 days or 10k runs.", "Subgroup gap widened in limit.")

    return {
        "change_id": candidate["change_id"],
        "lane": lane,
        "authority": authority,
        "expiry_days": expiry_days,
        "retest_rule": retest_rule,
        "reasons": reasons or ["Matches approved baseline envelope."],
    }


if __name__ == "__main__":
    root = Path(__file__).parent
    baseline = json.loads((root / "baseline_manifest.json").read_text(encoding="utf-8"))
    candidate = json.loads((root / "candidate_change.json").read_text(encoding="utf-8"))
    telemetry = {"subgroup_gap_breached": False, "override_spike": False, "subgroup_gap_widened_within_limit": False}
    result = evaluate(baseline, candidate, telemetry)
    print(json.dumps(result, indent=2))