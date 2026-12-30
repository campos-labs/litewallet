# LiteWallet

Python 3.14+ · uv · FastAPI · Pydantic v2 · Loguru · SQLAlchemy async · Psycopg 3 · PostgreSQL · Alembic.
Monólito modular em `litewallet/` com `main.py`, `api/`, `core/`, `db/` e domínios em `modules/`. Testes em `tests/`.

1. Antes de editar, leia a retomada com `sed '/^## /q' PLAN.md`. Busque regras comuns e o ID ativo em SPEC.md, por exemplo `rg '^- (Geral |\*\*3\.1 )' SPEC.md`.
2. Reutilize contexto válido. Use `rg` para símbolos e testes. Amplie só por impacto ou dúvida. Consulte GitHub se faltar requisito ou houver conflito. Evite histórico e arquivos inteiros.
3. Planeje sem editar. Informe escopo, aceite e decisões pendentes. Reabra decisões só com evidência de incompatibilidade.
4. Implemente apenas a etapa aprovada. Exija aprovação explícita para novas dependências.
5. Valide testes afetados, lint e formato. Corrija só o escopo. Marque itens validados no plano e atualize a retomada sem perder decisões.
6. Resuma em até cinco tópicos por padrão. Inclua mudanças, validações, erros relevantes e pendências, sem logs integrais ou código do diff.
7. Commits e pushes são exclusivos do usuário. Não execute `git commit` nem `git push`. Ao sugerir um commit, apresente os comandos de staging explícito, validação e commit para execução manual pelo usuário.

Sob demanda — `pyproject.toml` para ferramentas, `uv.lock` para versões, `DESIGN.md` para arquitetura e `docs/conventions.md` para erros e logs, se existir.

## Comandos

- Ambiente, se necessário — `uv sync --locked`
- `uv run --locked pytest -q <teste>`
- `uv run --locked ruff check .`
- `uv run --locked ruff format --check .`
