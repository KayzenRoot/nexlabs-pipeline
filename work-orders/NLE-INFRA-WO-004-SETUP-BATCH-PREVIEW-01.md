# NLE-INFRA-WO-004-SETUP-BATCH-PREVIEW-01

## Objetivo e contexto

Preparar a prévia de um lote pausado para a issue #14. A base é a main 8bd2edd3c4627b2b26e6346c9b63c48b3dfbccee, após o ensaio de configuração da PR #47 e a verificação sintética local de 105 rascunhos pausados e 104 repetições. Usar o catálogo e a imagem Paperclip já fixados.

## Escopo

Compilar offline um inventário sanitizado com IDs de empresa, ambiente e agentes. Vincular a seleção explícita, preservar o Zeus informado e ordenar as identidades ausentes pelo catálogo. Entregar CLI, fixture sintética e testes. O Context Lock e o resultado do lote permanecem em evidência local.

## Aceite

- AC01. Exigir escolha de adapter, modelo, tamanho do lote e identidade da versão fixada. Aceitar somente ambiente local sem preparação de plugin.
- AC02. Rejeitar IDs inválidos ou ambíguos, Zeus ausente, vínculos contraditórios e identidade existente fora do estado pausado.
- AC03. Limitar o lote às identidades ausentes e manter IDs estáveis por empresa, com gestores disponíveis antes dos subordinados. Retomada aceita somente o inventário fornecido e preserva os vínculos existentes.
- AC04. Registrar os digests do inventário e do candidato correspondente, com aplicação desabilitada e zero chamadas de runtime. Testar com fixtures sintéticas.
- AC05. Validar o Source Pack, o registro, a suíte focada, a CI e a revisão independente no HEAD exato.

## Limites

A prévia usa apenas arquivos locais e não produz comandos de aplicação. Autenticação, coleta ao vivo, provisionamento, ativação, credenciais, VPS, deploy e custos estão fora do incremento. Parar a integração se identidade, diff, CI ou auditoria divergirem.
