# NLE-INFRA-WO-003/OPS-01 — hardening offline e execução local supervisionada

- **Issue pai:** [#12 — NLE-INFRA-WO-003 · Provar recuperação do Paperclip e capacidade do Windows](https://github.com/KayzenRoot/nexlabs-pipeline/issues/12)
- **Base:** `b7fbfa31da6d92d19fcc6522582ae4f860821a8e` · árvore `5e2e667ca62931505cae14bcc8668cf221984ef0`
- **Branch:** `work/nle-infra-wo-003-ops-01`
- **Context Lock:** `locks/NLE-INFRA-WO-003-OPS-01-context-lock.json`
**Risco:** HIGH_ASSURANCE · **estado inicial:** `PHASE_A_OFFLINE_ONLY`

## OBJECTIVE

Preparar de forma revisável e fail-closed a execução local que poderá fechar os critérios operacionais da issue #12. A Fase A corrige os guardrails dos scripts de recuperação e valida esses guardrails sem runtime. A Fase B só poderá ocorrer em janelas separadas, com autorização explícita e renovada do proprietário para cada ação. Este Work Order e sua PR **não** autorizam carga, login, backup, restore, parada/reinício do Paperclip ou ativação de agente/workflow, e não fecham a issue #12.

## CONTEXT

- `docs/Checkpoint.md` registra PREP-01 integrado pela PR #25 e exige Work Order operacional, Context Lock fresco, operador/janela e autorização explícita antes de qualquer operação.
- A issue #12 continua OPEN, com quatro critérios não marcados. O inventário INV-01 tem evidência local sanitizada, mas a carga CAP-01, o backup frio, o restore validado e RPO/RTO continuam `NOT_RUN`.
- O precheck offline CAP-01, SHA-256 `20ba0a77f070b473e99d35ee7cb7f00b50f39e14b710a7ff21933f4619d1e7d9`, foi aprovado independentemente apenas para preparação. A revisão SHA-256 `ba8ac66a60d471edbe34263183bb2b7fffa2a425976d3b74f300c38438ea153c` registra invoker intencionalmente `UNARMED`, sem leitura de cgroup `memory.current/max/peak` e sem resultado de carga. A aprovação não autoriza nova janela.
- Uma tentativa local anterior terminou antes da carga (`load=NOT_RUN`, nenhum candidato restante). Ela não qualifica capacidade.
- Auditoria estática no base identificou que o helper de permissões do restore usava a rede padrão do Docker; o script de backup não exigia destino criptografado nem impedia `-SkipServiceStop`; e `Restore-Paperclip.ps1` podia imprimir `RESTORE_OK` sem validação de banco, vault ou health.
- A instalação reportada saudável e as medidas locais anteriores são evidência datada, não precondição atual. Todas as verificações dinâmicas devem ser repetidas na janela autorizada. A memória disponível da VM WSL, o limite do cgroup e o uso do cgroup são medidas distintas; ausência de contadores de uso permanece `UNKNOWN/NOT_RUN`.

## SCOPE

### Fase A — permitida agora, offline
- Atualizar a regressão estática do contrato de backup para o caminho normalizado dataPath; em falha de teste, publicar apenas código de erro sintético, sem caminho local.

- Exigir prova local de criptografia completa e proteção ativa do volume de destino antes de parar o Paperclip para backup. Falha, API indisponível ou destino sem letra de unidade local aborta antes de qualquer parada.
- Proteger o destino contra escrita acidental em raiz de volume, diretórios do Windows/Program Files, reparse points, diretórios sobrepostos a dados/segredos e pastas existentes sem ACL privada; não redefinir uma ACL existente para fazê-la passar. O alvo do restore também rejeita antepassados reparse antes de validar o volume.
- Remover o atalho `-SkipServiceStop` do caminho de backup frio.
- Restringir o helper Docker de permissões do restore a imagem já presente e pinada, sem rede, com filesystem raiz read-only e somente o bind do destino isolado.
- Trocar a mensagem enganosa `RESTORE_OK` por estados que distingam extração, correção de permissões e validação de recuperação ainda pendente.
- Adicionar testes offline sem Docker, WSL, host, segredos ou dados do Paperclip; executar esses testes no CI Windows já existente.
- Registrar neste Work Order o plano futuro, a matriz da issue #12, os gates de autorização e os bloqueios `UNKNOWN`.

### Fase B — documentada, NÃO AUTORIZADA neste incremento

1. CAP-01: uma única fixture sintética, descartável, sem rede/dados reais, até 10 min, 1 vCPU, 512 MiB RAM, sem swap adicional e até 256 MiB escritos. A janela de 35 min precisa estar integralmente disponível antes de iniciar; observar 5 min de baseline, até 10 min de carga e 15 min de recuperação/limpeza. Rejeitar estágio depois de `T+4:00` e execução depois de `T+4:30`; em qualquer gate perdido, manter `NOT_RUN` sem criar candidato.
2. Backup: login somente pelo proprietário na interface suportada, sem compartilhar senha/token com o executor. A autenticação deve ser resolvida pelo proprietário; nenhum reset, leitura de segredo, acesso ao banco ou bypass faz parte deste WO. Exigir janela separada para parada/retorno, volume de destino comprovadamente criptografado, ponto de consistência, backup frio, manifesto/hash e leitura posterior de health/persistência.
3. Restore: janela separada e autorização específica para a criação do helper/cópia isolada. Exigir destino novo, vazio, local e criptografado; impedir rede externa, efeitos, agentes e workflows; nunca substituir a origem. A cópia não pode iniciar com credenciais reais sem autorização específica para esse uso isolado. Verificar integridade do banco e do vault, versão/schema e health; extração de ZIP e reparo de permissões não bastam.
4. Medir RPO observado contra o alvo de 24 h e RTO observado contra o alvo de 4 h usando timestamps reais. Alvos não são resultados. Anexar apenas evidência sanitizada e auditoria independente do SHA exato; manter #12 aberta até todos os critérios passarem e o checkpoint ser revisado.

Cada fase operacional requer autorização nova e delimitada, com operador, início/fim em BRT, ações permitidas, impacto esperado, canal de abortagem e SHA revisado. A janela CAP-01 não autoriza backup/restore; a janela de recuperação não autoriza carga. Parada, restart, acesso a dados/segredos, execução de cópia, rede ou efeito externo nunca são inferidos de uma autorização genérica.

## OUT OF SCOPE

- Executar qualquer comando Docker/WSL contra o engine ou host, criar/iniciar/parar/remover containers, executar fixture/carga ou sondar saúde durante a Fase A.
- Alterar Docker Desktop, Paperclip, compose, imagem, credenciais, usuário/senha, vault, dados, ACLs reais, BitLocker, disco ou configuração global.
- Criar, abrir, descriptografar, copiar, mover ou restaurar backup real; autenticar; acessar segredos ou dados privados.
- VPS/SSH, deploy, rede externa, custos, mudança de conta, chamadas de modelo, ativação/importação de agentes, workflows, heartbeats ou efeitos reais.
- Marcar qualquer critério operacional da issue #12 como concluído, fechar a issue ou promover um checkpoint nesta Fase A.

## FILES / SOURCES TO READ

- `docs/Checkpoint.md`, `docs/Decisions-Ledger.md`, `docs/Backlog.md`, `docs/Scope.md`, `docs/Definition-of-Done.md`, `docs/Architecture.md`, `docs/Requirements.md`, `docs/Security.md`, `docs/Deployment.md`, `docs/Test-Benchmark-Plan.md`, `docs/Governance.md`.
- `work-orders/NLE-INFRA-WO-003-PREP-01.md`, seu Context Lock e `locks/source-lock.json`.
- `sources/NexLabs_Infrastructure_Plan/infra-qualification.json`, `sources/NexLabs_Infrastructure_Plan/runtime-policy.json`, `deploy/compose.yaml`, `deploy/local/compose.yaml`, `deploy/image-lock.json`.
- `scripts/windows/README.md`, `Backup-Paperclip.ps1`, `Restore-Paperclip.ps1`, `Paperclip.Common.ps1`, `Test-PaperclipDeployment.ps1` e `.github/workflows/docs-validation.yml`.
- Issue #12, estado e corpo vinculados ao hash no Context Lock. Evidências locais sanitizadas são referidas somente por digest; não copiar medidas do host, caminhos pessoais, valores de segredo ou conteúdo de backup para GitHub.

- tests/deployment/test_deploy_contract.py — contrato estático de enumeração de arquivos de backup.

## REQUIREMENTS / ARCHITECTURE RULES

1. A Fase A opera somente sobre código versionado e fixtures sintéticas. Seus testes não podem invocar Docker/WSL, rede, serviços Paperclip, login ou dados reais.
2. `Get-BitLockerVolume` deve ser consultado apenas no caminho de execução futuro, sem imprimir seu objeto completo. Aceitar somente `VolumeStatus=FullyEncrypted` e `ProtectionStatus=On`. Destino relativo, drive-relative, UNC, raiz de volume, diretório protegido do sistema, reparse point, sobreposição com dados/segredos, ACL existente não privada, estado parcial, desligado, indisponível ou não interpretável deve falhar antes de `docker compose stop`; não habilitar criptografia nem redefinir ACL existente automaticamente, nem pedir elevação. O restore deve rejeitar reparse points em todos os antepassados do destino antes da extração.
3. O backup existente inclui `data/`, mas não `secrets/paperclip.env`. O uso e a recuperação dessa configuração de segredo continuam `UNKNOWN`. Não declarar recuperação completa nem iniciar operação até a dependência e sua guarda segura serem confirmadas sem expor valores.
4. O helper do restore deve passar `--pull=never`, `--network none` e `--read-only`, usar a imagem pinada já no cache, limitar CPU/memória/processos e capabilities, e montar somente o diretório de restore em `/paperclip`. Nenhuma porta, Docker socket, privilégio ou volume adicional. O destino é rejeitado se a criptografia integral e a proteção BitLocker não puderem ser comprovadas ou se algum antepassado for reparse.
5. `RESTORE_STAGED_VALIDATION_PENDING` significa somente que extração e reparo do sistema de arquivos terminaram; não significa integridade do banco/vault ou serviço saudável. Se o reparo não ocorrer, reportar `RESTORE_EXTRACTED_ONLY_VALIDATION_REQUIRED` e sair com erro não zero. Nunca emitir `RESTORE_OK` neste caminho.
6. A amostra `/proc/meminfo` `MemAvailable` da distro Docker Desktop mede memória disponível da VM. Não é `memory.max`, `memory.current`, `memory.peak` nem RSS do processo. O precheck não obteve os contadores cgroup; não os fabricar ou inferir. Qualquer dado ausente continua `UNKNOWN/NOT_RUN` e aborta a execução se for exigido pelo invoker aprovado.
7. Teto adicional `US$0`; nenhuma dependência, runner pago, mudança de proteção GitHub, bypass, VPS, deploy ou ativação.

## ACCEPTANCE CRITERIA

### Fase A — critérios desta PR

- **AC-A1 — Source Check e Context Lock:** origin, base/head/tree, issue #12 e fingerprints correspondem aos valores declarados; Work Order e lock limitam os caminhos alterados.
- **AC-A2 — Backup fail-closed:** rejeitar caminhos relativos/drive-relative e aliases 8.3 com qualquer quantidade de dígitos antes da normalização/parada; verificar criptografia, proprietário confiável e ACL privada do destino; definir PAPERCLIP_DATA_DIR antes do lookup Compose e comprovar imagem/health e um bind ativo com destino exato e case-sensitive `/paperclip`, correspondente à pasta de dados que será arquivada; bloquear hard links ou metadado indisponível antes do ZIP. Preservar retorno e readback de health/bootstrap após qualquer tentativa de parada. Isso não comprova persistência de dados da aplicação.
- **AC-A3 — Restore isolado:** destino local absoluto validado antes da normalização; destino BitLocker e antepassados sem reparse validados antes da extração; argumentos do helper provam `--pull=never`, `--network none`, `--read-only`, limites de CPU/memória/processos, capabilities mínimas e somente o bind do destino. Imagem ausente falha sem pull.
- **AC-A3 complemento — Arquivo de restore local:** o arquivo fonte do backup deve ser local absoluto antes de leitura/normalização; rejeitar UNC, relativo e drive-relative para impedir acesso SMB implícito.
- **AC-A4 — Estado honesto:** saída de restore não declara conclusão integral; banco/vault/schema/health continuam explicitamente pendentes.
- **AC-A5 — Teste offline:** o teste PowerShell passa com fixtures de BitLocker/ACL, proprietário, caminhos absolutos/alias, mounts Windows/Docker Desktop com destino case-sensitive, hard links sintéticos, paths relativos de restore, limpeza sob `RUNNER_TEMP` distinto de `TEMP`, estado do restore e argumentos do helper; comprova zero chamadas Docker/WSL/rede.
  - Regressões offline para archive e target cobrem UNC, relativo e drive-relative sem acesso à rede.
- **AC-A6 — CI e auditoria:** CI Linux/Windows e scanners obrigatórios passam no SHA exato; revisão independente APPROVED sem defeito HIGH/CRITICAL no escopo da Fase A.
- **AC-A7 — Limites:** issue #12 continua OPEN; inventário/carga/backup/restore/RPO/RTO não são promovidos a PASS por esta PR. Worktree sem segredos e sem alterações de runtime.

### Fase B — critérios operacionais; todos iniciam NOT_RUN

| Critério da issue #12 | Prova necessária | Estado antes de nova autorização |
|---|---|---|
| Inventário e capacidade | INV-01 sanitizado mais CAP-01 em janela completa; RAM Windows, MemAvailable da VM, limites cgroup, disco e health separados | `PARTIAL / NOT_RUN` |
| Backup frio autenticado | Operador proprietário, destino criptografado, cobertura de estado/segredo resolvida, parada limpa, hash e retorno saudável | `NOT_RUN` |
| Restore e RPO/RTO | Restore em alvo isolado, integridade DB/vault/schema/health, timestamps reais e procedimento de retorno | `NOT_RUN` |
| Evidência e veredito | Evidence Bundle sanitizado e auditor independente do SHA operacional exato | `NOT_RUN` |

## TESTS / EVIDENCE

- Teste local determinístico da política PowerShell conforme AC-A5; deve registrar zero uso de Docker/WSL/rede e remover apenas arquivos sintéticos que ele próprio criar.
- Execução local no SHA publicado `6be9b30c2223b814990e40787e35b217c82323aa`: teste PowerShell offline — PASS, exit 0, 89 casos sintéticos; zero chamadas Docker/WSL/rede. Teste de contrato Python — PASS, 14 testes; validação do Source Pack — PASS. CI e auditoria independente do SHA publicado continuam pendentes.
- CI existente: `docs-validation` (validação do Source Pack, testes Python, registry, security, workflow e scan) e `security-windows`; incluir a execução do teste PowerShell offline no job Windows.
- Não executar `Backup-Paperclip.ps1`, `Restore-Paperclip.ps1`, scripts Docker/WSL, `docker stats`, invoker CAP-01 ou comandos de health durante esta Fase A.
- Evidence Bundle: base/head/tree; Context Lock e SHA-256; diff; comandos/exit codes; CI/scanners; matriz AC-A1–A7; veredito independente; limites, correções e riscos; hashes das evidências locais sem seus caminhos/conteúdos.

## DELIVERABLES

- Este Work Order e Context Lock fresco.
- Guardrails de backup/restore e testes offline, mais execução desses testes no CI Windows.
- PR revisável, Evidence Bundle e parecer independente em português.
- Delta de checkpoint apenas proposto: “hardening offline integrado; issue #12 permanece aberta e os critérios operacionais continuam NOT_RUN”. A promoção do checkpoint pertence à conclusão operacional e auditoria posterior.

## REVIEW FORMAT

Auditoria independente do SHA integrado: **APPROVED / CORRECTION REQUIRED / BLOCKED**, com matriz AC-A1–A7, arquivos/linhas, testes reproduzidos, limites observados e verificação explícita de que nenhuma operação local foi autorizada ou executada. O parecer da Fase A não aprova a Fase B.

## STOP CONDITION

Parar diante de base/origin/issue/fingerprint divergente, diff fora da allowlist, teste ou scanner falho, destino de backup sem criptografia comprovável, ambiguidade sobre o arquivo secreto externo, necessidade de login/reset/elevação/reconfiguração, health ou telemetria desconhecidos para a ação solicitada, janela insuficiente, segredo/dado privado, custo, rede, efeito ou ativação. Não ampliar escopo nem converter `UNKNOWN`/`NOT_RUN` em PASS.

## OPS-01 CORRECTION REQUIREMENTS — 2026-12-03

Estas correções fazem parte da mesma Work Order e complementam os critérios AC-A2, AC-A3, AC-A5 e AC-A6; prevalecem quando detalham o comportamento de backup/restore:

- Antes de qualquer resolução de caminho ou acesso ao runtime, o backup exige confirmação explícita do operador (`-SecretRecoveryConfirmed`) de que existe um método protegido separado para recuperar a configuração de segredos. O arquivo `paperclip.env` nunca entra no ZIP; a existência e suficiência do método separado continuam `UNKNOWN` até confirmação operacional independente.
- Antes da parada, rejeitar overrides Docker (`DOCKER_HOST`, `DOCKER_CONTEXT`, TLS/certificados), aceitar somente endpoint local `npipe://`, fixar esse endpoint em cada chamada ao engine e conferir a identidade, referência de imagem pinada por digest e estado `running|healthy` do container.
- Rejeitar aliases curtos 8.3 (`~N`) antes da normalização do Windows. Excluir somente `.codex/tmp` e seus descendentes, manter `.codex/tmp-extra` e demais caminhos limítrofes, rejeitar reparse points e falhar antes da criação do ZIP se não houver arquivo elegível. Revalidar destino criptografado, ACL dos antepassados e reparse points imediatamente antes de criar o arquivo.
- A origem do backup deve ser um caminho local absoluto sem alias 8.3; configurar PAPERCLIP_DATA_DIR antes do lookup Compose e comparar o bind ativo /paperclip com a pasta data que será arquivada. Aceitar somente fonte Windows absoluta ou a forma Docker Desktop /run/desktop/mnt/host/<drive>/...; fonte/tipo/formato desconhecido aborta antes da parada.
- Rejeitar caminhos relativos e drive-relative antes de GetFullPath. Exigir que o destino e todos os antepassados relevantes tenham proprietário confiável; o diretório final existente deve pertencer ao usuário operador.
- Antes de criar o ZIP, consultar o número de links do arquivo por handle local. Exigir exatamente um; contagem múltipla ou indisponível aborta. Uma fixture sintética de link físico para conteúdo de segredo deve falhar sem criar alvo de backup.
- O teste hospedado usa RUNNER_TEMP se definido e GetTempPath como fallback, validando esse caminho com o mesmo detector de alias. A falha de CI por alias no diretório temporário não permite relaxar o guard de produção.
- Depois de qualquer tentativa de parada, executar tentativa de start, espera por health e leitura posterior de health/bootstrap mesmo que o start lance erro. Acumular as falhas e retornar código diferente de zero; não afirmar recuperação saudável quando algum passo falhar.
- No restore, revalidar BitLocker, ACL de antepassados e reparse points antes da criação do destino, após a aplicação da ACL e depois da extração. Exceção ou indisponibilidade no reparo de permissões deve produzir `RESTORE_EXTRACTED_ONLY_VALIDATION_REQUIRED`, código de saída não zero e nenhuma alegação de `RESTORE_OK`.
- O teste offline deve cobrir esses casos com fixtures sintéticas, verificar a ordem de preflight/parada e revalidação, provar zero chamadas Docker/WSL/rede e restaurar todas as variáveis Docker do processo ao estado original.
- A checagem de ACL bloqueia escrita por principais não confiáveis, mas não separa processos executados sob a mesma identidade Windows. As revalidações reduzem a janela TOCTOU sem eliminá-la; registrar essa limitação e exigir operador local confiável e ACLs de host protegidas para qualquer operação futura.

## CORRECTION ACCEPTANCE MATRIX

| Complemento | Evidência offline esperada | Estado desta Work Order |
|---|---|---|
| Confirmação e exclusão dos segredos | teste do guard antes de path/runtime; fixture sintética `paperclip.env` ausente do ZIP | PASS local — CI e auditoria pendentes |
| Endpoint/container local pinado | endpoint remoto e overrides rejeitados antes do CLI; inspeção de código confirma host explícito em cada chamada de runtime; identidade antes de stop | PASS local — CI e auditoria pendentes |
| Exclusão por fronteira e ZIP vazio | `.codex/tmp` ausente, `.codex/tmp-extra` presente, nenhum ZIP criado quando todo conteúdo é excluído | PASS local — CI e auditoria pendentes |
| Retorno e readback após falha | simulação de start com erro ainda chama wait e health/bootstrap readback; resultado não zero | PASS local — CI e auditoria pendentes |
| Restore honesto | exceção de reparo resulta em extração-only e código não zero; revalidação antes/depois da extração | PASS local — CI e auditoria pendentes |
| Origem e mount do backup | env Compose definido antes do lookup; rejeita volumes de rede/indisponíveis, antepassados reparse e itens reparse na enumeração; metadata sintético confirma bind case-sensitive /paperclip igual a dataDir | PASS local — CI e auditoria pendentes |
| Segredo por hard link | hard link sintético de arquivo descartável é rejeitado antes da criação de qualquer ZIP | PASS local — CI e auditoria pendentes |
| Paths e proprietário | ~10/~123, relativo, drive-relative e owner não confiável cobertos sinteticamente | PASS local — CI e auditoria pendentes |
| Destination Linux case-sensitive | destino `/PAPERCLIP` é rejeitado e somente `/paperclip` exato é aceito | PASS local — CI e auditoria pendentes |
| Target de restore absoluto | relativo e drive-relative rejeitados antes de normalização no script e helper | PASS local — CI e auditoria pendentes |
| Arquivo fonte de restore local | UNC, unidades mapeadas, relativo, drive-relative e antepassados reparse do ZIP/sidecar rejeitados antes de leitura; alvo de restore também exige volume local | PASS local — CI e auditoria pendentes |
| Cleanup do runner | cleanup usa o mesmo base selecionado; fixture valida `RUNNER_TEMP` diferente de `TEMP` | PASS local — CI pendente |
| Corrida sob a mesma identidade | limitação explícita em README/evidência; sem alegar eliminação de TOCTOU | Limitação residual, requer controle operacional |

## CORRECTION DELTA — CI runs 47224724733 e 47227823303

- A allowlist inclui tests/deployment/test_deploy_contract.py somente para atualizar a expectativa estática do identificador DataDir para dataPath normalizado.
- O helper do teste PowerShell publica somente códigos sintéticos; mensagens inesperadas são reduzidas a NON_CANONICAL_ERROR, sem caminhos locais.
- No run 47227823303, o job Windows falhou em live_data_overlap_rejected: esperava BACKUP_TARGET_OVERLAPS_LIVE_DATA, mas o guard correto rejeitou primeiro o alias 8.3 do caminho temporário do runner com BACKUP_TARGET_SHORT_PATH_UNSUPPORTED. A fixture passou a preferir RUNNER_TEMP, com fallback para GetTempPath e o mesmo guard; nenhuma proteção de produção foi relaxada.
- A revisão independente encontrou e este delta corrige: sufixos 8.3 com múltiplos dígitos; normalização de caminho relativo antes da rejeição; PAPERCLIP_DATA_DIR ausente antes de compose ps; falta de prova do bind ativo /paperclip contra a pasta arquivada; comparação case-insensitive incorreta do destino Linux; inclusão potencial de conteúdo secreto por hard link; e falta de validação do proprietário das ACLs.
- A CI do SHA `6be9b30c2223b814990e40787e35b217c82323aa` confirmou que os 89 checks locais passaram, mas falhou na limpeza porque comparava `RUNNER_TEMP` com `TEMP`. O cleanup agora é ancorado ao temp base selecionado e tem fixture sintética com bases diferentes. A revisão também exigiu rejeitar destino `/PAPERCLIP` com comparação ordinal e paths relativos/drive-relative no restore antes de `GetFullPath`.
- Evidência local no SHA `6be9b30c2223b814990e40787e35b217c82323aa`: teste PowerShell com 89 casos sintéticos PASS e zero chamadas Docker/WSL/rede; teste Python de contrato (14) e validação do Source Pack PASS. Restam CI completo e auditoria independente no SHA publicado.
- Candidato de correção sobre a base `6be9b30c2223b814990e40787e35b217c82323aa`: teste PowerShell offline PASS com 94 casos; Python de contrato (14), Source Pack, parser de 10 scripts e `git diff --check` PASS; nenhuma chamada Docker/WSL/rede. CI e auditoria independente do novo SHA ainda pendentes.

## CORRECTION DELTA — review at 7b51fed

- A revisão final apontou risco de acesso SMB implícito quando o arquivo de backup de restore era UNC. O script e helper agora exigem arquivo local absoluto antes de normalizar ou ler, com rejeições sintéticas de UNC, relativo e drive-relative.
- Candidato local: teste PowerShell offline PASS com 99 casos; Python contract 14 PASS; Source Pack PASS (6 ZIPs / 364 fontes); parser de 10 scripts e git diff check PASS; zero chamadas Docker/WSL/rede. CI e revisão independente do novo SHA ainda pendentes.

## CORRECTION DELTA — drive mappings e reparse points de origem

- As revisões independentes do SHA ec07a256d00577dba541ad9a8a984cc9df124be0 demonstraram que a validação apenas sintática aceitava uma letra de unidade mapeada para rede e não bloqueava junctions no caminho do ZIP de restore.
- A validação agora consulta apenas o tipo local da unidade e aceita Fixed ou Removable; Network, Unknown e estado indisponível falham fechados. O fallback padrão para D: consulta metadados da unidade antes de selecioná-la, sem sondar D:\ com Test-Path.
- Antes de qualquer sondagem, os caminhos existentes são examinados do volume até o destino e antepassados reparse são rejeitados. A origem de dados do backup é percorrida uma pasta por vez; qualquer item reparse interrompe o backup antes da descida. Restore aplica o mesmo guard ao arquivo ZIP e ao sidecar antes de Test-Path, Get-Content, hash ou extração. Os caminhos de destino também recebem a validação top-down antes dos demais checks.
- Fixtures offline usam um stub que retorna Fixed ou Network e cobrem arquivo de restore sob junction local e junction dentro da árvore de backup. O harness não consulta DriveInfo real; nenhuma unidade mapeada, compartilhamento, rede, Docker, WSL ou Paperclip foi acessado.
- Validação local candidata: powershell.exe -NoLogo -NoProfile -File scripts/windows/Test-PaperclipRecoveryPolicy.ps1 — PASS, 106 casos e marcador no_docker_wsl_or_network_calls; python -m unittest discover -s tests/deployment -p test_deploy_contract.py -v — PASS, 14 testes; python scripts/validate_sources.py — PASS, 6 ZIPs/364 fontes; parser AST dos 9 scripts PowerShell e git diff --check — PASS. A CI e a revisão independente devem ser confirmadas no novo SHA publicado.
- A limitação TOCTOU sob a mesma identidade Windows permanece; nenhuma evidência nesta fase qualifica a Fase B. Issue #12 continua aberta e CAP-01/backup/restore/RPO/RTO continuam NOT_RUN ou UNKNOWN.
