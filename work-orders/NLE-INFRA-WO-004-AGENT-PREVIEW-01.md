# NLE-INFRA-WO-004-AGENT-PREVIEW-01

Base f97089714e7f4864e9795edfa8170117073c135d. Parent NLE-INFRA-WO-004-AGENT-PROVISIONER-01.

Add an offline review command for all 105 paused agents. Read hierarchy from the canonical provision plan, preserve reporting order, keep Zeus reconcile-only, require explicit adapter/model IDs, and bind the preview to the matching candidate by SHA-256. Existing candidate output is unchanged.

Scope: Registry CLI, provision module, focused tests, README and this Work Order. Test preparation only. No runtime admission, deployment, spend or checkpoint delta.

Acceptance: CLI succeeds with explicit synthetic choices and rejects missing choices. Preview matches candidate hash and canonical hierarchy. Registry tests, source validation, CI and independent review cover the exact candidate.
