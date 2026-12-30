# LiteWallet v1.0 — Retomada

**3.1 · Etapa 7/8 · Aceite operacional da CI** — `feat/3-identidade-e-tenant`
A CI da [PR #11](https://github.com/campos-labs/litewallet/pull/11) foi aprovada. A Etapa 8 está concluída, com o roteiro do README validado em clone limpo do commit `1a7bb903a571c2b9adc9d6d67afa4c0d61af3b5c`.

- [x] Aprovar o planejamento, atualizar o README e conferir o `.env.example`.
- [x] Registrar o SHA do commit da documentação e as evidências de reprodução em clone limpo.
- [x] Registrar as evidências da CI na PR e a aprovação da validação local do Typos para o aceite.
- [ ] Registrar as evidências de `merge_group` e do push na `main`, configurar o check obrigatório e comprovar o bloqueio na próxima PR regular.
- [ ] Registrar o aceite operacional final da Etapa 7 e concluir a atividade 3.1.

## 3.1 — Etapas da base modular

- [x] 1. Estrutura e dependências · `498f1bd`
- [x] 2. Configuração por ambiente e logs · `2832dd2`
- [x] 3. FastAPI e rotas de saúde · `3133ec2`
- [x] 4. PostgreSQL assíncrono
- [x] 5. Alembic, metadados, papel de migração e `upgrade head`
- [x] 6. Fixtures isoladas e teste de integração API/banco
- [ ] 7. GitHub Actions e check obrigatório após validação
- [x] 8. README e reprodução em clone limpo · `1a7bb90`

Ao avançar, preserve as decisões aprovadas na seção da atividade. Marque 3.1 somente após as oito etapas.

### Etapa 4 — Decisões aprovadas e aceite

- [x] Planejamento aprovado em 28/12/2026.
- [x] Implementar as oito decisões, atualizar `.env.example` e README e validar.
- [x] Aceite em banco descartável. Ready 200 → 503 → 200 sem reiniciar a API, live 200 durante a interrupção e conexões devolvidas ao pool.

1. Sem banco, iniciar com prontidão 503. `/health/live` independe dele.
2. Criar `AsyncEngine` e fábrica no lifespan, liberar o pool ao encerrar. Usar `db/{engine,session,health}.py` e `api/dependencies.py`.
3. `AsyncAdaptedQueuePool` com `pool_size=2`, `max_overflow=0`, `pool_timeout=1`, `pool_pre_ping=True` e `connect_timeout=2` (prazos em segundos).
4. `async_sessionmaker` com `expire_on_commit=False`, `autoflush=True`, `autobegin=False`. Sessão por requisição, escopo `function`. Transação explícita no serviço.
5. Separar bootstrap (`POSTGRES_INIT_*`) e API com privilégios mínimos. Preservar `postgres_data`.
6. Produção exige `DATABASE_SSLMODE=verify-full` e CA em `DATABASE_SSLROOTCERT`. Manter `DATABASE_ECHO` reservado. API sem eco SQL ou do pool. Ocultar parâmetros e segredos.
7. `/health/ready` usa uma sondagem compartilhada com `SELECT 1` no pool da API. Responder em até 3 s e acompanhar a limpeza.
8. Compose local em `127.0.0.1` (API 8000, banco 5432 por padrão). `APP_ENV=development`, credenciais explícitas, `service_started` e healthcheck de prontidão.

### Etapa 5 — Decisões aprovadas e aceite

- [x] Planejamento aprovado na atividade 3.1, com referência em `e2eb9e3`.
- [x] Implementar a infraestrutura e documentar o provisionamento e a operação.
- [x] Validar configuração, TLS, logs, metadados e migrations reais temporárias.
- [x] Validar papéis, adoção de volume, CLI, Docker e recuperação da API.
- [x] Validar Ruff, formatação, Typos comparado à referência, lockfile, coleta do pytest e diff.

Aceite em PostgreSQL 17 descartável com Python 3.14.11. `upgrade head` com histórico vazio e reexecução aprovados. Revisões temporárias confirmaram upgrade, downgrade, rollback e `alembic check`. O contêiner pontual executou a CLI, e a API voltou de 503 a 200 sem reinício, com liveness 200. Typos sem novos apontamentos. Pytest retornou código 5, com coleta vazia e imports verificados.

Revisão técnica identificou uma lacuna nos logs nativos do banco. O processo online do Alembic descarta registros dos namespaces de SQLAlchemy e Psycopg. Validados marcadores e `exc_info`, eventos Loguru, cancelamento, logger raiz, configuração da API, execução online, falha sanitizada e SQL offline em ambiente descartável.

1. Provisionar `litewallet` antes do Alembic. O migrator é dono do schema e de `litewallet.alembic_version`. A API recebe `CONNECT` e `USAGE`. Preservar papéis, credenciais e grants legados até revisão administrativa.
2. Usar o template assíncrono do Alembic com Psycopg 3, `NullPool` e `run_sync`. Compartilhar validações, URL e TLS com a API. Carregar credenciais próprias do ambiente e permitir SQL offline sem segredos.
3. Manter `versions/` vazio até a primeira alteração real. Validar o histórico vazio e usar revisões sintéticas somente em cópia descartável. A base declarativa usa uma metadata e imports explícitos dos domínios.
4. Usar as transações padrão do Alembic. Operadores autorizados executam uma migration por vez, verificam o banco antes de implantar a nova versão e preveem compatibilidade ou janela de manutenção.
5. Usar a CLI com uv como fluxo principal e documentar o contêiner pontual. Incluir os scripts na imagem e preservar o Compose e `postgres_data`.

### Etapa 6 — Decisões aprovadas e aceite

1. Usar Compose exclusivo com PostgreSQL 17, projeto por execução, `tmpfs`, porta dinâmica no loopback e credenciais fictícias. Provisionar sob demanda. Se a preparação falhar, a integração deve indicar a falha.
2. Compartilhar contêiner e papéis por sessão. Isolar base, engine, sessões, aplicação, HTTPX e loop por teste. Aplicar os privilégios das Etapas 4 e 5 e executar revisões sintéticas em cópias temporárias do Alembic.
3. Executar a suíte completa por padrão, com atalho rápido sem Docker. Medir linhas e branches sem percentual mínimo obrigatório, com terminal e opções de HTML e XML.

- [x] Validar configuração, FastAPI, logging, PostgreSQL e Alembic em Python 3.14.11 com ambiente externo e dependências do lockfile.
- [x] Demonstrar prontidão 200 → 503 → 200 na mesma aplicação, liveness 200 durante a indisponibilidade, cancelamento, devolução ao pool e limpeza de recursos.
- [x] Validar suíte rápida, integração repetida e isolada, falha explícita de provisionamento, cobertura, proteção de credenciais, Ruff, Typos, lockfile e diff.
- [x] Atualizar README e registrar os resultados antes de passar para o planejamento da Etapa 7.

A suíte rápida aprovou 58 testes em 7,01 s com Docker fora do `PATH`. A integração aprovou 11 testes em 45,78 s e repetiu o resultado em 43,49 s. Dois testes de integração executados isoladamente passaram em 9,76 s. A suíte completa aprovou 69 testes em 51,47 s, com zero reprovações e zero casos ignorados.

Cobertura de `litewallet` de 90,41% das linhas (669/740) e 78,06% dos branches (153/196). Os módulos com menor cobertura combinada foram `main.py` (75,34%), `api/server_logging.py` (79,59%) e `db/health.py` (82,61%). Relatórios HTML e XML foram gerados no ambiente temporário.

A falta do Docker e uma falha de autenticação provocada após a subida do PostgreSQL produziram falhas explícitas de setup, sem expor credenciais. As bases foram removidas e a verificação final confirmou a limpeza dos recursos do Compose de testes. A configuração do Uvicorn passou a descartar registros de `uvicorn.access` com `NullHandler`, cobrindo o caminho que podia escrever dados brutos no handler de contingência. Ruff, formatação, Typos em relação a `ca96dfa`, lockfile e diff foram validados.

### Etapa 7 — Decisões aprovadas, implementação e aceite pendente

1. Usar `[default.extend-words]` em [`typos.toml`](typos.toml) para palavras válidas em português revisadas individualmente. Novos apontamentos continuam bloqueando o check.
2. Ativar o check **Validações do LiteWallet** no ruleset existente depois de comprovar os três eventos no GitHub. O responsável mantém as regras vigentes da fila de merge e verifica o bloqueio com check falho ou ausente.
3. O responsável aprovou a falha controlada do Typos realizada na validação local da Etapa 7 como evidência de aceite. A aprovação dispensa provocar uma falha no GitHub Actions.

O [workflow CI](.github/workflows/ci.yml) executa um job em `ubuntu-24.04`, com Python de `.python-version`, uv 0.14.0, permissões de leitura e Actions fixadas por SHA completo. O cache do uv é gravado apenas em pushes na `main`. A suíte completa reutiliza o Compose da Etapa 6, e o teste das migrations do repositório executa `alembic check` como migrator na mesma base descartável após o upgrade. O resumo do job apresenta linhas e branches separadamente, sem percentual mínimo.

**Validação local**

- [x] Conferir os SHAs nas tags oficiais, a estrutura YAML e a sintaxe Bash das etapas. Validar Python 3.14.11, uv 0.14.0, lockfile, instalação travada, compatibilidade dos 43 pacotes instalados, Ruff, formatação e `git diff --check`.
- [x] Executar Typos com sucesso e confirmar que um erro deliberado em arquivo descartável externo retorna código 2.
- [x] Aprovar os 5 testes de migrations, incluindo o `alembic check` real, e os 69 testes da suíte completa. Confirmar a falha explícita sem Docker no `PATH` e a remoção dos contêineres, redes e volumes de teste.
- [x] Validar o resumo gerado a partir do JSON de cobertura e os relatórios HTML e XML. Cobertura de 90,41% das linhas (669/740) e 78,06% dos branches (153/196).

**Aceite operacional**

- [x] Realizar commit e push da branch `feat/3-identidade-e-tenant` e abrir a [PR #11](https://github.com/campos-labs/litewallet/pull/11).
- [x] Aprovar a CI na execução [52665964876](https://github.com/campos-labs/litewallet/actions/runs/52665964876), confirmar o cancelamento automático da execução obsoleta [52667487000](https://github.com/campos-labs/litewallet/actions/runs/52667487000) e aprovar a CI na execução [52667561784](https://github.com/campos-labs/litewallet/actions/runs/52667561784).
- [x] Repetir com sucesso os testes de integração no runner do GitHub para verificar os testes sensíveis a tempo.
- [ ] Comprovar e registrar a execução aprovada de `merge_group` pelo fluxo vigente da Issue #3.
- [ ] Comprovar e registrar a execução aprovada do push na `main` após o merge da PR #11.
- [ ] Confirmar o contexto e a origem do check **Validações do LiteWallet** e torná-lo obrigatório no ruleset existente da `main`.
- [ ] Comprovar e registrar o bloqueio de PRs com check falho ou ausente na próxima PR regular.
- [ ] Registrar o aceite operacional final da Etapa 7 e concluir a atividade 3.1.

### Etapa 8 — Documentação e aceite

- [x] Adicionar o roteiro de clone limpo, instalação travada, PostgreSQL isolado, papéis, Alembic, saúde da API, testes e limpeza. Conferir o `.env.example` com os perfis da aplicação e as variáveis do Compose. O exemplo permanece válido.
- [x] Validar a sintaxe dos 23 blocos shell do README, os links do roteiro, as chaves do exemplo e do Compose, Ruff, formatação, Typos e `git diff --check`.
- [x] Reproduzir o commit `1a7bb903a571c2b9adc9d6d67afa4c0d61af3b5c` em clone local limpo. Instalar 43 pacotes em ambiente virtual novo com Python 3.14.11 e uv 0.14.0. Aprovar `uv lock --check`, `uv sync --locked` e `uv pip check`, com árvore limpa ao final.
- [x] Provisionar PostgreSQL 17.12 em projeto Compose exclusivo com credenciais fictícias e portas livres em loopback. Validar os logins TCP da API e do migrator e os privilégios efetivos da API (`CONNECT` e `USAGE`). Executar duas vezes `alembic upgrade head`. A tabela de versão permaneceu vazia, sob propriedade do migrator e sem acesso para a API. `current`, `heads` e `history` retornaram sem revisões.
- [x] Iniciar a API pelo Compose. Liveness em `200` nas três sondagens e readiness em `200 → 503 → 200` após parar e retomar o PostgreSQL, com o mesmo ID e horário de início do contêiner da API.
- [x] Aprovar 58 testes unitários, 11 de integração em execução separada e os 69 da suíte completa, incluindo a conexão assíncrona e o `alembic check` real. O JSON de cobertura registrou 90,41% das linhas (669/740) e 78,06% dos branches (153/196). Ruff, formatação, Typos, `git diff --exit-code` e `git status --short` conferidos.
- [x] Remover contêineres, rede, volume, imagem local da API, clone, ambiente virtual e arquivos auxiliares. O inventário Docker antes e depois permaneceu idêntico, com as nove imagens e três redes preexistentes preservadas e sem contêineres ou volumes remanescentes.

## Mapa da v1.0

- [x] [#1 Bootstrap](https://github.com/campos-labs/litewallet/issues/1) · 7/7 entregas · `7841cdf`

A Epic #2 fica para depois da v1.0. IDs correspondem ao SPEC. Páginas do PDF original entre parênteses. A seta aponta para dependências de integração, sem impor ordem de implementação.

### [#3 — Identidade e Tenant](https://github.com/campos-labs/litewallet/issues/3)

- [ ] 3.1 Base modular, testes e CI (9)
- [ ] 3.2 Usuário, identidade e tenant (10) ← 3.1
- [ ] 3.3 Login Google (11) ← 3.2
- [ ] 3.4 JWT e sessão (12) ← 3.3
- [ ] 3.5 Contexto e RLS (13) ← 3.2
- [ ] 3.6 Prova de isolamento (14) ← 3.5

### [#4 — Recebimento de mídias](https://github.com/campos-labs/litewallet/issues/4)

- [ ] 4.1 Armazenamento privado (16) ← 6.6 (só a escolha do armazenamento)
- [ ] 4.2 Cadastro e estado da mídia (17)
- [ ] 4.3 Upload direto autorizado (18) ← 4.1 e 4.2
- [ ] 4.4 Validação e abandono (19) ← 4.6 para limpeza
- [ ] 4.5 Confirmação idempotente (20) ← 4.4 e 5.2
- [ ] 4.6 Retenção, exclusão e logs (21)

### [#5 — Processamento assíncrono](https://github.com/campos-labs/litewallet/issues/5)

- [ ] 5.1 RabbitMQ e Celery (23)
- [ ] 5.2 Transação da confirmação (24) ← 4.2
- [ ] 5.3 Publicação e recuperação (25) ← 5.1 e 5.2
- [ ] 5.4 Worker idempotente (26) ← 5.1 e 5.2
- [ ] 5.5 Retentativas e falhas (27) ← 5.4
- [ ] 5.6 Consulta da execução (28) ← 5.2
- [ ] 5.7 Teste de recuperação e reentrega (29) ← 4.5 e 5.3–5.6

### [#6 — Interpretação assistida por IA](https://github.com/campos-labs/litewallet/issues/6)

- [ ] 6.1 Contrato Pydantic (31)
- [ ] 6.2 Agente LangChain (32) ← 5.4 e 6.1
- [ ] 6.3 Imagem e itens (33) ← 6.2
- [ ] 6.4 Áudio (34) ← 6.2
- [ ] 6.5 Qualidade e incerteza (35) ← 6.3 e 6.4
- [ ] 6.6 Armazenamento, modelo e validação multimodal (36)

### [#7 — Registro financeiro](https://github.com/campos-labs/litewallet/issues/7)

- [ ] 7.1 Catálogo e classificação (38)
- [ ] 7.2 Decisão de registro (39) ← 6.1 e 7.1
- [ ] 7.3 Despesa e itens (40) ← 7.2
- [ ] 7.4 Possíveis duplicatas (41) ← 7.2
- [ ] 7.5 Resolução de pendências (42) ← 7.4 para duplicatas
- [ ] 7.6 Histórico e rastreabilidade (43) ← 7.3 e 7.5

### [#8 — Consultas e relatórios](https://github.com/campos-labs/litewallet/issues/8)

- [ ] 8.1 Consulta e filtros (45) ← 7.3
- [ ] 8.2 Indicadores e resumo (46) ← 8.1
- [ ] 8.3 Exportação CSV (47) ← 8.1
- [ ] 8.4 Análise opcional por IA (48) ← 8.2
- [ ] 8.5 Geração de HTML (49) ← 8.2
- [ ] 8.6 Destinatário e envio sob demanda (50) ← 8.5
- [ ] 8.7 Agenda semanal e mensal (51) ← 8.6
- [ ] 8.8 Recuperação do envio (52) ← 8.5 e 8.6
- [ ] 8.9 Validação integrada da v1.0 (53) ← 5.7, 6.6, 7.6 e 8.1–8.8
