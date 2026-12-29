# Copyright (c) 2026 Shreedhar
# Licensed under the MIT License. See LICENSE file for details.

import copy
import json
from pathlib import Path

import streamlit as st

from engine import evaluate
from ledger import append_decision, build_weekly_digest

ROOT = Path(__file__).parent
BASELINE_PATH = ROOT / "baseline_manifest.json"
CANDIDATE_PATH = ROOT / "candidate_change.json"
LEDGER_PATH = ROOT / "evidence_ledger.json"
DIGEST_PATH = ROOT / "weekly_digest.md"

st.set_page_config(page_title="Delta Gate MVP", layout="wide")
st.title("Compliance as CI: Delta Gate")
st.caption("Approval is discrete; engineering change is continuous.")

baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
clean_candidate = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))

presets = {
    "1. Typo fix (LOG_ONLY)": (copy.deepcopy(clean_candidate), {"subgroup_gap_breached": False, "override_spike": False, "subgroup_gap_widened_within_limit": False}),
    "2. Model gap trend (DELTA_REVIEW)": ({**clean_candidate, "change_id": "SCN-02", "model_version": "x1.md"}, {"subgroup_gap_breached": False, "override_spike": False, "subgroup_gap_widened_within_limit": True}),
    "3. 50 EUR refund tool (RE_APPROVAL)": ({**clean_candidate, "change_id": "SCN-03", "autonomy_tools_added": ["refund_50_eur"]}, {"subgroup_gap_breached": False, "override_spike": False, "subgroup_gap_widened_within_limit": False}),
    "4. Employee data (RE_APPROVAL)": ({**clean_candidate, "change_id": "SCN-04", "data_classes": [*baseline["data_classes"], "employee_data"]}, {"subgroup_gap_breached": False, "override_spike": False, "subgroup_gap_widened_within_limit": False}),
    "5. Threshold loosened (RE_APPROVAL)": ({**clean_candidate, "change_id": "SCN-05", "threshold_loosened": True}, {"subgroup_gap_breached": False, "override_spike": False, "subgroup_gap_widened_within_limit": False}),
    "6. Unnoticed subprocessor (HALT)": ({**clean_candidate, "change_id": "SCN-06", "vendor_subprocessor_new_country": True, "vendor_notice_honoured": False}, {"subgroup_gap_breached": False, "override_spike": False, "subgroup_gap_widened_within_limit": False}),
    "7. Intended use expanded (RE_APPROVAL)": ({**clean_candidate, "change_id": "SCN-07", "intended_use": "customer_facing_advice"}, {"subgroup_gap_breached": False, "override_spike": False, "subgroup_gap_widened_within_limit": False}),
    "8. Eval jump unexplained (DELTA_REVIEW)": ({**clean_candidate, "change_id": "SCN-08", "eval_dataset_refreshed": True, "score_delta": 0.08, "score_jump_explained": False}, {"subgroup_gap_breached": False, "override_spike": False, "subgroup_gap_widened_within_limit": False}),
    "9. Override spike (HALT)": ({**clean_candidate, "change_id": "SCN-09"}, {"subgroup_gap_breached": False, "override_spike": True, "subgroup_gap_widened_within_limit": False}),
    "10. Subgroup breach (HALT)": ({**clean_candidate, "change_id": "SCN-10"}, {"subgroup_gap_breached": True, "override_spike": False, "subgroup_gap_widened_within_limit": False}),
}

selected = st.selectbox("Pick a synthetic change scenario", list(presets.keys()))
candidate, telemetry = presets[selected]

col1, col2 = st.columns(2)
with col1:
    st.subheader("Baseline (B)")
    st.json(baseline)
with col2:
    st.subheader("Candidate (C) + Telemetry")
    st.json({"candidate": candidate, "telemetry": telemetry})

decision = evaluate(baseline, candidate, telemetry)
st.subheader(f"Gate Decision: {decision['lane']}")
st.write(f"Authority: {decision['authority']} | Expiry days: {decision['expiry_days']}")
st.write(f"Retest rule: {decision['retest_rule']}")
st.write("Reasons:", decision["reasons"])

if st.button("Record Decision to Ledger"):
    entry = append_decision(LEDGER_PATH, baseline, candidate, telemetry)
    DIGEST_PATH.write_text(build_weekly_digest(LEDGER_PATH), encoding="utf-8")
    st.success(f"Recorded {entry['change_id']} ({entry['lane']}) hash {entry['record_hash']}")

st.divider()
st.subheader("Weekly Digest")
if DIGEST_PATH.exists():
    st.markdown(DIGEST_PATH.read_text(encoding="utf-8"))
else:
    st.info("No digest yet. Click Record Decision to Ledger.")

st.subheader("Evidence Ledger")
if LEDGER_PATH.exists():
    st.json(json.loads(LEDGER_PATH.read_text(encoding="utf-8")))