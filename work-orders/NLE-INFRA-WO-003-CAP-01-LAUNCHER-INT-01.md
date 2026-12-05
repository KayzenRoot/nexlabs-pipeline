# NLE-INFRA-WO-003/CAP-01-LAUNCHER-INT-01 — integração offline do launcher

- **Issue pai:** #12 — recuperação do Paperclip e capacidade do Windows
- **Base:** 00128af4eb8a70ee11814d2a4bb0e1f55b73e81e · árvore 82ed3f897f4170be63e8729f3a62bf85f1134777
- **Branch:** codex/nle-infra-wo-003-cap-01-launch-int-01
- **Context Lock:** locks/NLE-INFRA-WO-003-CAP-01-LAUNCHER-INT-01-context-lock.json
- **Risco:** ELEVATED · **fase:** somente código, fixtures e validação offline

## OBJECTIVE

Integrar os oito pontos de chamada do launcher e o ponto de telemetria ao contrato de operações Docker por IDs fixos do supervisor. Manter argumentos construídos pelo supervisor, executável absoluto fixo, validação de IDs e caminhos, shell=False, limites e abortos. Corrigir a expectativa do teste de parada sem reduzir a validação do ID completo ou do estado de saída. Vincular byte a byte launcher e telemetria versionados ao verificador do bundle.

## CONTEXT

O pacote CAP-01 anterior, ZIP SHA-256 ab612879db7792551a2d96be1d932c564bb12505c0382d4ee933bfdfb9b04822, foi rejeitado na revisão independente: 24/25 testes passaram e nove chamadas ainda usavam listas de argumentos incompatíveis com _capture(operation_id, ...). O runner atual, integrado em 00128af, admite somente operações identificadas e argumentos validados. A correção fecha essa incompatibilidade offline; não torna o pacote pronto para carga e não reutiliza janela ou autorização.

Os dois locks existentes são evidência histórica e estão divergentes da base atual:

- DIAG-01: lock SHA-256 1b7609b947e88328357d872da78eeba869e97a3f597866ad84dc930d67de3ef5, base 1b643d032bb72b5377d19ac41ce70d8f3e7d320a.
- OPS-01: lock SHA-256 c15b526d487bd23a344f9408fea4d048aab29ad9c8b047e3138797c5616d847c, base b7fbfa31da6d92d19fcc6522582ae4f860821a8e.
- Base atual confirmada em origin/main: 00128af4eb8a70ee11814d2a4bb0e1f55b73e81e.

Este Work Order registra a divergência e cria lock próprio para o incremento de código. Ele não reescreve os locks antigos, não revalida o Work Order operacional, não arma o invoker e não concede autorização para a Fase B.

## SCOPE

- Versionar launch-authorized-window.py e windows_telemetry.py usados pelo candidato.
- Adicionar ao supervisor nove IDs fechados: inspeção/listagem do Paperclip, imagem e bind; criação, busca e remoção do candidato; e inspeção de telemetria. Cada operação constrói seu vetor de argumentos internamente e valida valores variáveis.
- Vincular byte a byte as cinco fontes CAP-01 do bundle: runner, guards, policy, launcher e telemetria.
- Acrescentar regressão sintética que prova os nove call sites fixos e simula subprocess.run; atualizar asserções do teste de parada para exigir operação fixa, ID completo e resultado confirmado.
- Compilar um novo pacote local desarmado depois de fixar o HEAD da PR, com manifesto/digests e evidência sanitizada da comparação byte a byte.

## FILES / SOURCES

- Canônicas: docs/Checkpoint.md, docs/Decisions-Ledger.md, docs/Scope.md, docs/Definition-of-Done.md, docs/Architecture.md, docs/Requirements.md, docs/Security.md e docs/Backlog.md.
- Fontes somente leitura: scripts/infra/cap01/supervisor_guards.py e supervisor_policy.py, além das fontes canônicas listadas acima.
- Arquivos a alterar: scripts/infra/cap01/supervisor_runner.py, scripts/infra/cap01/launch-authorized-window.py, scripts/infra/cap01/windows_telemetry.py, scripts/infra/check_cap01_bundle.py; tests/test_cap01_supervisor_diagnostics.py, tests/test_cap01_bundle.py e tests/test_cap01_launcher_operations.py.
- Governança deste incremento: este Work Order e o Context Lock indicado acima.
- Allowlist exata para escrita: os sete arquivos a alterar acima, este Work Order e seu Context Lock. As fontes somente leitura não entram na allowlist. Nenhum checkpoint, lock anterior, arquivo de runtime, invoker operacional versionado ou dado do host será alterado.

## OUT OF SCOPE

- Armar, executar ou ativar qualquer invoker; invocar Docker, WSL, Paperclip, carga, backup, restore ou parada real.
- Acessar segredos, dados reais, banco, login ou configuração; deploy, VPS, rede externa, agentes/workflows ou gastos.
- Alterar CPU/RAM/tempo/rede/escrita/swap/mounts, watchdog, lógica de abortagem, política operacional, checkpoint ou estado da issue #12.
- Renovar janela, Context Lock operacional, permissão CAP-01 ou qualquer autoridade da Fase B.

## REQUIREMENTS

- IDs de operação são literais constantes; chamadas com lista/arbitrary argv, PATH search, fallback ou shell=True falham em regressão.
- O executável segue sendo o caminho absoluto fixo já aprovado; parâmetros variáveis aceitos limitam-se a ID completo, nonce, digest de imagem e os dois caminhos Windows locais estritos da fixture.
- O comando de criação mantém --network none, raiz read-only, 1 vCPU, 512 MiB e swap limitado a 512 MiB; criação e remoção mantêm timeouts atuais.
- Falhas continuam sanitizadas e check=True; parar/limpar continua validando identidade completa e estado após a chamada.
- O invoker incluído no pacote candidato permanece UNARMED, com permit não fixado. A revisão do pacote não qualifica capacidade operacional.

## ACCEPTANCE CRITERIA

- **AC1 — nove chamadas integradas:** AST encontra exatamente oito IDs literais no launcher e um na telemetria; nenhum call site passa argv.
- **AC2 — comandos fechados:** teste usa apenas fixtures sintéticas e subprocess.run simulado para conferir argv exato, caminho do executável, timeout e shell=False nas nove operações; inputs inválidos não iniciam subprocesso.
- **AC3 — parada preservada:** teste exige ID de container completo na verificação e na chamada CONTAINER_STOP, timeout atual e estado final exited/parado.
- **AC4 — bundle ligado à fonte:** mudanças auto-consistentes no manifesto não podem substituir byte algum das cinco fontes CAP-01 rastreadas no Git.
- **AC5 — sem mudança de política:** limites, relógios, abortos, limpeza e permissões do fixture não se ampliam; revisão estática e regressões demonstram isso.
- **AC6 — gates:** testes locais, CI e revisões independentes passam no SHA exato da PR; pacote final é recompilado e revisado nesse SHA.
- **AC7 — estado preservado:** issue #12 permanece OPEN; checkpoint e locks OPS-01/DIAG-01 permanecem intactos; CAP-01 segue sem nova tentativa e sem autorização operacional.

## VALIDATION / EVIDENCE

- python -B -m unittest discover -s tests -p test_cap01_launcher_operations.py -v
- python -B -m unittest discover -s tests -p test_cap01_supervisor_diagnostics.py -v
- python -B -m unittest discover -s tests -p test_cap01_bundle.py -v
- Suíte offline do candidato python -B -m unittest -v test_supervisor_offline test_cap01_launcher_operations (somente processos sintéticos/mocados; nunca Docker).
- python -B -m py_compile nos módulos CAP-01 alterados e git diff --check.
- Verificador scripts/infra/check_cap01_bundle.py deve confirmar integridade, HEAD esperado, load=NOT_RUN e comparação byte a byte.
- CI e scanners requeridos na PR; auditoria independente deve citar o HEAD e digests exatos.

## DELIVERABLES

- Código e regressões offline, Context Lock novo, PR draft com Evidence Bundle e pacote candidato local UNARMED com digest SHA-256 do ZIP, manifesto e invoker.
- Registro sanitizado da divergência dos locks antigos e proposta de revalidá-los em Work Orders/execuções próprias antes de qualquer atividade operacional.
- Checkpoint Delta apenas proposto: “launcher e telemetria CAP-01 integrados por IDs fixos; capacidade permanece NOT_RUN/NOT_PASS, sem autorização; issue #12 aberta”.

## STOP CONDITION

Parar se origin/main, issue, fingerprints ou allowlist divergirem; se a correção exigir mudança de limite/política ou acesso ao runtime; se qualquer teste chamar Docker/WSL/rede; se o pacote deixar de estar UNARMED; ou se revisão/CI apontar defeito HIGH/CRITICAL. Não integrar a PR nesta etapa.
