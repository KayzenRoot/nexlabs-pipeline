# NLE-INFRA-WO-004-SETUP-REHEARSAL-01

## Objetivo

Preparar os agentes em rascunho pelo fluxo nativo da versão fixada do Paperclip. Base `3ce18112d7c28f165ec6624fd871da9dac75b205`. Incremento offline para as issues #13 e #14 após o ensaio de importação da PR #46.

## Escopo

Gerar em JSON os rascunhos ausentes e os vínculos sintéticos reaproveitando o catálogo. Na release fixada, a rota com `setupId` exige um usuário do board e usa `setupOnly`. A criação preserva a espera de configuração e pula os grants padrão do ciclo de contratação. Um ambiente de plugin pode acionar preparação. O ensaio usa fixture local, sem plugin. [Rota fixada](https://github.com/paperclipai/paperclip/blob/c0f132898d2a2677312d8c72096187b27a3d9a38/server/src/routes/agents.ts#L4831) · [Ciclo de contratação](https://github.com/paperclipai/paperclip/blob/c0f132898d2a2677312d8c72096187b27a3d9a38/server/src/services/agent-hiring.ts#L76)

## Aceite

- AC01. Exigir adapter e modelo explícitos, vincular o candidato e o pin e preservar o artefato de importação da PR #45.
- AC02. Gerar 104 rascunhos em ordem de gestores, usando IDs estáveis de fixture. Preservar Zeus e produzir zero rascunhos para inventário completo. Rejeitar entradas inválidas.
- AC03. Preparar o painel de configuração com pausa esperada, heartbeat desligado e as permissões mínimas da fixture. Simular a persistência no código pinado para verificar pausa, grants padrão e repetição com o mesmo `setupId`.
- AC04. Evidência do SHA exato, testes focados, validação de fontes, CI e revisão independente.

## Limites

Somente contrato e dados sintéticos. Configuração e permissões da instância instalada exigem leitura de retorno em etapa autorizada. O fluxo de contratação ou ativação após o rascunho fica fora deste incremento. US$0. Checkpoint operacional preservado.
