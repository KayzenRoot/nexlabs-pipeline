# NLE-INFRA-WO-003/PREP-01 — preparação offline de recuperação

**Classificação:** NECESSARY
**Risco deste incremento:** STANDARD; a qualificação operacional pai permanece HIGH_ASSURANCE.
**Base:** f43f7c6f39cd341a891daa0e423b3c0a5b2678c4
**Issue existente:** #12 — NLE-INFRA-WO-003 · Provar recuperação do Paperclip e capacidade do Windows
**Modo:** documentação e desenho de fixture sintética; sem acesso ao host ou runtime.

## OBJECTIVE

Preparar, de forma offline e reproduzível, o plano de qualificação de recuperação e capacidade do NLE-INFRA-WO-003. O pacote define evidências necessárias, sequência futura, fixture inerte, critérios de parada, revisão e autorização para uma eventual etapa operacional. Não executa nem satisfaz os critérios operacionais da issue #12.

## CONTEXT

- A main foi lida de volta em f43f7c6f39cd341a891daa0e423b3c0a5b2678c4 após a promoção do checkpoint do NLE-WF-WO-001; verify-checkpoint retornou CHECKPOINT_PROMOTED, STRUCTURAL_ONLY e external_approval_verified=false.
- A issue #18 está fechada com a matriz dos 14 critérios do Work Order pai e dos nove critérios da issue ligada aos SHAs de implementação e integração.
- A issue #12 já existe e contém os quatro critérios operacionais do NLE-INFRA-WO-003. Este incremento a reutiliza; não cria issue duplicada nem marca seus critérios como atendidos.
- As fontes arquiteturais declaram targets e capacidades planejadas. Valores do runtime e medições históricas não serão tratados como estado atual sem leitura futura autorizada.

## SCOPE

- Este Work Order de preparação e seu Context Lock.
- Matriz ligando cada um dos quatro critérios da issue #12 às evidências futuras necessárias e ao estado atual NOT_RUN.
- Desenho de uma fixture sintética inerte e do método para validar integridade, isolamento de restore, redaction e rollback sem tocar dados reais.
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
- locks/source-lock.json e issue #12 como registro externo do aceite operacional.

## REQUIREMENTS AND ARCHITECTURE RULES

1. Preservar NLE-ADR-INFRA-011 LOCAL FIRST: o trabalho futuro de recuperação se aplica à instalação Windows já existente; não autoriza VPS ou deploy.
2. Separar evidência de planejamento, fixture sintética, execução operacional e read-back. Somente a execução futura e seu read-back podem comprovar backup, restore, health, capacidade ou RPO/RTO reais.
3. Tratar UNKNOWN e NOT_RUN explicitamente; não converter ausência de leitura em zero, PASS ou resultado estimado.
4. A fixture será inerte: identidade claramente falsa, banco minúsculo descartável e marcador de vault sem segredo nem valor reutilizável. Nenhum caminho, chave ou arquivo real pode ser copiado para a fixture.
5. O método futuro de restore deve exigir destino novo, isolado e vazio; validar manifest e hashes antes/depois; nunca iniciar cópia com credenciais reais; definir limpeza somente para artefatos de fixture verificados como descartáveis.
6. O plano de capacidade usará os targets publicados apenas como limites de projeto. A coleta real de RAM/disco/versões e qualquer teste de carga ficam NOT_RUN e exigem autorização específica antes da execução.
7. RPO 24 h e RTO 4 h são alvos da issue #12, não resultados. A evidência futura deve registrar timestamps e interrupções observadas sem expor dados sensíveis.
8. Não adicionar dependências, credenciais, configuração de serviço, artefatos executáveis, alterações em runtime ou gasto.

## CONTRATO DA FIXTURE SINTÉTICA

- O pacote futuro usa somente três arquivos JSON pequenos: manifest, estado de banco fictício e marcador de vault fictício.
- O manifest declara explicitamente fixture-only, versão do formato, timestamp UTC fixo, lista ordenada de caminhos relativos e SHA-256 de cada arquivo.
- O estado fictício contém no máximo três registros sob tenant sintético, sem copiar tabelas, IDs, nomes, tokens ou estrutura privada do Paperclip.
- O marcador de vault contém apenas uma referência falsa e a string SYNTHETIC-NO-CREDENTIAL; não representa nem permite recuperar segredo.
- A validação futura confere paths relativos, hashes, contagem de registros e recusa reparse/symlink, destino existente ou caminho fora do diretório temporário isolado.
- Essa fixture valida apenas integridade e isolamento do método. Não prova compatibilidade de backup, banco, vault ou restore com Paperclip/PostgreSQL real.

## CONSTRAINTS

Somente trabalho offline e sintético; US$0. Nenhuma leitura ou escrita no host/runtime, nenhum efeito externo e nenhuma ativação. A autorização desta preparação não inclui operações de backup, restore, restart, health check ou coleta de capacidade reais. Essas ações exigem Work Order operacional aprovado, janela e autorização explícita separada.

## ACCEPTANCE CRITERIA

- **AC01 — Source Check e Context Lock:** base/tree iguais ao main f43f7c6; fontes críticas e source-lock com fingerprints registrados; Source Pack de 364 arquivos; lock captura caminhos e condições de stale; nenhum estado do host foi consultado.
- **AC02 — Matriz da issue #12:** cada um dos quatro critérios tem evidência futura definida, responsável/gate, status NOT_RUN e regra para não fechar a issue durante a preparação.
- **AC03 — Fixture sintética:** especificação suficiente para produzir e validar cenário inerte de backup/restore, com dados falsos, destino isolado e hashes determinísticos; sem segredo ou referência a dados reais.
- **AC04 — Runbook de recuperação:** sequência futura cobre ponto de consistência, parada limpa autorizada, backup, checksum, restauração isolada, validação, rollback e evidência redigida; nenhum passo operacional é executado neste incremento.
- **AC05 — Capacidade:** esquema de evidência e fonte futura para versões, RAM, disco e folga definidos; valores atuais permanecem UNKNOWN/NOT_RUN.
- **AC06 — RPO/RTO:** procedimento futuro documenta como medir os targets de 24 h e 4 h e como reportar falha; não registra medição presente.
- **AC07 — Limites e autorização:** pacote declara US$0, dados sintéticos, zero operações reais e bloqueio explícito de qualquer etapa operacional sem autorização separada.
- **AC08 — Integração:** PR com diff limitado ao Work Order e Context Lock, CI e scanners obrigatórios verdes, revisão independente do SHA exato e squash protegido sem bypass.

## MAPEAMENTO DO ACEITE DA ISSUE #12

| Critério da issue #12 | Evidência necessária para o NLE-INFRA-WO-003 operacional | Estado depois de PREP-01 |
|---|---|---|
| 1. Inventário Paperclip/Docker/WSL2, digest, loopback, persistência e folga de RAM/disco | Relatório sanitizado da coleta autorizada, vinculado ao host e ao momento; comparar com os limites publicados sem inferir capacidade | NOT_RUN; este incremento define somente os campos e a regra de coleta |
| 2. Backup frio após autenticação, parada limpa, hash, reinício e health | Registro autorizado da sequência, manifesto/hash, estado pré/pós e evidência de health sem segredo ou log privado | NOT_RUN; não autenticar, parar, reiniciar ou copiar runtime |
| 3. Restore isolado, integridade do banco/vault, RPO 24 h, RTO 4 h e retorno | Resultado do restore em destino isolado, checksums, timestamps medidos e procedimento de retorno aprovado | NOT_RUN; targets não são medições e nenhum backup será aberto |
| 4. Evidência sanitizada e auditoria independente | Evidence Bundle do WO operacional, revisão do SHA exato, gates, checkpoint e read-back | NOT_RUN para operação; PREP-01 recebe sua própria CI e auditoria, mas não libera a ordem seguinte |

## TESTS AND GATES

- Revisar hashes SHA-256 e Git blob do conjunto de fontes registradas no Context Lock.
- Conferir diff e modos de arquivo; nenhum caminho fora do escopo.
- Actions Linux/Windows, SonarCloud, Socket Alerts/Project e ECC enforce na PR final; auditoria independente HIGH_ASSURANCE do SHA exato.
- Não executar testes de recuperação, comandos de host, Docker, Paperclip ou PowerShell operacional neste incremento.

## DELIVERABLES

Work Order de preparação, Context Lock, matriz da issue #12 e PR revisável. Ao concluir este PREP-01, a issue #12 continua aberta e as quatro verificações operacionais continuam NOT_RUN. A próxima etapa operacional só pode começar após aprovação deste pacote, nova Context Lock, Work Order operacional e autorização explícita.

## REVIEW FORMAT

Registrar TASK_ID, base/head/tree, hashes de fontes, arquivos e modos alterados, matriz AC01–AC08, estado dos quatro critérios da issue #12, CI/scanners, revisão independente, riscos e veredito APPROVED / CORRECTION REQUIRED / BLOCKED. Distinguir plano, fixture sintética, execução e prova operacional.

## STOP CONDITION

Parar se o base ou fonte crítica mudar, a issue #12 for alterada sem reconciliação, surgir caminho fora do escopo, o plano exigir acesso ao host/runtime ou dados reais, houver segredo, custo, rede, efeito ou ativação, qualquer gate falhar, ou a revisão independente faltar. Não fechar issue #12 nem alegar recuperação/capacidade comprovadas neste incremento.
