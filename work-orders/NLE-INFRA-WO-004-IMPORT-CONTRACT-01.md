# NLE-INFRA-WO-004-IMPORT-CONTRACT-01

## Objetivo

Executar o serviço de portabilidade pinado do Paperclip com as fixtures da PR #45 e serviços em memória. Medir o pedido de contratação, os vínculos e grants solicitados e o resultado da repetição. Base `89c7455ed170f4fa9f6b259ae334ef5dd9d787ca`. Preparação para as issues #13 e #14.

## Escopo

Teste local do serviço na revisão `c0f132898d2a2677312d8c72096187b27a3d9a38` com chamadas de persistência simuladas. O teste verifica SHA-256 dos três arquivos upstream e dos dois artefatos produzidos pelo registry. O Node carrega o módulo de teste com dependências simuladas, imports externos bloqueados, geração de código por strings desativada e permissão de leitura dos cinco arquivos e do teste. A simulação usa o caminho de importação de agentes em empresa existente e uma identidade sintética para Zeus. [Implementação do Paperclip](https://github.com/paperclipai/paperclip/blob/c0f132898d2a2677312d8c72096187b27a3d9a38/server/src/services/company-portability.ts)

## Aceite

- AC01. Confirmar que a prévia usa as 104 identidades ausentes e que a leitura da prévia deixa a simulação sem mutações.
- AC02. Observar 104 pedidos pausados com heartbeat desabilitado, modelo escolhido e relações do catálogo. Conferir preservação do Zeus e rejeitar qualquer atualização dele na simulação.
- AC03. Repetir o mesmo artefato com `skip` e observar zero criações, alterações e grants adicionais.
- AC04. Registrar os grants implícitos observados, os pedidos sem pausa e os avisos quando Zeus está ausente. A meta de importação sem grants fica reprovada se o serviço pedir `tasks:assign`.
- AC05. Registrar testes, hashes, CI e auditoria independente no HEAD exato.

## Limites

Os resultados medem o serviço até as chamadas simuladas de contratação, agente, acesso e demais dependências. Banco, autenticação, runner, efetivação dos grants e estado persistido no Paperclip instalado exigem verificação própria. US$0 neste ensaio. Preservar o checkpoint operacional.
