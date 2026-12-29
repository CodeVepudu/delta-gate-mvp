# Copyright (c) 2026 Shreedhar
# Licensed under the MIT License. See LICENSE file for details.
"""Streamlit demo. Synthetic data only; the gate routes, humans decide.

Human-readable first: decision, approved baseline facts, what changed
(delta only) and telemetry signals. Raw JSON lives in collapsed
expanders for engineers and audit, not on the main page.
"""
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

# --- Plain-language helpers -------------------------------------------------

LABELS = {
    "system_id": "System",
    "baseline_version": "Approved version",
    "model_version": "Model version",
    "vendor": "Vendor",
    "intended_use": "Intended use",
    "data_classes": "Data it may use",
    "tool_permissions": "Tools it may use",
    "autonomy_level": "Autonomy level",
    "approved_by": "Approved by",
    "approved_at": "Approved on",
    "subgroup_gap_limit": "Max subgroup gap",
    "min_safety_eval": "Min safety score",
    "change_id": "Change",
    "owner": "Owner",
    "commit_hash": "Commit",
    "timestamp": "Change time",
    "eval_summary": "Evaluation",
    "score_delta": "Score change",
    "cumulative_small_changes": "Small changes since baseline",
}

# Candidate flags worth showing in plain language when they fire.
FLAG_LABELS = {
    "threshold_loosened": "Approval threshold loosened",
    "vendor_subprocessor_new_country": "Vendor subprocessor in a new country",
    "vendor_notice_honoured": "Vendor notice honoured",
    "unknown_provenance": "Unknown provenance",
    "eval_dataset_refreshed": "Evaluation dataset refreshed",
    "score_jump_explained": "Score jump explained",
    "population_expanded": "Affected population expanded",
    "controls_weakened": "Controls weakened",
    "human_oversight_reduced": "Human oversight reduced",
    "prompt_changed": "Prompt changed",
}

TELEMETRY_LABELS = {
    "subgroup_gap_breached": ("Subgroup gap", "BREACHED the approved limit", "within limit"),
    "subgroup_gap_widened_within_limit": ("Subgroup gap trend", "widening, still within limit", "stable"),
    "override_spike": ("Human overrides", "SPIKE detected", "normal"),
}

LANE_STYLE = {
    "LOG_ONLY": ("success", "Log only. No human ping. Silence, made auditable."),
    "DELTA_REVIEW": ("warning", "Delta review. A named reviewer checks only what changed."),
    "RE_APPROVAL": ("warning", "Re-approval. The approved envelope itself changed."),
    "HALT": ("error", "Halt. Stop first, restart only after the retest rule passes."),
}


def pretty(value):
    """Render a manifest value for humans, not parsers."""
    if value is None or value == "":
        return "not set"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple, set)):
        items = [str(v).replace("_", " ") for v in value]
        return ", ".join(items) if items else "none"
    if isinstance(value, float):
        return f"{value:.0%}" if 0 < value <= 1 else f"{value:g}"
    return str(value).replace("_", " ")


def delta_rows(base, cand):
    """Only what changed between approved baseline and candidate."""
    rows = []
    compared = [
        ("model_version", base.get("model_version", base.get("baseline_version"))),
        ("vendor", base.get("vendor")),
        ("intended_use", base.get("intended_use")),
        ("data_classes", base.get("data_classes")),
        ("tool_permissions", base.get("tool_permissions")),
        ("autonomy_level", base.get("autonomy_level")),
    ]
    for key, base_value in compared:
        cand_value = cand.get(key)
        if isinstance(base_value, list) and isinstance(cand_value, list):
            added = [v for v in cand_value if v not in base_value]
            removed = [v for v in base_value if v not in cand_value]
            if added or removed:
                change = []
                if added:
                    change.append("added " + pretty(added))
                if removed:
                    change.append("removed " + pretty(removed))
                rows.append((LABELS[key], pretty(base_value), "; ".join(change)))
        elif cand_value != base_value:
            rows.append((LABELS[key], pretty(base_value), pretty(cand_value)))
    for key, label in FLAG_LABELS.items():
        # Show a flag only when it is set against the safe default.
        safe = key in ("vendor_notice_honoured", "score_jump_explained")
        if key in cand and bool(cand[key]) != safe:
            rows.append((label, "no" if safe else "not present", pretty(cand[key])))
    if cand.get("autonomy_tools_added"):
        rows.append(("New autonomy tools", "none", pretty(cand["autonomy_tools_added"])))
    if cand.get("cumulative_small_changes"):
        rows.append((LABELS["cumulative_small_changes"], "0",
                     str(cand["cumulative_small_changes"])))
    if cand.get("score_delta"):
        rows.append((LABELS["score_delta"], "0", f"{cand['score_delta']:+.0%}"))
    return rows


# --- Page -------------------------------------------------------------------

selected = st.selectbox("Pick a synthetic change scenario", list(presets.keys()))
candidate, telemetry = presets[selected]
history = load_ledger(LEDGER_PATH) if LEDGER_PATH.exists() else []
decision = evaluate(baseline, candidate, telemetry, history=history)

# 1. Decision first, prominent.
lane = decision["lane"]
banner, lane_meaning = LANE_STYLE.get(lane, ("info", ""))
getattr(st, banner)(f"Gate decision: {lane.replace('_', ' ')} — {lane_meaning}")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Who decides", decision["authority"].replace(" + ", " +\n"))
m2.metric("Human ping", "yes" if decision["human_ping"] else "no")
m3.metric("Reviewer time (est.)", f"{decision['reviewer_minutes_estimate']} min")
m4.metric("Expiry", decision["expiry_date"] or "weekly digest")
st.write(f"**Retest rule:** {decision['retest_rule']}")
st.write("**Why:**")
for reason in decision["reasons"]:
    st.write(f"- {reason}")

st.divider()

# 2. Approved baseline facts beside what actually changed.
col1, col2 = st.columns(2)
with col1:
    st.subheader("Approved baseline")
    st.caption("What humans already approved. This is the envelope.")
    facts = [
        ("System", baseline.get("system_id")),
        ("Approved version", baseline.get("baseline_version")),
        ("Vendor / model", f"{baseline.get('vendor', '?')} / {baseline.get('model_version', '?')}"),
        ("Intended use", baseline.get("intended_use")),
        ("Data it may use", baseline.get("data_classes")),
        ("Tools it may use", baseline.get("tool_permissions")),
        ("Autonomy level", baseline.get("autonomy_level")),
        ("Max subgroup gap", baseline.get("subgroup_gap_limit")),
        ("Min safety score", baseline.get("min_safety_eval")),
        ("Approved by", baseline.get("approved_by")),
        ("Approved on", str(baseline.get("approved_at", ""))[:10]),
    ]
    st.table([{"Approved fact": name, "Value": pretty(value)} for name, value in facts])

with col2:
    st.subheader("What changed")
    st.caption(f"Change {candidate.get('change_id')} by {candidate.get('owner')} "
               f"(commit {candidate.get('commit_hash')}). Delta only, not the whole file.")
    rows = delta_rows(baseline, candidate)
    if rows:
        st.table([{"Changed": name, "Was approved": was, "Now": now}
                  for name, was, now in rows])
    else:
        st.success("Nothing material changed against the approved baseline.")
    st.write(f"**Evaluation:** {candidate.get('eval_summary', 'not provided')}")

    st.subheader("Telemetry signals")
    signals = []
    for key, (name, bad, good) in TELEMETRY_LABELS.items():
        fired = bool(telemetry.get(key))
        signals.append({"Signal": name, "State": bad if fired else good})
    st.table(signals)

with st.expander("Raw baseline, candidate and telemetry (engineers / audit)"):
    st.json({"baseline": baseline, "candidate": candidate, "telemetry": telemetry})

if st.button("Record Decision to Ledger"):
    try:
        entry = append_decision(LEDGER_PATH, baseline, candidate, telemetry)
        DIGEST_PATH.write_text(build_weekly_digest(LEDGER_PATH), encoding="utf-8")
        st.success(f"Recorded {entry['change_id']} ({entry['lane']}) hash {entry['record_hash'][:12]}")
        history = load_ledger(LEDGER_PATH)
    except ValueError as error:
        st.error(str(error))

st.divider()

# 3. Toxic workflow meter as summary metrics, raw data collapsed.
ok, message = verify_ledger(history)
meter = toxic_workflow_meter(history)
st.subheader("Toxic Workflow Meter")
st.caption("How much human attention the gate spent, and whether each ping earned it.")
t1, t2, t3, t4 = st.columns(4)
t1.metric("Decisions recorded", meter["total_decisions"])
t2.metric("Human pings", f"{meter['human_pings']} ({meter['ping_rate']:.0%})")
t3.metric("Log only (no ping)", meter["log_only"])
t4.metric("Reviewer time (est.)", f"{meter['reviewer_minutes_estimate']} min")
if meter["lanes"]:
    st.table([{"Lane": name.replace("_", " "), "Decisions": count}
              for name, count in sorted(meter["lanes"].items())])
st.write(f"Ledger integrity: {'OK' if ok else 'BROKEN'} - {message}")
st.caption("A hash chain makes tampering detectable, not impossible. Production use "
           "needs the ledger anchored where the writer cannot rewrite it. "
           "On hosted Streamlit the ledger file is ephemeral and shared; treat it as demo state.")
with st.expander("Raw toxic workflow meter (engineers / audit)"):
    st.json(meter)

st.subheader("Weekly Digest")
st.markdown(build_weekly_digest(LEDGER_PATH) if LEDGER_PATH.exists() else "No digest yet.")

st.subheader("Evidence Ledger")
if history:
    st.table([{
        "Change": r.get("change_id"),
        "Lane": str(r.get("lane", "")).replace("_", " "),
        "Decided by": r.get("authority"),
        "Owner": r.get("owner"),
        "Recorded": str(r.get("recorded_at", ""))[:10],
        "Hash": str(r.get("record_hash", ""))[:12],
    } for r in history])
else:
    st.write("No decisions recorded yet.")
with st.expander("Raw evidence ledger (engineers / audit)"):
    st.json(history)
