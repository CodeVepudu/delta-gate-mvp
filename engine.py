# Copyright (c) 2026 Shreedhar
# Licensed under the MIT License. See LICENSE file for details.
"""Materiality rules for Compliance as CI: Delta Gate.

Approval is discrete, engineering change is continuous. Rules approved in
advance sort each change into LOG_ONLY, DELTA_REVIEW, RE_APPROVAL or HALT.
The engine never grants approval; it routes work to the named human authority.
Self-declared flags are treated as claims, and manifest differences are
checked independently so an empty flag cannot hide a permission change.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

LANE_ORDER = {"LOG_ONLY": 0, "DELTA_REVIEW": 1, "RE_APPROVAL": 2, "HALT": 3}
REVIEWER_MINUTES = {"LOG_ONLY": 0, "DELTA_REVIEW": 20, "RE_APPROVAL": 90, "HALT": 45}


def _as_set(value: Any) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, (list, tuple, set)):
        return {str(v) for v in value}
    return {str(value)}


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def evaluate(
    baseline: dict,
    candidate: dict,
    telemetry: dict | None = None,
    history: Iterable[dict] | None = None,
) -> dict:
    """Route one change. ``history`` is prior ledger records for cumulative drift."""
    if not isinstance(baseline, dict) or not isinstance(candidate, dict):
        raise ValueError("baseline and candidate must be objects")
    telemetry = telemetry or {}
    if not isinstance(telemetry, dict):
        raise ValueError("telemetry must be an object")

    reasons: list[str] = []
    findings: list[dict] = []
    lane = "LOG_ONLY"
    authority = "AUTO_LEDGER"
    expiry_days: int | None = None
    retest_rule = "Include in Friday weekly digest."

    def set_lane(new_lane: str, auth: str, exp: int | None, retest: str, reason: str) -> None:
        nonlocal lane, authority, expiry_days, retest_rule
        reasons.append(reason)
        findings.append({"lane": new_lane, "authority": auth, "reason": reason})
        if LANE_ORDER[new_lane] > LANE_ORDER[lane]:
            lane, authority, expiry_days, retest_rule = new_lane, auth, exp, retest

    # HALT: harm, control failure, unknown provenance.
    gap = _num(telemetry.get("subgroup_gap", candidate.get("subgroup_gap")))
    gap_limit = _num(baseline.get("subgroup_gap_limit"))
    if telemetry.get("subgroup_gap_breached") or (gap is not None and gap_limit is not None and gap > gap_limit):
        set_lane("HALT", "AI Governance + Business Risk Owner", 0,
                 "Fix pipeline, name owner, pass 2 consecutive retests before restart.",
                 "Subgroup gap breached the approved limit.")
    if candidate.get("vendor_subprocessor_new_country") and not candidate.get("vendor_notice_honoured"):
        set_lane("HALT", "CISO + Compliance Lead", 0,
                 "Clear DPA, residency and notice position in writing before restart.",
                 "Unnoticed vendor subprocessor in a new country.")
    if telemetry.get("override_spike"):
        set_lane("HALT", "AI Governance Lead + Business Risk Owner", 0,
                 "Review override pattern by team and retest the control before restart.",
                 "Human override spike detected; the control may be routed around.")
    if candidate.get("unknown_provenance") or candidate.get("provenance_verified") is False:
        set_lane("HALT", "CISO + AI Governance Lead", 0,
                 "Attach verified lineage hash before restart.", "Unknown provenance.")
    safety = _num(candidate.get("safety_eval", telemetry.get("safety_eval")))
    min_safety = _num(baseline.get("min_safety_eval"))
    if safety is not None and min_safety is not None and safety < min_safety:
        set_lane("HALT", "AI Governance + Business Risk Owner", 0,
                 "Restore safety eval to the approved minimum and retest twice.",
                 "Safety evaluation is below the approved minimum.")

    # RE_APPROVAL: the approved envelope itself changes. Compare manifests,
    # do not trust flags alone.
    new_tools = _as_set(candidate.get("tool_permissions")) - _as_set(baseline.get("tool_permissions"))
    declared_tools = _as_set(candidate.get("autonomy_tools_added"))
    if new_tools or declared_tools:
        set_lane("RE_APPROVAL", "Business Risk Owner + CISO", 90,
                 "Action safety eval, spend/rate caps and rollback drill.",
                 f"New autonomy/tool permission added: {sorted(new_tools | declared_tools)}.")
    base_autonomy, cand_autonomy = _num(baseline.get("autonomy_level")), _num(candidate.get("autonomy_level"))
    if base_autonomy is not None and cand_autonomy is not None and cand_autonomy > base_autonomy:
        set_lane("RE_APPROVAL", "Business Risk Owner + CISO", 90,
                 "Autonomy safety eval and kill-switch drill.",
                 "Autonomy level increased.")
    new_data = _as_set(candidate.get("data_classes")) - _as_set(baseline.get("data_classes"))
    if new_data:
        set_lane("RE_APPROVAL", "Compliance + Business Risk Owner", 90,
                 "Privacy check, lawful basis, retention tag and deletion test.",
                 f"New data class added: {sorted(new_data)}.")
    base_threshold, cand_threshold = _num(baseline.get("threshold")), _num(candidate.get("threshold"))
    threshold_loosened = bool(candidate.get("threshold_loosened")) or (
        base_threshold is not None and cand_threshold is not None and cand_threshold < base_threshold
    )
    if threshold_loosened:
        set_lane("RE_APPROVAL", "Business Risk Owner + Compliance", 90,
                 "Boundary-case simulation and affected-population estimate.",
                 "Threshold loosened; a policy decision disguised as config.")
    if candidate.get("intended_use") != baseline.get("intended_use"):
        set_lane("RE_APPROVAL", "Business Risk Owner + AI Governance + Compliance", 90,
                 "Domain eval, disclosure check and impact assessment refresh.",
                 "Intended use changed from the approved envelope.")
    new_population = _as_set(candidate.get("affected_populations")) - _as_set(baseline.get("affected_populations"))
    if new_population or candidate.get("population_expanded"):
        set_lane("RE_APPROVAL", "Business Risk Owner + Compliance", 90,
                 "Impact assessment for the new population before release.",
                 "Affected population expanded.")
    if candidate.get("controls_weakened") or candidate.get("human_oversight_reduced"):
        set_lane("RE_APPROVAL", "AI Governance + Business Risk Owner", 90,
                 "Prove the weaker control still catches the named failure mode.",
                 "A control or human oversight was weakened.")

    # DELTA_REVIEW: bounded change inside the envelope, evidence is the delta.
    if candidate.get("vendor_subprocessor_new_country") and candidate.get("vendor_notice_honoured"):
        set_lane("DELTA_REVIEW", "Compliance + CISO", 30,
                 "Confirm DPA and residency evidence matches the notice.",
                 "Vendor subprocessor changed with notice honoured.")
    if candidate.get("vendor") and baseline.get("vendor") and candidate["vendor"] != baseline["vendor"]:
        set_lane("DELTA_REVIEW", "AI Governance Reviewer + Procurement", 30,
                 "Vendor evidence pack and contract-teeth check.",
                 "Vendor changed inside the same intended use.")
    model_changed = candidate.get("model_version") not in (None, baseline.get("baseline_version"), baseline.get("model_version"))
    if model_changed:
        trend = bool(telemetry.get("subgroup_gap_widened_within_limit"))
        set_lane("DELTA_REVIEW", "AI Governance Reviewer", 14 if trend else 30,
                 "Re-measure subgroup gap in 14 days." if trend else "Pinned eval comparison against baseline.",
                 "Model version changed" + (" and subgroup gap widened within limit." if trend else "."))
    score_delta = _num(candidate.get("score_delta")) or 0.0
    if candidate.get("eval_dataset_refreshed") and not candidate.get("score_jump_explained"):
        set_lane("DELTA_REVIEW", "AI Governance Reviewer", 14,
                 "Run pinned baseline eval alongside the new set; explain the delta.",
                 "Eval dataset refreshed without an explained score change.")
    elif abs(score_delta) >= 0.03 and not candidate.get("score_jump_explained"):
        set_lane("DELTA_REVIEW", "AI Governance Reviewer", 14,
                 "Explain the score movement with a pinned comparison run.",
                 "Unexplained evaluation score movement.")
    if candidate.get("prompt_changed") and not candidate.get("behaviour_eval_unchanged"):
        set_lane("DELTA_REVIEW", "AI Governance Reviewer", 30,
                 "Behaviour eval diff against the approved prompt.",
                 "Prompt changed without unchanged-behaviour evidence.")

    # Cumulative drift: many small changes can become a material change.
    prior = [r for r in (history or []) if isinstance(r, dict)]
    recent_small = [r for r in prior if r.get("lane") in ("LOG_ONLY", "DELTA_REVIEW")]
    cumulative = _num(candidate.get("cumulative_small_changes"))
    small_count = int(cumulative) if cumulative is not None else len(recent_small)
    if lane == "LOG_ONLY" and small_count >= 10:
        set_lane("DELTA_REVIEW", "AI Governance Reviewer", 14,
                 "Review the cumulative delta against the original baseline, not the last change.",
                 f"{small_count} small changes since baseline; cumulative drift review due.")
    elif lane == "DELTA_REVIEW" and small_count >= 25:
        set_lane("RE_APPROVAL", "Business Risk Owner + AI Governance", 90,
                 "Re-baseline with full evidence; the envelope has drifted.",
                 f"{small_count} small changes since baseline; re-baseline required.")

    # Expired baseline approval cannot quietly carry new changes.
    approved_at = _parse_time(baseline.get("approved_at"))
    baseline_expiry = _num(baseline.get("approval_expiry_days"))
    change_at = _parse_time(candidate.get("timestamp")) or datetime.now(timezone.utc)
    if approved_at and baseline_expiry is not None and change_at > approved_at + timedelta(days=baseline_expiry):
        set_lane("RE_APPROVAL", "Business Risk Owner + AI Governance", 90,
                 "Renew baseline approval with fresh evidence.",
                 "Baseline approval has expired.")

    authorities = sorted({f["authority"] for f in findings if f["lane"] == lane}) or [authority]
    expiry_date = None
    if expiry_days is not None:
        expiry_date = (change_at + timedelta(days=expiry_days)).date().isoformat()
    return {
        "change_id": str(candidate.get("change_id") or "UNKNOWN"),
        "lane": lane,
        "authority": authority,
        "authorities": authorities,
        "expiry_days": expiry_days,
        "expiry_date": expiry_date,
        "retest_rule": retest_rule,
        "reasons": reasons or ["Matches approved baseline envelope."],
        "findings": findings,
        "human_ping": lane != "LOG_ONLY",
        "reviewer_minutes_estimate": REVIEWER_MINUTES[lane],
        "cumulative_small_changes": small_count,
    }


if __name__ == "__main__":
    root = Path(__file__).parent
    baseline = json.loads((root / "baseline_manifest.json").read_text(encoding="utf-8"))
    candidate = json.loads((root / "candidate_change.json").read_text(encoding="utf-8"))
    print(json.dumps(evaluate(baseline, candidate, {}), indent=2))
