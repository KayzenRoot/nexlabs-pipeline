# NLE-WF-WO-001/CI-01 — restringir o gate ao Context Lock aplicável

- **Base:** `1f5507883e4303b0b8d8a6239d960fd810e4febe` · árvore `8acdbc7812d3dc243bd783940ab1739a818e9a90`
- **Branch:** `codex/nle-wf-wo-001-ci-01`
- **Context Lock:** `locks/NLE-WF-WO-001-CI-01-context-lock.json`
- **Risco:** STANDARD · **estado inicial:** `PREPARATION_CANDIDATE`
- **Bloqueio relacionado:** CI da PR #27, run `47179530153`; issue #18 está fechada e issue #12 permanece aberta.

## OBJECTIVE

Destravar o CI de mudanças que não pertencem ao escopo de NLE-WF-WO-001 sem reancorar nem alterar o Context Lock histórico. O gate completo `workflow verify --state pr` e seus comandos associados continuarão obrigatórios quando a alteração tocar implementação, fontes, locks ou documentos canônicos governados por esse Work Order. Todas as demais suítes, verificações de Source Pack, registry, security e scanner continuam executando em todo PR.

## CONTEXT

- A captura inicial usou `main=d9c0bb814ac852d9f765d90496838ec9700a7e16`; após as integrações das PRs #27 e #29, o Source Check atual usa `main=1f5507883e4303b0b8d8a6239d960fd810e4febe`, árvore `8acdbc7812d3dc243bd783940ab1739a818e9a90`.
- A PR #27 foi integrada em `2dcee4f673c6a1116baea38273f3aefe7cdf7c7a` (`2026-12-04T03:04:45Z`); a falha original `47179530153` permanece evidência histórica. A PR #29 foi integrada em `1f5507883e4303b0b8d8a6239d960fd810e4febe` (`2026-12-04T11:30:14Z`). A issue #18 está CLOSED e a #12 permanece OPEN.
- A run `47179530153` falhou nos testes de controle do workflow em Linux e Windows. Os testes inferem `--state pr` da presença global de `NLE_WORKFLOW_PR_HEAD_SHA` e `NLE_WORKFLOW_PR_MERGE_SHA`; isso faz smoke tests sem fixture avaliarem o lock de outra Work Order, cujo `base_sha` histórico é `2953681b5d56a869f2703e45707d526b5ede0809`.
- O Context Lock NLE-WF pertence a uma Work Order concluída e mantém evidência histórica da promoção CP-01. Na captura inicial, reescrever sua base/fingerprints para `d9c0bb8` apagaria a distinção entre aquela captura e o estado corrente; este Work Order preserva o lock histórico sem alteração.
- A própria suíte sintética já verifica transições PR e rejeição `CONTEXT_LOCK_MAIN_STALE`. Este incremento separa esses testes de fixture dos smoke tests gerais e restringe a execução do gate NLE-WF ao conjunto explícito de caminhos que ele governa.
- A condição de escopo não pode pular os testes gerais nem qualquer job obrigatório. SHA inválido, erro de Git ou falha de seleção devem falhar o job. Um PR que toque um caminho governado ainda executa todos os comandos de validação PR-state e continua sujeito à rejeição estrita de lock antigo.

## SCOPE

- Criar um seletor offline, fail-closed e determinístico para comparar a base e o head do PR e decidir se o gate específico de NLE-WF se aplica.
- Classificar como relevantes os caminhos do engine `workflow/`, do Source Pack `sources/`, da segurança do workflow, do Source Lock e do conjunto canônico explicitamente listado no seletor.
- Manter a validação completa `workflow verify/compile/c12/dry-run --state pr` em Linux e Windows para mudanças relevantes; em mudanças alheias, registrar seleção não aplicável e concluir os mesmos jobs após as outras verificações.
- Fazer os smoke tests CLI usarem argumentos locais determinísticos, independentes das variáveis de evento do GitHub, e isolar somente a consulta do Context Lock histórico.
- Adicionar regressões para a classificação de caminhos, falha fechada do seletor, independência dos SHAs de evento e preservação dos testes adversariais de lock.
- Registrar este Work Order e o Context Lock específico de CI-01 sem alterar o lock histórico de NLE-WF-WO-001.

## OUT OF SCOPE

- Atualizar, substituir, remover ou mover `locks/NLE-WF-WO-001-context-lock.json`, alterar seu `base_sha` ou reescrever a evidência histórica de CP-01.
- Relaxar `workflow verify`, introduzir fallback de estado, silenciar `CONTEXT_LOCK_MAIN_STALE`, ignorar testes, scans, jobs obrigatórios ou regras de branch.
- Alterar `workflow/`, Source Pack, locks canônicos, issue #18, checkpoint, main, PR #27 ou critérios operacionais da issue #12.
- Docker, WSL, Paperclip, login, dados, segredos, backup, restore, carga, deploy, VPS, ativação ou despesas.

## FILES / SOURCES TO READ

- `docs/Checkpoint.md`, `docs/Decisions-Ledger.md`, `docs/Scope.md`, `docs/Definition-of-Done.md`, `docs/Architecture.md`, `docs/Backlog.md` e `locks/source-lock.json`.
- `work-orders/NLE-WF-WO-001.md`, `locks/NLE-WF-WO-001-context-lock.json`, `workflow/context_lock.py`, `workflow/__main__.py` e `.github/workflows/docs-validation.yml`.
- `tests/test_workflow_controls.py`, `tests/test_workflow_adversarial.py` e a execução CI `47179530153` da PR #27.
- Issue #18, issue #12 e metadados da PR #27, somente para confirmar estado e escopo relacionado.

## REQUIREMENTS / ARCHITECTURE RULES

1. A seleção usa `git diff --no-renames --name-only -z` entre SHAs de 40 dígitos hexadecimais; não consulta rede/serviços. O Python retorna apenas `true`/`false`; cada runner valida esse resultado, propaga explicitamente qualquer exit code não zero e só então grava a saída nomeada em `GITHUB_OUTPUT`. O CLI não recebe caminho de escrita.
2. Erro de diff, SHA inválido ou nome de arquivo não decodificável resulta em falha não zero, sem classificar o gate como não aplicável.
3. O seletor mantém uma lista explícita de caminhos governados e testes para positivos e negativos. `.github/workflows/docs-validation.yml`, os smoke tests, os novos artefatos CI-01 e outros Work Orders não herdam o lock histórico NLE-WF; eles continuam sujeitos aos testes, revisões e gates próprios.
4. `workflow verify --state pr` continua verificando origem, base, head, merge-ref, pais, árvore e Context Lock quando aplicável. Lock stale nesse fluxo continua sendo rejeitado.
5. Os smoke tests chamam comandos sem `--state pr`, validam o Source Lock e a saída funcional, e isolam somente `verify_context_lock`. Os testes Git sintéticos continuam cobrindo modo candidato/PR e rejeição de base stale.
6. Nenhum job obrigatório é removido ou tornado opcional. Só os passos que consomem o Context Lock de NLE-WF podem ser marcados como não aplicáveis por mudança de escopo; Source Pack, suíte completa, registry, security e scanner permanecem ativos.
7. O Work Order e o lock registram SHA/base, árvore, caminhos permitidos, hashes de fontes críticas e todos os resultados como `PENDING/NOT_RUN` até sua execução real.

## CONSTRAINTS

Somente CI, testes sintéticos e documentos de escopo; custo adicional `US$0`. Não reescrever histórico, não atualizar o lock concluído, não fazer bypass e não executar runtime ou operações no host.

## ACCEPTANCE CRITERIA

- **AC-CI1 — Source Check e Context Lock:** origin, `main`, base/tree, fingerprints de fontes e allowlist correspondem à captura; alteração fora da allowlist reprova.
- **AC-CI2 — Seleção do gate:** caminhos runtime, fontes, segurança, Source Lock, Work Order pai NLE-WF e documentos canônicos governados selecionam o gate; CI genérico, smoke tests e Work Orders de outros escopos não selecionam o lock NLE-WF histórico.
- **AC-CI3 — Falha fechada:** SHA inválido, `git diff` malsucedido e saída com encoding inválido retornam erro e não escrevem `required=false`.
- **AC-CI4 — Smoke CLI:** os quatro comandos passam com ambos os SHAs de evento presentes no ambiente; apenas a consulta ao Context Lock é isolada no smoke, e o Source Lock continua validado.
- **AC-CI5 — Regressão de segurança:** os testes sintéticos de estado PR continuam passando e o caso de base stale continua rejeitando com `CONTEXT_LOCK_MAIN_STALE`.
- **AC-CI6 — CI remoto e auditoria:** jobs Linux e Windows e scanners obrigatórios passam no head exato; revisão independente aprova o mesmo SHA sem achado HIGH/CRITICAL.
- **AC-CI7 — Limites:** nenhum arquivo do lock histórico, issue #18, main ou PR #27 é alterado por esta Work Order; issue #12 continua aberta e todos os resultados operacionais permanecem `NOT_RUN`.

## HISTORICAL EXECUTION EVIDENCE — local, 2026-12-03 (initial base d9c0bb8)

Source Check confirmou `origin=https://github.com/KayzenRoot/nexlabs-pipeline.git`, `main=origin/main=d9c0bb814ac852d9f765d90496838ec9700a7e16` e árvore `179f28366133651f6fde4075c835243d8c6e1d36`. O Context Lock contém 15 fingerprints críticos, o hash atual deste Work Order e os seis caminhos permitidos. A classificação real em repositório Git sintético retornou `false` para arquivo de outro Work Order e `true` para `workflow/__main__.py` e `work-orders/NLE-WF-WO-001.md`.

A auditoria independente do head inicial `848909ee35fd544b1dfca29c8e346f7000eb8b89` retornou **CORRECTION REQUIRED** por uma omissão média: o Work Order pai `work-orders/NLE-WF-WO-001.md` não acionava o seletor. O caminho foi adicionado à lista governada e ao teste positivo; AC-CI2 e o Context Lock desta Work Order foram atualizados. A nova auditoria e os gates remotos no head corrigido continuam **PENDING**.

No head `62627c133bdb2eb0ee3ba7eabd9087599ea27836`, SonarCloud falhou a condição `C Security Rating on New Code` por tratar `--github-output` como caminho de escrita controlável. A correção remove esse argumento e a escrita de caminho do Python; o CLI retorna só o booleano e os steps do runner o encaminham para `GITHUB_OUTPUT`. Foi acrescentado teste unitário do formato de saída. Os novos testes, scanner e auditoria desse ajuste ainda precisam rodar.

A auditoria independente do head `17abad045a8eb7c0dfa2a5b79bd868483751424b` encontrou um defeito HIGH no wrapper Bash: a atribuição com command substitution podia não propagar erro do seletor. O step agora sai explicitamente com o exit code em caso de falha e rejeita qualquer saída diferente de `true`/`false`; o step PowerShell também valida os dois valores. Simulações em Git for Windows Bash (`bash.exe --noprofile --norc -e -c`) e PowerShell 7 (`pwsh -NoProfile -Command`) passaram: SHA inválido encerrou em 2 sem escrever saída; o caso válido encerrou em 0 com `required=false`. CI, scanners e auditoria independente deste head atualizado continuam **PENDING**.

- `python -m unittest discover -s tests -p test_workflow_ci_scope.py -v` — **PASS**, exit 0, 6 testes; inclui diff Git real em repositório temporário, casos positivos/negativos e rejeição de SHA, Git e encoding inválidos.
- `python -m unittest discover -s tests -p test_workflow_controls.py -v` — **PASS**, exit 0, 26 testes.
- O mesmo teste de controles foi repetido com `NLE_WORKFLOW_PR_HEAD_SHA` e `NLE_WORKFLOW_PR_MERGE_SHA` definidos para valores sintéticos — **PASS**, exit 0, 26 testes; Source Lock validado e os smoke tests não inferiram `--state pr`.
- `python -m unittest discover -s tests -p test_workflow_adversarial.py -k candidate_gate_strict -v` — **PASS**, exit 0, 1 teste; `CONTEXT_LOCK_MAIN_STALE` continua sendo rejeitado.
- `python scripts/workflow_ci_scope.py --base d9c0bb814ac852d9f765d90496838ec9700a7e16 --head d9c0bb814ac852d9f765d90496838ec9700a7e16` — exit 0; imprime apenas `false` para diff vazio.
- `python -m compileall -q scripts/workflow_ci_scope.py tests/test_workflow_ci_scope.py tests/test_workflow_controls.py` e `git diff --check` — **PASS**, exit 0.
- `python -m unittest discover -s tests -v` — execução local interrompida após o teste `candidate_gate_strict` passar, durante a suíte adversarial lenta; exit 1 por interrupção. Resultado completo é **NOT_RUN**, não PASS; o CI remoto integral continua obrigatório.
- GitHub Actions, scanners no head desta PR e revisão independente — **PENDING**.

## REANCORAGEM DO SOURCE CHECK — 2026-12-04

- Origem: `https://github.com/KayzenRoot/nexlabs-pipeline.git`; base atual `origin/main=1f5507883e4303b0b8d8a6239d960fd810e4febe`, árvore `8acdbc7812d3dc243bd783940ab1739a818e9a90`.
- A branch incorporou a main atual por merge normal, sem reescrita de histórico. O único conflito foi o passo do teste offline de recuperação no Windows, preservado junto ao seletor CI-01.
- O Context Lock CI-01 foi atualizado para essa base/árvore; os fingerprints foram calculados da árvore-base e o digest do Work Order cobre este arquivo. O Context Lock histórico NLE-WF permanece inalterado.
- PR #27 foi integrada em `2dcee4f673c6a1116baea38273f3aefe7cdf7c7a`; PR #29 em `1f5507883e4303b0b8d8a6239d960fd810e4febe`. A issue #18 está CLOSED; a issue #12 permanece OPEN.
- Esta reancoragem registra apenas a identidade das fontes. Validação do head final, CI remoto, scanners e auditoria independente permanecem PENDING até serem executados nesse SHA exato.

## TESTS

```text
python -m unittest discover -s tests -p test_workflow_ci_scope.py -v
python -m unittest discover -s tests -p test_workflow_controls.py -k cli -v
python -m unittest discover -s tests -p test_workflow_adversarial.py -k candidate_gate_strict -v
python scripts/workflow_ci_scope.py --base d9c0bb814ac852d9f765d90496838ec9700a7e16 --head d9c0bb814ac852d9f765d90496838ec9700a7e16
python -m unittest discover -s tests -v
```

O CI GitHub deve executar a suíte completa, validação de fontes, registry, security e scanner em Linux/Windows. Quando o seletor retornar `required=true`, também deve executar os quatro comandos NLE-WF em `--state pr` nos dois sistemas.

## DELIVERABLES

- Este Work Order e Context Lock novo, sem mutação do lock NLE-WF histórico.
- Seletor de escopo e testes regressivos; CI Linux/Windows condicionado somente para o gate NLE-WF específico.
- PR própria, Evidence Bundle com base/head/arquivos/comandos/estados de checks, parecer independente e proposta de Checkpoint Delta.
- Checkpoint Delta proposto: “CI separa o Context Lock histórico de NLE-WF de PRs sem alterações em seu escopo governado; o lock e a rejeição stale permanecem intactos; issue #12 continua aberta e operacionalmente NOT_RUN.”

## REVIEW FORMAT

Auditar exato HEAD: Source Check/Context Lock, allowlist, diff, classificação positiva/negativa, fail-closed, uso dos SHAs, jobs obrigatórios preservados, teste de rejeição stale e estado do lock histórico. Resultado **APPROVED / CORRECTION REQUIRED / BLOCKED**. A aprovação não vale para integração, runtime ou issue #12.

## STOP CONDITION

Parar se origin/base/head divergirem, qualquer arquivo fora da allowlist mudar, a seleção puder mascarar erro, um job obrigatório for pulado, os testes de rejeição stale falharem, o lock histórico for alterado ou surgir necessidade de bypass/runtime/rede/segredo/custo.
