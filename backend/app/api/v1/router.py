"""Versioned API surface.

The source registry is mounted here. Further domain modules register their own
routers; each must expose only verified data to public paths.
"""

from fastapi import APIRouter

from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.catalog.router import router as catalog_router
from app.modules.comparison.router import router as comparison_router
from app.modules.impact.router import router as impact_router
from app.modules.impact.user_router import router as impact_user_router
from app.modules.ingestion.router import router as ingestion_router
from app.modules.legal.router import router as legal_router
from app.modules.notifications.router import router as notifications_router
from app.modules.review.router import router as review_router
from app.modules.rules.router import router as rules_router
from app.modules.schemes.router import router as schemes_router
from app.modules.sources.router import router as registry_router

router = APIRouter(tags=["v1"])
router.include_router(auth_router, tags=["authentication"])
router.include_router(legal_router, tags=["legal"])
router.include_router(schemes_router, tags=["schemes"])
router.include_router(catalog_router, tags=["catalog"])
router.include_router(impact_user_router, tags=["impact"])
router.include_router(notifications_router, tags=["notifications"])
router.include_router(admin_router, tags=["admin"])
router.include_router(registry_router, tags=["source-registry"])
router.include_router(review_router, tags=["scheme-review"])
router.include_router(ingestion_router, tags=["ingestion"])
router.include_router(rules_router, tags=["rule-extraction"])
router.include_router(comparison_router, tags=["rule-comparison"])
router.include_router(impact_router, tags=["impact-assessment"])
