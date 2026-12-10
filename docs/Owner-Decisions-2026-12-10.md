# Decisões do proprietário — 2026-12-10 (registradas pelo executor)

Autorizações verbais do proprietário nesta sessão (chat, 2026-12-10):
"1 Autorizado" · "3 você decide … autorizo você a escolher e resolver" ·
"4 faça isso você também, autorizado" · "5 vou deixar público mesmo por enquanto".
Este registro **não** é ata formal nem substitui ADR numerada no
`docs/Decisions-Ledger.md`; ele consolida as decisões P0 do TODO mestre
(`docs/Status-Audit-2026-12-10.md`) para destravar execução. Qualquer item
"resolved" abaixo significa *direção decidida*, não capacidade operacional provada.

## D-P0-1 — Janelas operacionais (CAP-01, backup, restore): AUTORIZADO

O proprietário autorizou as janelas da Fase B de `NLE-INFRA-WO-003/OPS-01`,
**uma autorização por ação**, mantidos todos os gates do Work Order
(operador, janela integral, SHA revisado, canal de aborto, evidência
sanitizada, auditor independente). Autorização genérica não dispensa:
confirmação de criptografia do destino, `-SecretRecoveryConfirmed` do
backup, nem leitura de retorno pós-ação. Critérios da issue #12 seguem
`NOT_RUN` até evidência real de cada janela.

## D-P0-2 — Recuperação de `paperclip.env`: método a confirmar na janela

O arquivo de segredos vive fora do Git (`D:\NexLabs\Paperclip\secrets\paperclip.env`,
existência verificada sem leitura de conteúdo) e **nunca** entra no ZIP de
backup. Antes do backup frio, o operador deve confirmar método protegido
separado de recuperação dessa configuração (`-SecretRecoveryConfirmed`);
sem isso, o guardrail do OPS-01 bloqueia — corretamente.

## D-P0-3 — Grant `tasks:assign` do importador nativo: DECIDIDO

Contexto: o serviço de portabilidade pinado concede `tasks:assign` a agentes
novos no fluxo de contratação (evidência IMPORT-CONTRACT-01 AC04), enquanto o
fluxo `setupOnly`/rascunho (PR #47) cria agentes pausados **sem** grants padrão.

Decisão: **o caminho padrão de provisionamento é o fluxo de rascunho/setup**
(preview → setup), sem grants implícitos. O fluxo de contratação/importação
que pede `tasks:assign` só pode ser usado por lote, com aprovação explícita
do proprietário registrada no Work Order do lote e justificativa de necessidade.
Nenhum grant é aceito silenciosamente; a prévia de lote deve continuar
sinalizando grants solicitados (comportamento atual da PR #48).

## D-P0-4a — Rede privada: WireGuard RATIFICADO como direção

Ratificada a direção WireGuard para o escopo vivo de `NLE-INFRA-WO-002`
(hoje só contratos offline). Ratificação de tecnologia **não** autoriza
instalação/configuração: deploy exige WO próprio, janela, e preflight de
identidade/chaves. Até lá, nenhum descriptor de rede vira configuração real.

## D-P0-4b — Assinatura de produção e custódia de chaves: DIREÇÃO RATIFICADA

- Segredos só como `SecretRef` opaco versionado em Git; valores apenas em
  custódia do sistema operacional/Paperclip vault (mesmo padrão do AC16:
  `credential_source=paperclip_vault`), nunca em repo, fixture ou log.
- O verifier HMAC atual é **test-only** e não pode ser promovido a produção.
- A seleção concreta de verifier/custódia (algoritmo, rotação, revogação)
  fica para o preflight vivo de `NLE-INFRA-WO-004`, fail-closed até lá:
  nenhuma aprovação HIGH_ASSURANCE de produção sem essa definição implementada
  e testada. Esta ratificação é de direção e restrições, não de mecanismo.

## D-P0-4c — Identidade: Paperclip nativo é a fonte de verdade

Identidades, grants e conexões são os do Paperclip (reconciliados por
read-back, começando pelo Zeus em `NLE-INFRA-WO-004`); não se cria segunda
base de identidade. Adapters externos, se existirem, apenas projetam claims
verificáveis para os contratos de `security/` — nunca concedem acesso por si.

## D-P0-5 — Repositório público temporário: MANTIDO

Por decisão do proprietário (2026-12-10), o repositório permanece **público**
durante o desenvolvimento revisado, sob NLE-ADR-BOOT-007. Nenhum dado de
cliente, segredo ou evidência operacional bruta entra no Git. A conversão
para privado volta a ser gate antes de produção/dados reais; billing segue
`UNVERIFIED` até leitura explícita.

## D-P0-6 — 9Router e teto de gasto: NÃO ADOTADO / US$0 MANTIDO

9Router (opcional em `NLE-INFRA-WO-005`) **não** é adotado neste ciclo; nenhuma
dependência nova é introduzida por ele. O teto de gasto adicional segue
**US$0**; qualquer exceção exige novo escopo aprovado.

## Efeito prático

- #12 (INFRA-WO-003): caminho destravado para as três janelas (CAP-01 →
  backup → restore), cada uma com evidência própria; nenhum critério fecha
  por inferência.
- #13/#14 (INFRA-004): reconciliação viva do Zeus e lote piloto pausado pelo
  fluxo de rascunho ficam autorizados como próximos passos operacionais.
- Nada aqui aprova produção, deploy público, ativação ampla de agentes/
  workflows, trading real ou gasto.
