# LiteWallet v1.0 — Retomada

**3.1 · Etapa 5/8 · Alembic** — `feat/3-identidade-e-tenant`
A Etapa 4 foi implementada e validada. A Etapa 5 está pendente de planejamento.

- [ ] Planejar a Etapa 5 antes de editar.

## 3.1 — Etapas da base modular

- [x] 1. Estrutura e dependências · `498f1bd`
- [x] 2. Configuração por ambiente e logs · `2832dd2`
- [x] 3. FastAPI e rotas de saúde · `3133ec2`
- [x] 4. PostgreSQL assíncrono
- [ ] 5. Alembic, metadados, papel de migração e `upgrade head`
- [ ] 6. Fixtures isoladas e teste de integração API/banco
- [ ] 7. GitHub Actions e check obrigatório após validação
- [ ] 8. README e reprodução em clone limpo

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
