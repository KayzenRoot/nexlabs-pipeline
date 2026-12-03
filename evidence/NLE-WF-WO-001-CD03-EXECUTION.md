# NLE-WF-WO-001/CD-03 — Reconciliation and Evidence

Data: 2026-11-28
Repositório: `KayzenRoot/nexlabs-pipeline`
PR: #10 (draft, branch `work/nle-wf-wo-001`)
Base: `04724af867659e278210489c8ba91fc6344e3fb1`
HEAD CD-02 auditado: `1e6191729d8c6ddad1f3779999972d8e7a10853e`
Status: **CANDIDATE_PENDING_CD03_INDEPENDENT_AUDIT**

## 1. Preflight e reconciliação

- Working tree inicial limpo.
- HEAD local = `origin/work/nle-wf-wo-001` = `1e61917`; nenhum commit CD-03 local não publicado.
- `origin/main` permanece na base `04724af`.
- PR #10 permanece OPEN/DRAFT.
- Auditoria CD-03: `CORRECTION REQUIRED`, findings F01-R1–F07.
- 364 fontes preservadas; WF-ADR-001..005 permanecem PROPOSED.

## 2. Correções F01–F07

### F01-R1 — resource scope

- `WorkflowCommands._require_run_scope` compara tenant, project, task e workflow persistidos contra `CommandScope` e aplica o piso de risco.
- `Ledger.run_scoped` e as primitivas sensíveis recebem o escopo dentro da transação.
- Recovery filtra por tenant/project/task/workflow; não opera em todo o tenant.
- Testes negativos cross-project, cross-task e cross-workflow no mesmo tenant; nenhum registro é alterado.

### F01-R2 — gates canônicos e aprovação

- `WorkflowCommands` valida workflow canônico: existência, versão `0.1.0`, activation DISABLED, gate, risk, segregação reviewer/accountable/executor e C12.
- Ações de autorização incluem operação e estado (`workflow.run.transition.<from>.<to>`, lease/outbox/DLQ/flags/reconcile por estado).
- `HUMAN_APPROVAL_REQUIRED` exige HIGH_ASSURANCE e aprovação independente verificada.
- `authorizer` substituível foi removido; o boundary usa `authorize_workflow`.
- Aprovação só é persistida quando efetivamente verificada; aprovação fornecida em risco inferior é negada com rollback.
- Transições para EFFECT_READY/EFFECT_IN_PROGRESS são negadas no boundary porque todos os workflows estão DISABLED.

### F02/F04-R3 — mutações e invariantes

- Outbox exige revisão, escopo, stale/revoked/deadline, estado permitido e lease/fencing quando executor.
- Flags exigem revisão, incrementam revision e gravam `audit_events`.
- DLQ exige revisão, escopo e grava auditoria.
- Claim exige revisão; lease expirada não pode ser reclamada diretamente e exige recovery.
- `UNKNOWN_EFFECT` mantém reconciliação obrigatória e ausência de retry cego.

### F03/F04-R4 — ownership e concorrência

- `Ledger._transaction` usa RLock por instância e ownership de thread; thread estranha não entra em transação alheia.
- Leituras públicas são serializadas pelo mesmo lock.
- Migrações 3/4/5 são transacionais; v3 detecta tabela nova/parcial/rename; v4/v5 são resumíveis; v5 adiciona Run Contract completo e `audit_events`; v6 adiciona `actor_id` em audit_events e `actor_id/action` em transitions de forma resumível.
- Migração falha fechada sem registrar versão incompleta quando approvals falta e approvals_v3 é incompleta.
- Testes: mesma instância/threads, conexões independentes, processos independentes, nonce multiprocesso, crash dentro de transação, rollback após nonce, falha de registro de aprovação, revisão concorrente, reopen, `integrity_check` e `foreign_key_check`.
- `_consume_outcome` classifica `COMMITTED`, `REPLAY_REJECTED`, `CONFLICT` e `STORAGE_ERROR`; erro SQLite não é convertido em replay.

### F05 — Run Contract completo

- `RunContract` e schema `run-v1.json` incluem: workflow/version, run, correlation, event, tenant, project, task, idempotency_key, source_lock, agent_id, skill_lock(id/version/hash), model_id, quota, data_classification, risk, inputs_ref, output_ref, evidence_ref, deadline, approval_ref, status, gate, activation.
- DDL/migração v5 preenchem os campos; valores não qualificados permanecem `null` ou `0`, sem inventar modelo/skill/evidência.
- `status` é sincronizado com o estado; `deadline`, revisão, attempts, lease e flags continuam persistidos.
- `compiler.compile_run` emite `nexlabs.workflow-plan.v1` distinto do schema persistido, preservando step, agent, task, scope, autonomy_ceiling, eligible_packages e efeito DENY.
- Documentos event/run/plan são validados contra seus JSON Schemas por validador fail-closed próprio, sem dependência externa.

### F06 — Context Lock e C12

- `verify_context_lock` exige conjuntos exatos de 24 paths canônicos e 21 de implementação (não apenas contagens), SHA-256 e Git blob; valida base/árvore/ancestralidade/origin main, source lock 364 e drift de fontes/implementação.
- CLI `verify`, `compile`, `c12` e `dry-run` validam source/context lock antes de consumir fontes.
- 62 workflows preservados: 36 INTERNAL_ONLY, 12 POLICY_GATED_EXTERNAL, 14 HUMAN_APPROVAL_REQUIRED, todos DISABLED.
- C12 restrito a GOV-03/QNT-01/02/03/05; dispatcher NLE-ATHENA-PMO; zero grants/memória/skills/client; allowlist e varredura recursiva.

## 3. Testes

| Verificação | Resultado |
|---|---|
| Suíte local | **195/195 OK** |
| Baseline CD-02 | 156/156 OK |
| Novos testes CD-03 | 39 |
| `workflow verify` | PASS local |
| Source Pack | 7/7; 364 fontes |
| Registry | 105/92/1110; 0 writes |
| Security verify | PASS |
| Scanner | 497 arquivos, 0 achados |
| CLI compile/c12/dry-run | PASS local, com integrity gate |

## 4. CI e segurança

- Correction Delta 02: code head `53c2ca017be7b9b279954e9d5ac1c05e29a2e5ef` run **46151975227** e docs head `24fde2c3afdf5f07aba2ab1b2e437e65cd14117d` run **46152110904** — ambos SUCCESS (Linux 187 testes + Windows); Sonar 0; Socket/ECC PASS.
- Correction Delta 03, cadeia de code heads: `d2a2c90` (run **46157620690** — gate de lock + `FileNotFoundError` de `SemLock._rebuild` no Linux ao reconstruir `Barrier(1)` do worker de crash, corrigido com ready handshake sem barrier no cenário F); `2805912` (run **46158146428** — apenas gate de lock); `111d030` (docs intermediário, run **46158545728** — SUCCESS completo, 195 testes Linux, scanner 497/0); `a39d845` (run **46159239471** — apenas gate de lock, correções de causa raiz Sonar S5778/S3776/S1192).
- Correction Delta 03, HEAD documental final `1f25d01be8b5c2a20032507acf57b0c14ce583c8`: run **46159442073** — SUCCESS, dois jobs e todos os steps (lido por SHA no GitHub); Sonar 0 issues; Socket/ECC PASS.
- Correction Delta 04, code head `531a9208c70c73546bcb8f927a14fca2ef70ec57`: run **46162751744** — apenas os quatro gate-tests do Context Lock (esperado pre-docs; lock ainda vinculado ao HEAD anterior); demais testes Linux/Windows passam.
- Correction Delta 04, HEAD documental final `da5dd95e802340a11c71b5a30f82e085b5daeec7`: run **46163052490** — SUCCESS, dois jobs e todos os steps (195 testes Linux; Source Pack 364; scanner 497/0), lido por SHA no GitHub; Sonar 0 issues; Socket/ECC PASS.
- Correction Delta 05, code head `252689c5f9123e64544b790f3e65c4339b2e44a2`: run **46263944209** — apenas os quatro gate-tests do Context Lock (esperado pre-docs); demais testes Linux/Windows passam.
- Correction Delta 05, HEAD documental final `0c5284706afa4620d73ffdc6e8bcc2282855f846`: run **46264209874** — SUCCESS, dois jobs e todos os steps (199 testes Linux; Source Pack 364; scanner 497/0), lido por SHA no GitHub; Sonar 0 issues; Socket/ECC PASS.
- Correction Delta 06, code head `b3963777b390a69a66936625e6196474dafaf7aa`: run **46267049467** — apenas os quatro gate-tests do Context Lock (esperado pre-docs); demais testes Linux/Windows passam (201 testes).
- Correction Delta 06, HEAD documental final `3b7827ec6b107708bec72c0b899d9e41a32ce908`: run **46267359547** — SUCCESS, dois jobs e todos os steps (201 testes Linux; Source Pack 364; scanner 497/0), lido por SHA no GitHub; Sonar 0 issues; Socket/ECC PASS.
- Correction Delta 07, code head `743e5ad745242d1b089a1c6822e0a561cb768edb`: run **46303100100** — apenas os quatro gate-tests do Context Lock (esperado pre-docs); demais testes Linux/Windows passam (202 testes).
- INT-PF-01/CD-01, cadeia de code heads: `3b74e8d` / run **46409361137** (asserções multiplataforma dos testes de ciclo de vida corrigidas), `befdfc0` / run **46410026284** (22 paths no lock documental), `4d554a3` / run **46410638462** (Sonar 4 issues: literal duplicado e 3 path-traversal em argumentos CLI), `f840235` / run **46412172115** — apenas os quatro gate-tests do Context Lock (esperado pre-docs), Sonar **0 issues**.
- INT-PF-01/CD-02, code head `a81fe7097b660c7d762262ee7a20d1181ff57d33`: run **46430707556** — apenas os quatro gate-tests do Context Lock (esperado pre-docs); todos os novos testes de ciclo de vida e as 206 regressões prévias passam em Linux e Windows.
- O CI do HEAD documental final (commit que contém este lock) é verificado por read-back no SHA exato no GitHub e registrado no corpo da PR e no relatório externo; não é embutido no lock.
- SonarCloud: 0 issues abertas e Quality Gate passed na leitura final por SHA; correções de causa raiz sem supressão.
- Nenhum ruleset, proteção da main ou gate foi alterado.

## 5. Acceptance Criteria

| AC | Status local |
|---|---|
| AC01 Context Lock/base/364/fingerprints | PASS local; lock CD-03 pendente do commit |
| AC02 Event Contract | PASS |
| AC03 Run Contract/ledger/migrações (v3 semântica integral, legado canônico explícito) | PASS |
| AC04 estados (inclui VERIFIED→QUARANTINED) | PASS |
| AC05 autorização/escopo (primitiva fail-closed) | PASS |
| AC06 aprovação/nonce | PASS offline |
| AC07 atomicidade | PASS |
| AC08 concorrência/leases (multiprocesso sincronizado, resultados determinísticos) | PASS |
| AC09 recovery/retry | PASS |
| AC10 outbox/DLQ (append terminal + invalidação) | PASS |
| AC11 C12 | PASS |
| AC12 retry/limites/deadline | PASS |
| AC13 CLI | PASS local; integrity gate no commit final |
| AC14 CI/auditoria | CI do HEAD final por read-back; novo HEAD CD-01 aguarda auditoria independente |

## 6. Limitações

- SQLite é armazenamento local/offline, não isolamento produtivo.
- HMAC é test-only; identidade humana e custódia de chave são gates de produção.
- Cobertura não medida; sem alegação de cobertura.
- Migrações/crash são testados com bancos sintéticos.
- Auditoria independente CD-03 ainda não executada neste HEAD.

## 7. Checkpoint Delta

Somente propor após auditoria independente APPROVED no HEAD exato. Sem merge, promoção, NLE-WF-WO-002 ou NLE-INFRA-WO-003 nesta execução.

## 8. Correções da auditoria CD-03 no HEAD 798d441

- **HIGH-01:** payload de `workflow.run.create` agora inclui agent_id, skill_lock id/version/hash, model_id, quota, output_ref e evidence_ref; aprovação não pode ser reutilizada com RunOptions diferentes.
- **HIGH-02:** `WorkflowCommands` rejeita accountable executor; QNT-05 é marcado em C12 com `ACCOUNTABLE_EXECUTES`, `runtime_authorized=false` e `execution_allowed=false`, sem alterar as 364 fontes.
- **HIGH-03:** validador de schema aplica `minItems`, date-time com hora/fuso e rejeita keywords não suportadas; testes de nodes vazio e data-only.
- **MEDIUM-01:** `audit_events` registra `actor_id` em claim/flags/DLQ; comandos passam o principal autorizado.
- **MEDIUM-02:** `counts` e `integrity` usam o lock da instância.
- **MEDIUM-03:** `sqlite3.IntegrityError` é classificado como `CONFLICT`, não storage.
- **LOW-01:** CLI captura `SecurityError` e retorna `WORKFLOW_REJECTED`.
- **LOW-03:** skill_lock exige id/version/hash juntos; `quota` exposto no boundary.

## 9. Segunda correção da auditoria CD-03 (HEAD fa1a3b5)

- **HIGH-01:** schema v6 adiciona `audit_events.actor_id` e `transitions.actor_id/action` de forma transacional/resumível; upgrade de uma base v5 sem `actor_id` é testado.
- **MEDIUM-01:** `RunOptions.agent_id` não pode ser reviewer, accountable ou dispatcher; testes negativos para os três papéis.
- **MEDIUM-02:** transições e recovery gravam actor_id e ação autorizada; teste da transição `RECEIVED→VALIDATED`.
- CI passa a executar `python -m workflow c12` como step dedicado.

## 10. Correction Delta 02

- **F01-R1 append scope:** `_append_event` recebe scope completo, valida `run_scoped` na mesma transação e grava actor/action em auditoria; testes cross-project/task/workflow.
- **F02/F04 DLQ/quarentena:** `dead_letter` transiciona atomicamente para QUARANTINED, grava transição, DLQ e auditoria; outbox e retomada são negados; teste de rollback/duplicata.
- **F02/F04 outbox audit:** enqueue grava actor/action na mesma transação; duplicata reverte auditoria.
- **F03/F04 migration v3:** exige conjunto completo de colunas, índices e FK; parcial com quatro campos + run_id falha fechada e não registra versão.
- **F05 schema validator:** tipos e formatos desconhecidos são rejeitados; minItems/pattern/date-time recursivos mantidos.
- **AC08 multiprocesso:** criação concorrente do mesmo run/idempotency, eventos distintos, nonce, lease/fencing e recovery; exitcodes, integridade e FK verificados.

## 11. Correção da oitava auditoria

- **HIGH-01:** `WorkflowCommands.append_event` exige `run_id`; não há mais append público sem escopo/auditoria. Append com run usa `run_scoped` e grava `now` do comando.
- **HIGH-02:** QUARANTINED é transição permitida a partir dos estados não terminais relevantes (QUEUED/RUNNING/REVIEW/APPROVED/WAITING_APPROVAL/CORRECTION_REQUIRED/EFFECT_READY/EFFECT_IN_PROGRESS/UNKNOWN_EFFECT/RETRY_WAIT/STALE/BLOCKED), mantendo outbox e retomada bloqueados.
- **MEDIUM-01:** auditoria de append usa o timestamp da operação (`now`), não `event.received_at`.
- **LOW-01:** branch legado da migração v3 executa `_validate_approvals_v3` ao final.
- **AC08:** testes multiprocesso adicionais para mesmo run/idempotency, eventos distintos, lease/fencing e recovery; exitcodes/integridade/FK.

## 12. Correção da nona auditoria

- **HIGH-01:** `transition` e `reconcile` negam `QUARANTINED`; apenas `dead_letter` efetiva DLQ/quarentena/auditoria. `_transition` também nega o alvo para defesa em profundidade. Teste negativo com grant de transição.
- **LOW-01:** branch legado da migração v3 passa por `_validate_approvals_v3` após a cópia e criação de índices.

## 13. Correction Delta 03 (F07–F13 da décima auditoria)

Auditoria independente HIGH_ASSURANCE no HEAD `24fde2c3afdf5f07aba2ab1b2e437e65cd14117d` (code head `53c2ca0`) emitiu CORRECTION REQUIRED com F07–F13. Correções no mesmo WO/PR, code head `28059123ef4e7d9f4bacd37cabe28aa209018ced`:

- **F07 LOW — Lock/Evidence coerentes:** este Evidence Bundle e o Context Lock registram o code head e o HEAD documental separadamente, o CI real por run/SHA (incluindo os runs 46152110904/46151975227 do Delta 02 e o run 46158146428 do code head Delta 03, com falha esperada apenas no gate de lock) e removem a referência contraditória a auditoria aprovada; `independent_audit` registra o veredito CORRECTION REQUIRED da décima auditoria e o status pendente de reauditoria.
- **F08 HIGH — append em terminal/quarentena:** `commands.append_event` verifica o estado no boundary; `Ledger._append_event` revalida `state not in TERMINAL` (definição centralizada em `contracts.TERMINAL`) dentro da mesma transação; inserção de evento e auditoria permanecem atômicas. Testes: COMPLETED/CANCELLED/QUARANTINED negados, RECEIVED/RUNNING/VERIFIED permitidos, run inexistente e escopo cruzado negados, nenhum evento/auditoria parcial após falha.
- **F09 HIGH — invalidação da outbox na quarentena:** `Ledger._dead_letter` cancela atomicamente todas as mensagens `PENDING` do run (`status=CANCELLED`), grava audit `workflow.outbox.cancel` com actor/timestamp na mesma transação e inclui `outbox_cancelled` na auditoria do DLQ; `enqueue_outbox` já nega runs em `OUTBOX_BLOCKED_STATES` (inclui QUARANTINED); não há caminho de claim/dispatch nesta entrega (a elegibilidade futura é a status CANCELLED + revalidação de estado na fila). Testes: duas pendências canceladas, DLQ/transição/auditoria persistidas, enqueue negado, DLQ duplicado negado, rollback por falha injetada na auditoria não deixa runs/DLQ/transição/outbox/audit parciais.
- **F10 HIGH — migração v3 valida constraints reais:** `_validate_approvals_v3` agora valida, por PRAGMA e sqlite_master, as 23 colunas em ordem com tipo/NOT NULL/default/PK exatos, AUTOINCREMENT na PK, UNIQUE composto `(approval_id, run_id, tenant_id)`, `idx_approvals_run` não-unique com `(run_id, tenant_id)`, `idx_approvals_null_run` unique parcial em `approval_id` com predicado `run_id IS NULL`, FK única `(run_id, tenant_id) → runs(run_id, tenant_id)` na ordem e com ações NO ACTION, e `PRAGMA foreign_key_check`. Fixtures adversariais: índice com nome correto e definição errada (unique/colunas trocadas), índice parcial não-unique e sem predicado, ausência do UNIQUE composto, FK para tabela errada/uma coluna/ordem invertida, tipo e NOT NULL incorretos, PK sem AUTOINCREMENT — todos falham sem registrar versão (rollback integral); schema válido migra. Branch legado preservada.
- **F11 MEDIUM — concorrência sincronizada:** os cinco workers multiprocesso sinalizam READY pela fila e liberam via `multiprocessing.Barrier` compartilhada (timeout 30s); o controlador exige READY de todos antes da contenção, faz join com timeout, encerra órfãos, exige exitcode 0 e coleta resultados estruturados. Cenários: mesmo run/idempotência (um vencedor), eventos distintos (nenhuma perda), nonce (um COMMITTED), lease/fencing (um owner, epoch 1, claim pós-lease negado), recovery (uma transição). Crash/rollback usa READY handshake e encerra dentro da transação; banco recuperável com integrity/FK. Sem `sleep()` como sincronização.
- **F12 MEDIUM — VERIFIED → QUARANTINED:** `TRANSITIONS["VERIFIED"] = {COMPLETED, QUARANTINED}`; QUARANTINED permanece terminal; transição válida apenas via `dead_letter` (DLQ+transição+auditoria+invalidação atômicas); `transition`/`reconcile` genéricos continuam negando QUARANTINED no boundary e em `_transition`. Testes: VERIFIED→QUARANTINED via DLQ PASS; via transition/reconcile genéricos DENY; QUARANTINED→qualquer estado DENY; rollback do DLQ ausente coberto por F09.
- **F13 MEDIUM — scope fail-closed na primitiva:** `_append_event` exige scope completo (3-tupla project/task/workflow) sempre que `run_id` está presente, valida identificadores via `run_scoped` e remove o fallback por run_id+tenant; o caminho sem run permanece para eventos sem execução, conforme contrato interno. Testes diretos na primitiva: escopo correto PASS; ausente/malformado/cruzado (tenant, project, task, workflow) e run inexistente DENY, sem linhas parciais.

Suíte local: 195/195 OK (156 CD-02 + 39 CD-03) no code head. Segurança: root causes Sonar corrigidos sem supressão — S5778 (invocações únicas por bloco assertRaises/precomputadas), S3776 (`_validate_approvals_v3` dividido em validadores de colunas/UNIQUE/índices/FK), S1192 (constante `APPROVALS_V3_FK_ACTION`). Auditoria independente HIGH_ASSURANCE do HEAD final permanece PENDING.

## 14. Correction Delta 04 (F07/F10/F11 da décima primeira auditoria)

A décima primeira auditoria independente HIGH_ASSURANCE no HEAD `1f25d01be8b5c2a20032507acf57b0c14ce583c8` (code head `a39d845`) emitiu CORRECTION REQUIRED com F07/F10/F11 e **aprovou** F08, F09, F12 e F13 (preservados sem alteração). Correções no mesmo WO/PR, code head `531a9208c70c73546bcb8f927a14fca2ef70ec57`:

- **F07 LOW — documentação reconciliada:** o CI do HEAD documental final do Delta 03 `1f25d01` está registrado explicitamente como run **46159442073** (SUCCESS, dois jobs completos, lido por SHA no GitHub); Context Lock sem blockers de push/read-back já realizados — o único blocker restante é a auditoria independente; `next_action` restrito à auditoria; título da PR alinhado a CD-03.
- **F10 HIGH — DDL v3 validado semanticamente:** `_validate_approvals_v3_columns` compara o SQL normalizado completo do `sqlite_master` com o DDL canônico (`APPROVALS_V3_TABLE` renomeado), fixando a política de conflito default ABORT (sem `ON CONFLICT REPLACE/IGNORE`) e collations BINARY; `PRAGMA table_xinfo` confirma ausência de colunas ocultas/geradas fora das 23; os checks PRAGMA (colunas/UNIQUE/índices/FK) permanecem como defesa em profundidade. Fixtures adversariais novas: `UNIQUE ... ON CONFLICT REPLACE`, `ON CONFLICT IGNORE` e `approval_id TEXT COLLATE NOCASE NOT NULL` — todas falham fechado sem registrar versão (rollback integral); schema válido migra.
- **F11 MEDIUM — resultados determinísticos do recovery multiprocesso:** `test_process_recovery_has_single_transition` exige exatamente um `RETRY:1` e três `RETRY:0`, rejeita qualquer `ERROR`, `DENIED`, `STORAGE_ERROR` ou resultado inesperado, mantém exitcodes 0 e valida `integrity()` e `PRAGMA foreign_key_check` vazios.

Suíte local no code head Delta 04: 195/195 OK. Auditoria independente HIGH_ASSURANCE do novo HEAD final permanece PENDING.

## 15. Correction Delta 05 (F10-R1 + provas F10 da décima segunda auditoria)

A décima segunda auditoria independente HIGH_ASSURANCE no HEAD `da5dd95e802340a11c71b5a30f82e085b5daeec7` (code head `531a920`) emitiu CORRECTION REQUIRED com F10 residual (HIGH + evidência) e **aprovou** F07, F08, F09, F11, F12 e F13 (preservados sem alteração). Correções no mesmo WO/PR, code head `252689c5f9123e64544b790f3e65c4339b2e44a2`:

- **F10-R1 HIGH — reconhecimento fail-closed do schema legado:** `_migrate_v3` agora exige o **schema legado canônico exato** antes de qualquer operação destrutiva — `_canonical_legacy_approvals_ddl()` deriva o DDL canônico do `MIGRATION_1` verbatim (igualdade normalizada com o `sqlite_master`), `APPROVALS_LEGACY_COLUMN_SPECS` confere as 11 colunas em ordem com tipo/NOT NULL/posições da PK composta e `PRAGMA table_xinfo` nega colunas ocultas/geradas; `approvals_v3` residual ao lado de `approvals` é tratado como **schema misto rejeitado** (`approvals mixed schema`); v3 com coluna comum adicional, v3+coluna gerada e schemas mistos/parciais/novos são rejeitados **antes** de DROP/COPY/substituição; a projeção LEGACY só roda sobre o schema legado canônico comprovado; o caminho de retomada do v3 válido é preservado (pré-validação `_validate_approvals_v3_columns` antes do drop de artefatos) e a retomada do rename (`approvals_v3` pré-existente) valida colunas/xinfo antes do rename. Atomicidade/rollback integral mantidos (migração transacional; falha não registra versão).
- **F10 provas adversariais populadas:** nova fixture `_make_populated_v3` (row de aprovação com actor/project/task/workflow/risk HIGH_ASSURANCE/policy_epoch 7/nonce/evidências originais) e `_migration_snapshot` (tabelas, DDL, linhas, índices, foreign_key_check, integrity, versão). Cenários rejeitados com mensagem específica e snapshot **antes/depois idênticos**: `ON CONFLICT REPLACE`, `ON CONFLICT IGNORE`, `COLLATE NOCASE`, `COLLATE RTRIM`, coluna **gerada** adicional (`GENERATED ALWAYS AS ... VIRTUAL`), coluna comum adicional em v3, schema parcialmente migrado (11 legados + actor/project) populado. `assertRaisesRegex` específico — nenhum `assertRaises(Exception)` genérico como prova; os dois testes de v3 parcial também foram endurecidos para a mensagem exata.
- **Provas de preservação:** `test_canonical_legacy_migration_preserves_source_values` (conversão legítima preserva approval_id/run/tenant/approver/action/payload/policy/nonce/expires/result/created_at e aplica a projeção LEGACY canônica por linha); `test_v3_resume_preserves_populated_rows` (retomada v3 mantém linhas/DDL/integrity/FK e não deixa `approvals_v3`); `test_canonical_v3_rejects_duplicate_approval` (duplicata `(approval_id, run_id, tenant_id)` no schema canônico gera `IntegrityError` sem substituir nem ignorar silenciosamente o registro — actor intruso não entra).
- **Fixture mista do test antigo alinhada:** `make_v2_ledger(partial_v3=True)` + legado agora é rejeitado como schema misto com dados e DDL preservados (comportamento antigo de limpeza silenciosa era o próprio defeito auditado).
- Suíte local no code head Delta 05: **199/199 OK** (195 + 4 testes novos). Auditoria independente HIGH_ASSURANCE do novo HEAD final permanece PENDING.

## 16. Correction Delta 06 (F10-R2 da décima terceira auditoria)

A décima terceira auditoria independente HIGH_ASSURANCE no HEAD `0c5284706afa4620d73ffdc6e8bcc2282855f846` (code head `252689c`) emitiu CORRECTION REQUIRED com **F10-R2 (HIGH — ambiguous dual-table recovery)** e confirmou F10/F10-R1 e F07/F08/F09/F11/F12/F13 (preservados sem alteração). Correção no mesmo WO/PR, code head `b3963777b390a69a66936625e6196474dafaf7aa`:

- **F10-R2 — classificação explícita e mutuamente exclusiva:** novo `_classify_approvals_state(conn, tables)` decide antes de qualquer DROP/COPY/RENAME/substituição: (1) `approvals` legado canônico + `approvals_v3` ausente → **migrar** (projeção LEGACY transacional com troca controlada dentro do caminho legítimo); (2) `approvals` v3 canônico + `approvals_v3` ausente → **validar e retomar**; (3) `approvals` ausente + `approvals_v3` v3 canônico → **validar e recuperar** (rename + índices + validação); (4) ambas presentes → **rejeitar** (`approvals mixed schema`), mesmo com a segunda vazia; (5) ambas ausentes → **rejeitar** (`approvals table unavailable`); (6) schema desconhecido em qualquer posição → **rejeitar** (`approvals schema unknown` / `partial approvals_v3 cannot be recovered` / hidden inválido). Os dois `DROP TABLE IF EXISTS approvals_v3` foram eliminados — a classificação garante ausência; nenhuma autoridade é inferida, nada é mesclado e nenhuma tabela é descartada, mesmo vazia. Todos os dados coexistindo são preservados para recuperação formal. As validações canônicas de DDL, colunas, collations, UNIQUE, conflict policy, FK, índices e colunas geradas/ocultas permanecem (`_validate_approvals_v3*`, `_validate_canonical_legacy_approvals` simplificado com a guarda mista movida para a classificação).
- **Fixtures adversariais persistentes de dupla tabela** (`test_migration_v3_dual_table_states_are_mutually_exclusive`, com `approvals` v3 populado e `approvals_v3` com row distinta `approval-secondary`/`actor-secondary`/`nonce-secondary` ou row **conflitante** `approval-original`/`actor-intruder`, segunda vazia, segunda parcial, legado+v3 populados e ambas ausentes): exceção específica exigida (`assertRaisesRegex`), versão permanece 2, **snapshot completo antes/depois idêntico** — estendido para incluir presença, DDL, linhas e índices de `approvals_v3` — com rows de ambas as tabelas preservadas integralmente, DDL/constraints/índices idênticos, integrity ok e foreign_key_check vazio, sem alteração parcial persistida.
- **Recuperação legítima provada** (`test_v3_recovery_from_approvals_v3_only_preserves_rows`): `approvals` ausente + `approvals_v3` canônico populado → rename + índices + validação; row única preservada campo a campo, `approvals_v3` não permanece, version 6, integrity/FK ok.
- Caminhos legítimos 6 (legado sem segunda) e 7 (v3 canônico sem segunda) continuam cobertos por `test_canonical_legacy_migration_preserves_source_values` e `test_v3_resume_preserves_populated_rows`.
- `git diff --check` limpo (terminações LF normalizadas nos dois arquivos tocados); baseline 199/199 antes da mudança; suíte local no code head Delta 06: **201/201 OK** (199 + 2 testes novos). Auditoria independente HIGH_ASSURANCE do novo HEAD final permanece PENDING.

## 17. Correction Delta 07 (F10-R2 residual — semântica de identificadores)

A décima quarta auditoria independente HIGH_ASSURANCE no HEAD `3b7827ec6b107708bec72c0b899d9e41a32ce908` (code head `b396377`) emitiu CORRECTION REQUIRED com o **residual F10-R2 (HIGH — identifier semantics)** e confirmou F10/F10-R1 e F07/F08/F09/F11/F12/F13 (preservados sem alteração). Correção no mesmo WO/PR, code head `743e5ad745242d1b089a1c6822e0a561cb768edb`:

- **Resolução de identificadores equivalente ao SQLite:** novo `_sqlite_identifier(name)` faz fold apenas de ASCII A-Z (semântica de `sqlite3StrICmp`), e `_classify_approvals_state` resolve a presença de `approvals`/`approvals_v3` pelo nome dobrado — um `APPROVALS_V3` populado ao lado de `approvals` canônico agora é reconhecido como coexistência e rejeitado (`approvals mixed schema`) antes de qualquer mutação; os caminhos legítimos (legado → migrar, v3 → retomar, `approvals_v3` exclusivo → recuperar; ambas ausentes → rejeitar) permanecem inalterados.
- **Grafias não canônicas rejeitadas antes de qualquer mutação:** se a tabela presente dobra para `approvals`/`approvals_v3` mas o nome armazenado difere da grafia canônica (`APPROVALS`, `Approvals`, `APPROVALS_V3`, `Approvals_V3`, …), a classificação rejeita com `approvals identifier non-canonical` — sem renomear automaticamente, sem excluir, sem mesclar e sem avançar versão em estados ambíguos.
- **Fixtures adversariais populadas** (`test_migration_v3_identifier_casing_is_fail_closed`): `approvals`+`APPROVALS_V3`, `APPROVALS`+`approvals_v3`, `APPROVALS`+`APPROVALS_V3`, par misto (`Approvals`+`Approvals_V3`) — todas com registros em ambas as tabelas; `APPROVALS` isolada (forma legada populada) e `APPROVALS_V3` isolada (forma v3 populada) — todas rejeitadas com exceção específica, versão 2 e snapshot antes/depois idêntico. `_migration_snapshot` foi estendido para localizar as duas tabelas pela mesma semântica SQLite e capturar os **nomes reais armazenados**, DDL, linhas, índices, integrity e FK de cada uma (chaves novas `approvals_table`/`approvals_v3_table`).
- **`dual_v3_conflicting` aprimorada:** as duas tabelas agora contêm a **mesma chave composta** `(approval-original, legacy-run-1, tenant-1)` com actor/evidência divergentes (`actor-original`/`["evidence-original"]` vs `actor-intruder`/`["evidence-intruder"]`); após a rejeição, o snapshot idêntico prova que ambos os históricos permanecem íntegros.
- Matriz de estados da migração verificada exaustivamente antes de publicar: 6 cenários dual-table do Delta 06 + 6 cenários case-variantes + 3 caminhos legítimos (legado, retomada v3, recuperação `approvals_v3`-exclusivo) + duplicata negada — todos com comportamento declarado e testado.
- Suíte local no code head Delta 07: **202/202 OK** (baseline 201/201; +1 teste de matriz case-variante). `git diff --check` limpo. Auditoria independente HIGH_ASSURANCE do novo HEAD final permanece PENDING.

## 18. INT-PF-01/CD-01 — ciclo de vida do Context Lock (IPF01)

Diagnóstico aceito da auditoria INT-PF-01: `verify_context_lock()` exigia `origin/main == base_sha` mesmo após squash merge legítimo, rejeitando a main integrada com `CONTEXT_LOCK_MAIN_STALE`. Correção direcionada no mesmo WO/PR, code head `befdfc0e5e067abdacd3eae19431a988b6d180a4`:

- **Decisão arquitetural:** novo módulo `workflow/context_lock.py` com três estados mutuamente exclusivos e fail-closed: (A) `PRE_MERGE_CANDIDATE` — verificações estritas **inalteradas** em `workflow.verify`/`compile`/`c12`/`dry-run`, sem fallback; (B) `INTEGRATED` — via `python -m workflow verify-integrated --attestation <arquivo>`, exige atestação externa explícita ancorada no HEAD/tree aprovados, commit de squash com **árvore idêntica à aprovada**, **pai único igual à base autorizada**, HEAD e `origin/main` no merge, ambos os conjuntos históricos de fingerprints, 364 fontes e worktree limpo; (C) `CHECKPOINT_PROMOTED` — via `verify-checkpoint --lock <sucessor> --allowlist <paths> [--historical <lock-anterior>]`, com base própria, allowlist canônica explícita e fingerprints verificáveis; o lock histórico permanece intacto e verificável. Menor implementação segura: nenhum arquivo de migração/ledger/commands/autorização/contratos alterado.
- **Modelo de confiança da evidência externa:** o verificador offline valida apenas objetos Git locais, a estrutura da atestação (`nle-wf-integration-attestation.v1`) e a correspondência com o lock — **não autentica** proprietário, GitHub ou auditor; `evidence_ref` é ponteiro verificável fora do modo offline. Ausência/campo adulterado/schema desconhecido → rejeição determinística. Fixtures sintéticas em clones descartáveis, nenhuma evidência externa futura fabricada.
- **Sem autorreferência:** a atestação registra merge/tree/read-back, nunca o SHA do próprio commit que a contém; o lock usa `final_evidence_head=COMMIT_CONTAINING_THIS_LOCK`; sucessores referem-se ao lock anterior por caminho/blob resolvível — nunca ao próprio SHA futuro.
- **Fail-closed:** nenhuma flag `--ignore-stale/--skip-context-lock/--force-integrated`; nenhum estado autodeclarado em JSON contorna o modo candidato; nenhum merge com dois pais é aceito; drift de worktree (implementação, canônico, fontes) e de commits é rejeitado; estado desconhecido/campos ausentes/conjuntos incompletos falham.
- **Provas:** 3 novos testes Git reais (`ContextLockLifecycleTests`) em repositório descartável com remote bare local — cobrem IPF-P1 a IPF-P20, incluindo candidato válido/stale, squash válido/árvore errada/pai errado, HEAD aprovado ausente, atestação incompleta/schema inválido, drift de worktree (implementação/canônico/fontes), duas promoções documentais encadeadas, alteração fora da allowlist e verificação do lock histórico após integração/promoções. Mais 1 teste CLI para ausência de evidência. `git diff --check` limpo; LF normalizado nos arquivos tocados.
- Baseline: 202/202 antes da mudança. Code head: **206/206 OK** local (4 gate-tests de lock esperados antes do commit documental). Novo conjunto de implementação: **22 paths** (inclui `workflow/context_lock.py`), 24 canônicos e 364 fontes preservados.

**Atualização final CD-01 (code head `f840235`):** quatro findings Sonar corrigidos na raiz, sem supressão — `python:S1192` (`CONTEXT_LOCK_PATH` único) e `pythonsecurity:S8707` ×3 (`evidence_path` valida tipo, ausência de `..`, resolução, arquivo regular e não-symlink antes de qualquer leitura; `__main__` não constrói `Path()` diretamente de argumentos CLI). Sonar Cloud: 0 issues abertas. Suíte local final: 206/206 (4 gate-tests de lock esperados antes deste commit documental).

## 19. INT-PF-01/CD-02 — findings residuais da Rodada 17

Auditoria Rodada 17: **CORRECTION REQUIRED** com IPF-F01/F02/F03 (HIGH) e IPF-F04 (MEDIUM); correção direcionada no mesmo WO/PR, code head `a81fe7097b660c7d762262ee7a20d1181ff57d33`. Nenhum finding anterior reaberto.

- **IPF-F01 — delta Git completo:** `verify_checkpoint` agora obtém `git diff --no-renames --name-status <base> <candidate>` e exige que **todo** caminho adicionado/modificado/removido esteja na allowlist ou seja artefato de transição (`locks/NLE-WF-WO-001-context-lock.json`). PROMOTION_ELIGIBLE_PATHS limita promoção a `docs/Checkpoint.md`, `docs/Backlog.md` e `docs/Decisions-Ledger.md` — nunca CANONICAL_PATHS inteiro. Allowlist vinculada à transição (`work_order`, `base_sha`, `candidate_sha`, `paths`, `expected_fingerprints_sha256`, `expected_git_blob_fingerprints`), com verificação de blob/SHA-256 de todo arquivo alterado; representações ambíguas de caminho/status rejeitadas. Testes reais: promoção legítima, arquivo novo, código de segurança, configuração CI, documento canônico não elegível, allowlist inconsistente.
- **IPF-F02 — cadeia histórica e fronteira de confiança:** novo schema `nle-wf-historical-anchor.v1` liga o predecessor a um commit Git real e verificável (existência, ancestralidade, blob do lock no commit, SHA-256 + Git blob ID e equivalência documental), com base tree, relação pai/base e cadeia de promoções. No modo integrado, documentos canônicos fora do conjunto de implementação são conferidos contra os valores autorizados. Resultados carregam `trust=STRUCTURAL_ONLY` e `external_approval_verified=false`: evidência HTTPS/GitHub **não** é tratada como autenticação externa. Testes: lock legítimo/substituído/adulterado, base tree/predecessor/cadeia inválidos, evidência ausente, duas promoções legítimas, verificação histórica posterior, symlink rejeitado.
- **IPF-F03 — CLI funcional por estado:** `verify`, `compile`, `c12` e `dry-run` aceitam `--state candidate|integrated|checkpoint` com a evidência correspondente; modo candidato permanece o padrão estrito do CI de PR, sem fallback. `verify` continua executando smoke test do ledger; `compile` produz o catálogo, `c12` os cinco contratos e `dry-run` o DAG sem grants/efeitos. Nenhuma flag de bypass introduzida.
- **IPF-F04 — integridade do caminho de evidência:** `evidence_path()` verifica tipo, NUL, `..`, links/reparse points (incluindo junctions do Windows) e arquivo regular **antes** de `resolve()`, com erros de filesystem determinísticos; `resolve()` sozinho não é apresentado como prova.
- **Isolamento dos fixtures:** clones descartáveis via `git clone --no-hardlinks` + remote bare local, nunca `copytree` de worktree vinculado; HEAD/refs/remote do repositório principal verificados antes e depois.
- Baseline 206/206; code head **206/206** locais (4 gate-tests de lock esperados antes deste commit documental); `git diff --check` limpo; 364 fontes e 24+22 fingerprints preservados.

**Atualização final CD-02 (code head `d322e68`):** finding `python:S3776` em `verify_checkpoint` corrigido por decomposição em `_checkpoint_allowlist` e `_checkpoint_fingerprints`, sem alteração semântica; Sonar 0 issues. Suíte 206/206.

## 20. INT-PF-01/CD-03 — findings residuais Rodada 18

Auditoria Rodada 18: CORRECTION REQUIRED (IPF-F01-R1, IPF-F02-R1, IPF-F03-R1, IPF-F04 Windows). Correção no code head `61e7e1c85e41c7dbb05b0a144bb3f1b388f18640`:

- **F02-R1 — divergência Code HEAD / Final Evidence HEAD reproduzida:** no HEAD auditado, o blob do Evidence Bundle no code head `d322e689` é `8abddaf97f03d5b5a2e9f3ade934da5b7dc46e84` e o blob no HEAD documental final `c3b6c4e` é `b921c37babb9f189925bff9039ab1baca2aa22ee` — verificado por `git rev-parse <sha>:<path>`. O lock passa a declarar `implementation_fingerprint_refs`: código/testes ancorados no CODE_HEAD; Evidence/Work Order ancorados no FINAL_EVIDENCE_HEAD (revisão documental final), sem autorreferência. `resolve_implementation_ref()` escolhe a revisão correta em `verify`, `verify-integrated` e `verify_checkpoint`; cadeia, base tree, `main_readback` e consolidado histórico/vigente preservados.
- **F01-R1 — artefato de transição versionado:** o lock sucessor externo deve ser **byte-equal** ao blob versionado no HEAD da promoção (ou na âncora), com modo Git `100644 blob`, sem symlink/gitlink; allowlist sem paths/fingerprints extras ou ausentes; delta autorizado comparado ao conjunto efetivo de mudanças; duplicidades e tipos incompatíveis rejeitados.
- **F03-R1 — matriz CLI completa:** 4 comandos × 3 estados = 12 combinações positivas demonstradas (`verify`, `compile`, `c12`, `dry-run`), com smoke real do ledger, catálogo 62, cinco contratos C12 e DAG offline; metadados de confiança emitidos em stderr como `[TRUST] state=… trust=STRUCTURAL_ONLY external_approval_verified=false` — stdout JSON intacto; negativos para evidência ausente/adulterada.
- **F04 — paths Windows:** `evidence_path` com lstat antes de resolve, componentes intermediários e reparse points; testes para arquivo regular, symlink direto, symlink intermediário, junction NTFS real, caminho inexistente, diretório e caminho inválido (SKIP explícito com justificativa quando a plataforma não suporta a operação).

Baseline 206/206; code head **210/210** locais (4 gate-tests de lock esperados antes deste commit documental); `git diff --check` limpo; 364 fontes; 24 canônicos + 22 fingerprints de implementação com referências explícitas por revisão. F07–F13/F10-R1/R2 e melhorias CD-02 preservadas.

## 21. INT-PF-01/CD-04 — achado e correção da Rodada 19

Auditoria independente HIGH_ASSURANCE do HEAD `087ca99637038da2631c97b40a419cb706172484`: **CORRECTION REQUIRED**, achado HIGH. `verify_context_lock()` aceitava fingerprints obtidos de uma revisão antiga sem comparar com os blobs de implementação do HEAD e não vinculava referências SHA explícitas à cadeia do candidato. O próprio HEAD auditado não tinha deriva: code head `61e7e1c85e41c7dbb05b0a144bb3f1b388f18640` é ancestral e o delta contém apenas Evidence Bundle, Context Lock e Work Order.

Fix no code head `0b7d19d`: o gate candidato confere commits, ancestralidade base→code head→HEAD e todas as referências por caminho; exige fingerprints SHA-256 e Git blob iguais tanto na revisão referenciada quanto no HEAD atual. Os caminhos integrado e checkpoint vinculam `CODE_HEAD` ao head aprovado da implementação, preservam a equivalência da árvore squash e revalidam os blobs do HEAD corrente.

Verificação local executada: `test_candidate_lock_rejects_code_head_drift_and_unrelated_refs` **PASS** (1 teste; cobre alteração de código commitada e ref SHA não ancestral); `test_cli_matrix_all_commands_and_states` **PASS** (12 combinações, 4 comandos × 3 estados). O CI do novo HEAD documental final ainda precisa ser lido por SHA. O parecer também não encontrou evidência ECC para o SHA anterior; confirmar/publicar a evidência ECC aplicável ao novo SHA, depois pedir reauditoria independente. AC14 permanece pendente; sem merge, checkpoint, ativação ou efeitos externos.

## 22. INT-PF-01/CD-05 — ajuste dos estados de squash

O CI do HEAD `c8e87d472ddade29529ea4bce2f578d837c12919` executou 211 testes e falhou em dois casos de `test_checkpoint_delta_and_history`: a comparação de blob antecedia o gate de delta não autorizado, e um segundo checkpoint após squash foi rejeitado por ancestralidade `base → CODE_HEAD` que não existe nessa topologia.

Correção no code head `7f44131`: o candidato mantém a verificação estrita de ancestralidade e blob do HEAD; o estado integrado compara `CODE_HEAD` com o `approved_head` e mantém a equivalência da árvore squash; o checkpoint valida primeiro o delta/allowlist e depois compara fingerprints SHA-256 e Git blob no `HEAD` corrente.

Verificação local após a correção: `test_checkpoint_delta_and_history` **1/1 PASS**; suíte de 211 testes executada enquanto o Context Lock ainda estava desatualizado, com quatro falhas nos testes que consultam a CLI do worktree. A matriz de 12 estados/comandos e a regressão candidata passaram nessa execução. Depois do refresh do lock, reexecutar os testes de CLI afetados e depender do CI limpo do novo SHA para aceitação completa. ECC e auditoria independente do novo SHA também pendentes.

## 23. INT-PF-01/CD-06 — pré-validação da promoção de checkpoint

Code head: `b09bdcfe6092909edd78d3493ebcefb123cfa5c2`; base observada em `origin/main`: `45d2518c397a58d01cf12904ff971d47636612fb`.

### Contexto e escopo

Depois da integração do PR #10, confirmada em `45d2518c397a58d01cf12904ff971d47636612fb`, a promoção prevista no plano ficou bloqueada: o gate PR existente aplicava a comparação canônica de candidato à alteração autorizada de checkpoint, enquanto o verificador pós-squash requer `origin/main` no próprio HEAD. A issue #18 define esta correção como HIGH_ASSURANCE, somente offline e sem promoção ou runtime.

### Mudanças

- `workflow/__main__.py`: adiciona `--state pr`, exige os SHAs do evento `pull_request`, detecta delta em paths promovíveis, despacha a pré-validação de promoção ou mantém o fluxo candidato estrito para PRs comuns. O fluxo comum confere pais ordenados `[merge ref, origin/main, PR head]` e igualdade de árvore entre PR head e merge ref.
- `workflow/context_lock.py`: valida base atual, cadeia de pais, árvores, manifest/allowlist, âncora e Context Lock histórico, delta exato, blob/modo do artefato sucessor, fingerprints de implementação, Source Pack e worktree limpo. Saída permanece `STRUCTURAL_ONLY` com `external_approval_verified=false`.
- `.github/workflows/docs-validation.yml`: envia os SHAs imutáveis do evento e executa `verify`, `compile`, `c12` e `dry-run` em `--state pr` nos jobs Linux e Windows.
- `workflow/README.md` e regressões adversariais: documentam os estados e cobrem promoção válida, PR comum, base obsoleta, head/árvore/pais incorretos, allowlist, path fora de escopo, âncora e fingerprints.

### Resultados locais direcionados

- `python -m unittest discover -s tests -p test_workflow_adversarial.py -k pr_ -v`: **4 métodos PASS** no code head `b09bdcfe6092909edd78d3493ebcefb123cfa5c2`, incluindo nove subcasos negativos da promoção, PR comum válido, head/árvore inválidos e promoção válida.
- O run GitHub `46906812497` no HEAD anterior `41be21e8cbf2b0f4b3a8f88e86fa3d0a1b74cb04` falhou nos jobs Linux (215 testes, 17 falhas) e Windows (92 testes, 17 falhas). Os erros decorreram do fixture `IPF_BASE` fixado em `04724af867659e278210489c8ba91fc6344e3fb1`, diferente do `base_sha=45d2518c397a58d01cf12904ff971d47636612fb` do lock. O fixture foi alterado para obter a base diretamente do Context Lock; os quatro métodos passaram localmente depois desse ajuste.
- Sonar no HEAD anterior apontou S1940 (expressão booleana simplificável) e S1192 (literal de erro repetido); ambos foram corrigidos no code head `b09bdcfe6092909edd78d3493ebcefb123cfa5c2`. Os novos checks Linux/Windows, Sonar/Socket/ECC e auditoria independente HIGH_ASSURANCE permanecem pendentes no SHA final. Não há promoção de checkpoint nem autorização para iniciar `NLE-INFRA-WO-003` neste delta.

### Correction Delta CD06.1 — reauditoria do seletor PR | 2026-12-02

A auditoria independente do HEAD documental `ad7c8219a0bf3e3623e538b357be5a7869fddfd9` não emitiu veredito. Achado HIGH: o seletor tratava o manifesto `checkpoint_promotion` presente no lock como se tivesse sido introduzido pelo PR atual; depois de uma promoção integrada, isso rejeitaria PRs comuns, pois eles herdam o manifesto da base sem delta elegível. A mesma auditoria não confirmou os fingerprints do lock por hashes independentes. Sonar Quality Gate passou, mas registrou uma issue nova S1192 para o literal repetido `refs/remotes/origin/main` em `workflow/context_lock.py`.

No code head `bf2d276fad89ca29fdf30308fbe32807f20c3772`, a seleção compara presença e valor do manifesto do candidato com o lock histórico da base. Manifesto idêntico herdado segue no caminho comum estrito; campo novo/alterado sem path elegível é rejeitado, inclusive manifesto nulo. `CHECKPOINT_PROMOTION_KEY` centraliza o nome do campo e `ORIGIN_MAIN_REF` centraliza a ref Git. As duas regressões novas passaram (**1/1 cada**); o grupo completo `python -m unittest discover -s tests -p test_workflow_adversarial.py -k pr_ -v` passou **6/6 métodos**.

Leitura remota anterior: run `46910285248` para `ad7c821` passou nos jobs Linux `docs-validation` e Windows `security-windows`; ECC Security Evidence passou para o mesmo SHA. Sonar Quality Gate passou com uma issue nova. Essas evidências são anteriores ao code head corretivo e não fecham CD-06. Após o refresh do lock no commit `260d849a9bffa789776a99f3d73cb0c7ab6cb1f7`, passaram localmente `python -m workflow verify`, `compile`, `c12` e `dry-run`; validador de fontes 7/7, Registry 105 agentes/92 pacotes/1110 assignments, `security verify` e scanner (498 arquivos, 0 achados) também passaram. O grupo PR focado passou 6/6 métodos no code head `bf2d276`. A suíte completa Linux/Windows e os quatro comandos com `--state pr` ainda dependem do merge ref criado pelo GitHub; ler esses gates, Sonar, Socket e ECC no HEAD documental final e solicitar nova auditoria independente HIGH_ASSURANCE desse SHA. Sem merge, promoção de checkpoint, início de `NLE-INFRA-WO-003`, runtime, rede, VPS, segredos, agentes/workflows ativos ou despesa.

## Evidence Delta CD06.2 — revisão adversarial e correção | 2026-12-02

**Base:** `45d2518c397a58d01cf12904ff971d47636612fb`. **Code head:** `44e424acaba82c743e3477327e4985293bb1537a`. O HEAD anterior `602a943c7c9cf5a56537ae80aa2fd6b50e433677` teve Actions run `46917716735`, SonarCloud, Socket e ECC Security Evidence concluídos com sucesso. Depois disso, a revisão automática do GitHub registrou cinco findings nesse SHA: dois HIGH para mapas de fingerprint do sucessor e modo/tipo dos caminhos elegíveis; um MEDIUM sobre o marcador de confiança do fluxo PR comum; dois LOW sobre o estado final de Evidence Bundle e Context Lock. Referências: [fingerprint metadata](https://github.com/KayzenRoot/nexlabs-pipeline/pull/19#discussion_r4775784095), [path mode/type](https://github.com/KayzenRoot/nexlabs-pipeline/pull/19#discussion_r4775784193), [trust output](https://github.com/KayzenRoot/nexlabs-pipeline/pull/19#discussion_r4775784271), [Evidence Bundle](https://github.com/KayzenRoot/nexlabs-pipeline/pull/19#discussion_r4775784370), [Context Lock](https://github.com/KayzenRoot/nexlabs-pipeline/pull/19#discussion_r4775784470). Os checks verdes e a aprovação independente anteriormente registrada não eliminaram esses achados; a integração foi bloqueada e o PR voltou a draft.

Correções no code head `44e424acaba82c743e3477327e4985293bb1537a`: mapas de implementação SHA-256/Git blob/referências do lock sucessor vinculados ao lock histórico; metadados de blobs canônicos fora da allowlist preservados; caminhos elegíveis e lock de transição limitados a `100644 blob` em base, candidato/merge e read-back pós-squash; marcador `STRUCTURAL_ONLY` emitido para PRs comuns; README e regressões atualizados. A classificação externa permanece não autenticada (`external_approval_verified=false`).

### Verificação local direcionada

- `python -m unittest discover -s tests -p test_workflow_adversarial.py -k checkpoint_successor_fingerprint_metadata_is_bound -v`: **1/1 PASS**, alterações adversariais rejeitadas em PR e pós-squash.
- `python -m unittest discover -s tests -p test_workflow_adversarial.py -k checkpoint_promotion_rejects_canonical_mode_and_type_changes -v`: **1/1 PASS**, modo executável rejeitado e symlink recusado pelo parser de delta.
- `python -m unittest discover -s tests -p test_workflow_adversarial.py -k pr_state_keeps_ordinary_candidate_strict -v`: **1/1 PASS**, quatro comandos emitem o marcador de confiança.
- `python -m unittest discover -s tests -p test_workflow_adversarial.py -k pr_state_preflights_checkpoint_promotion_candidate -v`: **1/1 PASS**, promoção válida continua aceita estruturalmente.
- `python -m unittest discover -s tests -p test_workflow_adversarial.py -k checkpoint_delta_and_history -v`: **1/1 PASS**, caminho pós-squash e histórico preservados.
- `git diff --check`: **PASS** antes do commit de código.

As regressões acima foram executadas no worktree com os arquivos do code head `44e424a`; ainda não são CI remoto. CI Linux/Windows, SonarCloud, Socket, ECC, auditoria independente do SHA final e read-back das regras no momento da integração permanecem **PENDING**. O Context Lock final será regenerado após esta evidência. Issue #18 recebeu a correção de status no comentário `7358755823`. Nenhuma integração, promoção do checkpoint, ativação, VPS, segredo, deploy ou despesa foi realizada; custo adicional **US$0**.

## Evidence Delta CD-06.3 — regressões de estado PR | 2026-12-02

- **WORK_ORDER_ID:** `NLE-WF-WO-001/INT-PF-01/CD-06.3`
- **Base / tree:** `17f7c69d3c964d1148ecb0f65edde99530cf1667` / `dbaa994f93bf4a14d38a8a341d8d6c1f913ed529` (`main` observado).
- **Code head / tree:** `427b15a7721871cf0deefb21d753dd5cf00dc64c` / `37f516b536f13f2959e357711395fe38de815abe`.
- **Pais:** base `17f7c69d3c964d1148ecb0f65edde99530cf1667`.
- **Arquivos de código:** `tests/test_workflow_adversarial.py`, `tests/test_workflow_controls.py`.
- **HEAD de verificação local:** `73f25770bdb8c330cb85edf264175bbc2b664daa` (tree `5bab490441734a4e14b377cdef3b184bec5d756a`).

O run `46992534959` do candidato CP-01 `6b80e62f213ab2ee65f5796cd42c2f4567092db1` falhou: `docs-validation` registrou 25 falhas e `security-windows`, 4. O log mostrou que `_ipf_setup` partia do merge HEAD da promoção em vez da base do Context Lock, contaminando o baseline sintético; os testes de CLI também usavam o estado estrito durante um evento PR. SonarCloud, Socket Security Pull Request Alerts, Socket Project Report e ECC Security Evidence em modo enforce passaram naquele SHA. Esses resultados não qualificam a correção CD-06.3 nem substituem novos gates.

No code head `427b15a7721871cf0deefb21d753dd5cf00dc64c`, os fixtures agora partem de `IPF_BASE`, recalculam a base/árvore e metadados canônicos e aplicam os arquivos de implementação correntes. `CliTests` seleciona `--state pr` apenas quando os SHAs do head e do merge estão presentes; o padrão local continua estrito.

### Verificação local

- `python -m unittest discover -s tests -p test_workflow_adversarial.py -k pr_state -v`: **5 métodos PASS** após o ajuste do fixture, no conteúdo do code head `427b15a`.
- `python -m unittest discover -s tests -p test_workflow_controls.py -k CliTests -v`: **3 testes PASS** no HEAD local `73f2577` (86,337 s); o padrão local permaneceu estrito e as rejeições de evidência lifecycle passaram.
- `python -m workflow verify`: **PASS**, `WORKFLOW_OK workflows=62 c12=5 events=1 runs=1 nonces=0`.
- `python -m workflow compile`, `python -m workflow c12` e `python -m workflow dry-run`: **PASS**, exit status `0` cada; o dry-run manteve `execution_allowed=false`, `actual_effects=0` e limite de gasto `US$0`.
- A suíte completa não foi executada localmente; GitHub Actions deve confirmar os jobs Linux e Windows no HEAD final publicado.
- A comparação do diff do code head com a base contém somente os dois arquivos de teste acima.

### Gates remotos e estado

- **CI/ECC/Sonar/Socket CD-06.3:** PENDING no HEAD final desta correção.
- **Auditoria independente HIGH_ASSURANCE CD-06.3:** PENDING para o HEAD final; aprovação documental da PR #20 não é reutilizada.
- **PR #20 / CP-01:** permanece draft e sem merge. Seu read-back pós-squash e `verify-checkpoint` não foram executados.
- **Issue #18:** permanece aberta até a correção e o fluxo separado de checkpoint terem evidência suficiente.

Sem merge da correção ou do checkpoint, sem promoção, runtime, ativação, VPS, SSH, segredos, deploy ou despesa adicional (`US$0`).

### Correction Delta CD-06.3 — captura do HEAD de origem | 2026-12-02

Na PR #21, Actions run `46999621356` avaliou o HEAD exato `2f61f6f3662c8266c6d827cbbafcfcc76f83d176`. `docs-validation` concluiu com falha em `Run canonical tests`: **219 testes, 1 erro e 3 skips**. O erro em `ContextLockLifecycleTests.test_checkpoint_delta_and_history` era `NameError: IPF_MAIN_HEAD is not defined`; `Validate Source Pack` passou. `security-windows` também falhou: **96 testes, 2 erros em 715,683 s** — a mesma referência ausente e `_queue.Empty` após 60 s no handshake de `test_crash_inside_transaction_rolls_back_nonce`. O teste de nonce passou isolado localmente (**1/1, 0,547 s**), sem reproduzir esse timeout; nova execução Windows do candidato corrigido é necessária. SonarCloud reportou zero issues novas; os dois checks Socket passaram; ECC Security Evidence em modo enforce passou para esse SHA. Esses checks não eliminam as falhas obrigatórias de Actions.

A auditoria independente, vinculada a `2f61f6f`, retornou **CORRECTION REQUIRED**: achado HIGH para o símbolo ausente em `tests/test_workflow_adversarial.py` e achado MEDIUM para o `next_action` desatualizado no Context Lock. O reviewer verificou 46 fingerprints e os cinco caminhos do escopo; não executou testes nem consultou GitHub independentemente. Nenhuma aprovação desse HEAD foi emitida.

A correção está no code head `a825a65396b17eec091ca0ca0d470b004501ff77`, tree `6019c5bea4857735b9493e51e520ed3594fa200d`. O commit em `tests/test_workflow_adversarial.py` captura `git rev-parse HEAD` do checkout em `IPF_REPO_HEAD` antes da construção de clones, e a asserção final compara com esse valor. O teste direcionado `python -m unittest discover -s tests -p test_workflow_adversarial.py -k test_checkpoint_delta_and_history -v` passou **1/1** em **219,593 s**. `python -m unittest discover -s tests -p test_workflow_adversarial.py -k test_crash_inside_transaction_rolls_back_nonce -v` passou **1/1** localmente em **0,547 s**, sem reproduzir o timeout remoto. `git diff --check` passou antes do commit. O Context Lock final precisa registrar o SHA do novo code head e o novo HEAD documental; CI, ECC/Sonar/Socket e auditoria independente devem ser lidos novamente no HEAD final exato.

PR #20/CP-01 segue separada, draft e sem integração. O `verify-checkpoint` pós-squash permanece não executado. Não houve alteração de regras, bypass, ativação, runtime, VPS, deploy, segredo ou despesa (`US$0`).

### Read-back local após refresh do Context Lock

No HEAD `e61b37419d5b47dd76b7222c50bd76efb74611e6` (tree `e1028f6a8bd484d888aa72fb198e179e60cc5712`), após o refresh do lock, `python -m workflow verify`, `python -m workflow compile`, `python -m workflow c12`, `python -m workflow dry-run` e `git diff HEAD^ HEAD --check` terminaram com exit status **0**. O dry-run reportou `execution_allowed=false`, `actual_effects=0` e `new_spend_limit_usd=0`. Esta verificação local não substitui a CI Linux/Windows nem os gates remotos do HEAD final publicado.
