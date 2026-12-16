# LiteWallet

O LiteWallet é um projeto da Campos Labs para registrar e acompanhar despesas pessoais a partir de fotos de comprovantes e mensagens de áudio. Na v1.0, o usuário poderá enviar uma mídia pela API, acompanhar o processamento e consultar suas despesas por período, categoria e estabelecimento.

## Estado do projeto

O repositório está em preparação para o desenvolvimento da v1.0. Já é possível instalar as dependências, verificar a integração entre SQLAlchemy e Psycopg e executar o lint e a verificação de formatação.

A próxima entrega é **Identidade e Tenant**, com login pelo Google e criação de um espaço individual de dados por usuário. A API, os workers, as migrações e os serviços do Docker Compose ainda estão em desenvolvimento. O arquivo `main.py` está vazio.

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

O resultado esperado é `psycopg True`. A conexão com o banco e a execução de migrações serão verificadas quando o ambiente PostgreSQL e o Alembic estiverem configurados.

## Desenvolvimento e testes

As tarefas estão definidas no [pyproject.toml](pyproject.toml).

| Comando | Função |
| --- | --- |
| `uv run task lint` | Verifica o código com Ruff. |
| `uv run ruff format --check` | Verifica a formatação sem alterar arquivos. |
| `uv run task format` | Aplica as correções automáticas do Ruff e formata o código. |
| `uv run pytest -q` | Executa os testes disponíveis. |
| `uv run task test` | Executa o lint e os testes com cobertura do pacote `litewallet`. Após sucesso, gera o relatório em `htmlcov/index.html`. |

Por enquanto, `tests/` contém apenas `__init__.py`. O pytest retorna código 5 quando não encontra testes. A medição de cobertura depende da criação do pacote `litewallet` e dos primeiros testes.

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
- [Preparação do repositório dedicado](https://github.com/campos-labs/project-hub/issues/143)
- [Armazenamento e extração multimodal](https://github.com/campos-labs/project-hub/issues/138), [recuperação e idempotência](https://github.com/campos-labs/project-hub/issues/139), [isolamento entre tenants](https://github.com/campos-labs/project-hub/issues/140) e [retenção de mídias e logs](https://github.com/campos-labs/project-hub/issues/141)

## Licença

[MIT](LICENSE) © 2026 Campos Labs
