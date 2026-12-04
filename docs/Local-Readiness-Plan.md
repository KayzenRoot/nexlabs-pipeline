# Plano de prontidão local e entrega da NexLabs Pipeline

**Referência verificada em 2 de dezembro de 2026.** Base integrada `04724af867659e278210489c8ba91fc6344e3fb1`. Candidato de workflows `087ca99637038da2631c97b40a419cb706172484`. Acompanhe a execução em [issue de acompanhamento #11](https://github.com/KayzenRoot/nexlabs-pipeline/issues/11).

O objetivo é usar a NexLabs Pipeline no Windows com o catálogo completo de agentes, funções comprovadas e recuperação testada. Preservar os 364 originais e os seis ZIPs do Source Pack. Este plano aplica a direção **LOCAL FIRST** e segue a sequência do [backlog canônico](Backlog.md), o [checkpoint](Checkpoint.md) e as [decisões registradas](Decisions-Ledger.md). Cada mudança de runtime precisa do escopo e das autorizações de seu Work Order. A entrega v1.0 continua sujeita aos [critérios canônicos](Definition-of-Done.md), incluindo o ambiente privado previsto no projeto.

## Estado de partida

| Área | Evidência disponível | Trabalho restante |
| --- | --- | --- |
| Windows | Paperclip oficial pinado, Docker Desktop com WSL2, banco incorporado persistente e `/api/health` saudável, privado e autenticado em loopback. | Qualificar recuperação pós-login e medir capacidade de disco, RAM e execução. |
| Codex | Conexão gerenciada da assinatura aparece conectada na organização. O único agente, Zeus, está pausado, com autenticação local no runtime, modelo padrão e zero execuções observadas. | Vincular e testar a conexão gerenciada com acesso restrito. Reconciliar a identidade do Zeus. |
| Registry | 105 intenções em pausa e zero gravações. Fontes preservadas com 92 pacotes, 1.110 atribuições e 316 cenários individuais. | Entregar skills executáveis, integração compatível com Paperclip e aceitação por agente. |
| Workflow | Catálogo com 62 contratos desativados. O candidato inclui autorização, ledger, recuperação e C12 offline. | Reauditar o candidato e, nos WOs próprios, integrar o dispatcher e validar a execução autorizada. |
| GitHub | `main` até `NLE-INFRA-WO-002/CD-01`, com checkpoint promovido e reconciliação no PR #9. O [PR #10](https://github.com/KayzenRoot/nexlabs-pipeline/pull/10) segue em draft com cinco checks verdes no HEAD de referência. | Aprovação independente do HEAD do candidato, integração autorizada e read-back do código e do checkpoint. |

Na verificação Windows do candidato, a suíte Python passou 210 testes, o autoteste PowerShell passou 44 checks e a validação do Source Pack passou sete grupos. Esses resultados cobrem as verificações executadas com fixtures e simulações. A primeira tarefa do Zeus, o restore pós-login, o provisionamento e o piloto de workflows aguardam validação operacional. [CI do candidato](https://github.com/KayzenRoot/nexlabs-pipeline/actions/runs/46444630632) · [Evidência do ambiente local](../evidence/NLE-INFRA-WO-001-CD03-AUDIT.md)

## Marcos de aceite

| Marco | Evidência para considerar concluído |
| --- | --- |
| **Painel local** | Acesso autenticado, porta em loopback, identidade do container e persistência verificadas. Saúde observada na auditoria. A recuperação pós-login segue como etapa própria. |
| **Primeira execução local** | Zeus ligado ao ID `NLE-ZEUS-CEO`, runtime e modelo identificados, workspace isolado, conexão gerenciada com acesso limitado e uma tarefa sintética concluída sob demanda. Evidência inclui run, saída, consumo observado e teste de cancelamento. Este é um teste do executor Windows no WO cabível. |
| **Piloto de workflows** | Dispatcher integrado ao Paperclip no `NLE-WF-WO-002`, cenário GOV/SEC/FIN-03 com tarefas, aprovações, eventos, falhas, cancelamento e recuperação rastreáveis. Aplicar os pré-requisitos anteriores da sequência canônica e o escopo autorizado. |
| **105 agentes prontos** | Correspondência um a um entre IDs do catálogo e IDs no Paperclip, organograma preservado, 92 pacotes versionados, 1.110 atribuições reconciliadas e resultados registrados para os 316 cenários conforme o escopo de cada agente. Desativação e reversão por lote demonstradas. |
| **v1.0** | 62 workflows qualificados no escopo permitido, Intelligence Hub e 35 superfícies validados, segurança e segregação aprovadas, Oracle/Windows e recuperação medidos, custo incremental verificado e rollout privado autorizado, com smoke e checkpoint finais. |

## Sequência de execução

A numeração abaixo vem do [backlog canônico](Backlog.md). As issues acompanham conjuntos de entregas. Dentro de cada issue, executar um incremento por vez na ordem do backlog. Aprovação, integração e leitura de retorno de cada fatia liberam seu próximo dependente. Uma dependência nova pede preflight documentado e revisão da ordem conforme a governança.

| Ordem | WOs na sequência canônica | Saída verificável |
| --- | --- | --- |
| 1–3 | `NLE-INFRA-WO-001` → `NLE-SR-WO-001` → `NLE-INFRA-WO-002` | Incrementos integrados de infraestrutura local, Registry e contratos offline. |
| 4 | `NLE-WF-WO-001` | Fechar a auditoria e integrar o ledger. Acompanhar no [PR #10](https://github.com/KayzenRoot/nexlabs-pipeline/pull/10). |
| 5 | `NLE-INFRA-WO-003` | Paperclip e PostgreSQL no escopo privado, recuperação pós-login e capacidade. [Recuperação #12](https://github.com/KayzenRoot/nexlabs-pipeline/issues/12) |
| 6–7 | `NLE-INFRA-WO-004` → `NLE-INFRA-WO-005` | Codex e worker Windows, cancelamento, fila, quotas e limites. [Execução local #13](https://github.com/KayzenRoot/nexlabs-pipeline/issues/13) |
| 8 | `NLE-SR-WO-002` | 12 pacotes centrais executáveis, harness de qualificação e gateway de ferramentas. [Agentes #14](https://github.com/KayzenRoot/nexlabs-pipeline/issues/14) |
| 9–10 | `NLE-INT-WO-001` → `NLE-INFRA-WO-006` | Schemas e controle de acesso do Intelligence Hub, adapters, fixtures e preflight dos recursos. [v1.0 #16](https://github.com/KayzenRoot/nexlabs-pipeline/issues/16) |
| 11–15 | `NLE-INT-WO-002` → `NLE-INT-WO-003` → `NLE-INT-WO-004` → `NLE-INT-WO-005` → `NLE-INT-WO-006` | Ingestão e proveniência, RAG e Context Pack, grafo temporal, memória e avaliação. [v1.0 #16](https://github.com/KayzenRoot/nexlabs-pipeline/issues/16) |
| 16 | `NLE-CC-WO-001` | Qualificar a integração suportada e registrar a decisão de SDK e design. [v1.0 #16](https://github.com/KayzenRoot/nexlabs-pipeline/issues/16) |
| 17–21 | `NLE-SR-WO-003` → `NLE-SR-WO-004` → `NLE-SR-WO-005` → `NLE-SR-WO-006` → `NLE-SR-WO-007` | Skills por domínio, com engenharia, governança, comercial, marketing, produtos digitais, pesquisa, segurança e finanças/Web3 em laboratório conforme o escopo. [Agentes #14](https://github.com/KayzenRoot/nexlabs-pipeline/issues/14) |
| 22 | `NLE-WF-WO-002` | Dispatcher e piloto GOV/SEC/FIN-03 após os pré-requisitos. [Workflows #15](https://github.com/KayzenRoot/nexlabs-pipeline/issues/15) |
| 23–25 | `NLE-CC-WO-002` → `NLE-WF-WO-003` → `NLE-WF-WO-004` | Shell e Zeus, Software Factory com GitHub de teste, pesquisa e B2B/CRM com integrações simuladas. [Workflows #15](https://github.com/KayzenRoot/nexlabs-pipeline/issues/15) [v1.0 #16](https://github.com/KayzenRoot/nexlabs-pipeline/issues/16) |
| 26–31 | `NLE-CC-WO-003` → `NLE-WF-WO-005` → `NLE-WF-WO-006` → `NLE-CC-WO-004` → `NLE-WF-WO-007` → `NLE-CC-WO-005` | Domínios comerciais, e-books, checkout mock, mídia paga em leitura/dry-run, finanças e paper trading, com suas interfaces. [Workflows #15](https://github.com/KayzenRoot/nexlabs-pipeline/issues/15) [v1.0 #16](https://github.com/KayzenRoot/nexlabs-pipeline/issues/16) |
| 32–36 | `NLE-INT-WO-007` → `NLE-CC-WO-006` → `NLE-INFRA-WO-007` → `NLE-CC-WO-007` → `NLE-SR-WO-008` | Bindings completos 105/92/62, Intelligence Center, monitoramento/restore, aprovações e mobile, qualificação dos 105 e rollback. [Agentes #14](https://github.com/KayzenRoot/nexlabs-pipeline/issues/14) [v1.0 #16](https://github.com/KayzenRoot/nexlabs-pipeline/issues/16) |
| 37–40 | `NLE-WF-WO-008` → `NLE-INT-WO-008` → `NLE-INFRA-WO-008` → `NLE-CC-WO-008` | Qualificação ponta a ponta, recuperação e validação de segurança, rollout privado e aceite integrado. [Workflows #15](https://github.com/KayzenRoot/nexlabs-pipeline/issues/15) [v1.0 #16](https://github.com/KayzenRoot/nexlabs-pipeline/issues/16) |

Os WOs de skills 003 a 007 são pré-requisitos do piloto de workflows. Os bindings completos e a qualificação de todos os 105 são aceites posteriores. O piloto usa somente as identidades e ferramentas necessárias ao seu cenário.

O `docs/backlog.json` registra a ordem e as dependências. Seus 40 estados estão marcados como `NOT_STARTED` no snapshot verificado. Use o checkpoint, o estado narrativo do backlog e os PRs para acompanhar execução. Reconciliar a sinalização do README e desses campos na atualização documental pertinente, preservando os IDs e as dependências.

## Retomada imediata no PR #10

- [ ] Confirmar o HEAD, a base em `main`, a árvore Git, os fingerprints e o Evidence Bundle. Reexecutar os checks relevantes se o commit mudar.
- [ ] Reauditar os quatro pontos da Rodada 18 no HEAD de referência. Conferir referências por revisão, artefato de transição versionado, os 12 pares comando/estado da CLI e os testes de caminhos e junctions NTFS.
- [ ] Conferir os ACs do Work Order, incluindo integridade de ledger, deduplicação, lease/fencing, recuperação, idempotência, autorização e C12. Registrar o veredito independente no HEAD exato. Achados devem voltar como Correction Delta no mesmo PR.
- [ ] Com aprovação independente, checks válidos e autorização do proprietário, fazer a integração conforme o WO e conferir árvore e SHA por leitura de retorno. Promover o checkpoint conforme a governança e comprovar a transição com o contrato integrado antes de iniciar o próximo WO.

Referências do HEAD candidato. [Work Order](https://github.com/KayzenRoot/nexlabs-pipeline/blob/087ca99637038da2631c97b40a419cb706172484/work-orders/NLE-WF-WO-001.md) · [Evidence Bundle e Rodada 18](https://github.com/KayzenRoot/nexlabs-pipeline/blob/087ca99637038da2631c97b40a419cb706172484/evidence/NLE-WF-WO-001-CD03-EXECUTION.md#L253) · [Context Lock](https://github.com/KayzenRoot/nexlabs-pipeline/blob/087ca99637038da2631c97b40a419cb706172484/locks/NLE-WF-WO-001-context-lock.json)

## Correções e critérios por frente

### Recuperação e capacidade do Windows

- Inventariar a instalação que já funciona. Registrar versão e digest, persistência, dependências, disponibilidade de disco e memória e armazenamento do Docker. Medir a folga antes e depois do cenário local. Planejar a mudança do armazenamento do Docker ou a liberação de espaço se o volume do sistema estiver apertado.
- Com janela autorizada, fazer backup frio pós-login com parada limpa, hash, controle de acesso e reinício. Validar a restauração em destino novo e isolado, a consistência do banco e o material necessário para recuperação do vault. Manter os segredos e os arquivos de backup no ambiente privado. Medir RPO e RTO diante dos alvos de 24 h e 4 h, respectivamente. Para o aceite de operação contínua, qualificar backup diário criptografado, cópia independente e recuperação de filas e revogações. Registrar retorno que preserve revogações e evite duplicar efeitos.
- A evidência de saída inclui logs sanitizados de health, backup, verificação de hash, restore isolado e reinício, com origem e horário. Uma falha de restauração mantém o aceite pendente. [Operação Windows](../scripts/windows/README.md) · [Implantação local](../deploy/local/README.md) · [Recuperação e rollout](Deployment.md)

### Codex, identidade e execução controlada

- Inventariar o Zeus existente e reconciliar `NLE-ZEUS-CEO` com a identidade Paperclip. Registrar modelo suportado, adapter, workspace do projeto, escopo da conexão gerenciada, grants mínimos e cancelamento efetivo. Qualificar o worker sem privilégios administrativos e com isolamento de projeto. Manter a conexão de assinatura no caminho oficial previsto.
- Qualificar a identidade em execução e a autorização por escopo de empresa, projeto, agente e tarefa. Para operações HIGH_ASSURANCE, qualificar o vínculo à aprovação humana e a custódia de chave no WO responsável. Confirmar o bloqueio de acesso fora do escopo.
- No teste autorizado, executar uma tarefa com fixture, conferir saída/artifact e trilha no Paperclip, cancelamento, stop do worker e recuperação após falha. Começar com uma execução LLM global e um job pesado no Windows, mantendo heartbeats desativados. Medir consumo, confirmar o limite e o bloqueio com quota desconhecida ou esgotada, preservando US$0 incremental e a ausência de fallback pago. [Arquitetura](Architecture.md) · [Conexão Codex](../deploy/local/codex/README.md)

### Skills e provisionamento dos agentes

- Qualificar os 12 pacotes centrais e depois os pacotes de domínio na ordem de Registry. Para cada artefato registrar fonte, versão imutável, hash, licença, testes, lock do agente e rollback. Aplicar SR01–SR06 e evidenciar cobertura rastreável das 1.071 competências. Os candidatos de terceiros continuam em quarentena até revisão e qualificação.
- Compilar um pacote compatível a partir do Registry. Validar a prévia de importação nativa ou a integração pela API oficial da versão pinada. Usar o ID canônico como chave de reconciliação e registrar a correspondência com o Paperclip. O Zeus existente fica no plano como reconciliação. Os demais registros entram por lote, em pausa e com heartbeats desativados.
- Antes de aplicar em produção, provar em ambiente isolado que repetir o pacote resulta na mesma lista de agentes e hierarquia, que divergências param com relatório e que um lote pode ser revertido. Durante a aplicação autorizada, conferir a lista no painel e pela API apropriada e reconciliar papéis, superiores, instruções, workspace, adapter, modelos, skills e permissões.
- Medir os 316 cenários, preservar os vínculos 105/92/1.110 e registrar o resultado e o limite de uso de cada função. A liberação é por lote e por escopo qualificado. [Registry](../registry/README.md) · [Gates do plano de skills](../sources/NexLabs_Skills_Registry/README.md#L44-L50) · [Importação do Paperclip](https://docs.paperclip.ing/guides/power/export-import/)

### Dispatcher e execução de workflows

- Provar a integração do dispatcher com as interfaces suportadas e os eventos do Paperclip. A aplicação é dona do estado operacional e suas APIs são a fronteira de escrita. A execução precisa ligar tarefa, projeto, ator, autorização, correlação de eventos e versão da política e conciliar com o ledger.
- Testar repetição de entrega, concorrência, expiração de lease, reboot, cancelamento, revogação, fila de erros e efeito desconhecido. Um efeito desconhecido exige reconciliação antes do retry. Revalidar autorização no ponto de execução e usar cenários simulados para efeitos externos conforme o escopo.
- Preservar os limites de `NLE-WF-GOV-03`, `NLE-WF-QNT-01`, `NLE-WF-QNT-02`, `NLE-WF-QNT-03` e `NLE-WF-QNT-05`. O contrato C12 permite despacho nos limites estabelecidos, mantém execução, skills, acesso a clientes e memória bloqueados e exige segregação do despachante, executor, responsável e revisor.
- Aceitar o piloto com evidência GOV/SEC/FIN-03 e depois qualificar 62 testes específicos e pelo menos 372 instâncias comuns conforme os gates G01–G05. [Plano de workflows](../sources/NexLabs_Workflows/README.md#L44-L52) Campanhas com efeitos, produção externa e operações reais fora de escopo seguem as autorizações do [escopo canônico](Scope.md).

### Aceite integrado da v1.0

- Qualificar as fontes, proveniência, RAG, grafo, memória, avaliação, recuperação e isolamento do Intelligence Hub antes dos bindings completos. Validar ACL por projeto e cliente.
- Decidir a integração suportada no preflight do Command Center. Qualificar as 35 superfícies previstas, acessibilidade WCAG 2.2 AA, layout móvel e trilhas de aprovação.
- Validar a operação privada prevista no DoD, incluindo Oracle/Windows, backups e recuperação medidos, segurança e segregação, limites de custo e integrações no escopo aprovado. Obter autorização de rollout, executar smoke e read-back e registrar o checkpoint final. [Requisitos](Requirements.md) · [DoD](Definition-of-Done.md)

## Aceite de uso diário no Windows

- Registrar um procedimento testado para iniciar, verificar e parar a instalação local pelos scripts existentes. Confirmar que os dados e as configurações persistem após reinício autorizado.
- Com um perfil operador autorizado, abrir o painel, selecionar projeto e agente qualificado, atribuir uma tarefa de teste e encontrar sua saída, estado, histórico e consumo. Demonstrar como cancelar, pausar, tratar falha de quota e recuperar uma execução interrompida.
- Registrar em linguagem de operador os pré-requisitos, limites do ambiente, passo de recuperação e contato responsável. Uma etapa é aceita com evidência do cenário correspondente, além do resultado de CI.

## Como retomar e comprovar cada entrega

1. Abra [issue de acompanhamento #11](https://github.com/KayzenRoot/nexlabs-pipeline/issues/11), confira o checkpoint e os SHAs remotos e escolha o próximo WO liberado na sequência. Atualize na issue o WO ativo, seu PR e o bloqueio específico, se houver.
2. Antes de mudanças, registre pré-requisitos, versão, risco, escopo, plano de teste, rollback e Context Lock. Atividade privilegiada, credencial, concessão de acesso, ativação, gasto, merge e deploy seguem as autorizações correspondentes. Evidência com dados privados fica no ambiente privado.
3. Na revisão, anexe comandos, resultado, horário, ambiente, SHA, diffs, evidência de runtime quando pertinente e riscos residuais. O executor corrige no mesmo WO e o auditor independente dá o veredito. Com falha HIGH/CRITICAL, check vermelho, drift ou autorização pendente, registre o bloqueio com sua prova.
4. Feche a etapa quando os critérios de aceite estiverem comprovados e o estado integrado tiver sido lido de volta. Lance o próximo WO pela sequência canônica. [Governança](Governance.md)

Comandos offline do candidato `NLE-WF-WO-001`. Execute a partir da raiz do checkout pertinente e guarde a saída e o código de retorno.

```text
python scripts/validate_sources.py
python -m unittest discover -s tests -v
python -m registry verify
python -m security verify
python -m workflow verify
python -m workflow c12
python scripts/security/scan_repository.py
```
