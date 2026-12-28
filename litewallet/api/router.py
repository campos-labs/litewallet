"""Composition point for infrastructure and future business routers."""

from fastapi import APIRouter

from litewallet.api.health import router as health_router

API_V1_PREFIX = '/api/v1'


def create_router(*business_routers: APIRouter) -> APIRouter:
    """Include each business router under the current API version."""
    router = APIRouter()
    router.include_router(health_router)
    for business_router in business_routers:
        router.include_router(business_router, prefix=API_V1_PREFIX)
    return router
