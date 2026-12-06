# NLE-INFRA-WO-005-QUOTA-GATE-01 / CD-02

Base: 97d3563eb723da2d7eb1be0e9f93a0b21d7b2aa0. Parent: offline quota evaluator, issue #13.

Reject ambiguous JSON objects with duplicate field names at any depth. Keep the existing QUOTA_INPUT_INVALID result and preserve valid input, explicit selection and non-authorizing policy output. Scope: quota loader, synthetic tests, this order and the shared lock anchor for applicable workflow CI. Preserve all lock fingerprint maps and the historical checkpoint. Runtime, external calls and issue closure are excluded.

Acceptance: synthetic duplicates at both levels are rejected, the quota suite and workflow verification pass, and source validation, scanner, exact-head CI and independent review are recorded.
