# Copyright (c) 2026 Shreedhar
# Licensed under the MIT License. See LICENSE file for details.
"""Streamlit demo. Synthetic data only; the gate routes, humans decide."""
import copy
import json
from pathlib import Path

import streamlit as st

from engine import evaluate
from ledger import append_decision, build_weekly_digest, load_ledger, toxic_workflow_meter, verify_ledger

ROOT = Path(__file__).parent
BASELINE_PATH = ROOT / "baseline_manifest.json"
CANDIDATE_PATH = ROOT / "candidate_change.json"
LEDGER_PATH = ROOT / "evidence_ledger.json"
DIGEST_PATH = ROOT / "weekly_digest.md"

st.set_page_config(page_title="Delta Gate MVP", layout="wide")
st.title("Compliance as CI: Delta Gate")
st.caption("Approval is discrete; engineering change is continuous. "
           "Synthetic simulation: the gate routes changes, named humans decide.")

baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
clean_candidate = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))
IDLE = {"subgroup_gap_breached": False, "override_spike": False,
        "subgroup_gap_widened_within_limit": False}


def preset(change_id, telemetry=None, **changes):
    candidate = copy.deepcopy(clean_candidate)
    candidate.update(changes)
    candidate["change_id"] = change_id
    return candidate, {**IDLE, **(telemetry or {})}


presets = {
    "1. Typo fix (LOG_ONLY)": preset("SCN-01"),
    "2. Model gap trend (DELTA_REVIEW)": preset(
        "SCN-02", {"subgroup_gap_widened_within_limit": True}, model_version="x1.md"),
    "3. 50 EUR refund tool (RE_APPROVAL)": preset(
        "SCN-03", autonomy_tools_added=["refund_50_eur"],
        tool_permissions=[*baseline["tool_permissions"], "refund_50_eur"]),
    "4. Employee data (RE_APPROVAL)": preset(
        "SCN-04", data_classes=[*baseline["data_classes"], "employee_data"]),
    "5. Threshold loosened (RE_APPROVAL)": preset("SCN-05", threshold_loosened=True),
    "6. Unnoticed subprocessor (HALT)": preset(
        "SCN-06", vendor_subprocessor_new_country=True, vendor_notice_honoured=False),
    "7. Intended use expanded (RE_APPROVAL)": preset(
        "SCN-07", intended_use="customer_facing_advice"),
    "8. Eval jump unexplained (DELTA_REVIEW)": preset(
        "SCN-08", eval_dataset_refreshed=True, score_delta=0.08, score_jump_explained=False),
    "9. Override spike (HALT)": preset("SCN-09", {"override_spike": True}),
    "10. Subgroup breach (HALT)": preset("SCN-10", {"subgroup_gap_breached": True}),
    "11. Cumulative drift, 10 small changes (DELTA_REVIEW)": preset(
        "SCN-11", cumulative_small_changes=10),
}

selected = st.selectbox("Pick a synthetic change scenario", list(presets.keys()))
candidate, telemetry = presets[selected]
history = load_ledger(LEDGER_PATH) if LEDGER_PATH.exists() else []

col1, col2 = st.columns(2)
with col1:
    st.subheader("Baseline (B)")
    st.json(baseline)
with col2:
    st.subheader("Candidate (C) + Telemetry")
    st.json({"candidate": candidate, "telemetry": telemetry})

decision = evaluate(baseline, candidate, telemetry, history=history)
st.subheader(f"Gate Decision: {decision['lane']}")
st.write(f"Authority: {decision['authority']} | Expiry: {decision['expiry_date'] or 'weekly digest'}")
st.write(f"Retest rule: {decision['retest_rule']}")
st.write(f"Human ping: {decision['human_ping']} | Reviewer minutes (est.): "
         f"{decision['reviewer_minutes_estimate']}")
st.write("Reasons:", decision["reasons"])

if st.button("Record Decision to Ledger"):
    try:
        entry = append_decision(LEDGER_PATH, baseline, candidate, telemetry)
        DIGEST_PATH.write_text(build_weekly_digest(LEDGER_PATH), encoding="utf-8")
        st.success(f"Recorded {entry['change_id']} ({entry['lane']}) hash {entry['record_hash'][:12]}")
        history = load_ledger(LEDGER_PATH)
    except ValueError as error:
        st.error(str(error))

st.divider()
ok, message = verify_ledger(history)
st.subheader("Toxic Workflow Meter")
st.json(toxic_workflow_meter(history))
st.write(f"Ledger integrity: {'OK' if ok else 'BROKEN'} - {message}")
st.caption("A hash chain makes tampering detectable, not impossible. Production use "
           "needs the ledger anchored where the writer cannot rewrite it. "
           "On hosted Streamlit the ledger file is ephemeral and shared; treat it as demo state.")

st.subheader("Weekly Digest")
st.markdown(build_weekly_digest(LEDGER_PATH) if LEDGER_PATH.exists() else "No digest yet.")

st.subheader("Evidence Ledger")
st.json(history)
