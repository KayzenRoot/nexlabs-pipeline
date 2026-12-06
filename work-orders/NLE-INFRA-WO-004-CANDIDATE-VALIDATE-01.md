# NLE-INFRA-WO-004-CANDIDATE-VALIDATE-01

Base: 4daa2c872696ddbcb254a1c8b9bf72975c6e1714. Parent: NLE-INFRA-WO-004-AGENT-PROVISIONER-01, AC04.

Expose offline validation of a saved candidate using existing registry file rules and explicit adapter/model choices. Preserve compilation and the stable candidate format. Compare canonical JSON so numeric substitutes for booleans do not validate.

Scope: registry CLI, candidate validator, user instructions, synthetic registry tests and this order. Paperclip, providers, credentials and runtime state are outside this increment.

Acceptance: compiler behavior remains compatible, a saved candidate validates with matching explicit choices, and mismatched choices or scalar types fail. Source validation, scanner, CI and independent review apply. No checkpoint delta.
