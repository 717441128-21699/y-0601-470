from fastapi import APIRouter
from app.api.v1.auth import router as auth_router
from app.api.v1.base_data import router as base_data_router
from app.api.v1.sensor import router as sensor_router
from app.api.v1.warning_workorder import router as warning_workorder_router
from app.api.v1.stock import router as stock_router
from app.api.v1.rotation import router as rotation_router
from app.api.v1.inventory import router as inventory_router
from app.api.v1.report import router as report_router

api_router = APIRouter()

api_router.include_router(auth_router)
api_router.include_router(base_data_router)
api_router.include_router(sensor_router)
api_router.include_router(warning_workorder_router)
api_router.include_router(stock_router)
api_router.include_router(rotation_router)
api_router.include_router(inventory_router)
api_router.include_router(report_router)
