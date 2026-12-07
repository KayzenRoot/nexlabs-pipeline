# NLE-INFRA-WO-004-IMPORT-REHEARSAL-01

## Objetivo

Ensaiar offline a conversão de identidades faltantes para o formato de portabilidade do Paperclip, reaproveitando o catálogo e os vínculos sintéticos da PR #44. O incremento prepara o requisito de importação das issues #13 e #14.

## Contexto e escopo

Base `9ccc59dde7cf06eb21d2ad12783c99385faa2bda`. Revisar checkpoint, escopo, DoD, arquitetura, requisitos, decisões, pin da imagem, compilador e reconciliação atuais. O escopo cobre o comando do registry, comparação de inventário, conversão, regressões, instruções e esta ordem.

A release `v2026.1117.0` aponta para `c0f132898d2a2677312d8c72096187b27a3d9a38`. A implementação do importador define o formato dos arquivos, resolve gestores por slug e concede `tasks:assign` a agentes novos. O ensaio usa apenas vínculos fictícios e precisa expor essa concessão. A importação existente requer colisão `skip` e pausa explícita. [Código da release fixada](https://github.com/paperclipai/paperclip/blob/c0f132898d2a2677312d8c72096187b27a3d9a38/server/src/services/company-portability.ts).

## Requisitos e critérios

- AC01. Vincular o relatório ao digest da imagem pinada, ao candidato canônico e ao SHA-256 dos arquivos. Rejeitar divergência da imagem ou adapter cujo campo `model` ainda não foi verificado.
- AC02. Exigir adapter e modelo explícitos, preservados no YAML. Emitir só os agentes ausentes, vincular gestores já presentes pelo slug fictício e demais gestores pelo slug do catálogo.
- AC03. Um inventário somente com Zeus gera 104 agentes. Um inventário completo gera zero arquivos. Rejeitar vínculos ausentes ou ambíguos antes de emitir o relatório.
- AC04. Os arquivos carregam apenas identidades, instruções sintéticas, modelo escolhido, heartbeat desabilitado e orçamento zero. Relatório explicita pausa, estratégia de colisão, concessão nativa e `apply_allowed=false`.
- AC05. Cobrir CLI, regressões do registry, validação de fontes, scan, CI e auditoria independente no HEAD exato.

## Entrega e condição de parada

Entregar código, teste sintético e evidência do HEAD. A etapa é local e custa US$0. Importação, aprovação de grants, instalação, ativação, backup e deploy dependem de etapas próprias. Interromper a integração se a origem, os fingerprints, os testes ou a auditoria divergirem. Checkpoint operacional fora do escopo.
