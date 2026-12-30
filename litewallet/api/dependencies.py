"""FastAPI dependencies for application resources."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Own the session while the service owns its transaction."""
    async with request.app.state.session_factory() as session:
        yield session


SessionDependency = Annotated[
    AsyncSession, Depends(get_session, scope='function')
]
