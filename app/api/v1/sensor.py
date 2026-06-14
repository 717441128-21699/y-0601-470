from typing import Any, List, Optional
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status, Header, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.core.exceptions import (
    NotFoundException,
    BadRequestException,
    UnauthorizedException,
    ForbiddenException,
    ConflictException,
)
from app.utils.response import success_response, paginated_response
from app.core.dependencies import get_pagination_params
from app.models.user import User
from app.models.sensor import Sensor, SensorData, Device, DeviceOperationLog
from app.schemas.sensor import (
    SensorCreate,
    SensorUpdate,
    SensorResponse,
    SensorDataBatchCreate,
    SensorDataResponse,
    DeviceCreate,
    DeviceUpdate,
    DeviceControlRequest,
    DeviceResponse,
    DeviceOperationLogResponse,
)
from app.services.warning_engine import WarningEngine
from app.services.device_service import DeviceService

router = APIRouter(prefix="", tags=["传感器与设备管理"])


def _check_director_role(user: User) -> None:
    if not user.is_superuser and not any(r.code == "director" for r in user.roles):
        raise ForbiddenException("权限不足，需要主任角色")


def _check_keeper_or_director_role(user: User) -> None:
    if not user.is_superuser and not any(r.code in ["keeper", "director"] for r in user.roles):
        raise ForbiddenException("权限不足，需要保管员或主任角色")


@router.get("/sensors", response_model=Any)
async def list_sensors(
    warehouse_id: Optional[str] = None,
    type: Optional[str] = None,
    status: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_director_role(current_user)
    query = db.query(Sensor)
    if warehouse_id:
        query = query.filter(Sensor.warehouse_id == warehouse_id)
    if type:
        query = query.filter(Sensor.type == type)
    if status:
        query = query.filter(Sensor.status == status)
    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(Sensor.created_at.desc()).offset(skip).limit(page_size).all()
    return paginated_response(
        items=[SensorResponse.model_validate(s).model_dump() for s in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/sensors/{sensor_id}", response_model=Any)
async def get_sensor(
    sensor_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_director_role(current_user)
    sensor = db.query(Sensor).filter(Sensor.id == sensor_id).first()
    if not sensor:
        raise NotFoundException("传感器不存在")
    return success_response(data=SensorResponse.model_validate(sensor))


@router.post("/sensors", response_model=Any)
async def create_sensor(
    req: SensorCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_director_role(current_user)
    if db.query(Sensor).filter(Sensor.code == req.code).first():
        raise ConflictException("传感器编号已存在")
    sensor = Sensor(**req.model_dump())
    db.add(sensor)
    db.commit()
    db.refresh(sensor)
    return success_response(data=SensorResponse.model_validate(sensor), message="传感器创建成功")


@router.put("/sensors/{sensor_id}", response_model=Any)
async def update_sensor(
    sensor_id: str,
    req: SensorUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_director_role(current_user)
    sensor = db.query(Sensor).filter(Sensor.id == sensor_id).first()
    if not sensor:
        raise NotFoundException("传感器不存在")
    update_data = req.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(sensor, key, value)
    db.commit()
    db.refresh(sensor)
    return success_response(data=SensorResponse.model_validate(sensor), message="传感器更新成功")


@router.delete("/sensors/{sensor_id}", response_model=Any)
async def delete_sensor(
    sensor_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_director_role(current_user)
    sensor = db.query(Sensor).filter(Sensor.id == sensor_id).first()
    if not sensor:
        raise NotFoundException("传感器不存在")
    db.delete(sensor)
    db.commit()
    return success_response(message="传感器删除成功")


@router.post("/sensors/data", response_model=Any)
async def batch_report_sensor_data(
    req: SensorDataBatchCreate,
    x_sensor_token: Optional[str] = Header(None, alias="X-Sensor-Token"),
    token: Optional[str] = Query(None, description="传感器token"),
    db: Session = Depends(get_db),
):
    sensor_token = x_sensor_token or token
    if not sensor_token:
        raise UnauthorizedException("缺少传感器Token")
    from app.core.config import settings
    expected_token = getattr(settings, "SENSOR_TOKEN", None)
    if expected_token and sensor_token != expected_token:
        raise UnauthorizedException("传感器Token无效")

    processed_count = 0
    warning_count = 0
    for item in req.items:
        sensor = db.query(Sensor).filter(Sensor.code == item.sensor_code).first()
        if not sensor:
            continue
        report_time = item.report_time or datetime.utcnow()
        sensor_data = SensorData(
            sensor_id=sensor.id,
            value=item.value,
            temperature=item.temperature,
            humidity=item.humidity,
            pest_density=item.pest_density,
            pest_type=item.pest_type,
            report_time=report_time,
            raw_data=item.raw_data,
        )
        db.add(sensor_data)
        sensor.last_report_time = report_time
        sensor.last_value = item.value
        WarningEngine.process_sensor_data(db, sensor_data, sensor)
        processed_count += 1
        if sensor_data.is_warning:
            warning_count += 1
    db.commit()
    return success_response(
        data={"processed": processed_count, "warnings": warning_count},
        message="数据上报成功",
    )


@router.get("/sensors/{sensor_id}/data", response_model=Any)
async def get_sensor_history_data(
    sensor_id: str,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    page: int = 1,
    page_size: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sensor = db.query(Sensor).filter(Sensor.id == sensor_id).first()
    if not sensor:
        raise NotFoundException("传感器不存在")
    query = db.query(SensorData).filter(SensorData.sensor_id == sensor_id)
    if start_time:
        query = query.filter(SensorData.report_time >= start_time)
    if end_time:
        query = query.filter(SensorData.report_time <= end_time)
    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(SensorData.report_time.desc()).offset(skip).limit(page_size).all()
    return paginated_response(
        items=[SensorDataResponse.model_validate(d).model_dump() for d in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/devices", response_model=Any)
async def list_devices(
    warehouse_id: Optional[str] = None,
    type: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_director_role(current_user)
    query = db.query(Device)
    if warehouse_id:
        query = query.filter(Device.warehouse_id == warehouse_id)
    if type:
        query = query.filter(Device.type == type)
    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(Device.created_at.desc()).offset(skip).limit(page_size).all()
    return paginated_response(
        items=[DeviceResponse.model_validate(d).model_dump() for d in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/devices/{device_id}", response_model=Any)
async def get_device(
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise NotFoundException("设备不存在")
    return success_response(data=DeviceResponse.model_validate(device))


@router.post("/devices", response_model=Any)
async def create_device(
    req: DeviceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_director_role(current_user)
    if db.query(Device).filter(Device.code == req.code).first():
        raise ConflictException("设备编号已存在")
    device = Device(**req.model_dump())
    db.add(device)
    db.commit()
    db.refresh(device)
    return success_response(data=DeviceResponse.model_validate(device), message="设备创建成功")


@router.put("/devices/{device_id}", response_model=Any)
async def update_device(
    device_id: str,
    req: DeviceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_director_role(current_user)
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise NotFoundException("设备不存在")
    update_data = req.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(device, key, value)
    db.commit()
    db.refresh(device)
    return success_response(data=DeviceResponse.model_validate(device), message="设备更新成功")


@router.delete("/devices/{device_id}", response_model=Any)
async def delete_device(
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_director_role(current_user)
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise NotFoundException("设备不存在")
    db.delete(device)
    db.commit()
    return success_response(message="设备删除成功")


@router.post("/devices/{device_id}/control", response_model=Any)
async def control_device(
    device_id: str,
    req: DeviceControlRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_keeper_or_director_role(current_user)
    if req.action not in ["start", "stop"]:
        raise BadRequestException("操作类型无效，仅支持 start/stop")
    result = DeviceService.control_device(
        db=db,
        device_id=device_id,
        action=req.action,
        operator_id=current_user.id,
        trigger_type="manual",
        settings=req.settings,
        duration_minutes=req.duration_minutes,
    )
    return success_response(data=result, message=f"设备{req.action}操作成功")


@router.get("/devices/{device_id}/logs", response_model=Any)
async def get_device_operation_logs(
    device_id: str,
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise NotFoundException("设备不存在")
    query = db.query(DeviceOperationLog).filter(DeviceOperationLog.device_id == device_id)
    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(DeviceOperationLog.created_at.desc()).offset(skip).limit(page_size).all()
    return paginated_response(
        items=[DeviceOperationLogResponse.model_validate(l).model_dump() for l in items],
        total=total,
        page=page,
        page_size=page_size,
    )
