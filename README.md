# LiteWallet

O LiteWallet é um projeto da Campos Labs para registrar e acompanhar despesas pessoais a partir de fotos de comprovantes e mensagens de áudio. Na v1.0, o usuário poderá enviar uma mídia pela API, acompanhar o processamento e consultar suas despesas por período, categoria e estabelecimento.

## Estado do projeto

O repositório está em preparação para o desenvolvimento da v1.0. Já é possível instalar as dependências, verificar a integração entre SQLAlchemy e Psycopg e executar o lint e a verificação de formatação.

A próxima entrega é **Identidade e Tenant**, com login pelo Google e criação de um espaço individual de dados por usuário. O Docker Compose já configura o PostgreSQL para desenvolvimento local. A API, os workers e as migrações estão previstos para as próximas entregas.

O pacote `litewallet` reúne a base do monólito modular. Os pacotes `api/`, `core/` e `db/` ficam no mesmo nível de `modules/`, que reunirá os domínios de negócio. O arquivo `litewallet/main.py` está vazio.

## Preparar o ambiente local

Instale o [uv](https://docs.astral.sh/uv/getting-started/installation/) e execute os comandos na raiz do repositório. O projeto exige Python 3.14 ou superior e usa a versão 3.14.11 definida em [.python-version](.python-version) para desenvolvimento.

```bash
uv python install 3.14.11
uv sync --locked
```

O `uv` cria o ambiente virtual em `.venv` e instala as dependências de aplicação e desenvolvimento conforme o [uv.lock](uv.lock). Os comandos abaixo usam esse ambiente automaticamente. Para estas verificações, basta ter as dependências instaladas.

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
| `DATABASE_ECHO` | `false` | Opção de diagnóstico reservada para a integração SQLAlchemy. A configuração rejeita `true` em produção. |

Use credenciais fictícias em validações e credenciais próprias de cada processo em produção. Envie a senha ao ambiente do processo em Docker e CI e mantenha os segredos locais no `.env` ignorado pelo Git. Evite registrar o objeto de configuração ou a mensagem original de uma falha de carregamento.

Ao ler o `.env`, a aplicação preserva `$` e expressões como `${VAR}` sem interpolação. Em arquivos compartilhados com o Docker Compose, use aspas simples, como em `POSTGRES_PASSWORD='FakeProbe${UNSET}End'`. As aspas externas delimitam o valor e preservam espaços nas extremidades. O Compose pode expandir expressões em valores sem aspas ou com aspas duplas. Aspas dentro da senha seguem a sintaxe de escape do arquivo. Uma barra invertida dupla entre aspas simples pode produzir valores diferentes nos dois leitores. Para senhas com escapes ambíguos, injete o valor literal no ambiente do processo, que tem precedência sobre o arquivo.

`configure_logging(settings)` inicializa o Loguru explicitamente. Desenvolvimento usa texto em `stderr` com cor quando o terminal oferece suporte. Testes podem fornecer um fluxo de captura sem cor. Produção escreve uma linha JSON por evento em `stdout`, com campos permitidos pela aplicação. Os formatos usam mensagens fixas do catálogo de eventos e descartam mensagens livres, exceções brutas e dados adicionais fora do contrato.

## PostgreSQL local com Docker Compose

Para executar o banco, instale o Docker com o plugin Docker Compose e inicie o serviço Docker. O [compose.yml](compose.yml) usa PostgreSQL 17 e publica a porta apenas em `127.0.0.1`.

Na raiz do repositório, crie o arquivo de configuração local. A opção `-n` preserva um `.env` existente.

```bash
cp -n .env.example .env
```

Edite o `.env` antes da primeira inicialização. Preencha `POSTGRES_DB`, `POSTGRES_USER` e `POSTGRES_PASSWORD` com valores locais. Se a porta 5432 já estiver ocupada, escolha outra em `POSTGRES_PORT`. Mantenha as credenciais no `.env`, que o Git ignora.

`POSTGRES_PORT` define a porta publicada no host. O banco continua ouvindo na porta `5432` dentro do contêiner. No host, use `localhost` e a porta publicada. Um futuro serviço na mesma rede do Compose usará `postgres:5432`. O Compose pode ler o `.env` para preencher a configuração do banco mesmo sem um perfil selecionado para a aplicação.

Valide a configuração, inicie o banco e confira o estado do serviço.

```bash
docker compose config --quiet
docker compose up -d --wait postgres
docker compose ps postgres
```

O estado esperado é `healthy`. Se o serviço não ficar pronto, consulte os logs com `docker compose logs postgres`.

Para testar uma consulta dentro do contêiner, execute o comando abaixo. O resultado deve mostrar o banco e o usuário configurados.

```bash
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT current_database(), current_user;"'
```

O comando a seguir encerra o ambiente e preserva os dados no volume `postgres_data`.

```bash
docker compose down
```

## Desenvolvimento e testes

As tarefas estão definidas no [pyproject.toml](pyproject.toml).

| Comando | Função |
| --- | --- |
| `uv run task lint` | Verifica o código com Ruff. |
| `uv run ruff format --check` | Verifica a formatação sem alterar arquivos. |
| `uv run task format` | Aplica as correções automáticas do Ruff e formata o código. |
| `uv run pytest -q` | Executa os testes disponíveis. |
| `uv run task test` | Executa o lint e os testes com cobertura do pacote `litewallet`. Após sucesso, gera o relatório em `htmlcov/index.html`. |

Por enquanto, `tests/` contém apenas `__init__.py` e ainda não há testes funcionais. O pytest retorna código 5 quando não encontra testes. A medição de cobertura do pacote `litewallet` depende dos primeiros testes.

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
