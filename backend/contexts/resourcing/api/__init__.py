from ninja import Router

from .routes import router as time_router
from .schedule import router as schedule_router

router = Router()
router.add_router("/", time_router)
router.add_router("/", schedule_router)

__all__ = ["router"]
