# LiteWallet

O LiteWallet é um projeto da Campos Labs para registrar e acompanhar despesas pessoais a partir de fotos de comprovantes e mensagens de áudio. Na v1.0, o usuário poderá enviar uma mídia pela API, acompanhar o processamento e consultar suas despesas por período, categoria e estabelecimento.

## Estado do projeto

O repositório está em preparação para a v1.0. A aplicação FastAPI já roda localmente e em Docker, com monitoramento de liveness e readiness.

A entrega **Identidade e Tenant** prevê login pelo Google e criação de um espaço individual de dados por usuário. O Docker Compose executa a API e o PostgreSQL para desenvolvimento local. A API usa SQLAlchemy assíncrono com Psycopg 3. Os endpoints de negócio, os workers e as migrações estão previstos para as próximas etapas.

O pacote `litewallet` reúne a base do monólito modular. `main.py` expõe `create_app(settings=None)` e `create_server_app()` e coordena o ciclo de vida da aplicação. `api/` reúne a composição dos routers, o monitoramento, o tratamento de exceções e o middleware ASGI. `core/` reúne configuração e logging. `db/` concentra a engine, a fábrica de sessões e a sondagem do PostgreSQL. Os domínios de negócio serão adicionados em `modules/`.

## Preparar o ambiente local

Instale o [uv](https://docs.astral.sh/uv/getting-started/installation/) e execute os comandos na raiz do repositório. O projeto exige Python 3.14 ou superior e usa a versão 3.14.11 definida em [.python-version](.python-version) para desenvolvimento.

```bash
uv python install 3.14.11
uv sync --locked
```

O `uv` cria o ambiente virtual em `.venv` e instala as dependências de aplicação e desenvolvimento conforme o [uv.lock](uv.lock). Os comandos abaixo usam esse ambiente automaticamente. Para estas verificações, basta ter as dependências instaladas.

Em uma sandbox que compartilha o repositório com o host, use um ambiente temporário próprio fora da árvore de trabalho. Defina `UV_PROJECT_ENVIRONMENT` com o caminho absoluto antes da sincronização e use os binários desse ambiente nas verificações.

## Executar a API localmente

Provisione o papel `litewallet_api` conforme a seção de PostgreSQL local. Preencha `POSTGRES_DB`, `POSTGRES_USER` e `POSTGRES_PASSWORD` no ambiente do processo ou no arquivo local opcional, usando [`.env.example`](.env.example) como referência. A tarefa do Taskipy define `APP_ENV=development` no processo.

```bash
uv run --no-env-file task dev
```

A opção `--no-env-file` deixa a leitura do `.env` a cargo da aplicação. A execução dispensa ativação manual da `.venv`. O Uvicorn carrega a Application Factory em `127.0.0.1:8000`, exige o lifespan e recarrega alterações no código em desenvolvimento. Use `Ctrl+C` para iniciar o encerramento. O servidor concede até 15 segundos para drenar as conexões e tarefas antes de cancelar o trabalho pendente.

## Monitoramento e documentação HTTP

Os futuros endpoints de negócio usam o namespace `/api/v1`. As rotas de infraestrutura ficam na raiz.

| Endpoint | HTTP | Resposta |
| --- | --- | --- |
| `GET /health/live` | 200 | `{"status":"alive"}` |
| `GET /health/ready` | 200 | `{"status":"ready"}` |
| `GET /health/ready` | 503 | `{"status":"not_ready"}` |

As sondagens incluem `Cache-Control: no-store`. A API pode iniciar com o banco indisponível. A prontidão exige lifespan ativo e `SELECT 1` bem-sucedido com as credenciais e o pool da API. Sondagens simultâneas compartilham a operação em andamento e seu prazo de três segundos. A API volta a responder 200 quando a sondagem seguinte conclui com sucesso. O liveness permanece disponível durante falhas do banco. As respostas incluem um único `X-Request-ID`, um UUIDv4 gerado no servidor. Falhas internas usam os campos `code` e `detail` com mensagens públicas fixas. A indisponibilidade esperada usa o contrato específico da tabela.

| Ambiente | Swagger UI (`/docs`) | ReDoc (`/redoc`) | OpenAPI (`/openapi.json`) |
| --- | --- | --- | --- |
| `development` | Sim | Sim | Sim |
| `test` | — | — | Sim |
| `production` | — | — | — |

## Verificar a instalação

```bash
uv run python --version
uv run alembic --version
uv run python -c "import sqlalchemy, psycopg, greenlet; print(sqlalchemy.__version__, psycopg.__version__)"
uv run task lint
uv run ruff format --check
```

Para verificar se o SQLAlchemy seleciona o driver assíncrono do Psycopg, crie uma engine local. Essa verificação dispensa uma conexão com o PostgreSQL.

```bash
uv run python - <<'PY'
from sqlalchemy.ext.asyncio import create_async_engine

engine = create_async_engine('postgresql+psycopg://localhost/litewallet')
print(engine.dialect.driver, engine.dialect.is_async)
PY
```

O resultado esperado é `psycopg True`. Essa verificação confirma a seleção do driver. O Alembic está instalado e ainda precisa ser configurado para executar migrações.

## Configurações e logs

Defina `APP_ENV` no ambiente do processo antes de chamar `get_settings()`. Em desenvolvimento, use a raiz do projeto como diretório de execução.

```bash
export APP_ENV=development
```

O perfil `development` permite um arquivo `.env` opcional em UTF-8 no diretório de execução. Os perfis `test` e `production` carregam as configurações do processo. Um `APP_ENV` no arquivo local não seleciona o perfil. Para os demais campos, a precedência é valores passados explicitamente a `Settings`, variáveis do processo, arquivo local quando autorizado e valores padrão. Uma variável vazia no processo é validada como fornecida. Reinicie o processo para aplicar mudanças após o primeiro carregamento, pois `get_settings()` reutiliza a instância em cache.

| Variável | Padrão | Uso |
| --- | --- | --- |
| `APP_ENV` | — | Obrigatória no processo. Aceita `development`, `test` ou `production`. |
| `APP_NAME` | `LiteWallet` | Nome do serviço. Opcional, com tamanho entre 1 e 64. |
| `DEBUG` | `false` | Opcional. A configuração rejeita `true` em produção. |
| `LOG_LEVEL` | `INFO` | Opcional. Aceita `DEBUG`, `INFO`, `WARNING`, `ERROR` e `CRITICAL`. Em produção, o mínimo é `INFO`. |
| `POSTGRES_HOST` | `localhost` em desenvolvimento | Host ou IP sem porta. Obrigatório em teste e produção. |
| `POSTGRES_PORT` | `5432` em desenvolvimento | Porta de 1 a 65535. Obrigatória em teste e produção. |
| `POSTGRES_DB` | — | Nome obrigatório da base. Produção rejeita os valores de exemplo. |
| `POSTGRES_USER` | — | Papel obrigatório do banco. Produção rejeita os valores de exemplo e do Bootstrap. |
| `POSTGRES_PASSWORD` | — | Senha obrigatória. Preencha localmente antes do uso. |
| `DATABASE_ECHO` | `false` | Reservada. A API mantém o eco do SQLAlchemy desativado em todos os perfis. A configuração rejeita `true` em produção. |
| `DATABASE_SSLMODE` | `disable` em desenvolvimento e testes, `verify-full` em produção | Aceita `disable` e `verify-full`. Produção exige `verify-full`. |
| `DATABASE_SSLROOTCERT` | — | Com `verify-full`, indique o caminho absoluto de um arquivo de CA existente e legível pelo processo. |

Use credenciais fictícias em validações e credenciais próprias de cada processo em produção. Envie a senha ao ambiente do processo em Docker e CI e mantenha os segredos locais no `.env` ignorado pelo Git. Evite registrar o objeto de configuração ou a mensagem original de uma falha de carregamento.

Em produção, monte o arquivo de CA no contêiner somente para leitura e use o hostname coberto pelo certificado do PostgreSQL. Uma CA ausente ou inacessível impede a inicialização. Falha na negociação ou verificação remota mantém a prontidão em 503, sem fallback.

Ao ler o `.env`, a aplicação preserva `$` e expressões como `${VAR}` sem interpolação. Em arquivos compartilhados com o Docker Compose, use aspas simples, como em `POSTGRES_PASSWORD='FakeProbe${UNSET}End'`. As aspas externas delimitam o valor e preservam espaços nas extremidades. O Compose pode expandir expressões em valores sem aspas ou com aspas duplas. Aspas dentro da senha seguem a sintaxe de escape do arquivo. Uma barra invertida dupla entre aspas simples pode produzir valores diferentes nos dois leitores. Para senhas com escapes ambíguos, injete o valor literal no ambiente do processo, que tem precedência sobre o arquivo.

`configure_logging(settings)` inicializa o Loguru explicitamente. Desenvolvimento usa texto em `stderr` com cor quando o terminal oferece suporte. Testes podem fornecer um fluxo de captura sem cor. Produção escreve uma linha JSON por evento em `stdout`, com campos permitidos pela aplicação. Os formatos usam mensagens fixas do catálogo de eventos e descartam mensagens livres, exceções brutas e dados adicionais fora do contrato.

Ao concluir o processamento de uma requisição, o middleware registra o identificador, o método, o template da rota quando identificado, o status enviado e a duração. A sondagem registra transições com `database.unavailable` e `database.recovered`. O middleware omite respostas esperadas da sondagem e registra falhas inesperadas e cancelamentos. O access log padrão fica desabilitado.

Execute o Uvicorn em um processo dedicado. Ao carregar `uvicorn-log.json`, a CLI pode fechar um `FileHandler` de terceiros instalado antes da inicialização. O servidor usa um canal próprio com rótulos fixos e uma mensagem de contingência para falhas de escrita ou formatação. A mesma configuração descarta os logs nativos de `sqlalchemy.engine`, `sqlalchemy.pool` e `psycopg`.

Se o prazo de 15 segundos para concluir as requisições em andamento se esgotar, procure `server.drain_timeout` nos logs do servidor. Se o processo terminar antes de o middleware concluir a execução, o evento final de uma requisição interrompida pode faltar.

## Executar a API com Docker

O exemplo isola a API com configuração fictícia em runtime. O mapeamento de porta fica restrito ao loopback do host. Use o Compose da próxima seção para executar a API com um PostgreSQL local.

```bash
docker build -t litewallet:local .
docker run --rm --name litewallet-api -p 127.0.0.1:8000:8000 \
  -e APP_ENV=development -e POSTGRES_HOST=db.invalid -e POSTGRES_PORT=5432 \
  -e POSTGRES_DB=probe_db -e POSTGRES_USER=probe_user \
  -e POSTGRES_PASSWORD=FictitiousProbeOnly litewallet:local
```

O contêiner usa um worker, executado por um usuário sem privilégios. Nesse exemplo, `/health/live` retorna 200 e `/health/ready` retorna 503. Encerre com `docker stop --time 30 litewallet-api` em outro terminal. Esse prazo contempla a drenagem de 15 segundos do Uvicorn e a limpeza do lifespan.

## PostgreSQL local com Docker Compose

O [compose.yml](compose.yml) usa PostgreSQL 17 e publica API e banco somente em `127.0.0.1`. O Compose usa `APP_ENV=development` e a API conecta em `postgres:5432`. No host, use `localhost` e a porta definida por `POSTGRES_PORT` (padrão `5432`). `API_HOST_PORT` altera a porta externa da API (padrão `8000`). Esse Compose pressupõe um PostgreSQL local sem TLS.

### Volume novo

Na raiz do repositório, crie o arquivo de configuração local. A opção `-n` preserva um `.env` existente.

```bash
cp -n .env.example .env
```

Preencha `POSTGRES_INIT_USER=litewallet_bootstrap` e `POSTGRES_INIT_PASSWORD` para inicializar o banco e `POSTGRES_USER=litewallet_api` e `POSTGRES_PASSWORD` para a aplicação. Escolha senhas distintas antes de subir o banco. `POSTGRES_DB` é o nome compartilhado da base. O Compose mapeia as variáveis `POSTGRES_INIT_*` apenas para o PostgreSQL. O arquivo fica fora dos contêineres.

Confira a configuração, inicie o banco e consulte o estado do serviço.

```bash
docker compose config --quiet
docker compose up -d --wait postgres
docker compose ps postgres
```

O estado `healthy` indica que o PostgreSQL aceita conexões TCP. Entre no `psql` como administrador pelo socket local para provisionar o papel da API.

```bash
docker compose exec postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Execute o bloco a seguir na base verificada. Ele cria o papel somente se estiver ausente. Um papel existente com atributos inesperados ou membership é motivo para interromper e revisar.

```sql
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'litewallet_api') THEN
        CREATE ROLE litewallet_api LOGIN NOINHERIT NOSUPERUSER
            NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
    IF EXISTS (
        SELECT FROM pg_roles AS r
        WHERE r.rolname = 'litewallet_api'
          AND (NOT r.rolcanlogin OR r.rolinherit OR r.rolsuper OR r.rolbypassrls
               OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication
               OR EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid))
    ) THEN
        RAISE EXCEPTION 'Revise o papel litewallet_api antes de prosseguir';
    END IF;
END
$$;
```

Em volume novo dedicado ao LiteWallet, restrinja os grants públicos. Em volumes existentes, revise o impacto antes de revogar permissões compartilhadas.

```sql
REVOKE CONNECT, TEMPORARY ON DATABASE :"DBNAME" FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
```

Conceda acesso à base para a API. Na primeira definição ou numa rotação explícita, execute `\password litewallet_api` no `psql` e digite a senha configurada para a aplicação. Para repetir o provisionamento e preservar a senha existente, omita esse passo.

```sql
GRANT CONNECT ON DATABASE :"DBNAME" TO litewallet_api;
```

Verifique se o administrador é proprietário da base e se a API está sem objetos próprios. Use `\l+`, `\dn+`, `\dt+` e `\dp` para revisar owners e ACLs, e `\du+` e `\drg` para revisar papéis e memberships. Os checks abaixo incluem privilégios efetivos herdados de `PUBLIC`. Para uma base dedicada espera-se `connect = t` e os demais resultados falsos. Revise também `CREATE` e ACLs em qualquer outro schema de aplicação existente.

```sql
SELECT has_database_privilege('litewallet_api', current_database(), 'CONNECT') AS connect,
       has_database_privilege('litewallet_api', current_database(), 'CREATE') AS create_in_db,
       has_database_privilege('litewallet_api', current_database(), 'TEMP') AS temp,
       has_schema_privilege('litewallet_api', 'public', 'CREATE') AS create_in_public;
```

Saia da sessão de administração do `psql` e verifique o login por TCP. Digite a senha da API quando solicitado. O resultado deve mostrar a base esperada e `litewallet_api`.

```bash
docker compose exec postgres sh -c 'psql -X -h 127.0.0.1 -p 5432 -U litewallet_api -d "$POSTGRES_DB" -W -c "SELECT current_database(), current_user"'
docker compose up -d --build --wait api
docker compose ps
```

O healthcheck da API verifica `/health/ready`. `depends_on` ordena o início dos serviços. Uma interrupção do banco pode deixar a API `unhealthy` até a próxima sondagem bem-sucedida, sem reinício automático. `docker compose down` encerra os serviços e preserva `postgres_data`.

```bash
docker compose down
```

### Adoção de volume existente

Identifique o projeto Compose, o nome físico do volume `postgres_data`, o administrador efetivo e a base existente. Verifique se há um backup recuperável e obtenha autorização antes de mudar o ambiente existente. No cluster de destino, revise papéis, memberships, ownership e permissões herdadas de `PUBLIC` com as consultas anteriores. Preserve o volume, a montagem, os proprietários e os grants existentes até revisar qualquer alteração. Use a identidade administrativa e a senha já vigentes em `POSTGRES_INIT_USER` e `POSTGRES_INIT_PASSWORD`. Em um volume previamente inicializado, mudar essas variáveis ou recriar o contêiner não altera o cluster nem as senhas.

Com o administrador real, aplique somente a criação/verificação do papel e os grants aprovados. Se `litewallet_api` já for administrador, possuir objetos ou receber privilégios excessivos, interrompa e revise as dependências antes de trocar credenciais ou grants. Para rotação, use `\password` explicitamente, atualize o segredo e recrie a API para carregar a senha. Em falha parcial, confira os papéis e grants aplicados e retome do passo pendente preservando o volume. Teste a autenticação da API e o readiness antes de concluir a adoção.

## Desenvolvimento e testes

As tarefas estão definidas no [pyproject.toml](pyproject.toml).

| Comando | Função |
| --- | --- |
| `uv run --no-env-file task dev` | Inicia a API local com recarga automática. |
| `uv run task lint` | Verifica o código com Ruff. |
| `uv run ruff format --check` | Verifica a formatação sem alterar arquivos. |
| `uv run task format` | Aplica as correções automáticas do Ruff e formata o código. |
| `uv run pytest -q` | Executa os testes disponíveis. |
| `uv run task test` | Executa o lint e os testes com cobertura do pacote `litewallet`. Após sucesso, gera o relatório em `htmlcov/index.html`. |

Por enquanto, `tests/` contém apenas `__init__.py` e ainda não há testes funcionais. O pytest retorna código 5 quando não encontra testes. A medição de cobertura do pacote `litewallet` depende dos primeiros testes.

## Fluxo previsto para a v1.0

1. **Entrar com Google.** No primeiro acesso, o LiteWallet cria o usuário e seu tenant individual. Nos acessos seguintes, a mesma identidade recupera o mesmo espaço de dados.
2. **Enviar a mídia.** A API emite uma autorização temporária para envio direto ao armazenamento privado. O cliente confirma o upload em `POST /api/v1/media/{media_id}/complete`.
3. **Acompanhar a execução.** A API verifica a mídia e retorna um `workflow_id`. O cliente consulta `GET /api/v1/workflows/{workflow_id}`. Confirmações repetidas da mesma mídia retornam a mesma execução.
4. **Registrar a despesa.** O agente extrai os dados e a aplicação valida o resultado. Uma despesa válida pode ser registrada automaticamente. Possíveis duplicidades podem exigir uma decisão pela API. Uma execução também pode terminar sem gerar despesa.
5. **Consultar e exportar.** O usuário poderá consultar despesas e itens, exportar dados em CSV e receber relatórios por e-mail. O backend calcula os totais a partir das despesas registradas.

## Arquitetura prevista

O LiteWallet seguirá um monólito modular com API e workers em processos separados. O [desenho de arquitetura](DESIGN.md) detalha os contratos HTTP, o isolamento dos dados e a recuperação após falhas.

| Componente | Responsabilidade |
| --- | --- |
| FastAPI | Autenticar solicitações, autorizar operações e expor a API HTTP. |
| PostgreSQL | Persistir os dados e aplicar políticas de isolamento por `tenant_id` com Row-Level Security (RLS). |
| SQLAlchemy e Psycopg 3 | Acessar o PostgreSQL com sessões assíncronas na API e síncronas nos workers. |
| Alembic | Versionar e aplicar as migrações do banco de dados. |
| Celery e RabbitMQ | Distribuir e executar tarefas com retentativas e proteção contra registros duplicados. |
| LangChain e Pydantic | Interpretar imagens e áudios e validar a estrutura dos dados extraídos. |
| Object Storage | Armazenar mídias privadas com acesso restrito ao tenant autorizado. |

## Decisões e planejamento

- [RFC 005](https://github.com/campos-labs/project-hub/issues/39) e [ADR de arquitetura](https://github.com/campos-labs/project-hub/issues/135)
- [Provas de conceito de áudio](https://github.com/campos-labs/project-hub/pull/76) e [de comprovantes](https://github.com/campos-labs/project-hub/pull/82)
- [Avaliação do processamento assíncrono](https://github.com/campos-labs/project-hub/pull/86)
- [Preparação do repositório dedicado](https://github.com/campos-labs/litewallet/issues/1)
- [Armazenamento e extração multimodal](https://github.com/campos-labs/project-hub/issues/138), [recuperação e idempotência](https://github.com/campos-labs/project-hub/issues/139), [isolamento entre tenants](https://github.com/campos-labs/project-hub/issues/140) e [retenção de mídias e logs](https://github.com/campos-labs/project-hub/issues/141)

## Licença

[MIT](LICENSE) © 2026 Campos Labs
