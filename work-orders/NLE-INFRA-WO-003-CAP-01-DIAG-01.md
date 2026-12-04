# NLE-INFRA-WO-003/CAP-01-DIAG-01 — diagnóstico sanitizado do supervisor

- **Issue:** #12 · `NLE-INFRA-WO-003`
- **Base:** `1b643d032bb72b5377d19ac41ce70d8f3e7d320a` · árvore `02774d9b6481c2e8760834cff578a4f5e28050d9`
- **Branch:** `codex/nle-infra-wo-003-cap01-diag-01`
- **Context Lock:** `locks/NLE-INFRA-WO-003-CAP-01-DIAG-01-context-lock.json`
- **Risco:** ELEVATED · **fase:** somente código e validação offline

## OBJECTIVE

Versionar a fonte do supervisor usado no CAP-01 e tornar falhas de chamadas Docker diagnosticáveis por etapa e classe de erro, sem registrar argumentos, saída do processo, caminhos ou dados privados. A mudança não altera decisões, limites, prazos, abortos, limpeza ou a autorização operacional.

## CONTEXT

A tentativa autorizada de CAP-01 em 2026-12-04 terminou `ABORTED` após 43,7 segundos, com `DOCKER_COMMAND_FAILED`; o resultado permaneceu `NOT_PASS`. A revisão independente da fonte usada, SHA-256 `0e844fa18984bb6deca2269af16cbc50681f745e855bffd4690fc573f054bac2`, confirmou que `_capture` agrupava falha de processo, timeout, erro do sistema e decodificação em um único código. A origem específica da falha continua `UNKNOWN`; esta alteração só melhora uma futura observação e não justifica repetir a carga.

Issue #12 permanece aberta. Nenhuma janela CAP-01 está ativa. O destino de backup e o método protegido para recuperar a configuração de segredos continuam fora deste incremento.

## SCOPE

- Adicionar ao repositório a cópia revisável de `supervisor_runner.py` e suas dependências puras `supervisor_guards.py` e `supervisor_policy.py`, a partir dos artefatos já revisados. Os SHA-256 de origem são, respectivamente, `0e844fa18984bb6deca2269af16cbc50681f745e855bffd4690fc573f054bac2`, `e2dc3e25f9cd65e8ca52f6c697a6f4797178e669ed8551e5244367a6e2987e58` e `47cb52163a4e5f2583f88a18494127724a9be6827e52fb46f6552a04fa480862`.
- Atribuir identificadores fixos às três chamadas `_capture`: inspeção de contexto, inspeção do container candidato e parada do candidato.
- Mapear apenas para categorias fixas `TIMEOUT`, `NONZERO_EXIT`, `OS_ERROR`, `OUTPUT_ENCODING_ERROR` e `PROCESS_ERROR`; descartar detalhes de exceção, argumentos, stdout e stderr.
- Adicionar testes sintéticos que forcem cada classe por mock, verifiquem os códigos sanitizados e comprovem que nenhuma chamada Docker real ocorre.

## OUT OF SCOPE

- Executar, armar ou publicar novo invoker CAP-01; criar/iniciar/parar/remover container ou chamar Docker/WSL/Paperclip.
- Repetir carga, alterar qualquer limite/aborto/watchdog, ler segredos/dados reais, fazer backup/restore, login, reconfiguração, deploy, VPS, ativação ou gasto.
- Promover critério da issue #12, atualizar o checkpoint operacional ou fechar a issue.

## ACCEPTANCE CRITERIA

- **AC1 — Fonte rastreável:** os três módulos são revisáveis no repositório; sua origem corresponde aos hashes registrados acima.
- **AC2 — Diagnóstico seguro:** cada chamada Docker usa um identificador constante; cada exceção coberta produz somente o código fixo da operação e a categoria. Valores falsos de `args`, stdout/stderr e caminho nunca aparecem.
- **AC3 — Sem mudança de comportamento:** estados de abort, tempos, limites, identidade do candidato, parada e limpeza permanecem idênticos; falha continua `ABORT_SUPERVISOR` com `abortReason` sanitizado.
- **AC4 — Teste isolado:** testes direcionados usam somente mocks e sintéticos; nenhum processo Docker/WSL, rede ou serviço é invocado.
- **AC5 — Integração:** CI/scanners obrigatórios passam no HEAD exato; auditoria independente não encontra defeito HIGH/CRITICAL.
- **AC6 — Estado operacional:** issue #12 permanece OPEN; CAP-01 continua `ABORTED/NOT_PASS`, sem nova tentativa ou promoção.

## VALIDATION / EVIDENCE

- Teste direcionado: `python -B -m unittest discover -s tests -p test_cap01_supervisor_diagnostics.py -v`.
- `git diff --check` e scanners/CI exigidos pelo repositório no SHA exato.
- Evidência deve registrar base/head, fingerprints, comandos/exit codes, matriz AC1–AC6, digest do bundle revisado e auditoria independente. Não incluir caminhos locais, dados do host ou saída Docker.

## DELIVERABLES

- Fonte rastreável, testes offline, Context Lock fresco, PR revisável e Evidence Bundle.
- Checkpoint Delta apenas proposto: “diagnóstico Docker do supervisor CAP-01 refinado offline; capacidade continua ABORTED/NOT_PASS e issue #12 aberta”.

## STOP CONDITION

Parar se o checkout, issue ou hashes divergirem; se a implementação precisar alterar a política de abortos, tocar o runtime, exigir segredo/rede/custo, ou se os testes não puderem provar ausência de chamadas externas. Nenhum resultado offline autoriza nova carga.
