# LiteWallet

O LiteWallet é um projeto da Campos Labs para registrar e acompanhar despesas pessoais a partir de fotos de comprovantes e mensagens de áudio. Na v1.0, o usuário poderá enviar uma mídia pela API, acompanhar o processamento e consultar suas despesas por período, categoria e estabelecimento.

## Estado do projeto

O repositório está em preparação para a v1.0. A aplicação FastAPI já roda localmente e em Docker, com monitoramento de liveness e readiness.

A entrega **Identidade e Tenant** prevê login pelo Google e criação de um espaço individual de dados por usuário. O Docker Compose executa a API e o PostgreSQL para desenvolvimento local. A API usa SQLAlchemy assíncrono com Psycopg 3. A infraestrutura do Alembic está disponível e o histórico de revisões está vazio. Os endpoints de negócio e os workers estão previstos para as próximas etapas.

O pacote `litewallet` reúne a base do monólito modular. `main.py` expõe `create_app(settings=None)` e `create_server_app()` e coordena o ciclo de vida da aplicação. `api/` reúne a composição dos routers, o monitoramento, o tratamento de exceções e o middleware ASGI. `core/` reúne configuração e logging. `db/` concentra a engine, a fábrica de sessões e a sondagem do PostgreSQL. Os domínios de negócio serão adicionados em `modules/`.

## Preparar o ambiente local

Instale o [uv](https://docs.astral.sh/uv/getting-started/installation/) e execute os comandos na raiz do repositório. O projeto exige Python 3.14 ou superior e usa a versão 3.14.11 definida em [.python-version](.python-version) para desenvolvimento.

```bash
uv python install 3.14.11
uv sync --locked
```

O `uv` cria o ambiente virtual em `.venv` e instala as dependências de aplicação e desenvolvimento conforme o [uv.lock](uv.lock). Os comandos abaixo usam esse ambiente automaticamente. Para estas verificações, basta ter as dependências instaladas.

Em uma sandbox que compartilha o repositório com o host, use um ambiente temporário próprio fora da árvore de trabalho. Defina `UV_PROJECT_ENVIRONMENT` com o caminho absoluto antes da sincronização e use os binários desse ambiente nas verificações.

## Reproduzir em clone limpo

Use Git, Bash, curl, uv 0.14.0, Python 3.14.11 e Docker no socket local `/var/run/docker.sock`, com Docker Compose que ofereça `up --wait` e `start --wait`. A reprodução precisa de acesso às dependências do lockfile e às imagens referenciadas pelo [Compose](compose.yml) e pelo [Dockerfile](Dockerfile). Execute os blocos na mesma sessão Bash e prossiga após cada verificação bem-sucedida.

### 1. Clonar o commit e instalar as dependências

Na raiz do repositório de origem, selecione o commit a reproduzir. O exemplo parte do `HEAD` e clona somente o conteúdo versionado.

```bash
source_repo=$(git rev-parse --show-toplevel)
repro_sha=$(git rev-parse HEAD)
repro_dir=$(mktemp -d /tmp/litewallet-repro.XXXXXXXX)
git clone --no-local --no-checkout "$source_repo" "$repro_dir/checkout"
cd "$repro_dir/checkout"
git checkout --detach "$repro_sha"
git rev-parse HEAD
git status --short
```

Guarde o SHA e confira se `git status --short` retorna vazio. Em uma sessão dedicada à reprodução, descarte variáveis herdadas de configuração da aplicação, do banco e das ferramentas.

```bash
unset VIRTUAL_ENV CONDA_PREFIX DEBUG LOG_LEVEL API_HOST_PORT
unset "${!APP_@}" "${!POSTGRES_@}" "${!DATABASE_@}" "${!PG@}"
unset "${!COMPOSE_@}" "${!DOCKER_@}" "${!UV_@}" "${!PYTHON@}"
export UV_NO_ENV_FILE=1 UV_NO_CONFIG=1
export UV_PROJECT_ENVIRONMENT="$repro_dir/checkout/.venv"
export UV_CACHE_DIR="$repro_dir/uv-cache"
uv --version
test "$(uv --version | cut -d ' ' -f 2)" = 0.14.0
uv python find --no-python-downloads "$(cat .python-version)" ||
    uv python install "$(cat .python-version)"
uv lock --check
uv sync --locked
test "$(.venv/bin/python --version)" = "Python $(cat .python-version)"
uv pip check --python .venv/bin/python
```

### 2. Iniciar um PostgreSQL descartável e provisionar os papéis

Use as variáveis de [`.env.example`](.env.example) para criar o `.env` do clone. O bloco seleciona duas portas livres no loopback e usa senhas fictícias. Se outro processo ocupar uma porta antes de o Compose publicá-la, repita a seleção no projeto descartável.

```bash
read -r POSTGRES_PORT API_HOST_PORT < <(.venv/bin/python - <<'PY'
from socket import socket

with socket() as postgres, socket() as api:
    postgres.bind(("127.0.0.1", 0))
    api.bind(("127.0.0.1", 0))
    print(postgres.getsockname()[1], api.getsockname()[1])
PY
)
cat > .env <<EOF
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=${POSTGRES_PORT:?}
API_HOST_PORT=${API_HOST_PORT:?}
POSTGRES_DB=litewallet_repro
POSTGRES_INIT_USER=litewallet_bootstrap
POSTGRES_INIT_PASSWORD=FakeBootstrapRepro
POSTGRES_USER=litewallet_api
POSTGRES_PASSWORD=FakeApiRepro
EOF

repro_suffix=${repro_dir##*.}
repro_project="litewallet-repro-${repro_suffix,,}"
mkdir "$repro_dir/docker"
repro_docker() {
    docker --config "$repro_dir/docker" --host unix:///var/run/docker.sock "$@"
}
repro_compose() {
    repro_docker compose --project-name "$repro_project" \
        --env-file "$repro_dir/checkout/.env" -f "$repro_dir/checkout/compose.yml" "$@"
}
repro_docker info --format '{{.ServerVersion}}'
repro_docker compose version
repro_docker ps -a --filter "label=com.docker.compose.project=$repro_project"
repro_docker network ls --filter "label=com.docker.compose.project=$repro_project"
repro_docker volume ls --filter "label=com.docker.compose.project=$repro_project"
repro_docker image ls --filter "reference=$repro_project-api"
```

Confira se as listagens estão vazias antes de iniciar o projeto. Use `repro_compose` para todos os comandos deste projeto, inclusive na limpeza.

```bash
repro_compose config --quiet
repro_compose up -d --wait postgres
repro_compose ps postgres
repro_compose exec postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

No `psql`, use `\conninfo` para verificar se a sessão usa `litewallet_bootstrap` e a base `litewallet_repro` do banco descartável. Execute a revogação de grants públicos de [Volume novo](#volume-novo), siga o [provisionamento pelo administrador](#provisionamento-pelo-administrador) e confira os privilégios efetivos. Defina `FakeApiRepro` para `litewallet_api` e `FakeMigratorRepro` para `litewallet_migrator` com `\password`. Saia da sessão e execute as duas verificações de login por TCP do provisionamento usando `repro_compose exec`.

### 3. Executar o Alembic e verificar a API

Siga [Alembic no host](#alembic-no-host) usando a senha fictícia do migrator. Reexecute `upgrade head` antes de remover a variável de senha. Com o histórico vazio, `current`, `heads` e `history` retornam sem revisões. Reabra o `psql` como bootstrap no banco descartável e confira a tabela de versão.

```sql
SELECT tableowner FROM pg_tables
WHERE schemaname = 'litewallet' AND tablename = 'alembic_version';
SELECT count(*) FROM litewallet.alembic_version;
SELECT has_table_privilege(
    'litewallet_api', 'litewallet.alembic_version',
    'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, MAINTAIN'
) AS api_has_access;
```

O resultado esperado é proprietário `litewallet_migrator`, zero linhas e `api_has_access` com valor `f`. Saia do `psql` e suba a API.

```bash
repro_compose up -d --build --wait api
repro_compose ps
repro_api_id=$(repro_compose ps -q api)
repro_api_started=$(repro_docker inspect -f '{{.State.StartedAt}}' "$repro_api_id")
repro_health() {
    for probe in live ready; do
        curl --noproxy '*' -sS --max-time 5 -w ' HTTP %{http_code}\n' \
            "http://127.0.0.1:$API_HOST_PORT/health/$probe"
    done
}
repro_health
repro_compose stop postgres
repro_health
repro_compose start --wait postgres
repro_health
test "$(repro_compose ps -q api)" = "$repro_api_id"
test "$(repro_docker inspect -f '{{.State.StartedAt}}' "$repro_api_id")" = "$repro_api_started"
```

Compare os resultados com [Monitoramento e documentação HTTP](#monitoramento-e-documentação-http). O liveness deve responder `200` nas três verificações. A prontidão deve passar de `200` para `503` e voltar a `200`. Se a recuperação ainda estiver em andamento na primeira sondagem, repita `repro_health` após o PostgreSQL ficar saudável.

### 4. Executar os testes e limpar os recursos

A suíte completa inclui os testes de integração com PostgreSQL próprio e `alembic check`. Guarde os totais de testes e a cobertura de linhas e branches.

```bash
export COVERAGE_FILE="$repro_dir/.coverage"
uv run --locked task test-unit
uv run --locked task test
uv run --locked coverage json -o "$repro_dir/coverage.json"
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked typos .
git diff --exit-code
git status --short
```

Ao terminar ou após uma falha, limpe o projeto descartável. Confira que as listagens retornam vazias e que a suíte terminou sem falhas de limpeza do seu projeto de integração. Guarde o SHA, os resultados e o relatório de cobertura antes de remover o diretório temporário.

```bash
repro_compose down --volumes --rmi local
repro_docker ps -a --filter "label=com.docker.compose.project=$repro_project"
repro_docker network ls --filter "label=com.docker.compose.project=$repro_project"
repro_docker volume ls --filter "label=com.docker.compose.project=$repro_project"
repro_docker image ls --filter "reference=$repro_project-api"
```

## Executar a API localmente

Provisione o PostgreSQL e execute o Alembic conforme a seção de PostgreSQL local. Preencha `POSTGRES_DB`, `POSTGRES_USER` e `POSTGRES_PASSWORD` no ambiente do processo ou no arquivo local opcional, usando [`.env.example`](.env.example) como referência. A tarefa do Taskipy define `APP_ENV=development` no processo.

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

O resultado esperado é `psycopg True`, que confirma a seleção do driver. Para executar migrations, siga a seção de PostgreSQL local.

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

O estado `healthy` indica que o PostgreSQL aceita conexões TCP. Entre no `psql` como administrador pelo socket local.

```bash
docker compose exec postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Em volume novo dedicado ao LiteWallet, restrinja os grants públicos. Em volumes existentes, siga o procedimento de adoção antes de alterar permissões.

```sql
REVOKE CONNECT, TEMPORARY ON DATABASE :"DBNAME" FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
```

### Provisionamento pelo administrador

Verifique o servidor, a base e o administrador com `\conninfo` antes de executar o bloco. Em volume novo, verifique também que `litewallet_bootstrap` é dono da base. O bloco cria apenas os papéis ausentes, exige que ambos sejam logins sem privilégios administrativos ou memberships e confere o owner do schema. `litewallet_worker` fica reservado para uma etapa futura.

```sql
BEGIN;
SET LOCAL search_path = pg_catalog;

DO $$
DECLARE
    role_name name;
BEGIN
    FOREACH role_name IN ARRAY ARRAY['litewallet_api', 'litewallet_migrator'] LOOP
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = role_name) THEN
            EXECUTE format(
                'CREATE ROLE %I LOGIN NOINHERIT NOSUPERUSER '
                'NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS', role_name
            );
        END IF;
        IF EXISTS (
            SELECT FROM pg_roles AS r
            WHERE r.rolname = role_name
              AND (NOT r.rolcanlogin OR r.rolinherit OR r.rolsuper OR r.rolbypassrls
                   OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication
                   OR EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid))
        ) THEN
            RAISE EXCEPTION 'Revise o papel % antes de prosseguir', role_name;
        END IF;
    END LOOP;
END
$$;

CREATE SCHEMA IF NOT EXISTS litewallet AUTHORIZATION litewallet_migrator;

DO $$
DECLARE
    version_table regclass := to_regclass('litewallet.alembic_version');
BEGIN
    IF (SELECT nspowner FROM pg_namespace WHERE nspname = 'litewallet')
       <> 'litewallet_migrator'::regrole THEN
        RAISE EXCEPTION 'Revise o proprietário do schema litewallet';
    END IF;
    IF has_database_privilege('litewallet_api', current_database(), 'CREATE, TEMP')
       OR EXISTS (
           SELECT FROM pg_namespace
           WHERE has_schema_privilege('litewallet_api', oid, 'CREATE')
       )
       OR EXISTS (
           SELECT FROM pg_shdepend
           WHERE refclassid = 'pg_authid'::regclass
             AND refobjid = 'litewallet_api'::regrole AND deptype = 'o'
             AND dbid IN (0, (SELECT oid FROM pg_database WHERE datname = current_database()))
       ) THEN
        RAISE EXCEPTION 'Revise o ownership ou os privilégios de DDL da API';
    END IF;
    IF version_table IS NOT NULL AND EXISTS (
        SELECT FROM pg_class
        WHERE oid = version_table
          AND (relkind <> 'r' OR relowner <> 'litewallet_migrator'::regrole
               OR has_table_privilege('litewallet_api', oid,
                   'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, MAINTAIN')
               OR has_any_column_privilege('litewallet_api', oid,
                   'SELECT, INSERT, UPDATE, REFERENCES'))
    ) THEN
        RAISE EXCEPTION 'Revise o tipo, o proprietário e os acessos de alembic_version';
    END IF;
    IF EXISTS (
        SELECT FROM pg_default_acl AS d
        CROSS JOIN LATERAL aclexplode(d.defaclacl) AS acl
        WHERE d.defaclrole = 'litewallet_migrator'::regrole
          AND d.defaclnamespace IN (0, 'litewallet'::regnamespace)
          AND d.defaclobjtype = 'r'
          AND acl.grantee IN (0, 'litewallet_api'::regrole)
    ) THEN
        RAISE EXCEPTION 'Revise os default privileges de tabelas do migrator';
    END IF;
END
$$;

GRANT CONNECT ON DATABASE :"DBNAME" TO litewallet_api, litewallet_migrator;
GRANT USAGE ON SCHEMA litewallet TO litewallet_api;
COMMIT;
```

Na primeira definição ou em uma rotação aprovada, use `\password litewallet_api` e `\password litewallet_migrator` no `psql` com senhas distintas. Em reexecuções, omita esse passo para preservar as senhas. Inspecione os acessos efetivos, inclusive os herdados de `PUBLIC`. A API deve ter `connect` e `usage`, com os demais resultados falsos.

```sql
SELECT has_database_privilege('litewallet_api', current_database(), 'CONNECT') AS connect,
       has_database_privilege('litewallet_api', current_database(), 'CREATE') AS create_in_db,
       has_database_privilege('litewallet_api', current_database(), 'TEMP') AS temp,
       has_schema_privilege('litewallet_api', 'litewallet', 'USAGE') AS usage,
       has_schema_privilege('litewallet_api', 'litewallet', 'CREATE') AS create_in_schema;
```

Saia da sessão administrativa e verifique os logins por TCP. Digite a senha de cada papel quando solicitada.

```bash
docker compose exec postgres sh -c 'psql -X -h 127.0.0.1 -p 5432 -U litewallet_api -d "$POSTGRES_DB" -W -c "SELECT current_database(), current_user"'
docker compose exec postgres sh -c 'psql -X -h 127.0.0.1 -p 5432 -U litewallet_migrator -d "$POSTGRES_DB" -W -c "SELECT current_database(), current_user"'
```

O schema deve existir antes do upgrade, pois o Alembic cria nele `litewallet.alembic_version` sob o papel migrator. Revise após o upgrade o owner da tabela e garanta que a API não tenha acesso efetivo a ela. Conceda à API acesso aos futuros objetos somente quando as revisões correspondentes precisarem disso.

### Alembic no host

Defina `APP_ENV` e as duas variáveis `POSTGRES_MIGRATOR_*` no ambiente do processo. Em desenvolvimento, o Alembic pode carregar as configurações comuns do `.env` da raiz, com precedência das variáveis do processo. As credenciais do migrator são obrigatórias no processo. Em produção, forneça `DATABASE_SSLMODE=verify-full` e `DATABASE_SSLROOTCERT` com o caminho absoluto da CA legível pelo processo.

```bash
export APP_ENV=development POSTGRES_MIGRATOR_USER=litewallet_migrator
read -r -s -p 'Senha do migrator: ' POSTGRES_MIGRATOR_PASSWORD
printf '\n'
export POSTGRES_MIGRATOR_PASSWORD
uv run --locked --no-env-file alembic upgrade head
uv run --locked --no-env-file alembic current
uv run --locked --no-env-file alembic heads
uv run --locked --no-env-file alembic history
unset POSTGRES_MIGRATOR_PASSWORD
```

Use Bash para o prompt acima. Com `versions/` vazio, é esperado que `current`, `heads` e `history` não listem revisões. Reexecutar o upgrade mantém a tabela de versão vazia. Para revisar SQL sem carregar credenciais nem abrir conexão, use `uv run --locked --no-env-file alembic upgrade head --sql`.

Com o banco validado, suba a API.

```bash
docker compose up -d --build --wait api
docker compose ps
```

O healthcheck da API verifica `/health/ready`. `depends_on` ordena o início dos serviços. Uma interrupção do banco pode deixar a API `unhealthy` até a próxima sondagem bem-sucedida, sem reinício automático. `docker compose down` encerra os serviços e preserva `postgres_data`.

```bash
docker compose down
```

### Adoção de volume existente

Identifique o projeto Compose, o nome físico do volume `postgres_data`, o administrador efetivo e a base existente. Verifique se há um backup recuperável e obtenha autorização antes de mudar o ambiente existente. No cluster de destino, revise papéis, memberships, ownership e permissões herdadas de `PUBLIC` com as consultas anteriores. Preserve o volume, a montagem, os proprietários e os grants existentes até revisar qualquer alteração. Use a identidade administrativa e a senha já vigentes em `POSTGRES_INIT_USER` e `POSTGRES_INIT_PASSWORD`. Em um volume previamente inicializado, mudar essas variáveis ou recriar o contêiner não altera o cluster nem as senhas.

Antes do provisionamento, inventarie owners, objetos, grants, default privileges e memberships com `\l+`, `\dn+`, `\dt+`, `\dp`, `\ddp`, `\du+` e `\drg`. Procure tabelas de versão em todos os schemas e compare o histórico registrado com as revisões do código. Interrompa a adoção se encontrar objetos divergentes, histórico incompatível, owners inesperados ou privilégios excessivos. Reconcilie cada diferença com uma alteração aprovada antes do upgrade, sem usar `stamp head` para ocultá-la.

Com o administrador efetivo, aplique o bloco de provisionamento somente após a revisão. Preserve senhas, dados, owners e grants existentes até aprovar qualquer mudança específica. Se houver rotação, use `\password` e atualize apenas o processo que usa o segredo alterado. Conclua verificando os dois logins, `alembic current` e a prontidão da API.

### Alembic em contêiner pontual

Da raiz, construa a imagem com `docker build -t litewallet:local .`. Defina `LITEWALLET_COMPOSE_NETWORK` com a rede do projeto Compose em uso. Use `export` para `POSTGRES_DB` e as duas variáveis do migrator no shell, como no fluxo do host. O contêiner usa o DNS `postgres` e a porta interna `5432`.

```bash
docker run --rm --network "$LITEWALLET_COMPOSE_NETWORK" \
  -e APP_ENV=development -e POSTGRES_HOST=postgres -e POSTGRES_PORT=5432 \
  -e POSTGRES_DB -e POSTGRES_MIGRATOR_USER -e POSTGRES_MIGRATOR_PASSWORD \
  litewallet:local alembic upgrade head
```

Em um destino com TLS, forneça o host que consta no certificado e monte a CA em modo somente leitura no caminho informado por `DATABASE_SSLROOTCERT`. Passe apenas as variáveis necessárias ao migrator.

### Política de revisões e releases

Versione as migrations junto ao código e inclua em cada release as revisões da versão. A primeira revisão permanente deve registrar uma mudança real. Use o ID gerado pelo Alembic e uma descrição curta em `snake_case`. Revise o SQL e o downgrade, aplique Ruff aos scripts e confira se o grafo tem um único head quando houver revisões. Execute `alembic check` em uma base de validação e revise manualmente alterações que o autogenerate não cobre, como grants e políticas RLS.

Somente desenvolvedores autorizados executam migrations, uma por vez, com o papel migrator. Verifique o destino, o estado da base e o backup antes do upgrade. Confira o resultado no banco antes de implantar a nova versão da aplicação. Preserve a compatibilidade com a versão em execução ou combine uma janela de manutenção. Em falha, confira objetos e versão antes de repetir. Use downgrade somente quando a revisão tiver reversão segura e validada. As migrations têm execução própria, fora do lifespan da API.

## Desenvolvimento e testes

As tarefas estão definidas no [pyproject.toml](pyproject.toml).

| Comando | Função |
| --- | --- |
| `uv run --no-env-file task dev` | Inicia a API local com recarga automática. |
| `uv run task lint` | Verifica o código com Ruff. |
| `uv run ruff format --check` | Verifica a formatação sem alterar arquivos. |
| `uv run task format` | Aplica as correções automáticas do Ruff e formata o código. |
| `uv run task test-unit` | Executa os testes rápidos e contratos ASGI sem Docker. |
| `uv run pytest tests/integration` | Executa a integração com PostgreSQL descartável. |
| `uv run pytest` | Executa a suíte completa. |
| `uv run task test` | Executa a suíte completa e exibe cobertura de linhas, branches e linhas faltantes do pacote `litewallet`. |

Os testes rápidos ficam em `tests/unit/`. Os testes com banco ficam em `tests/integration/` e usam o marcador `integration`. Para executar um caso específico, use o caminho e o nome do teste, por exemplo `uv run pytest tests/integration/test_database.py::test_query_cancellation_returns_the_connection_to_the_pool`.

### Banco de integração e cobertura

A integração requer Docker no socket local `/var/run/docker.sock`, Docker Compose com suporte a `up --wait` e acesso à imagem `postgres:17-bookworm`. A fixture inicia [tests/compose.yml](tests/compose.yml) na primeira solicitação de banco. Cada execução tem projeto exclusivo, porta dinâmica em `127.0.0.1`, credenciais fictícias e dados em `tmpfs`. As configurações vêm desse projeto, com arquivo de ambiente explícito e configuração Docker temporária. O Compose de desenvolvimento e seu banco podem continuar em execução.

Os papéis são compartilhados na execução, e cada teste recebe sua própria base com schema `litewallet`. As conexões HTTP, as sessões e os pools são encerrados antes da remoção das bases. As revisões sintéticas do Alembic são geradas em diretórios temporários. O teardown remove o projeto de teste. Se Docker, Compose ou a preparação do banco falharem, o pytest sinaliza falha de setup da integração. Confira o daemon local, o plugin Compose e a disponibilidade da imagem.

Após `uv run task test`, execute `uv run coverage html` para gerar `htmlcov/index.html` ou `uv run coverage xml` para gerar `coverage.xml`.

### Integração contínua

O workflow [CI](.github/workflows/ci.yml) executa o job **Validações do LiteWallet** em PRs para a `main`, nos grupos da fila de merge e em pushes na `main`. Ele verifica lockfile, dependências instaladas, lint, formatação, ortografia e a suíte completa. A integração inclui `alembic upgrade head` e `alembic check` com as migrations e os metadados do repositório.

Com o Python de [`.python-version`](.python-version) e uv 0.14.0, execute na raiz:

```sh
export UV_NO_ENV_FILE=1
uv --version
uv lock --check
uv sync --locked
.venv/bin/python --version
uv pip check --python .venv/bin/python
uv run --locked task lint
uv run --locked ruff format --check .
uv run --locked typos .
uv run --locked task test
```

O [`typos.toml`](typos.toml) lista palavras válidas em português que o Typos sinaliza. Corrija erros reais e acrescente apenas termos válidos após revisão. O resumo de cada execução bem-sucedida em **Actions → CI** mostra os totais e percentuais de linhas e branches do pacote `litewallet`, sem percentual mínimo obrigatório.

A ativação de **Validações do LiteWallet** como check obrigatório está pendente. Após verificar execuções bem-sucedidas em PR, na fila de merge e no push na `main`, o responsável adiciona o contexto emitido pelo GitHub Actions ao ruleset existente da `main` e verifica o bloqueio de PRs com check falho ou ausente. O [plano](PLAN.md) registra a sequência e as evidências.

### Executar no SBX

Na raiz do repositório, confira a versão do Python e prepare um ambiente externo com as dependências travadas. Use os executáveis desse ambiente durante a validação.

```sh
set -e
stage_dir=$(mktemp -d /tmp/litewallet-tests.XXXXXXXX)
stage_python=$(command -v python3)
test "$("$stage_python" --version)" = "Python 3.14.11"
env -u VIRTUAL_ENV -u UV_ENV_FILE UV_PROJECT_ENVIRONMENT="$stage_dir/venv" \
    uv sync --locked --python "$stage_python" --no-python-downloads
"$stage_dir/venv/bin/python" -m pytest -q tests/unit
"$stage_dir/venv/bin/python" -m pytest -q tests/integration
COVERAGE_FILE="$stage_dir/.coverage" PATH="$stage_dir/venv/bin:$PATH" \
    "$stage_dir/venv/bin/task" test
```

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
