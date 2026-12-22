# LiteWallet

O LiteWallet é um projeto da Campos Labs para registrar e acompanhar despesas pessoais a partir de fotos de comprovantes e mensagens de áudio. Na v1.0, o usuário poderá enviar uma mídia pela API, acompanhar o processamento e consultar suas despesas por período, categoria e estabelecimento.

## Estado do projeto

A API FastAPI inicia com Uvicorn, carrega a configuração por ambiente e
consulta o PostgreSQL 17 com SQLAlchemy assíncrono e Psycopg 3. O Alembic
gerencia o schema. O histórico de revisões está vazio até a primeira
modelagem, prevista na [issue #10](https://github.com/campos-labs/litewallet/issues/10).

`GET /health` é o endpoint técnico desta etapa. Identidade, autenticação,
sessão e isolamento por tenant serão entregues nas próximas issues.

| Caminho | Responsabilidade |
| --- | --- |
| `litewallet/main.py` | Factory ASGI, ciclo de vida e verificação de disponibilidade. |
| `litewallet/dependencies.py` | Sessão assíncrona por unidade de trabalho via FastAPI. |
| `litewallet/core/` | Configurações tipadas compartilhadas pela API e pelo Alembic. |
| `litewallet/database/` | Base declarativa, engine, pool e fábrica de sessões. |
| `migrations/` | Ambiente Alembic e diretório de revisões. |
| `tests/` | Suítes unitária e de integração e Compose de testes. |

O lifespan valida a conexão na inicialização e descarta a engine ao
encerrar. A dependência HTTP libera a sessão. Cada caso de uso controla
suas transações explicitamente.

## Preparar o ambiente local

Instale [uv](https://docs.astral.sh/uv/getting-started/installation/), Docker
e o plugin Docker Compose. O uv 0.14.0 usado na CI oferece o Python
3.14.11 para download. Se já tiver esse Python no sistema, o uv pode
usar a instalação existente. Execute os comandos na raiz do repositório.

```bash
uv python install 3.14.11
uv lock --check
uv sync --locked
cp -n .env.example .env
```

Preencha as três variáveis obrigatórias de banco com valores locais. O
`.env` é opcional quando as variáveis já estão no ambiente. As variáveis
do processo prevalecem sobre as do arquivo. Use aspas simples no
`.env` para valores com `$` ou `#`. Para uma senha literal que contenha
uma expressão como `${NOME}`, forneça a senha pelo ambiente do processo
para evitar a expansão pelo leitor de dotenv.

| Variável | Padrão | Finalidade |
| --- | --- | --- |
| `APP_ENV` | `development` | Aceita também `test` e `production`. |
| `APP_NAME` | `LiteWallet` | Título da aplicação. |
| `DEBUG` | `false` | Modo de depuração do FastAPI para uso local. |
| `LOG_LEVEL` | `INFO` | Nível dos logs da aplicação. Aceita `DEBUG`, `INFO`, `WARNING`, `ERROR` e `CRITICAL`. |
| `POSTGRES_HOST` | `localhost` | Endereço do banco para execução local. |
| `POSTGRES_PORT` | `5432` | Porta publicada do PostgreSQL para execução local. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Obrigatórias | Banco e credenciais. |
| `DATABASE_ECHO` | `false` | Logs do SQLAlchemy para diagnóstico local. |
| `API_PORT` | `8000` | Porta HTTP publicada pelo Compose no loopback do host. |

Mantenha credenciais fora do Git, dos logs e dos relatórios. Use sempre
`docker compose config --quiet` para validar a configuração sem exibir
os valores interpolados.

## Executar a API com uv

```bash
docker compose config --quiet
docker compose up -d --wait postgres
uv run task migrate
uv run task run
```

Em outro terminal, execute `curl --fail http://127.0.0.1:8000/health`.
A resposta esperada é HTTP 200 com `{"status":"ok"}`. Se o banco ficar
indisponível após a inicialização, a API retorna HTTP 503 com
`{"status":"unavailable"}`. O banco precisa estar acessível para a API
iniciar. O endpoint confirma disponibilidade, e a CLI do Alembic
confirma o estado do schema separadamente.

Encerre a API com Ctrl+C e execute `docker compose down` para interromper
os serviços preservando o volume local.

## Executar a API com Docker Compose

```bash
docker compose config --quiet
docker compose build api
docker compose up -d --wait postgres
docker compose run --rm api alembic upgrade head
docker compose up -d --wait api
curl --fail http://127.0.0.1:8000/health
```

A API usa `postgres:5432` dentro da rede Compose, independentemente da
porta publicada no host. O container recebe as configurações por
variáveis de ambiente. A imagem executa como `appuser`. O Alembic roda
como operação explícita em um container temporário.

### Limites do banco local

O papel criado pela imagem oficial a partir de `POSTGRES_USER` tem
privilégios administrativos. A configuração é exclusiva do ambiente
local. O usuário Linux `appuser` é independente das permissões do banco.
Separe os papéis de administração, migração, execução da API e execução
dos workers antes da RLS ou de disponibilizar a aplicação em um ambiente
compartilhado, o que ocorrer primeiro. Essa separação é uma dependência
da [issue #13](https://github.com/campos-labs/litewallet/issues/13).

## Gerenciar migrações

```bash
uv run alembic upgrade head
uv run alembic current --check-heads
uv run alembic check
```

O primeiro upgrade prepara a tabela de controle em um banco vazio.
Quando houver modelos, carregue-os no ambiente Alembic antes de gerar
uma revisão com `uv run alembic revision --autogenerate -m "description"`.
Revise as operações geradas e valide upgrade e downgrade em um banco
descartável. Operações específicas do PostgreSQL podem exigir ajustes
manuais. `uv run alembic downgrade -1` reverte uma revisão quando ela
existe. Downgrades podem remover dados. Confira o destino antes de
executá-los.

## Testes e qualidade

```bash
uv run pytest -m "not integration" -v
uv run task lint
uv run ruff format --check
uv run typos
```

A suíte unitária roda sem banco. Para integração, suba o PostgreSQL
descartável em um projeto Compose independente.

```bash
docker compose --env-file /dev/null -p litewallet-test -f tests/compose.yml up -d --wait
uv run pytest -m integration -v
uv run task test
docker compose --env-file /dev/null -p litewallet-test -f tests/compose.yml down
```

O banco de testes usa a porta `5433`, credenciais sintéticas e armazenamento
temporário. Em caso de conflito, exporte `LITEWALLET_TEST_PORT` com uma
porta livre antes de iniciar o banco e executar o Pytest. A suíte cria um
banco exclusivo por teste e remove apenas os bancos que criou. Os testes
de migração incluem o ambiente oficial vazio e uma revisão temporária
com upgrade e downgrade.

`uv run task test` executa Ruff e a suíte completa com cobertura e grava
o relatório em `htmlcov/index.html`. Use `uv run task format` para aplicar
as correções do Ruff e formatar o código.

O GitHub Actions roda em PRs para `main` e em pushes na `main`. A CI valida
o lockfile, instala as dependências bloqueadas, verifica formatação e
ortografia e executa a suíte completa uma vez. O relatório de cobertura
fica disponível como artefato.

## Validar um clone limpo

1. Use uma cópia independente, instale as dependências bloqueadas e
   prepare uma configuração local sintética a partir de `.env.example`.
2. Se houver outro ambiente ativo, escolha um nome exclusivo com
   `COMPOSE_PROJECT_NAME` e portas livres com `POSTGRES_PORT`, `API_PORT` e
   `LITEWALLET_TEST_PORT`. A tarefa `run` aceita a porta via `UVICORN_PORT`.
3. Valide o Compose, construa a imagem e inicialize o banco. Aplique as
   migrações, verifique os heads, inicie a API e consulte `/health`.
4. Repita o fluxo com uv e execute os testes e verificações de qualidade.
5. Encerre somente os projetos Compose usados na validação.

Se houver erro de conexão, confira `docker compose ps`, a porta e
`docker compose logs postgres api`. Alterar o `.env` depois de o PostgreSQL
inicializar o volume não muda as credenciais persistidas. Use as
credenciais do volume ou prepare outro projeto com volume novo.

## Fluxo previsto para a v1.0

1. **Entrar com Google.** No primeiro acesso, o LiteWallet cria o usuário e seu tenant individual. Nos acessos seguintes, a mesma identidade recupera o mesmo espaço de dados.
2. **Enviar a mídia.** A API emite uma autorização temporária para envio direto ao armazenamento privado. O cliente confirma o upload em `POST /media/{media_id}/complete`.
3. **Acompanhar a execução.** A API verifica a mídia e retorna um `workflow_id`. O cliente consulta `GET /workflows/{workflow_id}`. Confirmações repetidas da mesma mídia retornam a mesma execução.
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
