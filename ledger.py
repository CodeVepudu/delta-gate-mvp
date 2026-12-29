# Copyright (c) 2026 Shreedhar
# Licensed under the MIT License. See LICENSE file for details.

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from engine import evaluate


def make_hash(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:12]


def append_decision(ledger_path: Path, baseline: dict, candidate: dict, telemetry: dict) -> dict:
    decision = evaluate(baseline, candidate, telemetry)
    record = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "record_hash": make_hash({"baseline": baseline, "candidate": candidate, "decision": decision}),
        "owner": candidate.get("owner", "unknown"),
        "commit_hash": candidate.get("commit_hash", "none"),
        "eval_summary": candidate.get("eval_summary", ""),
        "human_ping": decision["lane"] != "LOG_ONLY",
        **decision,
    }

    existing = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else []
    existing.append(record)
    ledger_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return record


def build_weekly_digest(ledger_path: Path) -> str:
    records = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else []
    log_only = [r for r in records if r["lane"] == "LOG_ONLY"]
    pings = sum(1 for r in records if r["human_ping"])

    lines = [
        "# Weekly Digest (Auditable Silence)",
        f"Total decisions: {len(records)} | Human pings: {pings} | LOG_ONLY count: {len(log_only)}",
        "",
    ]
    for r in log_only:
        lines.append(f"- {r['change_id']} ({r['commit_hash']}) by {r['owner']} [hash {r['record_hash']}]: {r['eval_summary']}")
    return "\n".join(lines)


if __name__ == "__main__":
    root = Path(__file__).parent
    baseline = json.loads((root / "baseline_manifest.json").read_text(encoding="utf-8"))
    candidate = json.loads((root / "candidate_change.json").read_text(encoding="utf-8"))
    telemetry = {"subgroup_gap_breached": False, "override_spike": False, "subgroup_gap_widened_within_limit": False}

    entry = append_decision(root / "evidence_ledger.json", baseline, candidate, telemetry)
    digest_path = root / "weekly_digest.md"
    digest_path.write_text(build_weekly_digest(root / "evidence_ledger.json"), encoding="utf-8")

    print("Recorded:", entry["change_id"], entry["lane"], entry["record_hash"])
    print("Wrote:", digest_path.name)