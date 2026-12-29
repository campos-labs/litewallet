# syntax=docker/dockerfile:1

FROM python:3.14.11-slim-bookworm

# Configurações do Python e do uv
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_DEV=1 \
    UV_PYTHON_DOWNLOADS=never

# Diretório de trabalho
WORKDIR /app

# Instala o uv utilizando a imagem oficial
COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /uvx /bin/

# Copia os arquivos de gerenciamento de dependências
COPY pyproject.toml uv.lock .python-version ./

# Instala as dependências em uma camada separada
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project

# Copia o código da aplicação e a configuração do servidor
COPY litewallet/ ./litewallet/
COPY migrations/ ./migrations/
COPY README.md uvicorn-log.json alembic.ini ./

# Confere as dependências do projeto virtual
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-editable

# Disponibiliza os executáveis do ambiente virtual
ENV PATH="/app/.venv/bin:$PATH"

# Cria um usuário sem privilégios administrativos
RUN groupadd --gid 10001 appgroup \
    && useradd \
        --uid 10001 \
        --gid appgroup \
        --create-home \
        --shell /usr/sbin/nologin \
        appuser

# Define o usuário de execução
USER appuser

# Porta da API FastAPI
EXPOSE 8000

# Servidor ASGI com configurações fornecidas em runtime
CMD ["uvicorn", "litewallet.main:create_server_app", "--factory", "--lifespan", "on", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log", "--no-proxy-headers", "--no-server-header", "--log-config", "uvicorn-log.json", "--timeout-graceful-shutdown", "15"]
