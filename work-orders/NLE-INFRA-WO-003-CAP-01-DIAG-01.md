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

- Adicionar ao repositório cópias revisáveis de `supervisor_runner.py` e suas dependências puras `supervisor_guards.py` e `supervisor_policy.py`. Os artefatos de origem revisados tinham SHA-256 `0e844fa18984bb6deca2269af16cbc50681f745e855bffd4690fc573f054bac2`, `e2dc3e25f9cd65e8ca52f6c697a6f4797178e669ed8551e5244367a6e2987e58` e `47cb52163a4e5f2583f88a18494127724a9be6827e52fb46f6552a04fa480862`; correções estáticas posteriores e seus hashes finais serão registrados na evidência.
- Atribuir identificadores fixos às três chamadas `_capture`: inspeção de contexto, inspeção do container candidato e parada do candidato.
- Mapear apenas para categorias fixas `TIMEOUT`, `NONZERO_EXIT`, `OS_ERROR`, `OUTPUT_ENCODING_ERROR` e `PROCESS_ERROR`; descartar detalhes de exceção, argumentos, stdout e stderr. Construir o vetor de argumentos internamente por operação fixa, validando valores variáveis antes de chamar o processo com `shell=False`.
- Vincular o verificador offline do bundle às três fontes versionadas (`supervisor_runner.py`, `supervisor_guards.py`, `supervisor_policy.py`) por comparação byte a byte; bundle com código diferente deve falhar mesmo que seu manifesto próprio seja consistente.
- Adicionar testes sintéticos para as classes de falha e divergência de bundle por mocks/fixtures, comprovando que nenhuma chamada Docker real ocorre.

## FILES / SOURCES

- Fontes de política: `docs/Checkpoint.md`, `docs/Backlog.md`, `docs/Scope.md`, `docs/Definition-of-Done.md`, `docs/Architecture.md`, `docs/Requirements.md`, `docs/Security.md`, `work-orders/NLE-INFRA-WO-003-OPS-01.md` e seu Context Lock.
- Implementação: `scripts/infra/cap01/{__init__.py,supervisor_runner.py,supervisor_guards.py,supervisor_policy.py}`, `scripts/infra/check_cap01_bundle.py`.
- Testes: `tests/test_cap01_supervisor_diagnostics.py`, `tests/test_cap01_bundle.py`.
- Allowlist de alterações: somente os caminhos de implementação, teste, este Work Order e `locks/NLE-INFRA-WO-003-CAP-01-DIAG-01-context-lock.json` listados acima.

## OUT OF SCOPE

- Executar, armar ou publicar novo invoker CAP-01; criar/iniciar/parar/remover container ou chamar Docker/WSL/Paperclip.
- Repetir carga, alterar qualquer limite/aborto/watchdog, ler segredos/dados reais, fazer backup/restore, login, reconfiguração, deploy, VPS, ativação ou gasto.
- Promover critério da issue #12, atualizar o checkpoint operacional ou fechar a issue.

## ACCEPTANCE CRITERIA

- **AC1 — Fonte rastreável:** a proveniência dos três módulos corresponde aos hashes de origem registrados acima; as fontes finais são revisáveis no repositório e o verificador rejeita bundle que difere byte a byte delas.
- **AC2 — Diagnóstico seguro:** cada chamada Docker usa um identificador constante; cada exceção coberta produz somente o código fixo da operação e a categoria. Valores falsos de `args`, stdout/stderr e caminho nunca aparecem.
- **AC3 — Sem mudança de comportamento:** estados de abort, tempos, limites, identidade do candidato, parada e limpeza permanecem idênticos; falha continua `ABORT_SUPERVISOR` com `abortReason` sanitizado.
- **AC4 — Teste isolado:** testes direcionados usam somente mocks e sintéticos; rejeitam operação ou parâmetros de comando fora da allowlist e manifesto coerente com código divergente; nenhum processo Docker/WSL, rede ou serviço é invocado.
- **AC5 — Integração:** CI/scanners obrigatórios passam no HEAD exato; auditoria independente não encontra defeito HIGH/CRITICAL.
- **AC6 — Estado operacional:** issue #12 permanece OPEN; CAP-01 continua `ABORTED/NOT_PASS`, sem nova tentativa ou promoção.

## VALIDATION / EVIDENCE

- Testes direcionados: `python -B -m unittest discover -s tests -p test_cap01_supervisor_diagnostics.py -v` e `python -B -m unittest discover -s tests -p test_cap01_bundle.py -v`.
- `git diff --check` e scanners/CI exigidos pelo repositório no SHA exato.
- Evidência deve registrar base/head, fingerprints, comandos/exit codes, matriz AC1–AC6, digest do bundle revisado e auditoria independente. Não incluir caminhos locais, dados do host ou saída Docker.

## DELIVERABLES

- Fonte rastreável, testes offline, Context Lock fresco, PR revisável e Evidence Bundle.
- Checkpoint Delta apenas proposto: “diagnóstico Docker do supervisor CAP-01 refinado offline; capacidade continua ABORTED/NOT_PASS e issue #12 aberta”.

## STOP CONDITION

Parar se o checkout, issue ou hashes divergirem; se a implementação precisar alterar a política de abortos, tocar o runtime, exigir segredo/rede/custo, ou se os testes não puderem provar ausência de chamadas externas. Nenhum resultado offline autoriza nova carga.

## SCOPE DELTA — 2026-12-04

Na revisão da integração, o verificador existente aceitava qualquer código acompanhado de manifesto próprio consistente. A comparação byte a byte com as fontes agora versionadas foi adicionada para garantir que o diagnóstico chegue ao próximo bundle; sem ela, a fonte no Git não impediria o uso acidental do runner antigo. Este delta não altera gates operacionais nem autoriza execução.

## CI CORRECTION DELTA — 2026-12-04

O SonarCloud da PR #32 identificou risco de injeção porque a origem do executável vinha do argumento do watchdog, além de apontar uma captura redundante de exceção. A correção usa o nome fixo `docker`, não encaminha mais um caminho de executável do processo pai, constrói os argumentos internamente por operação, valida contexto/endpoint/ID do candidato/modelo, mantém `shell=False` e remove apenas a captura redundante de `BrokenPipeError` (já coberta por `OSError`). Não altera timeouts, decisões, limites, abortos, identidade, parada ou limpeza; testes sintéticos cobrem a rejeição antes de iniciar processo.

## INDEPENDENT REVIEW CORRECTION DELTA — 2026-12-04

A auditoria independente identificou que o token relativo `docker` ainda permitia resolução pelo `PATH` (CWE-427). O executável agora é fixado no caminho absoluto padrão do Docker Desktop para Windows (`C:\Program Files\Docker\Docker\resources\bin\docker.exe`); o caminho recebido do chamador e o `PATH` não escolhem o binário. Uma regressão sintética coloca um `docker.exe` falso no `PATH` e confirma que o prefixo continua apontando ao caminho fixo, sem iniciar qualquer processo. Se a instalação não existir nesse caminho, a chamada falha fechada e sanitizada; não há fallback para resolução por `PATH`. Esta correção não altera limites, tempos, decisões ou limpeza.
