# Unified Backlog

## Current execution state | 2026-12-10
- Full state audit integrated by PR #49 at `e6bbf2c8d52827d3212a3b9d4c3a111fdaff2d84` (base `9dd082d`, PR #48): `docs/Status-Audit-2026-12-10.md` records inventory, deterministic validations (source validator 7/7, registry/security verify, security scan 559/0, full local suite 323/323 PASS on clean `main`), per-WO status and the ordered master TODO (P0 owner decisions → P1 maintenance → INFRA-003 operational → INFRA-004/005 live → orders 8–40). README "Estado" section corrected in the same PR (superseded CD-03 text); `docs/backlog.json` remains all-`NOT_STARTED` **by validator design** (anti-activation gate in `scripts/validate_sources.py`), not a status store.
- Since CP-RECONCILE-003 (PR #36, 2026-12-05): NLE-WF-WO-001 quota evaluator offline (PR #37, `76a02e0`) plus reanchors (PRs #38/#39) and corrections CD-01/CD-02 (PRs #40/#41); NLE-INFRA-WO-004 offline slices PRs #42–#48 (candidate-validate, agent-preview, synthetic agent-reconcile, import-rehearsal, import-contract, setup-rehearsal, setup-batch-preview), the IPF fixture UTF-8 decoding fix (PR #53) and reanchor (PR #54). Earlier offline slices not recorded in the 2026-12-05 top section (all merged 2026-12-03/05, before PR #36): NLE-INFRA-WO-003 OPS-01 Phase A (PR #27), CAP-01 bundle/diagnostics/launcher (PRs #29/#32/#33), recovery metrics (PR #30); PR #34 provisioner was already recorded below. All remain offline/synthetic: no live Zeus reconciliation, synthetic task, worker, queue, quota-in-runtime, backup or restore proof.
- Issues #12 and #13 remain OPEN with operational criteria NOT_RUN (the authorized CAP-01 attempt of 2026-12-04 ended `ABORTED/NOT_PASS`); issues #14/#15/#16 remain open with no live slice started; orders 8–40 not started. CP-RECONCILE-004 (this delta) reanchors the shared Context Lock to `6807da6` (via common reanchors PRs #51/#53/#54) and awaits its own exact-SHA gates, independent audit and post-squash `verify-checkpoint`. No VPS, activation, deploy or spend (US$0).

## Current execution state | 2026-12-05
- NLE-INFRA-WO-004-AGENT-PROVISIONER-01 was integrated by PR #34 at `92685939c6babfad0d87f4ace30a01840b9fa9b7` (audited head `4a7fd22749c1058897b24e471b0b81148af8a686`). Exact-head Actions run `47523830919`, SonarCloud, Socket Security and independent review passed. It compiles 105 paused offline candidates only when adapter and model are explicitly selected; it does not install or activate agents.
- PR #35 reanchored the shared Context Lock and was protected-squash integrated at `d9c72c58dae8802878e29123b222c37c13aec74d` (tree `80a8065ff62ecd6f0e7fc7c78bcedcba824641bb`). CP-RECONCILE-003 records the PR #34 offline candidate evidence in the canonical checkpoint.
- Issues #12 and #13 remain OPEN. Issue #12's four operational criteria remain NOT_RUN; the candidate compiler does not prove Paperclip runtime, adapter compatibility, backup or restore readiness.
- NLE-BOOTSTRAP-001 is APPROVED and squash-merged; PR #1 and PR #2 are closed/merged.
- NLE-INFRA-WO-001 APPROVED and squash-merged at 28a40b0f6ddf3b4dee5f2663ec96639a74cc49fd; checkpoint promoted.
- NLE-SR-WO-001/CD-01 APPROVED and squash-merged in PR #5 at 126de4d059915abf55eb03fa51e53c0bc8ab0cd9; checkpoint promoted. Registry is offline/dry-run only; 53/53 tests, CI, SonarCloud, Socket and ECC passed.
- NLE-INFRA-WO-002/CD-01 APPROVED and squash-merged in PR #7 at `6d6f87c60144386c1242673322d147338a4dab61`; checkpoint promoted via PR #8 at `6eacae4c8b6f4d3a5c43c84074b2061e6dca49db`. Offline security contracts only; 98/98 tests, 45/45 security controls, CI Linux/Windows, SonarCloud, Socket and ECC passed. No runtime, network, credentials or spend.
- NLE-WF-WO-001/INT-PF-01/CD-06.2 was integrated through PR #19: candidate `6c00c181e20b129416e6ca0b133525297ef8ca23`, squash/read-back `17f7c69d3c964d1148ecb0f65edde99530cf1667`; exact Actions, SonarCloud, both Socket checks and ECC Security Evidence passed, and the final Context Lock correction was independently approved.
- NLE-WF-WO-001/INT-PF-01/CD-06.3 was integrated through PR #21: exact candidate `84e9aefa93e5c2eb8eab9215bb77e05d716489a9`, squash/read-back `6a966e8a47a5d4f811f7b3cd90d51c3c680f0512`, tree `18be891674cafe22fa147a9f40023c8c77998f28`. Actions run `47003701141` passed (`docs-validation`: 219 tests; `security-windows`: 96 tests); SonarCloud and both Socket checks passed; ECC Security Evidence enforce passed; independent HIGH_ASSURANCE review approved the exact head. Post-squash `verify-integrated` passed with `STRUCTURAL_ONLY` and `external_approval_verified=false`.
- NLE-WF-WO-001/INT-PF-01/CP-01 foi promovido pela PR #20: head aprovado `b8fef88529281fb5bcd5961f275bca25a615a037`, squash/read-back `d41f4b039351437acd6583a3b117e0914815dd4b`, árvore `4873478cb9d49e5450adb6683257319f1bb94b5b`, pai/base `6a966e8a47a5d4f811f7b3cd90d51c3c680f0512`. Actions run `47011886896`, SonarCloud, Socket, ECC enforce e auditoria independente passaram no SHA exato; `verify-checkpoint` retornou `CHECKPOINT_PROMOTED` (`STRUCTURAL_ONLY`). Estado registrado em 2026-12-02; a conclusão final segue nos itens abaixo.
- NLE-WF-WO-001/FINAL-DOD-RECONCILE-001 foi auditado no head `993c2b3a24c995683101f1d7c222a6d80935f238` (base `5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b`, árvore `24a715709bb5d3bd9742e9cd07c676a71a359ba3`): Actions `47048269972` Linux/Windows, SonarCloud, Socket Alerts/Project, ECC enforce e auditoria independente passaram. Squash/read-back em `cc028636248d918aeb6b28294136276c7a678dd2`, árvore idêntica, pai/base `5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b`.
- NLE-WF-WO-001/CP-RECONCILE-001 concluído: PR #24 integrou o checkpoint final em f43f7c6f39cd341a891daa0e423b3c0a5b2678c4; verify-checkpoint pós-squash passou como STRUCTURAL_ONLY. A issue #18 foi fechada após a matriz AC01–AC14/1–9 e auditoria; a referência da matriz foi corrigida no comentário #7372720550. NLE-INFRA-WO-003/PREP-01 foi preparado offline e integrado pela PR #25: candidato febf7ca4d90a130efe8ebf69248d0736a8f5e7b8, squash/read-back 2953681b5d56a869f2703e45707d526b5ede0809, árvore ffbca13cbee8c19a23ff0796a3d48e3cc7c3629c.
- Local-first deliverables: portable compose, pinned official image digest with linux/amd64 and linux/arm64 manifests, localhost-only access on `127.0.0.1:3100`, protected local secrets outside Git, embedded PostgreSQL persistence, healthcheck, PowerShell start/stop/status/backup/restore scripts, VPS-oriented external PostgreSQL preparation and operational docs.
- No VPS SSH/deploy, agent import/hiring, skill activation, workflow activation, heartbeat, external effect, API key or spend is authorized by NLE-INFRA-WO-001/CD-03. Docker Desktop 4.100.1 and the Paperclip container are running healthy locally; persistence, restart, backup and isolated restore were validated. The owner claim is verified (`bootstrapStatus=ready`) and Codex subscription auth is **PASS** via the official Paperclip-managed connection (`tool_connections` active, `credential_source=paperclip_vault`, active grant; live usage check succeeded), so **AC16 is MET**. One paused default agent (`Zeus`) exists from the claim and has no task execution. CD-03 is **APPROVED**; auth-gate CI run `45892550947` and independent read-only audit passed. No agent may run without separate authorization.
- O DoD de NLE-WF-WO-001 (AC01–AC14) e os nove critérios da issue #18 estão ligados a evidência exata no Work Order; issue #18 CLOSED. PREP-01 passou Actions run 47065828883, SonarCloud, Socket Alerts/Project, ECC enforce e auditoria independente no HEAD febf7ca4d90a130efe8ebf69248d0736a8f5e7b8. Issue #12 permanece OPEN e seus quatro critérios operacionais continuam NOT_RUN; PREP-01 não comprova capacidade, backup ou recuperação.

NLE-WF-WO-001 is complete: CP-RECONCILE-001 was integrated at f43f7c6f39cd341a891daa0e423b3c0a5b2678c4 after exact-head gates and post-squash checkpoint verification. NLE-INFRA-WO-003/PREP-01 is complete as offline synthetic preparation via PR #25 (main read-back 2953681b5d56a869f2703e45707d526b5ede0809). Issue #12 stays open with all four operational criteria NOT_RUN. Operational execution requires a separate Work Order and explicit owner authorization; this backlog row does not authorize runtime. Sequence below preserves all 40 prior IDs (5 families x 8). INFRA/CC short forms in original docs correspond to NLE-INFRA/NLE-CC. Each row is an umbrella if too large: executor proposes small slices with stable child ID, acceptance and evidence; no parallel activation before gates. No duplicate auth/queue/FinOps/evaluation: first implementation owner establishes contract, later WOs extend or qualify existing components. Preflight may reveal prerequisite not met (e.g., GOV/SEC/FIN pilot skills, Web3 skill qualification before ENG production, embedding resources before ingestion); stop and propose dependency-only reordering for audit, never silently skip gate. SR-WO-003..007 precedem o piloto WF-WO-002; qualificar somente os agentes necessários em cada WO de skills, e todos no SR-WO-008. WF-WO-001 resolve C12 com contrato dispatch-only e testes sem conceder acesso. Web3 permanece local/simulado. No real production operations authorized by a backlog row. Audit dependencies before compiling each WO.

| Ordem | ID | Escopo | Risco |
|---:|---|---|---|
| 1 | NLE-INFRA-WO-001 | Inventário e compatibilidade read-only | LOW |
| 2 | NLE-SR-WO-001 | Registry schema, locks, quarentena e validador | ELEVATED |
| 3 | NLE-INFRA-WO-002 | Rede privada, identidade, secrets e isolamento | HIGH_ASSURANCE |
| 4 | NLE-WF-WO-001 | Contrato de eventos, autorização e ledger | HIGH_ASSURANCE |
| 5 | NLE-INFRA-WO-003 | Paperclip e PostgreSQL privado, backups iniciais | HIGH_ASSURANCE |
| 6 | NLE-INFRA-WO-004 | Codex oficial, worker Windows, cancelamento | HIGH_ASSURANCE |
| 7 | NLE-INFRA-WO-005 | Fila/quotas/FinOps, 9Router opcional | HIGH_ASSURANCE |
| 8 | NLE-SR-WO-002 | 12 core packages, harness e tool gateway | HIGH_ASSURANCE |
| 9 | NLE-INT-WO-001 | Foundation schemas, ACL, adapters e fixtures | HIGH_ASSURANCE |
| 10 | NLE-INFRA-WO-006 | Recursos do Intelligence Hub e Registry | ELEVATED |
| 11 | NLE-INT-WO-002 | Ingestão, proveniência, retenção e embeddings | HIGH_ASSURANCE |
| 12 | NLE-INT-WO-003 | RAG híbrido e Context Pack | HIGH_ASSURANCE |
| 13 | NLE-INT-WO-004 | Grafo temporal e ACL de caminhos | HIGH_ASSURANCE |
| 14 | NLE-INT-WO-005 | Memória, feedback, evolução de skills | HIGH_ASSURANCE |
| 15 | NLE-INT-WO-006 | Evaluation/FinOps e benchmarks | ELEVATED |
| 16 | NLE-CC-WO-001 | Preflight SDK, plugin vs sidecar, design system | ELEVATED |
| 17 | NLE-SR-WO-003 | Skills engenharia/governança piloto | ELEVATED |
| 18 | NLE-SR-WO-004 | Skills comerciais/marketing piloto | ELEVATED |
| 19 | NLE-SR-WO-005 | Skills digitais e checkout mock | ELEVATED |
| 20 | NLE-SR-WO-006 | Demais competências corporativas, pesquisa e segurança | ELEVATED |
| 21 | NLE-SR-WO-007 | Skills Web3 e finanças em laboratório | HIGH_ASSURANCE |
| 22 | NLE-WF-WO-002 | Dispatcher Paperclip, GOV/SEC/FIN piloto | HIGH_ASSURANCE |
| 23 | NLE-CC-WO-002 | Shell, dashboard, ZEUS, integração nativa | ELEVATED |
| 24 | NLE-WF-WO-003 | Software Factory e GitHub teste | ELEVATED |
| 25 | NLE-WF-WO-004 | Pesquisa, B2B, CRM e orgânico mock | ELEVATED |
| 26 | NLE-CC-WO-003 | CRM/vendas/clientes e Software Factory | ELEVATED |
| 27 | NLE-WF-WO-005 | E-books, checkout, entrega e conciliação | HIGH_ASSURANCE |
| 28 | NLE-WF-WO-006 | Paid media read-only e dry-run | HIGH_ASSURANCE |
| 29 | NLE-CC-WO-004 | Marketing, ads, social, e-books | ELEVATED |
| 30 | NLE-WF-WO-007 | Finanças corporativas e paper trading | HIGH_ASSURANCE |
| 31 | NLE-CC-WO-005 | Finanças/FinOps/trading simulado | HIGH_ASSURANCE |
| 32 | NLE-INT-WO-007 | Integração bindings completos 105/92/62 | HIGH_ASSURANCE |
| 33 | NLE-CC-WO-006 | Intelligence Center, skills e benchmarks | HIGH_ASSURANCE |
| 34 | NLE-INFRA-WO-007 | Monitoramento, restore, recuperação | HIGH_ASSURANCE |
| 35 | NLE-CC-WO-007 | Infra, security, approvals e mobile | HIGH_ASSURANCE |
| 36 | NLE-SR-WO-008 | Qualificação dos 105 agentes e rollback | HIGH_ASSURANCE |
| 37 | NLE-WF-WO-008 | Operações e qualificação ponta a ponta | HIGH_ASSURANCE |
| 38 | NLE-INT-WO-008 | Red team, recovery e qualificação INT | HIGH_ASSURANCE |
| 39 | NLE-INFRA-WO-008 | Qualificação infraestrutura e rollout controlado | HIGH_ASSURANCE |
| 40 | NLE-CC-WO-008 | Qualificação integrada UI e release gate | HIGH_ASSURANCE |

Final release: only after all domain gates and v1.0 DoD; production private authorization separate. IMPORTANT/FUTURE items in Scope; no automatic expansion.
