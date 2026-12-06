# NLE-INFRA-WO-005-QUOTA-GATE-01 / CD-01

Correct the offline quota evaluator from PR #37. The positive integer freshness limit is explicit and a valid value must not cause a conversion overflow. Preserve inclusive freshness at the exact boundary and reject evidence one microsecond older.

Base: `d2011fdde0b2e5c9cfe0c55d4c41f75b5945c69a`. Sources: the parent Work Order, Architecture, Requirements, Checkpoint, and the shared workflow lock. Reanchor the shared lock with this code correction as prescribed by WO-004 AC06; preserve all fingerprint maps and historical checkpoint bytes.

Scope: this file, the quota evaluator, its synthetic regressions, and the shared lock base/tree/capture/note. Issue #13 is the parent. This correction is offline, with explicit provider/model and all non-authorization flags preserved. No operational claims, runtime, provider access, spend or issue closure.

Acceptance: the quota suite passes, including the large limit and fractional boundary; workflow verification, source validation and scanner pass; CI and independent review cover the exact PR HEAD.
