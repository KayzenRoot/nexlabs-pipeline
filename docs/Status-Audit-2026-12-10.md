# Auditoria de estado do projeto — 2026-12-10

> **Base auditada:** `origin/main` em `9dd082dcb4b7733519bd6187166c45de502e5b27`
> (PR #48, 2026-12-07). **Branch desta auditoria:** `work/nle-status-audit-001`.
> **Modo:** somente leitura, offline, US$0. Nenhum runtime, rede, VPS, segredo,
> modelo ou efeito externo foi tocado. Este documento **não promove checkpoint**,
> não fecha Work Order e não autoriza deploy, ativação ou gasto.
>
> Hierarquia preservada: `docs/Checkpoint.md` e `docs/Backlog.md` continuam sendo
> as fontes canônicas de estado. Onde este arquivo divergir deles, prevalecem
> Git, testes e evidências — e a divergência deve virar correção, não fé.

## Resoluções executadas em 2026-12-10 (pós-auditoria)

- **Decisões P0 registradas (PR #57):** janelas autorizadas; grant `tasks:assign`
  decidido (setup/rascunho como padrão); ADRs de direção decididas (WireGuard,
  custódia vault/SecretRef fail-closed, identidade nativa); repo público mantido;
  9Router não adotado — `docs/Owner-Decisions-2026-12-10.md`.
- **CAP-01 executado com sucesso em 2026-12-10** (ver seção P2-1 e
  `evidence/NLE-INFRA-WO-003-CAP01-20261210-EVIDENCE.md`): após liberar disco
  (prune de builder cache + fstrim + compactação do VHDX, engine ≥10 GiB),
  staging auditado em 3 rodadas independentes e janela integral cumprida sem
  OOM, dentro dos tetos, com cleanup confirmado.

- **PR #49 merged** (`e6bbf2c`): esta auditoria integrada. **PR #17 fechada** como superseded; 36 branches remotas de PRs mergeadas + órfãs deletadas (só resta `main`).
- **CP-RECONCILE-004 promovido** (PRs #51 → #53 → #54 → #55, cada uma auditada de forma independente no SHA exato): Checkpoint/Backlog atualizados até a PR #54 e lock reancorado em dois passos (comum + promoção). `verify-checkpoint` pós-squash: **CHECKPOINT_PROMOTED** (`STRUCTURAL_ONLY`, `external_approval_verified=false`) no read-back `39fd574`.
- **Bug real corrigido (PR #53):** o fixture IPF decodificava `git show` do lock como cp1252 (locale do runner) e o en-dash U+2013 de `final_head_note` virava mojibake → `CHAIN_IMPLICIT_ANCHOR_INVALID` só no `security-windows`. Fix: `encoding='utf-8', errors='strict'` nos subprocessos. Causa provada por byte-count (lock em `d9c72c5` ASCII puro vs 3 bytes U+2013 depois) + diff vazio no diagnóstico.
- **P1-4 feito** (README "Estado" atual). **P1-3 esclarecido:** `backlog.json` é gate anti-ativação do validator, não status store — não sincronizar.
- **Readiness P0 revalidada na `main` atual:** testes offline CAP-01 + recovery (`test_cap01_*`, `test_measure_recovery`) **44/44 PASS**. As janelas operacionais (CAP-01/backup/restore) continuam exigindo autorização e presença do proprietário — nada foi executado.

## TL;DR

- O projeto tem **559 arquivos versionados** (364 são o Source Pack intocado),
  14.203 linhas de Python, 48 PRs — **todas mergeadas exceto a #17 (draft)**.
- Dos **40 Work Orders de domínio**: **3 concluídos**, **4 em andamento**
  (só fatias offline; o aceite operacional continua aberto) e **33 não começados**.
- Tudo que foi mergeado até aqui é **offline/sintético**: `operational_tests_run: 0`,
  `enabled_agents: 0`, `qualified: 0` em todos os planos. Nenhum agente, skill,
  workflow, heartbeat ou Paperclip foi ativado em produção.
- As validações estruturais passam hoje (validator 7/7, registry, security, scan 0).
- O bloqueio real do projeto não é código: são **autorizações operacionais**
  (janelas, login do proprietário, grants) — issues #12/#13 — e uma **dívida de
  manutenção** (Context Lock stale na ponta da `main`, `backlog.json` zerado,
  `README.md` e topo do Checkpoint/Backlog desatualizados desde 2026-12-05).

## 1. Inventário do que existe

| Área | Conteúdo | Estado real |
|---|---|---|
| `sources/` (364 arq.) | 6 ZIPs + 5 planos extraídos + agent-pack | Preservado byte a byte (validator PASS). Validação apenas estrutural: `STRUCTURAL_VALIDATION_ONLY`, 0 testes operacionais |
| Catálogos | 105 agentes, 92 pacotes (`SPEC.md`), 1.110 atribuições, 1.071 competências, 316 cenários, 62 workflows, 35 telas | Planejados e travados por lock; **0 qualificados, 0 implementados, 0 ativos** |
| `workflow/` (18 arq.) | Contratos de eventos, ledger SQLite append-only, autorização, compiler/C12, quota evaluator, context-lock lifecycle | Offline, testado; explicitamente **não é dispatcher nem runtime** |
| `registry/` (15 arq.) | Compiler offline, locks de agentes, quarentena, provisionador dry-run, preview/reconcile/import rehearsal/setup rehearsal/batch preview (sintéticos) | Offline; zero writes em Paperclip |
| `security/` (16 arq.) | Autorização deny-by-default, approval HIGH_ASSURANCE, rede privada (descritores), SecretRef opaco, isolamento de workspace | Só contratos; HMAC é test-only, nonce em memória é test-only, sem adapter de identidade real |
| `scripts/` (23 arq.) | Validator, scanner, inventários read-only, scripts PowerShell Windows (start/stop/backup/restore), pacote CAP-01 (`scripts/infra/cap01/`), `measure_recovery.py` | Guardrails fail-closed bons; nenhum executado contra runtime nesta auditoria |
| `deploy/` (11 arq.) | Compose base/local/VPS, imagem pinada `2026.1117.0`, loopback `127.0.0.1:3100` | Contrato estático testado; CI nunca sobe Docker |
| CI | `.github/workflows/docs-validation.yml` (Linux + Windows `security-windows`) | Só em PR para `main`; sem deploy, sem Docker, sem rede |
| Governança | Branch protection, squash-only, Evidence em `evidence/`, locks em `locks/` | OK; repo segue **PUBLIC temporário** (produção deve ser privada) |

## 2. Validações executadas nesta auditoria (determinísticas, 2026-12-10)

| Comando | Resultado |
|---|---|
| `python scripts/validate_sources.py` | **PASS 7/7** — 6 ZIPs, 364 arquivos, 105/92/1110/1071/62/35, C12 preservado, 40 WOs sem duplicar |
| `python -m registry verify` | **PASS** — 105 agentes, 92 pacotes, 1.110 assignments, 105 intents, `runtime_writes=0` |
| `python -m security verify` | **PASS** — `default_deny=true`, rede offline, secrets opacos |
| `python scripts/security/scan_repository.py` | **PASS** — 559 arquivos, 0 findings |
| Todos os `*.json` versionados | **PASS** — parseiam sem erro |
| `python -m workflow verify` (estrito, na ponta da `main`) | **REJEITA** `CONTEXT_LOCK_MAIN_STALE` — esperado/fora do fluxo de PR; ver dívida P1-1 |
| `python -m workflow verify --state pr` (fora de PR) | REJEITA `CHECKPOINT_PR_HEAD_INVALID` — esperado fora do merge-ref |
| `python -m unittest discover -s tests -v` | **PASS — 323 testes OK em 866,6s** (exit 0, worktree limpo da `main`) |
| Marcadores `TODO/FIXME/placeholder/stub/TBD` no código | **0 ocorrências** em `workflow/ registry/ security/ scripts/ tests/ deploy/` |

Nota de método: a primeira execução da suíte nesta auditoria rodou por engano na
branch antiga `work/nle-wf-wo-001-int-pf-01-cp01` (200 testes, 26 falhas de lock
históricas daquela branch). Foi descartada e refeita sobre a `main` limpa — os
números acima são apenas da execução válida.

## 3. Estado dos 40 Work Orders

### 3.1 Concluídos (guarda-chuva encerrado)

| Ordem | WO | Evidência |
|---:|---|---|
| — | NLE-BOOTSTRAP-001 | PR #1 squash `301905a`, checkpoint promovido, B01–B08 PASS |
| 1 | NLE-INFRA-WO-001 | PR #3 squash `28a40b0`; runtime local healthy, claim e AC16 (Codex subscription) PASS — **histórico**; estado atual do host não revalidado |
| 2 | NLE-SR-WO-001 | PR #5 squash `126de4d`, AC01–AC07 PASS; registry offline 105/92/1110 (runtime sempre foi fora de escopo) |
| 4 | NLE-WF-WO-001 | DoD AC01–AC14 fechado, issue #18 encerrada, CP-01 promovido (PR #20), reconcile final (PRs #22–#24, #26), `verify-checkpoint` PASS |

### 3.2 Em andamento — fatias offline mergeadas, aceite operacional aberto

| Ordem | WO | Já mergeado (offline) | O que falta para fechar |
|---:|---|---|---|
| 3 | NLE-INFRA-WO-002 | CD-01 completo: contratos de segurança (PRs #7/#8) | Escopo vivo do guarda-chuva: rede privada real (ADR WireGuard **não ratificado**), identidade real, custódia de chaves de produção, SecretRef com provider — tudo continua gate aberto |
| 5 | NLE-INFRA-WO-003 (issue #12) | PREP-01 (PR #25), OPS-01 Fase A (PR #27), CAP-01 bundle/diag/launcher (PRs #29/#32/#33), recovery metrics (PR #30), `measure_recovery.py` | **Fase B inteira**: inventário sanitizado em janela, carga CAP-01, backup frio pós-login, restore isolado DB/vault, RPO/RTO medidos. 4 critérios da #12 = `NOT_RUN`. Tentativa CAP-01 já autorizada em 2026-12-04 terminou `ABORTED/NOT_PASS` (`DOCKER_COMMAND_FAILED`, origem `UNKNOWN`) |
| 6 | NLE-INFRA-WO-004 (issues #13/#14) | Provisioner (PR #34), candidate-validate (#42), agent-preview (#43), agent-reconcile sintético (#44), import-rehearsal (#45), import-contract (#46), setup-rehearsal (#47), setup-batch-preview (#48) | Reconciliação **viva** do Zeus (ID/adapter/modelo/workspace/grants por read-back), tarefa sintética sob demanda, cancelamento/desligamento do worker, conta sem privilégio admin. Achado: o importador nativo pede grant `tasks:assign` — meta "sem grants" reprovada no ensaio (AC04 da IMPORT-CONTRACT-01) |
| 7 | NLE-INFRA-WO-005 (issue #13) | Quota evaluator offline (PR #37) + CD-01 freshness overflow (PR #40) + CD-02 duplicate JSON fields (PR #41) + reanchors (PRs #35/#38/#39) | Fila/concorrência viva (1 LLM inicial), quota ao vivo, prova de bloqueio de fallback pago, comportamento com quota desconhecida/esgotada, 9Router (opcional, não decidido) |

Classificação cruzada com Jev (`jev_classify`, advisory): INFRA-001/002/003/004/005,
SR-002 e WF-002 com decisão `auto`; SR-001 e WF-001 ficaram `review`. A evidência
determinística (PR mergeada + ACs PASS) prevalece sobre o advisory, conforme a
política do repositório — SR-001 e WF-001 estão concluídos.

### 3.3 Não começados — 33 WOs (ordens 8–40)

Nenhum tem Work Order, código ou evidência no repositório além da linha do backlog.
Ordem e dependência são as de `docs/Backlog.md` — **não paralelizar ativação**:

| Ordens | Família | Escopo |
|---|---|---|
| 8 | NLE-SR-WO-002 | 12 pacotes centrais reais (hoje só `SPEC.md`), harness, tool gateway |
| 9–15 | NLE-INT-WO-001..006 + NLE-INFRA-WO-006 | Intelligence Hub: schemas/ACL/fixtures → ingestão/embeddings → RAG/Context Pack → grafo temporal → memória/learning → evaluation/FinOps; recursos |
| 16 | NLE-CC-WO-001 | Preflight SDK (plugin vs sidecar), design system |
| 17–21 | NLE-SR-WO-003..007 | Skills piloto por domínio (engenharia/gov, comercial, digital, corporativo, Web3/finanças em laboratório) — **pré-requisito da ordem 22** |
| 22 | NLE-WF-WO-002 | Dispatcher Paperclip + piloto GOV/SEC/FIN (resolve na prática os 5 C12 dispatch-only) |
| 23 | NLE-CC-WO-002 | Shell, dashboard, ZEUS, integração nativa |
| 24–31 | NLE-WF-WO-003..007 + NLE-CC-WO-003..005 | Software Factory, pesquisa/B2B/CRM, e-books/checkout, paid media read-only, finanças/paper trading, telas 35 |
| 32–35 | NLE-INT-WO-007, NLE-CC-WO-006, NLE-INFRA-WO-007, NLE-CC-WO-007 | Bindings completos 105/92/62, Intelligence Center, monitoramento/restore, segurança/aprovações/mobile |
| 36–40 | NLE-SR-WO-008, NLE-WF-WO-008, NLE-INT-WO-008, NLE-INFRA-WO-008, NLE-CC-WO-008 | Qualificação total: 105 agentes, 62 workflows ponta a ponta, red team INT, rollout controlado, release gate UI |

Release v1.0 (DoD D01–D08) só após as ordens 1–40; deploy de produção privado é
autorização separada. Trading real, mainnet, saques, APIs pagas: **fora de escopo**.

### 3.4 Issues abertas (acompanhamento)

| Issue | Cobre | Estado |
|---|---|---|
| #11 | Prontidão Windows / visão geral | Aberta; checklist reflete 2026-12-03 (desatualizada) |
| #12 | INFRA-WO-003 operacional | **Aberta, 4/4 critérios `NOT_RUN`** |
| #13 | INFRA-WO-004/005 vivo | Aberta; 0/4 critérios provados em runtime |
| #14 | SR: provisionar/qualificar 105 agentes | Aberta; só preparação offline (PRs #42–#48) |
| #15 | WF: dispatcher + 62 workflows | Aberta; nenhuma fatia viva começada |
| #16 | INT + CC + rollout + v1.0 | Aberta; nenhuma ordem 9–40 começada |
| PR #17 | Plano de prontidão local (1 arquivo) | **Draft desde a base antiga**; `docs/Local-Readiness-Plan.md` existe só nessa branch |

## 4. TODO mestre (faça nesta ordem)

Marcar `[x]` só com evidência no GitHub (PR mergeada, run verde no SHA exato,
read-back). Nada aqui autoriza runtime por si só.

### P0 — Decisões e autorizações do proprietário (bloqueia todo o resto operacional)

- [x] P0-1 Janelas da Fase B do INFRA-WO-003 AUTORIZADAS pelo proprietário (2026-12-10, uma por ação; gates do OPS-01 intactos) da Fase B do INFRA-WO-003, **uma por ação**:
      CAP-01 (janela integral ≥35 min), backup (parada+retorno), restore isolado.
      Sem isso, #12 não sai de `NOT_RUN`. Operador, janela BRT, SHA revisado, canal de aborto.
- [ ] P0-2 Resolver backup de segredos: o ZIP de backup **exclui** `secrets/paperclip.env`;
      hoje o método protegido de recuperação dessa config é `UNKNOWN`. Confirmar método
      separado fora do Git antes de qualquer backup "completo".
- [x] P0-3 Grant `tasks:assign` DECIDIDO (delegado ao executor): caminho padrão = fluxo setup/rascunho sem grants; contratação com grant só por lote com aprovação explícita — ver `docs/Owner-Decisions-2026-12-10.md` que o importador nativo concede a agentes
      novos (achado IMPORT-CONTRACT-01 AC04): aceitar com justificativa, ou usar só o
      fluxo `setupOnly`/rascunho (PR #47) que pula grants.
- [x] P0-4 ADRs DECIDIDAS (delegado ao executor): WireGuard ratificado como direção; custódia via vault/SecretRef (mecanismo no preflight INFRA-004, fail-closed até lá); identidade nativa Paperclip como fonte de verdade — ver `docs/Owner-Decisions-2026-12-10.md`. Ratificação de direção não autoriza deploy.
- [x] P0-5 Repo público temporário MANTIDO por decisão do proprietário (2026-12-10) sob NLE-ADR-BOOT-007; conversão para privado segue gate pré-produção; billing `UNVERIFIED`.
- [x] P0-6 9Router NÃO adotado neste ciclo; teto US$0 mantido (decisão registrada em `docs/Owner-Decisions-2026-12-10.md`).

### P1 — Dívida de manutenção (barata, destrava confiança; fazer antes de nova fatia)

- [x] P1-1 Reancorar o Context Lock compartilhado (feito via PRs #51/#54/#55 + este reanchor pós-promoção) `locks/NLE-WF-WO-001-context-lock.json`
      na ponta atual da `main` (padrão PR #38/PR39): hoje `workflow verify` estrito rejeita
      com `CONTEXT_LOCK_MAIN_STALE` na ponta (a suíte passa porque usa fixtures sintéticas
      e o gate de PR é escopado). Sem reanchor periódico, o estado "verificado" da `main`
      fica ambíguo. Preservar fingerprints e o objeto `checkpoint_promotion`.
- [x] P1-2 Atualizar topo de `docs/Checkpoint.md`/`docs/Backlog.md` — feito na promoção CP-RECONCILE-004 (PR #55): PRs #36–#54, INFRA-003/004/005 e esta auditoria registrados; `verify-checkpoint` CHECKPOINT_PROMOTED.
- [ ] P1-3 **Não** "sincronizar" `docs/backlog.json` mudando status: o validator exige
      `NOT_STARTED` nos 40 itens (`scripts/validate_sources.py:114`, teste
      `test_unapproved_activation`) — é um gate anti-ativação da era bootstrap, não um
      status store. A correção correta é documentar isso (feito aqui em §5) ou, se um dia
      houver store de status, trocar validator+teste juntos em WO próprio.
- [x] P1-4 Reescrever a seção "Estado CD-03" do `README.md` — feito neste incremento
      (seção "Estado" atual, CD-03 preservado como histórico em `evidence/`).
- [ ] P1-5 Registrar no `docs/Decisions-Ledger.md`/índice as aprovações já executadas
      (INFRA-002, WF-001, fatias INFRA-003/004/005) distinguindo "aprovado offline" de
      "ratificado para runtime".
- [x] P1-6 Resolver a PR #17 — fechada como superseded por esta auditoria (PR #49); conteúdo recuperável no histórico da PR. Pendência restante: atualizar o corpo da issue #11 (hoje cita o plano antigo) — ação de issue, sem código.
- [x] P1-7 Higiene Git (remoto): 41 branches remotas órfãs deletadas (restou só `main`). A checkout local principal segue na branch antiga `6b80e62` com 351 "modificados" fantasma (blob idêntico, diff vazio) — atualizar quando o proprietário retomar nela; worktrees locais de sessões antigas não foram removidos.
- [ ] P1-8 Remover `__pycache__` locais não versionados das checkouts (ruído em scans/results).

### P2 — NLE-INFRA-WO-003 operacional (issue #12; exige P0-1/P0-2)

- [x] P2-1 Janela CAP-01 executada em 2026-12-10 (autorizada): baseline 5 min →
      carga sintética 10 min → limpeza confirmada. **FIXTURE_COMPLETED** exit 0,
      pico 279 MiB/512, escritos 178,8 MiB/256, Paperclip healthy em todas as amostras.
      Evidência sanitizada: `evidence/NLE-INFRA-WO-003-CAP01-20261210-EVIDENCE.md`.
      (A tentativa de 2026-12-04 abortou com `DOCKER_COMMAND_FAILED` antes da carga.)
- [ ] P2-2 Inventário sanitizado no host (versões, digest, loopback, persistência, RAM/disco,
      cgroup `memory.current/max/peak`) vinculado a host+momento; sem segredos no Git.
- [ ] P2-3 Backup frio pós-login (login só do proprietário), destino BitLocker comprovado,
      parada limpa, manifesto/hash, reinício e read-back de health da origem.
- [ ] P2-4 Restore em destino isolado novo/vazio: integridade DB/vault/schema + health
      (extração de ZIP sozinha não conta; `RESTORE_OK` foi removido de propósito no OPS-01).
- [ ] P2-5 Medir RPO observado (alvo 24 h) e RTO observado (alvo 4 h) com timestamps reais
      via `scripts/infra/measure_recovery.py` (hoje só validado com sintéticos).
- [ ] P2-6 Evidence Bundle sanitizado + auditoria independente do SHA operacional +
      checkpoint; só então fechar a #12 e liberar a ordem 6 (INFRA-004 vivo).

### P3 — NLE-INFRA-WO-004/005 vivo (issue #13; exige P2-6)

- [ ] P3-1 Reconciliar o Zeus **vivo** (`NLE-ZEUS-CEO`): read-back de ID, adapter, modelo,
      workspace, conexão gerenciada; provar grants mínimos e rejeição fora de escopo.
- [ ] P3-2 Tarefa sintética sob demanda de ponta a ponta: identidade efetiva, trilha,
      cancelamento, desligamento do worker, isolamento, conta sem admin.
- [ ] P3-3 Aplicar lote piloto pausado (prévia da PR #48 vira comando só após P0-3),
      conferir cada ID no painel/API, repetição sem duplicata (`skip`).
- [ ] P3-4 Fila/concorrência viva: 1 LLM inicial, leases/fencing sob carga real sintética.
- [ ] P3-5 Quota ao vivo: classificar desconhecida/stale/esgotada em runtime; provar
      bloqueio de fallback pago (70%/90% da Architecture) com evidência, não só evaluator.

### P4 — Fundação que falta (ordens 8–15)

- [ ] P4-1 SR-WO-002: transformar os 12 pacotes core de `SPEC.md` em pacotes reais
      versionados com testes/licenças/hashes; harness + tool gateway.
- [ ] P4-2 INT-WO-001: schemas foundation, ACL, adapters, fixtures.
- [ ] P4-3 INFRA-WO-006: recursos do Intelligence Hub/Registry dimensionados com medição.
- [ ] P4-4 INT-WO-002: ingestão com proveniência/retenção; embeddings (decidir recurso/local).
- [ ] P4-5 INT-WO-003: RAG híbrido + Context Pack. INT-WO-004: grafo temporal + ACL de caminhos.
- [ ] P4-6 INT-WO-005: memória/feedback/evolução de skills com gates. INT-WO-006: evaluation/FinOps/benchmarks.

### P5 — Command Center preflight (ordem 16)

- [ ] P5-1 CC-WO-001: decisão SDK plugin vs sidecar registrada; design system sobre as 35 telas.

### P6 — Skills piloto (ordens 17–21, pré-requisito do dispatcher)

- [ ] P6-1 SR-WO-003 eng/governança; SR-WO-004 comercial/marketing; SR-WO-005 digital/checkout mock;
      SR-WO-006 corporativo/pesquisa/segurança; SR-WO-007 Web3/finanças **só em laboratório**.
      Qualificar só os agentes dos pilotos; os 105 completos só na ordem 36.

### P7 — Piloto vivo (ordens 22–23)

- [ ] P7-1 WF-WO-002: dispatcher sobre APIs/eventos Paperclip (ledger da WF-001 já existe),
      piloto GOV/SEC/FIN-03 com tarefa↔identidade↔projeto↔aprovação↔política↔ledger;
      deduplicação, cancelamento, restart, lease/fencing, efeito desconhecido; C12 mantido dispatch-only.
- [ ] P7-2 CC-WO-002: shell/dashboard/ZEUS sobre a integração nativa provada.

### P8 — Domínios (ordens 24–31)

- [ ] P8-1 WF-WO-003 Software Factory (GitHub teste); WF-WO-004 pesquisa/B2B/CRM orgânico mock;
      WF-WO-005 e-books/checkout/conciliação (dinheiro só simulado); WF-WO-006 paid media read-only/dry-run;
      WF-WO-007 finanças corporativas + paper trading. Telas correspondentes em CC-WO-003/004/005.

### P9 — Integração e qualificação final (ordens 32–40)

- [ ] P9-1 INT-WO-007 bindings 105/92/62; CC-WO-006 Intelligence Center; INFRA-WO-007
      monitoramento/restore contínuo; CC-WO-007 infra/security/aprovações/mobile.
- [ ] P9-2 SR-WO-008: qualificar os 105 agentes + rollback por lote; reconciliar
      1.110 atribuições e cobertura das 1.071 competências; cenários SR01–SR06.
- [ ] P9-3 WF-WO-008: 62 cenários específicos + ≥372 instâncias comuns, gates G01–G05, rollback.
- [ ] P9-4 INT-WO-008 red team/recovery; INFRA-WO-008 rollout controlado; CC-WO-008 release gate UI.
- [ ] P9-5 DoD v1.0 D01–D08 conferido item a item; somente então pedir autorização de
      deploy privado de produção (separada) + smoke/read-back + checkpoint final.

## 5. Contradições e dívidas de documentação encontradas

1. `README.md` (raiz) descreve CD-03: "PR #1 draft", "Round 2 PENDING", "merge NÃO AUTORIZADO" — superado pelo CD-04/PR #1 mergeada.
2. `docs/backlog.json`: 40/40 `NOT_STARTED`, incluindo WOs concluídos.
3. `docs/Checkpoint.md`/`docs/Backlog.md`: topo em 2026-12-05; PRs #36–#48 não registradas.
4. Locks históricos de INFRA-001/SR-001/INFRA-002/WF-001 foram escritos pré-merge e nunca
   refrescados (campos `next_action` obsoletos); o estado real vive no Checkpoint.
5. `docs/Decisions-Ledger.md` termina na era SR-001; INFRA-002/WF/infra fatias não constam.
6. Issue #11 desatualizada desde 2026-12-03 e aponta para plano que só existe na PR #17 draft.
7. Evidência formal de auditoria de INFRA-002 no HEAD exato do merge repousa em revisão
   registrada em conversa (sem artefato formal no GitHub) — proveniência mais fraca que a dos demais WOs.

## 6. Riscos permanentes (não são TODO, são limites)

- Repo **público temporário**: nada de dados de clientes/segredos; converter para privado antes de produção.
- C12: os 5 workflows dispatch-only (`GOV-03`, `QNT-01/02/03/05`) **nunca** executam via dispatcher até o WF-WO-002 provar o contrário.
- HMAC test-only e nonce em memória (security) não servem para produção; o nonce durável vive no ledger do workflow.
- Traversal/UNC/hardlink/TOCTOU do registry: regressões existem, fuzzing não é exaustivo.
- Backup pré-auth antigo não prova recuperação do estado autenticado atual (ver P0-2/P2-3).
- Cobertura: planos-fonte são `STRUCTURAL_ONLY` — evidência estrutural nunca substitui execução operacional.

## 7. Como usar este arquivo

1. Antes de abrir qualquer PR nova: ler P0/P1; se a tarefa é operacional, ela está em P2/P3 e exige autorização nova.
2. Ao concluir um item: marcar `[x]`, linkar PR/run evidência e atualizar `docs/Checkpoint.md`
   no mesmo incremento (com lock reancorado, P1-1), senão este arquivo volta a mentir.
3. A fonte de verdade continua sendo Git + CI + evidência; este TODO é o mapa, não o território.
