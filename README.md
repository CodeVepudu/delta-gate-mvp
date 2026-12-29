# Compliance as CI: Delta Gate (MVP)

Approval is discrete; engineering change is continuous.

Compliance that re-approves every file change is spoon-feeding. Compliance
that checks nothing between approvals is theatre. The craft is in the delta.

This simulation sorts each AI system change into one of four lanes using
rules humans approved in advance. The gate never grants approval. It routes
work to a named human authority, with an expiry and a retest rule.

| Lane | Meaning | Human ping |
| --- | --- | --- |
| `LOG_ONLY` | Inside the approved envelope. Record hash, owner, eval. | No, weekly digest |
| `DELTA_REVIEW` | Bounded change. Reviewer sees only the delta and evidence diff. | Yes, time-boxed |
| `RE_APPROVAL` | The envelope itself changed: use, data, tool, population, weaker control. | Yes, named authority |
| `HALT` | Harm signal, control failure or unknown provenance. Stop first. | Yes, restart needs a named human |

Materiality is checked against the baseline manifest, not only against
self-declared flags, so a tool added to `tool_permissions` cannot hide
behind an empty `autonomy_tools_added` list. Cumulative small changes
escalate: 10 log/delta changes trigger a drift review against the original
baseline, 25 force re-baselining.

## Run it

```bash
pip install -r requirements.txt
python test_scenarios.py
streamlit run app.py
```

## Project structure

```text
delta-gate-mvp/
├── app.py                    Streamlit demo, 11 synthetic scenarios
├── baseline_manifest.json    Approved envelope
├── candidate_change.json     Example change event
├── engine.py                 Materiality rules, four lanes
├── evidence_ledger.json      Hash-chained decision records
├── ledger.py                 Append, verify, toxic-workflow meter, digest
├── requirements.txt
├── test_scenarios.py         10 takeover scenarios plus regression tests
└── weekly_digest.md          Auditable silence report
```

## Honest limits

- Synthetic data and rules only. No real clients, models, tickets or telemetry.
- It cannot detect a silent vendor change nobody reports. It routes reported
  change events; discovery still needs vendor monitoring and contract teeth.
- Flags such as `threshold_loosened` are claims. Where the manifest allows
  it, the engine compares values directly, but a dishonest manifest defeats it.
- The ledger hash chain makes tampering detectable, not impossible. Anyone
  who can rewrite the whole file can rebuild the chain. Production use needs
  external anchoring and access control.
- On hosted Streamlit the ledger file is ephemeral and shared between
  visitors. Treat recorded decisions there as demo state, not evidence.
- Reviewer minutes are estimates for the toxic-workflow meter, not measured
  workload. The point is that every human ping must earn its ping.
- This is a learning demo, not legal advice and not an EU AI Act, ISO/IEC
  42001 or NIST AI RMF compliance product.

## License

Copyright (c) 2026 Shreedhar. See the `LICENSE` file for terms.
