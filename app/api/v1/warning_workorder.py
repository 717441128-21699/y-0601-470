from typing import Any, List, Optional
from datetime import datetime
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import and_, or_

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.core.exceptions import (
    NotFoundException,
    BadRequestException,
    ForbiddenException,
    ConflictException,
)
from app.utils.response import success_response, paginated_response
from app.core.dependencies import get_pagination_params
from app.models.user import User, Role
from app.models.warning_workorder import Warning, Workorder, WorkorderRecord
from app.models.base_data import Warehouse, GrainPile
from app.schemas.warning_workorder import (
    WarningAcknowledge,
    WarningResolve,
    WarningResponse,
    WorkorderCreate,
    WorkorderAssign,
    WorkorderStart,
    WorkorderProgress,
    WorkorderComplete,
    WorkorderReview,
    WorkorderResponse,
    WorkorderRecordResponse,
)
from app.utils.common import generate_order_no
from app.core.config import settings

router = APIRouter(prefix="", tags=["预警与工单管理"])


@router.get("/warnings", response_model=Any)
async def list_warnings(
    status: Optional[str] = Query(None, description="预警状态"),
    level: Optional[str] = Query(None, description="预警级别"),
    type: Optional[str] = Query(None, description="预警类型"),
    warehouse_id: Optional[str] = Query(None, description="仓房ID"),
    start_time: Optional[datetime] = Query(None, description="开始时间"),
    end_time: Optional[datetime] = Query(None, description="结束时间"),
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Warning).options(
        joinedload(Warning.warehouse),
        joinedload(Warning.grain_pile),
    )

    if status:
        query = query.filter(Warning.status == status)
    if level:
        query = query.filter(Warning.level == level)
    if type:
        query = query.filter(Warning.type == type)
    if warehouse_id:
        query = query.filter(Warning.warehouse_id == warehouse_id)
    if start_time:
        query = query.filter(Warning.created_at >= start_time)
    if end_time:
        query = query.filter(Warning.created_at <= end_time)

    user_roles = [r.code for r in current_user.roles]
    if "keeper" in user_roles and "director" not in user_roles and "regulator" not in user_roles:
        query = query.join(Warehouse).filter(
            or_(
                Warehouse.manager_id == current_user.id,
                Warning.created_by == current_user.id,
            )
        )

    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(Warning.created_at.desc()).offset(skip).limit(page_size).all()

    return paginated_response(
        items=[WarningResponse.model_validate(w).model_dump() for w in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/warnings/{warning_id}", response_model=Any)
async def get_warning_detail(
    warning_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    warning = db.query(Warning).options(
        joinedload(Warning.warehouse),
        joinedload(Warning.grain_pile),
        joinedload(Warning.sensor),
        joinedload(Warning.workorder),
    ).filter(Warning.id == warning_id).first()

    if not warning:
        raise NotFoundException("预警不存在")

    return success_response(data=WarningResponse.model_validate(warning).model_dump())


@router.put("/warnings/{warning_id}/acknowledge", response_model=Any)
async def acknowledge_warning(
    warning_id: str,
    req: WarningAcknowledge,
    current_user: User = Depends(require_roles("keeper", "director")),
    db: Session = Depends(get_db),
):
    warning = db.query(Warning).filter(Warning.id == warning_id).first()
    if not warning:
        raise NotFoundException("预警不存在")

    if warning.status not in ["pending", "acknowledged"]:
        raise BadRequestException("当前预警状态不允许确认")

    warning.status = "acknowledged"
    warning.acknowledged_at = datetime.utcnow()
    warning.acknowledged_by = current_user.id

    db.commit()
    db.refresh(warning)

    from app.core.notification import notification_manager
    await notification_manager.notify_warning(
        warning_id=warning.id,
        title="预警已确认",
        content=f"预警 {warning.code} 已由 {current_user.real_name} 确认",
    )

    return success_response(data=WarningResponse.model_validate(warning).model_dump(), message="预警确认成功")


@router.put("/warnings/{warning_id}/resolve", response_model=Any)
async def resolve_warning(
    warning_id: str,
    req: WarningResolve,
    current_user: User = Depends(require_roles("keeper", "director")),
    db: Session = Depends(get_db),
):
    warning = db.query(Warning).filter(Warning.id == warning_id).first()
    if not warning:
        raise NotFoundException("预警不存在")

    if warning.status == "resolved":
        raise BadRequestException("预警已解决")

    warning.status = "resolved"
    warning.resolved_at = datetime.utcnow()
    warning.resolved_by = current_user.id
    warning.resolution_note = req.resolution_note

    workorder = None
    if req.generate_workorder and not warning.has_workorder:
        from app.services.workorder_service import WorkorderService
        workorder_service = WorkorderService(db)
        workorder = workorder_service.create_workorder_from_warning(warning, current_user.id)
        warning.has_workorder = True
        warning.workorder_id = workorder.id

    db.commit()
    db.refresh(warning)

    from app.core.notification import notification_manager
    await notification_manager.notify_warning(
        warning_id=warning.id,
        title="预警已解决",
        content=f"预警 {warning.code} 已由 {current_user.real_name} 解决: {req.resolution_note}",
    )

    result = WarningResponse.model_validate(warning).model_dump()
    if workorder:
        result["generated_workorder"] = WorkorderResponse.model_validate(workorder).model_dump()

    return success_response(data=result, message="预警解决成功")


@router.post("/warnings/{warning_id}/workorder", response_model=Any)
async def warning_to_workorder(
    warning_id: str,
    current_user: User = Depends(require_roles("keeper", "director")),
    db: Session = Depends(get_db),
):
    warning = db.query(Warning).filter(Warning.id == warning_id).first()
    if not warning:
        raise NotFoundException("预警不存在")

    if warning.has_workorder:
        raise ConflictException("该预警已关联工单")

    from app.services.workorder_service import WorkorderService
    workorder_service = WorkorderService(db)
    workorder = workorder_service.create_workorder_from_warning(warning, current_user.id)

    warning.has_workorder = True
    warning.workorder_id = workorder.id
    warning.status = "acknowledged"
    warning.acknowledged_at = datetime.utcnow()
    warning.acknowledged_by = current_user.id

    db.commit()
    db.refresh(workorder)

    from app.core.notification import notification_manager
    await notification_manager.notify_workorder(
        workorder_id=workorder.id,
        title="新工单创建",
        content=f"由预警 {warning.code} 生成工单: {workorder.title}",
        keeper_id=workorder.assigned_keeper_id,
    )

    return success_response(data=WorkorderResponse.model_validate(workorder).model_dump(), message="预警转工单成功")


@router.get("/workorders", response_model=Any)
async def list_workorders(
    status: Optional[str] = Query(None, description="工单状态"),
    priority: Optional[str] = Query(None, description="优先级"),
    type: Optional[str] = Query(None, description="工单类型"),
    assigned_keeper_id: Optional[str] = Query(None, description="保管员ID"),
    warehouse_id: Optional[str] = Query(None, description="仓房ID"),
    is_stubborn: Optional[bool] = Query(None, description="是否顽固隐患"),
    start_time: Optional[datetime] = Query(None, description="开始时间"),
    end_time: Optional[datetime] = Query(None, description="结束时间"),
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Workorder).options(
        joinedload(Workorder.warehouse),
        joinedload(Workorder.grain_pile),
        joinedload(Workorder.assigned_keeper),
    )

    if status:
        query = query.filter(Workorder.status == status)
    if priority:
        query = query.filter(Workorder.priority == priority)
    if type:
        query = query.filter(Workorder.type == type)
    if assigned_keeper_id:
        query = query.filter(Workorder.assigned_keeper_id == assigned_keeper_id)
    if warehouse_id:
        query = query.filter(Workorder.warehouse_id == warehouse_id)
    if is_stubborn is not None:
        query = query.filter(Workorder.is_stubborn == is_stubborn)
    if start_time:
        query = query.filter(Workorder.created_at >= start_time)
    if end_time:
        query = query.filter(Workorder.created_at <= end_time)

    user_roles = [r.code for r in current_user.roles]
    if "keeper" in user_roles and "director" not in user_roles and "regulator" not in user_roles:
        query = query.filter(
            or_(
                Workorder.assigned_keeper_id == current_user.id,
                Workorder.created_by == current_user.id,
            )
        )

    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(Workorder.created_at.desc()).offset(skip).limit(page_size).all()

    return paginated_response(
        items=[WorkorderResponse.model_validate(w).model_dump() for w in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/workorders", response_model=Any)
async def create_workorder(
    req: WorkorderCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user_roles = [r.code for r in current_user.roles]
    if not any(r in user_roles for r in ["keeper", "director", "quality_inspector"]):
        raise ForbiddenException("权限不足")

    from app.services.workorder_service import WorkorderService
    workorder_service = WorkorderService(db)

    data = req.model_dump()
    data["created_by"] = current_user.id

    if not data.get("assigned_keeper_id"):
        warehouse = db.query(Warehouse).filter(Warehouse.id == data["warehouse_id"]).first()
        if not warehouse:
            raise NotFoundException("仓房不存在")
        nearest_keeper = workorder_service.find_nearest_keeper(
            warehouse_id=data["warehouse_id"],
            latitude=data.get("latitude") or warehouse.latitude,
            longitude=data.get("longitude") or warehouse.longitude,
        )
        if nearest_keeper:
            data["assigned_keeper_id"] = nearest_keeper.id

    workorder = workorder_service.create_workorder(data)

    from app.core.notification import notification_manager
    await notification_manager.notify_workorder(
        workorder_id=workorder.id,
        title="新工单创建",
        content=f"工单: {workorder.title}",
        keeper_id=workorder.assigned_keeper_id,
    )

    return success_response(data=WorkorderResponse.model_validate(workorder).model_dump(), message="工单创建成功")


@router.get("/workorders/{workorder_id}", response_model=Any)
async def get_workorder_detail(
    workorder_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    workorder = db.query(Workorder).options(
        joinedload(Workorder.warehouse),
        joinedload(Workorder.grain_pile),
        joinedload(Workorder.assigned_keeper),
        joinedload(Workorder.records),
        joinedload(Workorder.warnings),
    ).filter(Workorder.id == workorder_id).first()

    if not workorder:
        raise NotFoundException("工单不存在")

    data = WorkorderResponse.model_validate(workorder).model_dump()
    data["records"] = [WorkorderRecordResponse.model_validate(r).model_dump() for r in workorder.records]

    return success_response(data=data)


@router.put("/workorders/{workorder_id}/assign", response_model=Any)
async def assign_workorder(
    workorder_id: str,
    req: WorkorderAssign,
    current_user: User = Depends(require_roles("director")),
    db: Session = Depends(get_db),
):
    workorder = db.query(Workorder).filter(Workorder.id == workorder_id).first()
    if not workorder:
        raise NotFoundException("工单不存在")

    if workorder.status in ["completed", "cancelled"]:
        raise BadRequestException("当前工单状态不允许派单")

    keeper = db.query(User).join(User.roles).filter(
        User.id == req.assigned_keeper_id,
        User.is_active == True,
        Role.code == "keeper",
    ).first()
    if not keeper:
        raise NotFoundException("指定的保管员不存在或无效")

    old_keeper_id = workorder.assigned_keeper_id
    workorder.assigned_keeper_id = req.assigned_keeper_id

    record = WorkorderRecord(
        workorder_id=workorder.id,
        action="assign",
        record_type="status",
        handled_by=current_user.id,
        before_status=workorder.status,
        after_status=workorder.status,
        description=f"派单给 {keeper.real_name}" + (f"，备注: {req.note}" if req.note else ""),
    )
    db.add(record)
    db.commit()
    db.refresh(workorder)

    from app.core.notification import notification_manager
    await notification_manager.notify_workorder(
        workorder_id=workorder.id,
        title="工单已派单",
        content=f"工单 {workorder.code} 已派单给 {keeper.real_name}",
        keeper_id=keeper.id,
    )

    return success_response(data=WorkorderResponse.model_validate(workorder).model_dump(), message="派单成功")


@router.put("/workorders/{workorder_id}/start", response_model=Any)
async def start_workorder(
    workorder_id: str,
    req: WorkorderStart,
    current_user: User = Depends(require_roles("keeper")),
    db: Session = Depends(get_db),
):
    workorder = db.query(Workorder).filter(Workorder.id == workorder_id).first()
    if not workorder:
        raise NotFoundException("工单不存在")

    if workorder.assigned_keeper_id != current_user.id:
        raise ForbiddenException("只能由指派的保管员开始处理")

    if workorder.status not in ["pending", "assigned"]:
        raise BadRequestException("当前工单状态不允许开始处理")

    old_status = workorder.status
    now = datetime.utcnow()
    workorder.status = "in_progress"
    if not workorder.first_response_at:
        workorder.first_response_at = now
    workorder.started_at = now

    record = WorkorderRecord(
        workorder_id=workorder.id,
        action="start",
        record_type="status",
        handled_by=current_user.id,
        before_status=old_status,
        after_status="in_progress",
        description=req.description or "开始处理工单",
    )
    db.add(record)
    db.commit()
    db.refresh(workorder)

    from app.core.notification import notification_manager
    await notification_manager.notify_workorder(
        workorder_id=workorder.id,
        title="工单已开始处理",
        content=f"工单 {workorder.code} 已由 {current_user.real_name} 开始处理",
    )

    return success_response(data=WorkorderResponse.model_validate(workorder).model_dump(), message="开始处理成功")


@router.put("/workorders/{workorder_id}/progress", response_model=Any)
async def update_workorder_progress(
    workorder_id: str,
    req: WorkorderProgress,
    current_user: User = Depends(require_roles("keeper")),
    db: Session = Depends(get_db),
):
    workorder = db.query(Workorder).filter(Workorder.id == workorder_id).first()
    if not workorder:
        raise NotFoundException("工单不存在")

    if workorder.assigned_keeper_id != current_user.id:
        raise ForbiddenException("只能由指派的保管员更新进度")

    if workorder.status != "in_progress":
        raise BadRequestException("当前工单状态不允许更新进度")

    record = WorkorderRecord(
        workorder_id=workorder.id,
        action="progress",
        record_type="progress",
        handled_by=current_user.id,
        before_status=workorder.status,
        after_status=workorder.status,
        description=req.description,
        temperature=req.temperature,
        humidity=req.humidity,
        moisture_content=req.moisture_content,
        pest_count=req.pest_count,
        attachments=req.attachments,
    )
    db.add(record)
    db.commit()

    return success_response(message="进度更新成功")


@router.put("/workorders/{workorder_id}/complete", response_model=Any)
async def complete_workorder(
    workorder_id: str,
    req: WorkorderComplete,
    current_user: User = Depends(require_roles("keeper")),
    db: Session = Depends(get_db),
):
    workorder = db.query(Workorder).filter(Workorder.id == workorder_id).first()
    if not workorder:
        raise NotFoundException("工单不存在")

    if workorder.assigned_keeper_id != current_user.id:
        raise ForbiddenException("只能由指派的保管员完成工单")

    if workorder.status != "in_progress":
        raise BadRequestException("当前工单状态不允许完成")

    from app.services.workorder_service import WorkorderService
    workorder_service = WorkorderService(db)

    complete_data = {
        "description": req.description,
        "result": req.result,
        "temperature": req.temperature,
        "humidity": req.humidity,
        "moisture_content": req.moisture_content,
        "pest_count": req.pest_count,
        "attachments": req.attachments,
    }
    workorder = workorder_service.complete_workorder(
        workorder_id=workorder.id,
        keeper_id=current_user.id,
        data=complete_data,
    )

    from app.core.notification import notification_manager
    await notification_manager.notify_workorder(
        workorder_id=workorder.id,
        title="工单已完成",
        content=f"工单 {workorder.code} 已由 {current_user.real_name} 完成，请审核",
    )

    return success_response(data=WorkorderResponse.model_validate(workorder).model_dump(), message="工单完成成功")


@router.put("/workorders/{workorder_id}/review", response_model=Any)
async def review_workorder(
    workorder_id: str,
    req: WorkorderReview,
    current_user: User = Depends(require_roles("director", "quality_inspector")),
    db: Session = Depends(get_db),
):
    workorder = db.query(Workorder).filter(Workorder.id == workorder_id).first()
    if not workorder:
        raise NotFoundException("工单不存在")

    if workorder.status != "pending_review":
        raise BadRequestException("当前工单状态不允许审核")

    old_status = workorder.status
    now = datetime.utcnow()
    workorder.review_at = now
    workorder.review_by = current_user.id
    workorder.review_result = req.review_result
    workorder.review_note = req.review_note

    if req.review_result == "pass":
        workorder.status = "completed"
    elif req.review_result == "fail":
        workorder.status = "failed"
    elif req.review_result == "rework":
        workorder.status = "in_progress"
    else:
        raise BadRequestException("无效的审核结果")

    record = WorkorderRecord(
        workorder_id=workorder.id,
        action="review",
        record_type="status",
        handled_by=current_user.id,
        before_status=old_status,
        after_status=workorder.status,
        description=f"审核结果: {req.review_result}, 意见: {req.review_note}",
    )
    db.add(record)
    db.commit()
    db.refresh(workorder)

    from app.core.notification import notification_manager
    result_text = {"pass": "通过", "fail": "不通过", "rework": "返工"}.get(req.review_result, req.review_result)
    await notification_manager.notify_workorder(
        workorder_id=workorder.id,
        title="工单审核完成",
        content=f"工单 {workorder.code} 审核{result_text}: {req.review_note}",
        keeper_id=workorder.assigned_keeper_id,
    )

    return success_response(data=WorkorderResponse.model_validate(workorder).model_dump(), message="审核完成")


@router.get("/workorders/{workorder_id}/records", response_model=Any)
async def get_workorder_records(
    workorder_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    workorder = db.query(Workorder).filter(Workorder.id == workorder_id).first()
    if not workorder:
        raise NotFoundException("工单不存在")

    records = db.query(WorkorderRecord).options(
        joinedload(WorkorderRecord.handler),
    ).filter(WorkorderRecord.workorder_id == workorder_id).order_by(WorkorderRecord.created_at.asc()).all()

    return success_response(data=[WorkorderRecordResponse.model_validate(r).model_dump() for r in records])


@router.put("/workorders/{workorder_id}/mark-stubborn", response_model=Any)
async def mark_stubborn_issue(
    workorder_id: str,
    current_user: User = Depends(require_roles("director")),
    db: Session = Depends(get_db),
):
    workorder = db.query(Workorder).filter(Workorder.id == workorder_id).first()
    if not workorder:
        raise NotFoundException("工单不存在")

    if workorder.is_stubborn:
        raise BadRequestException("该工单已标记为顽固隐患")

    workorder.is_stubborn = True
    workorder.stubborn_notified = True

    record = WorkorderRecord(
        workorder_id=workorder.id,
        action="mark_stubborn",
        record_type="status",
        handled_by=current_user.id,
        before_status=workorder.status,
        after_status=workorder.status,
        description="标记为顽固隐患",
    )
    db.add(record)
    db.commit()
    db.refresh(workorder)

    from app.core.notification import notification_manager
    directors = db.query(User).join(User.roles).filter(
        User.is_active == True,
        Role.code == "director",
    ).all()
    director_ids = [str(d.id) for d in directors]

    await notification_manager.create_notification(
        user_ids=director_ids,
        title="顽固隐患告警",
        content=f"工单 {workorder.code} ({workorder.title}) 已被标记为顽固隐患，请重点关注",
        notification_type="urgent",
        related_id=workorder.id,
        related_type="workorder",
        priority="urgent",
    )

    return success_response(data=WorkorderResponse.model_validate(workorder).model_dump(), message="顽固隐患标记成功")
