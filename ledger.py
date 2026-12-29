# Copyright (c) 2026 Shreedhar
# Licensed under the MIT License. See LICENSE file for details.
"""Append-only, hash-chained evidence ledger.

A hash chain makes tampering detectable, not impossible. Anyone who can
rewrite the whole file can rebuild the chain, so production use needs the
ledger anchored somewhere the writer cannot rewrite. This demo says so.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from engine import evaluate

GENESIS = "0" * 64


def canonical_hash(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# Backwards-compatible name; now returns the full hash, not a 12-char prefix.
def make_hash(payload: dict) -> str:
    return canonical_hash(payload)


def load_ledger(ledger_path: Path) -> list[dict]:
    if not ledger_path.exists():
        return []
    data = json.loads(ledger_path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise ValueError("ledger must be a JSON list of records")
    return data


def verify_ledger(records: list[dict]) -> tuple[bool, str]:
    """Check prev-hash linkage and record hashes. Legacy records without a
    chain are reported, not silently trusted."""
    prev = GENESIS
    for index, record in enumerate(records):
        if "prev_hash" not in record or "record_hash" not in record:
            return False, f"record {index} ({record.get('change_id', '?')}) has no hash chain"
        if record["prev_hash"] != prev:
            return False, f"record {index} prev_hash does not match the previous record"
        body = {k: v for k, v in record.items() if k != "record_hash"}
        if canonical_hash(body) != record["record_hash"]:
            return False, f"record {index} ({record.get('change_id', '?')}) hash mismatch"
        prev = record["record_hash"]
    return True, f"{len(records)} record(s), chain intact"


def append_decision(ledger_path: Path, baseline: dict, candidate: dict, telemetry: dict | None = None) -> dict:
    telemetry = telemetry or {}
    existing = load_ledger(ledger_path)
    ok, message = verify_ledger(existing)
    if existing and not ok:
        raise ValueError(f"refusing to append to a broken ledger: {message}")
    change_id = str(candidate.get("change_id") or "UNKNOWN")
    commit = str(candidate.get("commit_hash") or "none")
    if any(r.get("change_id") == change_id and r.get("commit_hash") == commit for r in existing):
        raise ValueError(f"duplicate decision for {change_id} at {commit}; ledger is append-only")

    decision = evaluate(baseline, candidate, telemetry, history=existing)
    record = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "prev_hash": existing[-1]["record_hash"] if existing else GENESIS,
        "owner": candidate.get("owner", "unknown"),
        "commit_hash": commit,
        "eval_summary": candidate.get("eval_summary", ""),
        "baseline_hash": canonical_hash(baseline),
        "candidate_hash": canonical_hash(candidate),
        "telemetry": telemetry,
        **decision,
    }
    record["record_hash"] = canonical_hash(record)
    existing.append(record)

    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(ledger_path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(existing, handle, indent=2)
            handle.write("\n")
        os.replace(tmp_name, ledger_path)  # atomic on the same filesystem
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return record


def toxic_workflow_meter(records: list[dict]) -> dict:
    """How much human attention the gate spent, and whether each ping earned it."""
    lanes = Counter(str(r.get("lane", "UNKNOWN")) for r in records)
    pings = sum(1 for r in records if r.get("human_ping"))
    minutes = sum(int(r.get("reviewer_minutes_estimate") or 0) for r in records)
    total = len(records)
    return {
        "total_decisions": total,
        "lanes": dict(lanes),
        "human_pings": pings,
        "ping_rate": round(pings / total, 3) if total else 0.0,
        "reviewer_minutes_estimate": minutes,
        "log_only": lanes.get("LOG_ONLY", 0),
    }


def build_weekly_digest(ledger_path: Path) -> str:
    records = load_ledger(ledger_path)
    meter = toxic_workflow_meter(records)
    ok, message = verify_ledger(records)
    lines = [
        "# Weekly Digest (Auditable Silence)",
        f"Total decisions: {meter['total_decisions']} | Human pings: {meter['human_pings']} "
        f"({meter['ping_rate']:.0%}) | LOG_ONLY: {meter['log_only']} | "
        f"Reviewer minutes (est.): {meter['reviewer_minutes_estimate']}",
        f"Ledger integrity: {'OK' if ok else 'BROKEN'} - {message}",
        "",
        "## Log-only changes (silence, made auditable)",
    ]
    log_only = [r for r in records if r.get("lane") == "LOG_ONLY"]
    lines += [
        f"- {r.get('change_id')} ({r.get('commit_hash')}) by {r.get('owner')} "
        f"[hash {str(r.get('record_hash', ''))[:12]}]: {r.get('eval_summary', '')}"
        for r in log_only
    ] or ["- none"]
    lines += ["", "## Human pings (each must earn its ping)"]
    pings = [r for r in records if r.get("human_ping")]
    lines += [
        f"- {r.get('change_id')} {r.get('lane')} -> {r.get('authority')}: "
        f"{'; '.join(r.get('reasons', []))}"
        for r in pings
    ] or ["- none"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    root = Path(__file__).parent
    baseline = json.loads((root / "baseline_manifest.json").read_text(encoding="utf-8"))
    candidate = json.loads((root / "candidate_change.json").read_text(encoding="utf-8"))
    entry = append_decision(root / "evidence_ledger.json", baseline, candidate, {})
    (root / "weekly_digest.md").write_text(
        build_weekly_digest(root / "evidence_ledger.json"), encoding="utf-8"
    )
    print("Recorded:", entry["change_id"], entry["lane"], entry["record_hash"][:12])
