# NLE-INFRA-WO-003/PREP-01 — preparação offline de recuperação

**Classificação:** NECESSARY
**Risco deste incremento:** STANDARD; a qualificação operacional pai permanece HIGH_ASSURANCE.
**Base:** f43f7c6f39cd341a891daa0e423b3c0a5b2678c4
**Issue existente:** #12 — NLE-INFRA-WO-003 · Provar recuperação do Paperclip e capacidade do Windows
**Modo:** documentação e desenho de fixture sintética; sem acesso ao host ou runtime.

## OBJECTIVE

Preparar, de forma offline e reproduzível, o plano de qualificação de recuperação e capacidade do NLE-INFRA-WO-003. O pacote define evidências necessárias, sequência futura, fixture inerte, critérios de parada, revisão e autorização para uma eventual etapa operacional. Reancorar o Context Lock estrito compartilhado no main promovido para que PRs comuns voltem a validar sem tratar o manifesto de promoção herdado como uma nova promoção. Não executa nem satisfaz os critérios operacionais da issue #12.

## CONTEXT

- A main foi lida de volta em f43f7c6f39cd341a891daa0e423b3c0a5b2678c4 após a promoção do checkpoint do NLE-WF-WO-001; verify-checkpoint retornou CHECKPOINT_PROMOTED, STRUCTURAL_ONLY e external_approval_verified=false.
- A issue #18 está fechada com a matriz dos 14 critérios do Work Order pai e dos nove critérios da issue ligada aos SHAs de implementação e integração.
- A issue #12 já existe e contém os quatro critérios operacionais do NLE-INFRA-WO-003. Este incremento a reutiliza; não cria issue duplicada nem marca seus critérios como atendidos.
- A primeira execução da CI desta preparação falhou em Linux e Windows com CONTEXT_LOCK_MAIN_STALE: o Context Lock compartilhado ainda tinha base cc028636, enquanto main já estava em f43f7c6. A correção reancora o baseline e seus fingerprints em f43f7c6; o objeto checkpoint_promotion herdado fica intacto para que PRs comuns continuem no caminho estrito.
- As fontes arquiteturais declaram targets e capacidades planejadas. Valores do runtime e medições históricas não serão tratados como estado atual sem leitura futura autorizada.

## SCOPE

- Este Work Order de preparação e seu Context Lock.
- Reancoragem do locks/NLE-WF-WO-001-context-lock.json compartilhado para o main promovido, preservando em Git o estado anterior e sem alterar o código do workflow.
- Matriz ligando cada um dos quatro critérios da issue #12 às evidências futuras necessárias e ao estado atual NOT_RUN.
- Desenho de uma fixture sintética inerte e do método para validar integridade, isolamento de restore, redaction e rollback sem tocar dados reais.
- Sequência de runbook futuro para consistência, parada, backup, restore isolado, retorno e evidência, sem execução operacional.
- Plano de captura de capacidade com campos explícitos para versões, RAM, disco e folga, mantendo todos os valores do host como UNKNOWN/NOT_RUN nesta etapa.
- Procedimento futuro para medir RPO 24 h e RTO 4 h, sem alegar que qualquer alvo foi medido.

## OUT OF SCOPE

- Inspecionar Windows, Docker, WSL2, containers, Paperclip, PostgreSQL, vault, processos, logs, arquivos ou recursos atuais do host.
- Criar, parar, reiniciar, autenticar, copiar ou alterar qualquer instância local de Paperclip.
- Fazer backup ou restore de banco, vault, identidade, assinatura ou estado real; abrir ou extrair backups existentes.
- Ler credenciais, tokens, arquivos de configuração privados ou dados pessoais.
- VPS, SSH, rede externa, deploy, ativação de agente, skill, heartbeat ou workflow, chamada de modelo, efeito real, exploração de vulnerabilidade ou despesa.
- Marcar os critérios de operação da issue #12 como PASS. Esta preparação não substitui a janela operacional nem a autorização futura.

## FILES AND SOURCES TO READ

- docs/Checkpoint.md, docs/Decisions-Ledger.md, docs/Scope.md, docs/Definition-of-Done.md, docs/Architecture.md, docs/Requirements.md, docs/Security.md e docs/Backlog.md.
- work-orders/NLE-INFRA-WO-001.md e work-orders/NLE-INFRA-WO-002.md.
- sources/NexLabs_Infrastructure_Plan/README.md, runtime-policy.json, infra-qualification.json e source-lock.json.
- locks/source-lock.json, locks/NLE-WF-WO-001-context-lock.json e issue #12 como registro externo do aceite operacional.
- workflow/context_lock.py e workflow/__main__.py para comprovar por leitura o comportamento estrito de PR comum; nenhum código será alterado.

## REQUIREMENTS AND ARCHITECTURE RULES

1. Preservar NLE-ADR-INFRA-011 LOCAL FIRST: o trabalho futuro de recuperação se aplica à instalação Windows já existente; não autoriza VPS ou deploy.
2. Separar evidência de planejamento, fixture sintética, execução operacional e read-back. Somente a execução futura e seu read-back podem comprovar backup, restore, health, capacidade ou RPO/RTO reais.
3. Tratar UNKNOWN e NOT_RUN explicitamente; não converter ausência de leitura em zero, PASS ou resultado estimado.
4. A fixture será inerte: identidade claramente falsa, banco minúsculo descartável e marcador de vault sem segredo nem valor reutilizável. Nenhum caminho, chave ou arquivo real pode ser copiado para a fixture.
5. O método futuro de restore deve exigir destino novo, isolado e vazio; validar manifest e hashes antes/depois; nunca iniciar cópia com credenciais reais; definir limpeza somente para artefatos de fixture verificados como descartáveis.
6. O plano de capacidade usará os targets publicados apenas como limites de projeto. A coleta real de RAM/disco/versões e qualquer teste de carga ficam NOT_RUN e exigem autorização específica antes da execução.
7. RPO 24 h e RTO 4 h são alvos da issue #12, não resultados. A evidência futura deve registrar timestamps e interrupções observadas sem expor dados sensíveis.
8. Não adicionar dependências, credenciais, configuração de serviço, artefatos executáveis, alterações em runtime ou gasto.
9. Atualizar no Context Lock compartilhado base, árvore, head de captura e mapas SHA-256/Git blob para refletir exatamente f43f7c6. Preservar sem alteração o objeto checkpoint_promotion histórico; a seleção de PR comum deve permanecer estrita. Não remover verificações nem reescrever histórico.

## CONTRATO DA FIXTURE SINTÉTICA

- O pacote futuro usa somente três arquivos JSON pequenos: manifest, estado de banco fictício e marcador de vault fictício.
- O manifest declara explicitamente fixture-only, versão do formato, timestamp UTC fixo, lista ordenada de caminhos relativos e SHA-256 de cada arquivo.
- O estado fictício contém no máximo três registros sob tenant sintético, sem copiar tabelas, IDs, nomes, tokens ou estrutura privada do Paperclip.
- O marcador de vault contém apenas uma referência falsa e a string SYNTHETIC-NO-CREDENTIAL; não representa nem permite recuperar segredo.
- A validação futura confere paths relativos, hashes, contagem de registros e recusa reparse/symlink, destino existente ou caminho fora do diretório temporário isolado.
- Essa fixture valida apenas integridade e isolamento do método. Não prova compatibilidade de backup, banco, vault ou restore com Paperclip/PostgreSQL real.

## RUNBOOK FUTURO (PLANEJAMENTO, NÃO EXECUTAR NESTE WO)

Qualquer execução requer um Work Order operacional aprovado, Context Lock novo, operador nomeado, autorização do proprietário e janela aprovada. Esta sequência não concede essas autorizações nem deve ser executada durante o PREP-01:

1. **Ponto de consistência:** registrar em UTC a referência do backup recuperável mais recente, o início da janela e o estado de saúde observado pela pessoa autorizada. Não copiar dados nesta etapa.
2. **Preflight:** confirmar por fonte autorizada a instância de origem, o destino protegido, o método documentado de parada/retorno e a ausência de caminhos ambíguos. Se qualquer item for UNKNOWN, parar.
3. **Parada limpa:** o operador autorizado encerra a instância pelo procedimento aprovado, sem remover volumes. Se a parada falhar ou houver escrita pendente, não iniciar o backup frio.
4. **Backup frio:** criar a cópia protegida dos componentes mínimos aprovados, gerar manifesto e SHA-256, reler o hash e confirmar igualdade. Nunca registrar valores de segredos ou conteúdo privado no Evidence Bundle.
5. **Retorno da origem:** reiniciar a instância original pelo procedimento aprovado e verificar health e persistência. Se falhar, parar a qualificação e preservar a origem para recuperação autorizada.
6. **Restore isolado:** somente com autorização específica, usar destino novo, vazio e isolado; bloquear tráfego externo, credenciais reais, agentes, workflows e efeitos. Validar hashes e consistência do estado restaurado sem substituir a origem.
7. **Rollback/parada:** em qualquer divergência, interromper o teste, manter a origem intacta e registrar o motivo. Não apagar backup real automaticamente; qualquer limpeza posterior exige escopo aprovado e destino comprovadamente descartável.
8. **Evidência e revisão:** registrar tempos UTC, checksums, resultados PASS/FAIL/UNKNOWN, limites e desvios em forma sanitizada; exigir auditor independente antes do aceite operacional e do checkpoint.

## ESQUEMA DE EVIDÊNCIA DE CAPACIDADE (SEM COLETA NESTE WO)

| Campo futuro | Fonte autorizada | Unidade/critério | Estado nesta preparação |
|---|---|---|---|
| Windows, Docker Desktop, WSL2, Paperclip e digest da imagem | Inventário local read-only aprovado e metadados da imagem | Versão/build exatos e digest imutável; bind/persistência registrados sem valores privados | UNKNOWN / NOT_RUN |
| RAM total e disponível no início e no pico do cenário aprovado | Coleta local sanitizada e cenário sintético controlado do WO operacional | MiB; comparar com INFRA-Q02 (`MemAvailable >= 2 GiB`) e caps candidatos publicados | UNKNOWN / NOT_RUN |
| Espaço total/livre no volume e crescimento observado | Coleta local sanitizada antes/depois da janela aprovada | GiB; comparar com os caps candidatos de crescimento em `runtime-policy.json` e preservar espaço dos serviços existentes | UNKNOWN / NOT_RUN |
| Folga RAM/disco e decisão de capacidade | Valores medidos acima, limites de `Architecture.md` e `runtime-policy.json` | Registrar valor medido, limite aplicado, cálculo, timestamp e serviços existentes; sem extrapolar capacidade por ausência de dado | UNKNOWN / NOT_RUN |

Os caps publicados são limites de projeto, não medições nem promessa de capacidade. O inventário real e os serviços existentes prevalecem. Não executar carga, leitura de host, Docker, WSL2 ou Paperclip durante o PREP-01.

## MÉTODO FUTURO PARA RPO/RTO (NÃO MEDIDO)

- **RPO observado (horas):** diferença entre o instante UTC da falha declarada e o timestamp do último ponto de dados comprovadamente recuperável. Comparar com o alvo de 24 h.
- **RTO observado (horas):** diferença entre o instante UTC em que a indisponibilidade foi declarada e o instante em que a restauração passou os checks de integridade e health aprovados. Comparar com o alvo de 4 h.
- Registrar timestamps de origem, cálculo, relógio/fuso, interrupções e evidência de cada extremo. Se a recuperação não concluir dentro do alvo, reportar FAIL com duração observada; nunca inferir PASS por planejamento.
- Nesta preparação, ambos permanecem NOT_RUN; os alvos de 24 h e 4 h não são resultados.

## CONSTRAINTS

Somente trabalho offline e sintético; US$0. Nenhuma leitura ou escrita no host/runtime, nenhum efeito externo e nenhuma ativação. A autorização desta preparação não inclui operações de backup, restore, restart, health check ou coleta de capacidade reais. Essas ações exigem Work Order operacional aprovado, janela e autorização explícita separada.

## ACCEPTANCE CRITERIA

- **AC01 — Source Check e Context Lock:** os dois locks capturam base/tree iguais ao main f43f7c6; os mapas do Context Lock compartilhado são recalculados do Git e o manifesto histórico permanece byte a byte igual; fontes críticas e source-lock fingerprinted; Source Pack de 364 arquivos; nenhum estado do host foi consultado.
- **AC02 — Matriz da issue #12:** cada um dos quatro critérios tem evidência futura definida, responsável/gate, status NOT_RUN e regra para não fechar a issue durante a preparação.
- **AC03 — Fixture sintética:** especificação suficiente para produzir e validar cenário inerte de backup/restore, com dados falsos, destino isolado e hashes determinísticos; sem segredo ou referência a dados reais.
- **AC04 — Runbook de recuperação:** sequência futura cobre ponto de consistência, parada limpa autorizada, backup, checksum, restauração isolada, validação, rollback e evidência redigida; nenhum passo operacional é executado neste incremento.
- **AC05 — Capacidade:** esquema de evidência e fonte futura para versões, RAM, disco e folga definidos; valores atuais permanecem UNKNOWN/NOT_RUN.
- **AC06 — RPO/RTO:** procedimento futuro documenta como medir os targets de 24 h e 4 h e como reportar falha; não registra medição presente.
- **AC07 — Limites e autorização:** pacote declara US$0, dados sintéticos, zero operações reais e bloqueio explícito de qualquer etapa operacional sem autorização separada.
- **AC08 — Integração:** PR com diff limitado ao Work Order, Context Lock PREP-01 e reancoragem do Context Lock compartilhado; CI estrito Linux/Windows e scanners obrigatórios verdes, revisão independente do SHA exato e squash protegido sem bypass.

## MAPEAMENTO DO ACEITE DA ISSUE #12

| Critério da issue #12 | Evidência necessária para o NLE-INFRA-WO-003 operacional | Responsável futuro e gate | Estado depois de PREP-01 |
|---|---|---|---|
| 1. Inventário Paperclip/Docker/WSL2, digest, loopback, persistência e folga de RAM/disco | Relatório sanitizado da coleta autorizada, vinculado ao host e ao momento; registrar versões/digest, bind loopback, persistência e comparar capacidade com os limites publicados | Operador local autorizado; gate de escopo read-only aprovado, origem/digest identificados e relatório sanitizado | NOT_RUN; este incremento define somente os campos e a regra de coleta |
| 2. Backup frio após autenticação, parada limpa, hash, reinício e health | Registro autorizado da sequência, manifesto/hash, estado pré/pós e evidência de health sem segredo ou log privado | Operador nomeado e janela aprovada pelo proprietário; gate de parada limpa, hash verificado e health da origem após retorno | NOT_RUN; não autenticar, parar, reiniciar ou copiar runtime |
| 3. Restore isolado, integridade do banco/vault, RPO 24 h, RTO 4 h e retorno | Resultado do restore em destino isolado, checksums, timestamps medidos e procedimento de retorno aprovado | Operador autorizado e revisor independente; gate de destino novo/vazio/isolado, integridade e efeitos externos negados | NOT_RUN; targets não são medições e nenhum backup será aberto |
| 4. Evidência sanitizada e auditoria independente | Evidence Bundle do WO operacional, revisão do SHA exato, gates, checkpoint e read-back | Auditor independente do executor; gate de evidência sanitizada, aceite operacional e read-back do checkpoint antes de fechar a issue | NOT_RUN para operação; PREP-01 recebe sua própria CI e auditoria, mas não libera a ordem seguinte |

## TESTS AND GATES

- Revisar hashes SHA-256 e Git blob do conjunto de fontes registradas no Context Lock.
- Conferir diff e modos de arquivo; nenhum caminho fora do escopo.
- Confirmar que verify/compile/C12/dry-run passam pelo caminho estrito de PR comum e que o manifesto de promoção herdado não é classificado como novo delta.
- Actions Linux/Windows, SonarCloud, Socket Alerts/Project e ECC enforce na PR final; auditoria independente HIGH_ASSURANCE do SHA exato.
- Não executar testes de recuperação, comandos de host, Docker, Paperclip ou PowerShell operacional neste incremento.

## DELIVERABLES

Work Order de preparação, Context Lock novo, Context Lock compartilhado reancorado, matriz da issue #12 e PR revisável. Ao concluir este PREP-01, a issue #12 continua aberta e as quatro verificações operacionais continuam NOT_RUN. A próxima etapa operacional só pode começar após aprovação deste pacote, nova Context Lock, Work Order operacional e autorização explícita.

## REVIEW FORMAT

Registrar TASK_ID, base/head/tree, hashes de fontes, arquivos e modos alterados, matriz AC01–AC08, estado dos quatro critérios da issue #12, CI/scanners, revisão independente, riscos e veredito APPROVED / CORRECTION REQUIRED / BLOCKED. Distinguir plano, fixture sintética, execução e prova operacional.

## STOP CONDITION

Parar se o base ou fonte crítica mudar, a issue #12 for alterada sem reconciliação, surgir caminho fora do escopo, o plano exigir acesso ao host/runtime ou dados reais, houver segredo, custo, rede, efeito ou ativação, qualquer gate falhar, ou a revisão independente faltar. Não fechar issue #12 nem alegar recuperação/capacidade comprovadas neste incremento.
