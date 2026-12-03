# NLE-WF-WO-001/CD-01 — Event, authorization and ledger contracts

**Classification:** NECESSARY
**Risk:** HIGH_ASSURANCE
**Parent:** NLE-WF-WO-001 (event, authorization and ledger)
**Base:** `04724af867659e278210489c8ba91fc6344e3fb1`
**Mode:** OFFLINE_CONTRACT_ONLY — no runtime activation

## OBJECTIVE

Recover and publish the offline workflow-control slice: strict event envelopes, a durable append-only SQLite ledger, state machine, deny-by-default authorization using the approved security contracts, durable approval nonce/replay protection, lease fencing, crash recovery, outbox/DLQ and the C12 dispatch-only contract for the five affected workflows.

## SCOPE

- Standard-library-only Python package `workflow/`.
- Event envelope validation, canonical hash and idempotency.
- SQLite ledger with WAL, full synchronous writes, append-only event triggers, transactional run/event/outbox writes.
- State machine with explicit transitions and terminal states.
- Reuse of `security.authorization` for exact-scope workflow authorization and `security.approval` for HIGH_ASSURANCE approval.
- Durable nonce consumption; concurrency and lease fencing; recovery from expired leases and unknown effects.
- C12 validation for `NLE-WF-GOV-03`, `NLE-WF-QNT-01`, `NLE-WF-QNT-02`, `NLE-WF-QNT-03`, `NLE-WF-QNT-05`.
- Tests, CLI, Work Order, Context Lock and Evidence Bundle.

## OUT OF SCOPE

Paperclip API/DB writes, dispatcher execution, workflow/agent/routine activation, live network, WireGuard, VPS/SSH, secrets or credential resolution, model calls, production effect delivery, merge, checkpoint promotion and any spend.

## ACCEPTANCE CRITERIA

- **AC01:** Context Lock captures the real base tree `d0f135f2…`, 364 Source Pack files and zero canonical/implementation fingerprint divergence; approved implementation is preserved.
- **AC02:** Event envelope rejects unknown types, invalid IDs, non-UTC or reversed timestamps, non-SHA-256 payloads, unsafe payload references and unknown risk/classification.
- **AC03:** Event ledger is durable and append-only: unique event/idempotency keys, immutable events (UPDATE/DELETE fail), WAL and integrity check.
- **AC04:** State machine permits only declared transitions, rejects invalid/terminal transitions and records each transition with revision.
- **AC05:** Workflow authorization is deny-by-default, exact-scope and zero-spend/external-effect using the approved security contracts.
- **AC06:** HIGH_ASSURANCE approval is bound to the full request scope; durable nonce is single-use across process restart; replay and self-approval deny. Offline verification uses the security package's test-only HMAC adapter; real human identity and production key custody remain an explicit later production gate and are not claimed by this CD.
- **AC07:** Run creation is atomic with its event and transition; duplicate event/idempotency produces no second run or partial row.
- **AC08:** Concurrent writers yield exactly one winner for the same idempotency/run; distinct events all commit; lease ownership and fencing reject stale writers.
- **AC09:** Recovery converts expired RUNNING leases to RETRY_WAIT and EFFECT_IN_PROGRESS to UNKNOWN_EFFECT without blind retry; no automatic effect delivery.
- **AC10:** Outbox uniqueness, DLQ sanitized references and terminal/quarantine behavior are enforced; no external effect is implemented.
- **AC11:** C12 output contains exactly the five dispatch-only workflows; dispatcher is never executor, accountable or reviewer; no skill, memory or client grants; all remain DISABLED.
- **AC12:** Retry policy blocks 401/403, respects 429 Retry-After, caps attempts at 2 and never retries unknown effects; spend remains 0.
- **AC13:** `python -m workflow verify` validates source lock, catalog/C12 and a durable ledger smoke test deterministically.
- **AC14:** Full canonical suite/validators on Linux; security and workflow suites plus `workflow verify` on Windows; SonarCloud, Socket and ECC pass; independent HIGH_ASSURANCE audit APPROVED on the exact HEAD; no runtime activation or spend.

## TESTS

```text
python -m unittest discover -s tests -v
python scripts/validate_sources.py
python -m registry verify
python -m security verify
python -m workflow verify
python scripts/security/scan_repository.py
```

## STOP CONDITIONS

Any HIGH/CRITICAL finding, failed check, source drift, stale Context Lock, secret exposure, real network/VPS/runtime write, agent/workflow activation, additional spend or missing independent audit blocks merge and the next Work Order.

## DELIVERABLES

Workflow package, schemas/contracts, tests, CLI, Work Order, Context Lock, Evidence Bundle and draft PR. No merge, checkpoint promotion, VPS, secrets, agents, models or spend.

## HIGH_ASSURANCE Correction Delta CD-02 | 2026-11-27

A auditoria oficial no HEAD `82180fa4c9a29fc735ecb492c1e497bc75d0d53a` emitiu CORRECTION REQUIRED com F01–F06. Correções no mesmo Work Order/PR:

- **F01:** `WorkflowCommands` é a única fronteira pública de mutação; autorização security.authorization/approval, nonce, mutação e transição na mesma transação; Ledger expõe apenas leitura e primitivas privadas; payload assinado deriva dos parâmetros do comando e de `policy_epoch`; risco de evento não pode ser rebaixado; `APPROVED → VERIFIED → COMPLETED`.
- **F02:** tenant/project/task/workflow/risk no run; FKs compostas; referências de event/run/outbox/DLQ/approval validadas; append com run existente do mesmo tenant; revisão obrigatória; colisão de idempotência/payload rejeitada; outbox bloqueado em run terminal ou BLOCKED; SQL parametrizado; WAL obrigatório sem fallback silencioso; integrity/FK check; SQLite explicitamente local.
- **F03:** nonce exige expiração futura, retenção de 24h, replay/rollback/atomicidade; aprovação persistida com escopo completo, incluindo approver_role/evidence_refs/max_spend/issued_at; `run_id` nullable para append/recovery; migração v3 transacional, resiliente a legado/parcial/retomada; schema v6 resumível com backfill fail-closed de risco (ausente/não-string/lista/objeto/inválido vira HIGH_ASSURANCE); rollback remove nonce/aprovação; HMAC test-only.
- **F04:** recovery libera lease expirada, incrementa attempts/revision e aplica cap sem exceder 2; lease ativa preservada; fencing obrigatório em RUNNING/EFFECT_IN_PROGRESS; EFFECT_IN_PROGRESS pode ser claimado e verificado; stale/revogado/deadline expirado nunca retorna a retry; BLOCKED tem saídas definidas; UNKNOWN_EFFECT exige `reconciliation_ref`; deadline/TTL; 429/5xx cap 2 consistente com o ledger.
- **F05:** RunContract com risk, schemas versionados e conferidos contra contratos, migrações v4 transacionais/resumíveis com backfill de risco fail-closed, 62-workflow compiler com summary/grants derivados, DAG/validate_dag, CLI verify/compile/dry-run, source lock/deadline/stale/revogação irreversível e approval persistida restaurados.
- **F06:** Context Lock verifica base tree, ancestralidade, `origin/main` obrigatório, drift/worktree de fontes e implementação, canônicos no base e HEAD, conjuntos 24 canônicos + 17 de implementação e 364 fontes; C12 usa allowlist no workflow/steps e varredura recursiva de campos aninhados de privilégio/memória/skill/client; zero grants é verificado nos 62 workflows.

## Acceptance Criteria CD-02

AC01 Context Lock/base/364/fingerprints; AC02 Event Contract; AC03 Run/ledger/migrações/imutabilidade; AC04 estados e APPROVED→VERIFIED→COMPLETED; AC05 command boundary/deny-by-default; AC06 approval/nonce/replay/rollback offline; AC07 atomicidade; AC08 concorrência/lease/fencing; AC09 recovery/retry/reconciliação; AC10 outbox/DLQ; AC11 C12 canônico; AC12 retry/limites; AC13 CLI verify/compile/dry-run; AC14 CI/auditoria. Status local: AC01–AC13 PASS em 156/156 testes; AC14 PENDING final HEAD.

**Não declarar o Work Order pai completo enquanto a auditoria independente CD-02 e os gates remotos não estiverem APPROVED.** Sem merge, checkpoint, VPS, Paperclip runtime, segredos, agentes, workflows, modelo ou despesa.

## HIGH_ASSURANCE CD-03 — Reconciliation | 2026-11-28

Auditoria CD-03 no HEAD `1e61917` emitiu CORRECTION REQUIRED com F01-R1–F07. Correções no mesmo Work Order/PR:

- **F01-R1:** binding completo tenant/project/task/workflow/run/actor/action/target/risk dentro da transação; recovery filtrado pelo escopo; testes cross-project/task/workflow.
- **F01-R2:** validação canônica de workflow/version/activation/gate/risk/segregação; autorização por operação e estado; HUMAN_APPROVAL_REQUIRED e C12; aprovação verificada; authorizer substituível removido; DISABLED sem efeitos.
- **F02/F04-R3:** outbox com revisão/stale/revoked/deadline/lease; flags com revision e audit_events; DLQ com revisão/auditoria; claim com revisão e lease expirada exigindo recovery.
- **F03/F04-R4:** ownership transacional por thread/instância; migrações v3/v4/v5 transacionais e resumíveis; classificação COMMITTED/REPLAY_REJECTED/CONFLICT/STORAGE_ERROR; testes multiprocesso, crash, rollback e migração interrompida.
- **F05:** RunContract completo conforme README original; DDL/schema/migração/compilador reconciliados; skill_lock/model/quota/refs/status/gate; validação real de event/run/plan contra JSON Schemas.
- **F06:** conjuntos exatos de 24 paths canônicos + 21 de implementação; integridade antes de verify/compile/c12/dry-run; lock CD-03; 364 fontes, 62 workflows e C12 preservados.
- **F07:** auditoria independente pendente no HEAD final.

Status local: AC01–AC13 PASS em 195/195 testes; AC14 PENDING. Sem merge, checkpoint, VPS, Paperclip runtime, segredos, agentes, workflows ativos, modelo, efeitos externos ou despesa.

## HIGH_ASSURANCE CD-03 — Correction Delta 03 | 2026-11-28

A décima auditoria independente no HEAD `24fde2c3afdf5f07aba2ab1b2e437e65cd14117d` (code head `53c2ca0`) emitiu CORRECTION REQUIRED com F07–F13. Correções no mesmo Work Order/PR, code head `28059123ef4e7d9f4bacd37cabe28aa209018ced`:

- **F07:** Context Lock/Evidence Bundle coerentes — code head e HEAD documental separados, CI real por run/SHA, sem referência a auditoria aprovada; `independent_audit` registra CORRECTION REQUIRED da décima auditoria e reauditoria pendente.
- **F08:** append negado em estados terminais (COMPLETED/CANCELLED/QUARANTINED) no boundary e dentro da transação, com definição centralizada `TERMINAL`; RECEIVED/RUNNING/VERIFIED permanecem permitidos; sem evento/auditoria parcial.
- **F09:** `dead_letter` cancela atomicamente a outbox `PENDING` do run, audita `workflow.outbox.cancel` com actor/timestamp e inclui o contador no audit do DLQ; enqueue permanece negado em QUARANTINED; rollback integral provado.
- **F10:** migração v3 valida por PRAGMA/sqlite_master as 23 colunas (tipo/NOT NULL/default/PK/AUTOINCREMENT), UNIQUE composto, `idx_approvals_run` não-unique `(run_id, tenant_id)`, `idx_approvals_null_run` unique parcial com predicado, FK `(run_id, tenant_id) → runs(run_id, tenant_id)` e `foreign_key_check`; fixtures adversariais por divergência com rollback e versão não registrada; branch legado preservada.
- **F11:** multiprocesso com READY handshake + `Barrier` compartilhada, timeouts, cleanup, exitcodes e resultados estruturados nos cenários mesmo run/idempotência, eventos distintos, nonce, lease/fencing (epoch monotônico, claim pós-lease negado) e recovery; crash/rollback com READY e integrity/FK; sem sleep como sincronização.
- **F12:** `VERIFIED → QUARANTINED` legal, apenas via `dead_letter`; QUARANTINED terminal; transition/reconcile genéricos negam o alvo.
- **F13:** `_append_event` fail-closed — scope completo obrigatório com `run_id`, identificadores validados via `run_scoped`, fallback parcial removido, eventos sem run preservados pelo contrato interno.

Aceitação AC-F07–AC-F13: PASS local; AC01–AC14 anteriores válidos em 195/195 testes. CI do HEAD documental final por read-back no SHA; auditoria independente HIGH_ASSURANCE PENDING. Sem merge, checkpoint, NLE-WF-WO-002, NLE-INFRA-WO-003, VPS, SSH, Paperclip runtime, segredos, agentes, workflows, chamadas de modelo, deploy, efeitos externos ou despesa (US$0).

## NLE-WF-WO-001/INT-PF-01/CD-01 — Context Lock lifecycle | 2026-11-30

Auditoria INT-PF-01 aceita; correção direcionada IPF01 no mesmo WO/PR, code head `befdfc0e5e067abdacd3eae19431a988b6d180a4`. Novo módulo `workflow/context_lock.py` (22º fingerprint de implementação) com estados mutuamente exclusivos: candidato (estrito, inalterado), integrado (atestação externa + squash com árvore aprovada, pai único = base autorizada, 364 fontes e fingerprints históricos) e sucessor canônico (allowlist explícita, base própria, lock histórico preservado). Nenhuma flag de bypass; nenhum fallback automático; fail-closed em estado desconhecido. Testes Git reais descartáveis cobrem IPF-P1–P20; 206/206 locais. F07–F13 e F10-R1/R2 preservados. Auditoria independente do novo HEAD pendente; sem merge, checkpoint, VPS, agentes, workflows, runtime, deploy ou despesa (US$0).

## NLE-WF-WO-001/INT-PF-01/CD-02 — Rodada 17 | 2026-11-30

Correção exclusiva de IPF-F01/F02/F03/F04 no code head `a81fe7097b660c7d762262ee7a20d1181ff57d33`: delta Git completo na promoção com allowlist vinculada e paths elegíveis explícitos; cadeia histórica com âncora Git verificável e fronteira `STRUCTURAL_ONLY`; CLI funcional em candidate/integrated/checkpoint sem fallback; evidence_path fail-closed para symlink/reparse antes de resolve. F07–F13/F10-R1/R2 preservados; 206/206 testes; CI no HEAD final; Draft mantido; sem merge/checkpoint/próximo WO; US$0.

## NLE-WF-WO-001/INT-PF-01/CD-03 — Rodada 18 | 2026-11-30

Correção exclusiva de IPF-F01-R1/F02-R1/F03-R1/F04: fingerprints com referências por revisão Git (CODE_HEAD vs FINAL_EVIDENCE_HEAD), artefato de transição versionado validado por blob/modo, matriz CLI 4×3 com trust em stderr e provas de paths Windows (junction real). 210/210 testes, CI no HEAD final, Draft mantido; sem merge/checkpoint/próximo WO; US$0.

## NLE-WF-WO-001/INT-PF-01/CD-04 — Rodada 19 | 2026-12-02

A auditoria independente HIGH_ASSURANCE do HEAD `087ca99637038da2631c97b40a419cb706172484` concluiu **CORRECTION REQUIRED** com achado HIGH: o gate candidato verificava fingerprints de `CODE_HEAD` na revisão indicada pelo lock, mas aceitava deriva commitada em caminhos de implementação do HEAD atual e referências explícitas sem vínculo à cadeia do candidato. Neste HEAD não foi observada divergência: `61e7e1c` é ancestral e o delta até o HEAD auditado contém somente Evidence Bundle, Context Lock e Work Order.

Correção no code head `0b7d19d`: o candidato valida que o code head e cada referência são commits válidos na cadeia entre base e HEAD, e compara os fingerprints de conteúdo e Git blob tanto na referência quanto no HEAD efetivo. Os verificadores integrado e checkpoint vinculam `CODE_HEAD` ao commit de implementação aprovado, preservam a verificação de árvore squash e confirmam os fingerprints no HEAD corrente. A regressão adversarial cobre código alterado depois da captura e SHA explícito fora da cadeia.

Verificação local direcionada: regressão adversarial **1/1 PASS**; matriz CLI completa **12/12 PASS** em `verify`, `compile`, `c12` e `dry-run` para candidato, integrado e checkpoint. CI do HEAD documental final e nova auditoria independente permanecem pendentes. Sem merge, promoção de checkpoint, Paperclip runtime, VPS, segredos, ativação de agentes/workflows, chamadas de modelo ou despesa.

## NLE-WF-WO-001/INT-PF-01/CD-05 — Rodada 20 | 2026-12-02

O CI do candidato `c8e87d472ddade29529ea4bce2f578d837c12919` reprovou 2 testes de ciclo de vida em 211. Um caso exigia que a rejeição do delta não autorizado precedesse o comparador de implementação; outro exercitava um segundo checkpoint após squash, em que o `CODE_HEAD` histórico não é ancestral do novo base.

Correção no code head `7f44131`: a exigência base→`CODE_HEAD`→HEAD permanece estrita no candidato. Na integração, a cadeia é validada contra o `approved_head` e a árvore squash continua byte-equivalente. No checkpoint, referências históricas são verificadas contra seu head de implementação, e a comparação do HEAD corrente acontece após a validação do delta e da allowlist, preservando a rejeição específica de paths fora de escopo.

`test_checkpoint_delta_and_history` passou após a correção; na suíte local o mesmo teste, a regressão de deriva/ref e a matriz 12×3 também passaram. A execução local completa de 211 durante o refresh do lock teve 4 falhas nos testes de CLI que verificam a árvore ainda não finalizada; serão reexecutados após a atualização dos fingerprints. CI limpo do novo SHA, Windows security, ECC e auditoria independente permanecem pendentes. Sem merge, promoção, runtime, agentes ativos, modelo, rede ou despesa.

## NLE-WF-WO-001/INT-PF-01/CD-06 — pré-validação de promoção em PR | 2026-12-02

Após a integração autorizada do PR #10 em `45d2518c397a58d01cf12904ff971d47636612fb`, a tentativa de seguir o checkpoint do plano revelou que o CI exigido usava o verificador candidato contra documentos que mudam durante a promoção, enquanto `verify-checkpoint` exige a leitura de `main` depois do squash. A issue #18 registra o Work Order delimitado para resolver esse bloqueio sem promover o checkpoint neste incremento.

Correção no code head `ece58373101a674a74cb2d672a3bc788f876dae4`: o modo explícito `--state pr` foi adicionado ao CLI e ao CI Linux/Windows. O estado vincula o SHA informado pelo evento ao segundo pai do merge ref, exige a base atual como primeiro pai e compara as árvores do head declarado e do merge ref. PRs comuns continuam no Context Lock estrito. Promoções são selecionadas apenas quando há delta em path elegível e passam a validar a base `origin/main`, manifest/allowlist exatos, âncora histórica, pais/árvore, artefato sucessor, delta, fingerprints de implementação, 364 fontes e worktree limpo. O gate pós-squash `verify-checkpoint` permanece separado. A confiança continua `STRUCTURAL_ONLY` e `external_approval_verified=false`.

O primeiro CI para `41be21e8cbf2b0f4b3a8f88e86fa3d0a1b74cb04` (run `46906812497`) falhou nos 215 testes Linux e nos 92 adversariais Windows, com 17 falhas em cada job. A causa comum foi o fixture Git fixar `IPF_BASE` em `04724af`, anterior à base `45d2518` registrada no Context Lock, desviando os testes antes dos asserts pretendidos. O fixture agora lê `base_sha` do lock. Sonar também apontou S1940 e S1192 no code head; a expressão foi simplificada e o erro compartilhado foi centralizado.

Correção e testes direcionados no novo code head `b09bdcfe6092909edd78d3493ebcefb123cfa5c2`: grupo `-k pr_` **4/4 métodos PASS**, incluindo nove rejeições adversariais, PR comum válido, head/árvore incorretos e promoção válida. CI Linux/Windows, Sonar/Socket/ECC e auditoria independente HIGH_ASSURANCE do novo SHA documental permanecem pendentes. Esta correção não promove o checkpoint nem inicia `NLE-INFRA-WO-003`; sem ativação de runtime/agentes/workflows, VPS, segredos, chamadas de modelo, efeitos externos ou despesa.

### Correction Delta CD06.1 — manifesto herdado | 2026-12-02

A auditoria independente do HEAD documental `ad7c8219a0bf3e3623e538b357be5a7869fddfd9` não emitiu veredito e encontrou um defeito HIGH: depois que uma promoção válida fosse integrada, o manifesto `checkpoint_promotion` herdado pelo lock faria PRs comuns posteriores caírem no seletor de promoção e falharem por falta de delta elegível. A revisão também registrou um novo S1192 para o literal repetido `refs/remotes/origin/main` em `workflow/context_lock.py`.

Correção no code head `bf2d276fad89ca29fdf30308fbe32807f20c3772`: a seleção compara a presença **e** o valor do manifesto do candidato com o lock da base. Manifesto inalterado herdado mantém PR comum no fluxo estrito; manifesto novo/alterado sem path de promoção elegível falha fechado, inclusive quando o novo valor é `null`. `CHECKPOINT_PROMOTION_KEY` e `ORIGIN_MAIN_REF` centralizam os literais compartilhados. As duas regressões novas passaram **1/1 cada**; o grupo completo `python -m unittest discover -s tests -p test_workflow_adversarial.py -k pr_ -v` passou **6/6 métodos**.

No SHA anterior `ad7c821`, o run `46910285248` concluiu `docs-validation` e `security-windows` com sucesso; Sonar reportou Quality Gate passed com uma issue nova, e o gate ECC Security Evidence passou. Esses resultados não cobrem o code head corretivo. CI Linux/Windows, Sonar sem issue nova, Socket, ECC e reauditoria HIGH_ASSURANCE do HEAD documental final permanecem pendentes. Acrescentar à aceitação a regressão de PR comum sobre uma base que já contém manifesto de promoção. Sem merge, promoção, runtime, VPS, segredos, agentes/workflows ativos, chamadas de modelo, efeitos externos ou despesa.

Após o refresh do Context Lock no commit `260d849a9bffa789776a99f3d73cb0c7ab6cb1f7`, passaram localmente `python -m workflow verify`, `compile`, `c12` e `dry-run`; o validador de fontes passou 7/7 grupos, Registry verificou 105 agentes/92 pacotes/1110 assignments, `python -m security verify` passou e `scan_repository.py` encontrou 0 achados em 498 arquivos. A suíte completa Linux/Windows e a validação `--state pr` no merge ref continuam sob o gate remoto exato do HEAD final.

## NLE-WF-WO-001/INT-PF-01/CD-06.2 — correções após revisão do PR #19 | 2026-12-02

Base: `45d2518c397a58d01cf12904ff971d47636612fb`. O HEAD `602a943c7c9cf5a56537ae80aa2fd6b50e433677` tinha Actions, SonarCloud, Socket e ECC verdes e uma aprovação de auditoria independente registrada. Uma revisão automática posterior do GitHub nesse mesmo HEAD encontrou cinco itens, incluindo dois HIGH: o lock sucessor não vinculava todos os mapas de blob/referência à âncora histórica, e caminhos canônicos permitidos aceitavam alteração de modo mantendo os bytes. Também apontou a ausência do limite de confiança para o caminho PR comum e evidência/Context Lock pendentes apesar do read-back concluído. A integração foi suspensa; o PR #19 voltou para draft. O resultado anterior foi preservado como histórico e não serve como aceite desta correção.

No code head `44e424acaba82c743e3477327e4985293bb1537a`, `workflow/context_lock.py` exige igualdade dos mapas SHA-256, Git blob e referências de implementação do lock sucessor com o lock histórico; fingerprints Git canônicos fora da allowlist também precisam permanecer iguais. Os caminhos elegíveis e o artefato de transição são verificados como blobs regulares `100644` na base e no candidato/merge, e no read-back pós-squash. Mudança de tipo `T` continua falhando fechado no parser de delta. `workflow/__main__.py` agora emite o marcador `STRUCTURAL_ONLY` também para PR comum em todos os quatro comandos; README e regressões foram atualizados.

Verificação local direcionada no worktree após a correção: regressões de metadados de fingerprint **1/1 PASS**; modos/tipos **1/1 PASS**; marcador de confiança comum **1/1 PASS**; candidato de promoção válido **1/1 PASS**; ciclo de checkpoint e read-back **1/1 PASS**. A primeira execução da regressão de tipo symlink verificou que o parser já o rejeita como `CHECKPOINT_DELTA_AMBIGUOUS`; a expectativa foi alinhada a essa rejeição fail-closed e a repetição passou. `git diff --check` passou antes do commit.

CI, SonarCloud, Socket, ECC e auditoria independente do SHA final desta correção ainda estão pendentes. O Context Lock será atualizado após a captura da evidência final; nenhum gate futuro será marcado como concluído antecipadamente. Sem merge, promoção de checkpoint, runtime, ativação de agentes/workflows, VPS, segredos, deploy, chamadas de modelo ou despesa adicional (US$0).

## NLE-WF-WO-001/INT-PF-01/CD-06.3 — corrigir fixtures, estado PR e captura do HEAD | 2026-12-02

**WORK_ORDER_ID:** `NLE-WF-WO-001/INT-PF-01/CD-06.3`

**Classificação:** NECESSARY

**Risco:** HIGH_ASSURANCE

**Modo:** correção offline de testes/CI; sem ativação de runtime.

### OBJECTIVE

Corrigir as regressões de teste identificadas no candidato de promoção CP-01, preservando o validador estrito de candidatos comuns e a separação entre pré-validação PR e verificação pós-squash.

### CONTEXT

Na PR #20, base `17f7c69d3c964d1148ecb0f65edde99530cf1667`, o HEAD `6b80e62f213ab2ee65f5796cd42c2f4567092db1` e a árvore `fd59782fe2b91463a5369c5bd3db67a7f30a80d4` acionaram o run `46992534959`: `docs-validation` falhou em 25 testes e `security-windows` em 4. SonarCloud, ambos os checks Socket e ECC Security Evidence em modo enforce passaram; a auditoria independente daquele SHA avaliou apenas a consistência documental/Context Lock da PR de checkpoint e não aprovou a implementação CD-06.3.

O diagnóstico foi reproduzido nos testes: `_ipf_setup` usava o merge HEAD candidato como baseline sintética, fazendo os documentos e o manifesto da promoção parecerem estado histórico. Em paralelo, `CliTests` executava o modo estrito padrão durante CI de PR, embora o evento forneça os SHAs necessários para `--state pr`.

O run `46999621356` da PR #21 no HEAD `2f61f6f3662c8266c6d827cbbafcfcc76f83d176` encontrou uma regressão restante em `test_checkpoint_delta_and_history`: `IPF_MAIN_HEAD` era referenciado sem definição depois da troca de baseline. `docs-validation` executou 219 testes e terminou com 1 erro e 3 skips. A auditoria independente do mesmo SHA classificou esse defeito como HIGH e registrou também que o `next_action` do Context Lock dizia “publicar” embora a PR já estivesse publicada. A correção captura o HEAD do checkout em `IPF_REPO_HEAD`, compara esse valor após as operações nos clones temporários e atualiza o estado da próxima etapa no lock; ela não muda a validação de checkpoint.

O job `security-windows` do mesmo run terminou com 96 testes, 2 erros: a referência ausente acima e timeout do handshake de `test_crash_inside_transaction_rolls_back_nonce` após 60 s em `_start_and_await_ready`. A execução isolada local desse teste passou em 0,547 s; a causa do timeout não foi reproduzida e permanece pendente de uma nova execução Windows do candidato corrigido.

### SCOPE

- Construir os fixtures Git adversariais sobre o `IPF_BASE` obtido do Context Lock e sobrepor somente os caminhos de implementação usados pelo caso.
- Recalcular no fixture a base/árvore, os fingerprints e blobs canônicos correspondentes a `IPF_BASE`.
- Fazer os testes de CLI selecionar explicitamente `--state pr` somente quando os SHAs de head e merge do evento estiverem disponíveis; manter o modo estrito padrão em execução local.
- Capturar o HEAD do checkout principal antes das operações adversariais e verificar que os clones temporários não alteram o repositório de origem.
- Atualizar este Work Order, o Evidence Bundle e o Context Lock para a correção CD-06.3.

### OUT OF SCOPE

Promover ou integrar CP-01/PR #20, concluir o Work Order pai, iniciar outro Work Order, ativar Paperclip, agentes ou workflows, executar chamadas de modelo, acessar rede/VPS/SSH, usar segredos, fazer deploy ou incorrer em despesa.

### FILES / SOURCES TO READ

`tests/test_workflow_adversarial.py`, `tests/test_workflow_controls.py`, `workflow/context_lock.py`, `.github/workflows/docs-validation.yml`, este Work Order, `evidence/NLE-WF-WO-001-CD03-EXECUTION.md`, `locks/NLE-WF-WO-001-context-lock.json`, PR #20 e issue #18.

### REQUIREMENTS / ARCHITECTURE RULES

- Fixtures de PR comum devem começar da revisão-base do lock, nunca de um merge ref que já contenha os documentos candidatos.
- O candidato de implementação sob teste deve ser aplicado ao fixture somente nos caminhos de implementação definidos pelo próprio contrato.
- `--state pr` depende da presença conjunta dos SHAs do evento; sem ambos, os comandos locais preservam o estado estrito.
- O teste de ciclo confirma que as operações temporárias deixam o HEAD do checkout principal intacto usando uma referência definida no próprio módulo.
- Nenhum fallback, bypass, alteração de allowlist, mudança de runtime ou relaxamento de verificação é permitido.
- O Context Lock deve usar `main` observado como base, manter o Source Lock e os conjuntos canônicos/de implementação exatos e distinguir code head de evidence head.

### CONSTRAINTS

Custo adicional `US$0`; sem VPS, ativação, rede, credenciais, modelo, efeitos externos ou deploy. A PR de correção permanece separada da PR de checkpoint.

### ACCEPTANCE CRITERIA

- [x] Cinco métodos selecionados por `-k pr_state` passam localmente após a correção dos fixtures.
- [x] Os comandos CLI permanecem estritos localmente e escolhem `--state pr` somente com os dois SHAs do evento; `CliTests` e regressões do estado PR passaram localmente.
- [x] `test_checkpoint_delta_and_history` passa após restaurar a captura explícita do HEAD de origem; o teste terminou em 219,593 s.
- [x] `docs-validation`, `security-windows`, SonarCloud e os dois checks Socket passaram no HEAD exato `84e9aefa93e5c2eb8eab9215bb77e05d716489a9` (run `47003701141`).
- [x] ECC Security Evidence enforce passou nesse mesmo HEAD, no comentário [#7363252262](https://github.com/KayzenRoot/nexlabs-pipeline/pull/21#issuecomment-7363252262).
- [x] Auditoria independente HIGH_ASSURANCE aprovou o HEAD exato `84e9aefa93e5c2eb8eab9215bb77e05d716489a9`; as conversas de PR #21 estavam resolvidas antes da integração. As duas observações automáticas posteriores à integração em PR #20 foram corrigidas por PR #22 e resolvidas.
- [x] CD-06.3 foi integrado sob as regras de `main` por squash protegido, sem bypass, em `6a966e8a47a5d4f811f7b3cd90d51c3c680f0512`. CP-01 permaneceu separado em PR #20 e passou `verify-checkpoint` pós-squash em `d41f4b039351437acd6583a3b117e0914815dd4b`; a reconciliação documental posterior PR #22 passou novo read-back em `5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b`.

### Auditoria de fechamento | NLE-WF-WO-001/FINAL-DOD-RECONCILE-001

**Base auditada:** `5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b` (`main` e `origin/main`), árvore `14dfe8d72475b5b9313d69f3452101ee384a993f`; origem `https://github.com/KayzenRoot/nexlabs-pipeline.git`. O candidato #22 `a633708303f4f5de32c1d8730af9277576784006` tem a mesma árvore e foi integrado por squash como filho único de `d41f4b039351437acd6583a3b117e0914815dd4b`.

**Evidência transversal:** [CI da PR #21, run 47003701141](https://github.com/KayzenRoot/nexlabs-pipeline/actions/runs/47003701141) passou no SHA `84e9aefa93e5c2eb8eab9215bb77e05d716489a9` (219 testes Linux, 96 Windows); [CI da PR #22, run 47020815543](https://github.com/KayzenRoot/nexlabs-pipeline/actions/runs/47020815543) passou no candidato exato `a633708303f4f5de32c1d8730af9277576784006` (árvore integrada em `5395fcec`). SonarCloud e os dois checks Socket passaram nesses candidatos; ECC enforce passou em [#21](https://github.com/KayzenRoot/nexlabs-pipeline/pull/21#issuecomment-7363252262), [#20](https://github.com/KayzenRoot/nexlabs-pipeline/pull/20#issuecomment-7364390075) e [#22](https://github.com/KayzenRoot/nexlabs-pipeline/pull/22#issuecomment-7365620356). Auditorias independentes HIGH_ASSURANCE aprovaram os heads exatos das PRs #21, #20 e #22. Os SHA e resultados distintos são preservados abaixo; checks de candidato não são apresentados como checks de merge SHA.

#### DoD pai — NLE-WF-WO-001

| Critério | Resultado e evidência vinculada ao SHA |
|---|---|
| AC01 — Context Lock, base, Source Pack e fingerprints | **PASS.** O Context Lock da reconciliação #22 preserva 364 fontes, 24 fingerprints canônicos e 22 de implementação; #22 foi auditada no head `a633708…` e integrada em `5395fcec`. Read-back `verify-checkpoint` passou em `5395fcec`, `STRUCTURAL_ONLY`, sem alegar aprovação externa. |
| AC02 — Event Contract | **PASS.** Testes de envelope e digest determinístico e de campos/referências inválidos em [`test_workflow_controls.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_controls.py#L163-L195); a suíte Linux do run `47020815543` executou sobre o tree exato do head `a633708…`, igual ao tree de `5395fcec`. |
| AC03 — Ledger durável, imutável e migrações | **PASS.** Atomicidade de evento/run e append-only em [`test_workflow_controls.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_controls.py#L197-L219); migração v3, rejeições adversariais e preservação de schema em [`test_workflow_adversarial.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_adversarial.py#L1189-L1304). Run `47020815543`, head `a633708…`, tree igual ao SHA integrado `5395fcec`. |
| AC04 — Transições de estado e terminais | **PASS.** Transições inválidas/terminais e sequência válida em [`test_workflow_controls.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_controls.py#L221-L252); transação, revisão e gravação da transição em [`workflow/ledger.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/workflow/ledger.py#L224-L274); quarentena/DLQ em [`test_workflow_adversarial.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_adversarial.py#L1632-L1695). Run `47020815543`, head `a633708…`. |
| AC05 — Autorização deny-by-default e escopo exato | **PASS.** Escopo exato, tenant incompatível, ausência de grant e spend negado em [`test_workflow_controls.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_controls.py#L286-L316); mutation sem grant, tenant/grant incorretos, escopo cruzado e recovery autorizado em [`test_workflow_adversarial.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_adversarial.py#L560-L641). Run `47020815543`, head `a633708…`. |
| AC06 — Aprovação HIGH_ASSURANCE, nonce e replay | **PASS offline.** Replay negado e concorrência/expiração de nonce: [`test_workflow_controls.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_controls.py#L253-L357) e [`test_workflow_adversarial.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_adversarial.py#L2019-L2157); run `47020815543`. Identidade humana e custódia de chaves seguem explicitamente fora desta qualificação offline.
| AC07 — Criação atômica/idempotência | **PASS.** [`test_duplicate_event_is_atomic_and_has_no_second_run`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_controls.py#L197-L206) e regressões de transação; run `47020815543`, head `a633708…`. |
| AC08 — Concorrência, leases e fencing | **PASS.** Mesmo run/idempotência com um único vencedor, eventos distintos, lease/fencing e recovery multiprocesso em [`test_workflow_adversarial.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_adversarial.py#L2274-L2355); run `47020815543`, head `a633708…`. |
| AC09 — Recovery sem retry cego | **PASS.** Recovery, lease expirada, limite de tentativas e unknown effect em [`test_workflow_controls.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_controls.py#L358-L392) e [`test_workflow_adversarial.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_adversarial.py#L2158-L2237); run `47020815543`, head `a633708…`. |
| AC10 — Outbox/DLQ e quarentena | **PASS; sem entrega de efeitos.** Unicidade, referência sanitizada, cancelamento atômico e rollback em [`test_workflow_controls.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_controls.py#L393-L407) e [`test_workflow_adversarial.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_adversarial.py#L1696-L1742); run `47020815543`, head `a633708…`. |
| AC11 — C12 dispatch-only, cinco workflows e zero grants | **PASS.** [`test_c12_exact_five_dispatch_only_contracts`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_controls.py#L408-L418) e regressões negativas; run `47020815543`, head `a633708…`. Todos permanecem DISABLED; não houve ativação. |
| AC12 — Retry, limites e zero spend | **PASS.** [`test_retry_policy_respects_auth_rate_limit_and_attempt_cap`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_controls.py#L467-L490), mais execução `dry-run` com `execution_allowed=false`, `actual_effects=0` e limite adicional `US$0` documentada na PR #21; run `47020815543`, head `a633708…`. |
| AC13 — CLI verify/compile/C12/dry-run | **PASS offline.** Regressões da CLI em [`test_workflow_controls.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_controls.py#L491-L510); matriz de quatro comandos no merge ref sintético 19a59edf da PR #22 registrada no corpo da PR e executada no run `47020815543`, head `a633708…`. O read-back de checkpoint pós-squash em `5395fcec` também passou.
| AC14 — CI, scanners e auditoria independente no exato candidato | **PASS.** Head CD-06.3 `84e9aefa…`: run `47003701141`, SonarCloud, Socket Alerts/Project, ECC enforce e auditoria independente APPROVED. Head CP-reconcile `a633708…`: run `47020815543`, os mesmos quatro gates remotos e auditoria independente APPROVED. Squashes normais/read-backs: `6a966e8`, `d41f4b0` e `5395fcec`; sem runtime/ativação/spend. |

#### Issue #18 — critérios de CD-06

| Critério | Resultado e evidência vinculada ao SHA |
|---|---|
| 1. Promoção documental válida pré-validada no merge ref do GitHub | **PASS.** PR #20, head `b8fef885…`, merge ref `7990c414…`, Actions `47011886896`; PR #22, head `a633708…`, merge ref `19a59edf…`, Actions `47020815543`. |
| 2. Base/head/merge-ref/tree/pais, diff/allowlist, âncora, lock, fingerprints e fontes verificados | **PASS.** PR #20 foi squash em `d41f4b0` com pai/base `6a966e8`; PR #22 em `5395fcec` com pai/base `d41f4b0`, tree `14dfe8d…` idêntico ao candidato; ambas passaram os verificadores candidatos e read-back separados. |
| 3. Drift de base, head/tree/pais, manifesto, âncora/fingerprints e paths fora de escopo falham fechado | **PASS.** Regressões em [`test_workflow_adversarial.py`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_adversarial.py#L2799-L2911) e [`#L3030-L3150`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_adversarial.py#L3030-L3150); run `47003701141`, head CD-06.3 `84e9aefa…`. |
| 4. Manifesto de promoção herdado e inalterado segue o caminho comum estrito | **PASS.** [`test_pr_state_accepts_ordinary_candidate_with_inherited_promotion_manifest`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_adversarial.py#L2701-L2775); run `47020815543`, head `a633708…`. |
| 5. Manifesto novo `null` sem path elegível falha fechado | **PASS.** [`test_pr_state_rejects_new_null_promotion_manifest_without_eligible_path`](https://github.com/KayzenRoot/nexlabs-pipeline/blob/5395fcec08bce199ddfd4b60cfd0e4bee4fdaf3b/tests/test_workflow_adversarial.py#L2776-L2798); run `47020815543`, head `a633708…`. |
| 6. Estado PR explícito e CLI verify/compile/C12/dry-run usam a mesma seleção | **PASS.** [PR #22](https://github.com/KayzenRoot/nexlabs-pipeline/pull/22) registra 4/4 comandos no merge ref sintético `19a59edf…`; run `47020815543`, head `a633708…`; estado local comum permanece estrito. |
| 7. Linux/Windows e testes adversariais no SHA exato | **PASS.** PR #21, head `84e9aefa…`, run `47003701141` (219 Linux, 96 Windows); PR #22, head `a633708…`, run `47020815543`. |
| 8. Auditoria independente HIGH_ASSURANCE aprova o candidato exato | **PASS.** Auditorias independentes registradas nos heads exatos #21 `84e9aefa…`, #20 `b8fef885…` e #22 `a633708…`; resultado final da reconciliação é read-back em `5395fcec`. |
| 9. Correção integrada antes da promoção separada; read-back pós-squash | **PASS.** CD-06.3 integrou antes de CP-01. PR #20 promoveu CP-01 e `verify-checkpoint` passou no SHA `d41f4b0`; PR #22 reconciliou os documentos e repetiu `verify-checkpoint` em `5395fcec`, sempre `STRUCTURAL_ONLY`, `external_approval_verified=false`.

**Fechamento:** os critérios funcionais e da issue #18 têm evidência aprovada nos SHAs acima. O registro canônico ainda precisa de uma correção documental separada em `docs/Backlog.md` e `docs/Checkpoint.md`, ancorada a um Context Lock sucessor da base então vigente; por isso, este registro **não declara o Work Order pai fechado**. Após integração protegida e auditoria independente dessa reconciliação final, a issue #18 e o DoD pai poderão ser fechados. Só então o próximo incremento será a preparação offline de `NLE-INFRA-WO-003`, com fixtures sintéticas e sem ativação.

### TESTS

```text
python -m unittest discover -s tests -p test_workflow_adversarial.py -k pr_state -v
python -m unittest discover -s tests -p test_workflow_controls.py -k CliTests -v
python -m unittest discover -s tests -p test_workflow_adversarial.py -k test_checkpoint_delta_and_history -v
python -m workflow verify
python -m workflow compile
python -m workflow c12
python -m workflow dry-run
```

GitHub Actions, ECC e a auditoria independente devem ser consultados no SHA final publicado. Execuções locais não substituem esses gates.

### DELIVERABLES

Correção de regressões em PR própria, Evidence Bundle e Context Lock vinculados a base/head exatos, CI/ECC/auditoria do GitHub e CP-01 mantido separado e pendente.

### REVIEW FORMAT

Registrar base, code head, HEAD documental, tree, caminhos, comandos e resultados, run/checks por SHA, achados e veredito independente. O aceite da revisão documental de CP-01 não vale como auditoria da implementação CD-06.3.

### STOP CONDITION

Parar se `main` mudar, o lock ficar stale, aparecer caminho fora do escopo, um gate falhar, houver achado HIGH/CRITICAL, a auditoria independente faltar ou for exigida autorização específica de merge. Não usar bypass nem promover CP-01 antes do read-back pós-squash.
