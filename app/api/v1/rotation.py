from typing import Any, List, Optional
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_

from app.core.database import get_db
from app.core.security import get_current_user
from app.core.exceptions import (
    NotFoundException,
    BadRequestException,
    ForbiddenException,
)
from app.utils.response import success_response, paginated_response
from app.core.dependencies import get_pagination_params
from app.models.user import User, Role
from app.models.rotation import (
    RotationPlan,
    RotationPlanPile,
    RotationApproval,
    PurchaseSaleTask,
)
from app.models.base_data import GrainPile, GrainType
from app.schemas.rotation import (
    RotationPlanCreate,
    RotationPlanUpdate,
    RotationPlanSubmit,
    RotationApprovalAction,
    RotationPlanResponse,
    RotationPlanPileResponse,
    RotationApprovalResponse,
    RotationSuggestionResponse,
    RotationSuggestionItem,
    PurchaseSaleTaskCreate,
    PurchaseSaleTaskUpdate,
    PurchaseSaleTaskResponse,
)
from app.services.rotation_service import RotationService, APPROVAL_LEVEL_ROLE_MAP, APPROVAL_LEVEL_NAME_MAP
from app.utils.common import generate_order_no
from app.core.notification import notification_manager

router = APIRouter(prefix="/rotation", tags=["轮换计划管理"])


@router.get("/suggestions", response_model=Any)
async def get_rotation_suggestions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    service = RotationService(db)
    suggestions = service.generate_rotation_suggestions()

    result = []
    for item in suggestions:
        suggestion_items = []
        for s in item["suggestions"]:
            suggestion_items.append(RotationSuggestionItem(**s))
        resp = RotationSuggestionResponse(
            grain_type_id=item["grain_type_id"],
            grain_type_name=item["grain_type_name"],
            total_piles=item["total_piles"],
            total_weight=item["total_weight"],
            need_rotation_piles=item["need_rotation_piles"],
            need_rotation_weight=item["need_rotation_weight"],
            suggestions=suggestion_items,
        )
        result.append(resp.model_dump())

    return success_response(data=result)


@router.get("/rotations", response_model=Any)
async def list_rotation_plans(
    status: Optional[str] = Query(None, description="状态筛选"),
    plan_year: Optional[int] = Query(None, description="年度筛选"),
    grain_type_id: Optional[str] = Query(None, description="粮食品种筛选"),
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(RotationPlan)

    if status:
        query = query.filter(RotationPlan.status == status)
    if plan_year:
        query = query.filter(RotationPlan.plan_year == plan_year)
    if grain_type_id:
        query = query.filter(RotationPlan.grain_type_id == grain_type_id)
    if keyword:
        query = query.filter(
            or_(
                RotationPlan.code.like(f"%{keyword}%"),
                RotationPlan.name.like(f"%{keyword}%"),
            )
        )

    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    plans = query.order_by(RotationPlan.created_at.desc()).offset(skip).limit(page_size).all()

    items = []
    for plan in plans:
        resp = RotationPlanResponse.model_validate(plan)
        resp.total_approval_levels = plan.total_approval_levels
        resp.is_approval_timeout = plan.is_approval_timeout
        items.append(resp.model_dump())

    return paginated_response(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/rotations/{id}", response_model=Any)
async def get_rotation_plan(
    id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = db.query(RotationPlan).filter(RotationPlan.id == id).first()
    if not plan:
        raise NotFoundException("轮换计划不存在")

    resp = RotationPlanResponse.model_validate(plan)
    resp.total_approval_levels = plan.total_approval_levels
    resp.is_approval_timeout = plan.is_approval_timeout

    approval_list = []
    for approval in plan.approvals:
        a_resp = RotationApprovalResponse.model_validate(approval)
        a_resp.level_name = approval.level_name
        a_resp.is_timeout = approval.is_timeout
        approval_list.append(a_resp.model_dump())
    resp_dict = resp.model_dump()
    resp_dict["approvals"] = approval_list

    return success_response(data=resp_dict)


@router.post("/rotations", response_model=Any)
async def create_rotation_plan(
    req: RotationPlanCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    grain_type = db.query(GrainType).filter(GrainType.id == req.grain_type_id).first()
    if not grain_type:
        raise NotFoundException("粮食品种不存在")

    code = generate_order_no("RP")
    plan = RotationPlan(
        code=code,
        type=req.type,
        name=req.name,
        plan_year=req.plan_year,
        plan_quarter=req.plan_quarter,
        grain_type_id=req.grain_type_id,
        grain_type_name=req.grain_type_name or grain_type.name,
        total_out_amount=req.total_out_amount,
        total_in_amount=req.total_in_amount,
        estimated_start_date=req.estimated_start_date,
        estimated_end_date=req.estimated_end_date,
        market_price_estimation=req.market_price_estimation,
        estimated_profit=req.estimated_profit,
        storage_age_reason=req.storage_age_reason,
        quality_reason=req.quality_reason,
        market_reason=req.market_reason,
        reason_summary=req.reason_summary,
        status="draft",
        current_approval_level=0,
        approval_urgency=req.approval_urgency,
        created_by=current_user.id,
    )
    db.add(plan)
    db.flush()

    total_pile_out = 0
    for pile_req in req.grain_piles:
        pile = db.query(GrainPile).filter(GrainPile.id == pile_req.grain_pile_id).first()
        if not pile:
            db.rollback()
            raise NotFoundException(f"粮堆ID {pile_req.grain_pile_id} 不存在")
        if pile.weight < pile_req.planned_out_weight:
            db.rollback()
            raise BadRequestException(f"粮堆 {pile.code} 库存不足")

        plan_pile = RotationPlanPile(
            rotation_plan_id=plan.id,
            grain_pile_id=pile.id,
            grain_pile_code=pile.code,
            warehouse_id=pile.warehouse_id,
            warehouse_name=pile.warehouse.name if pile.warehouse else "",
            grain_type_id=pile.grain_type_id,
            grain_type_name=pile.grain_type.name if pile.grain_type else "",
            grade=pile.grade,
            production_year=pile.production_year,
            current_weight=pile.weight,
            planned_out_weight=pile_req.planned_out_weight,
            storage_days=pile.storage_days,
            quality_score=pile.quality_score,
        )
        db.add(plan_pile)
        total_pile_out += pile_req.planned_out_weight

    service = RotationService(db)
    service.create_approval_chain(plan.id)

    db.commit()
    db.refresh(plan)

    resp = RotationPlanResponse.model_validate(plan)
    resp.total_approval_levels = plan.total_approval_levels
    return success_response(
        data=resp.model_dump(),
        message="轮换计划创建成功",
    )


@router.put("/rotations/{id}", response_model=Any)
async def update_rotation_plan(
    id: str,
    req: RotationPlanUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = db.query(RotationPlan).filter(RotationPlan.id == id).first()
    if not plan:
        raise NotFoundException("轮换计划不存在")

    if plan.status not in ["draft", "rejected"]:
        raise BadRequestException("当前状态不可修改")

    if plan.created_by and plan.created_by != current_user.id:
        user_roles = [r.code for r in current_user.roles]
        if "superadmin" not in user_roles and "director" not in user_roles:
            raise ForbiddenException("无权限修改该计划")

    update_data = req.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(plan, key, value)

    db.commit()
    db.refresh(plan)

    resp = RotationPlanResponse.model_validate(plan)
    resp.total_approval_levels = plan.total_approval_levels
    return success_response(
        data=resp.model_dump(),
        message="更新成功",
    )


@router.put("/rotations/{id}/submit", response_model=Any)
async def submit_rotation_plan(
    id: str,
    req: RotationPlanSubmit,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = db.query(RotationPlan).filter(RotationPlan.id == id).first()
    if not plan:
        raise NotFoundException("轮换计划不存在")

    if plan.created_by and plan.created_by != current_user.id:
        user_roles = [r.code for r in current_user.roles]
        if "superadmin" not in user_roles and "director" not in user_roles:
            raise ForbiddenException("无权限提交该计划")

    service = RotationService(db)
    result = service.submit_for_approval(id, current_user.id)

    if not result["success"]:
        raise BadRequestException(result["message"])

    updated_plan = result["rotation_plan"]
    resp = RotationPlanResponse.model_validate(updated_plan)
    resp.total_approval_levels = updated_plan.total_approval_levels
    resp.is_approval_timeout = updated_plan.is_approval_timeout

    return success_response(
        data=resp.model_dump(),
        message="提交审批成功",
    )


@router.put("/rotations/{id}/approve", response_model=Any)
async def process_rotation_approval(
    id: str,
    req: RotationApprovalAction,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = db.query(RotationPlan).filter(RotationPlan.id == id).first()
    if not plan:
        raise NotFoundException("轮换计划不存在")

    pending_approval = None
    for approval in plan.approvals:
        if approval.status == "pending":
            pending_approval = approval
            break

    if not pending_approval:
        raise BadRequestException("当前没有待审批的环节")

    if req.action not in ["approve", "reject"]:
        raise BadRequestException("无效的操作类型，必须是 approve 或 reject")

    if req.action == "reject" and not req.rejection_reason:
        raise BadRequestException("驳回必须填写驳回原因")

    service = RotationService(db)
    result = service.process_approval(
        approval_id=pending_approval.id,
        approver_id=current_user.id,
        action=req.action,
        note=req.approval_note,
        reason=req.rejection_reason,
    )

    if not result["success"]:
        raise BadRequestException(result["message"])

    updated_plan = result["rotation_plan"]
    resp = RotationPlanResponse.model_validate(updated_plan)
    resp.total_approval_levels = updated_plan.total_approval_levels
    resp.is_approval_timeout = updated_plan.is_approval_timeout

    return success_response(
        data=resp.model_dump(),
        message=f"审批操作成功：{req.action}",
    )


@router.post("/rotations/{id}/remind", response_model=Any)
async def remind_rotation_approval(
    id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = db.query(RotationPlan).filter(RotationPlan.id == id).first()
    if not plan:
        raise NotFoundException("轮换计划不存在")

    if plan.status not in ["awaiting_approval", "approving"]:
        raise BadRequestException("当前状态无需催办")

    pending_approval = None
    for approval in plan.approvals:
        if approval.status == "pending":
            pending_approval = approval
            break

    if not pending_approval:
        raise BadRequestException("没有待审批的环节")

    approver_id = pending_approval.approver_id
    if not approver_id:
        role_code = APPROVAL_LEVEL_ROLE_MAP.get(pending_approval.level)
        if role_code:
            users = db.query(User).join(User.roles).filter(
                User.is_active == True,
                Role.code == role_code,
            ).all()
            approver_ids = [u.id for u in users]
        else:
            approver_ids = []
    else:
        approver_ids = [approver_id]

    pending_approval.reminded_count = (pending_approval.reminded_count or 0) + 1
    pending_approval.last_reminded_at = datetime.utcnow()
    db.commit()

    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            level_name = APPROVAL_LEVEL_NAME_MAP.get(pending_approval.level, f"Level{pending_approval.level}")
            asyncio.ensure_future(notification_manager.create_notification(
                user_ids=approver_ids,
                title=f"【催办】轮换计划{level_name}",
                content=f"计划 {plan.code}：{plan.name} 等待您审批，请尽快处理",
                notification_type="rotation",
                related_id=plan.id,
                related_type="rotation_plan",
                priority="urgent",
            ))
    except Exception:
        pass

    return success_response(message="催办通知已发送")


@router.get("/approvals/pending", response_model=Any)
async def get_pending_approvals(
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    service = RotationService(db)
    all_pending = service.get_pending_approvals(current_user.id)

    total = len(all_pending)
    skip, _ = get_pagination_params(page, page_size)
    paged = all_pending[skip:skip + page_size]

    items = []
    for approval in paged:
        a_resp = RotationApprovalResponse.model_validate(approval)
        a_resp.level_name = approval.level_name
        a_resp.is_timeout = approval.is_timeout
        items.append(a_resp.model_dump())

    return paginated_response(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/tasks", response_model=Any)
async def list_purchase_sale_tasks(
    type: Optional[str] = Query(None, description="任务类型 purchase/sale"),
    status: Optional[str] = Query(None, description="状态筛选"),
    rotation_plan_id: Optional[str] = Query(None, description="轮换计划ID"),
    grain_type_id: Optional[str] = Query(None, description="粮食品种筛选"),
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(PurchaseSaleTask)

    if type:
        query = query.filter(PurchaseSaleTask.type == type)
    if status:
        query = query.filter(PurchaseSaleTask.status == status)
    if rotation_plan_id:
        query = query.filter(PurchaseSaleTask.rotation_plan_id == rotation_plan_id)
    if grain_type_id:
        query = query.filter(PurchaseSaleTask.grain_type_id == grain_type_id)
    if keyword:
        query = query.filter(
            or_(
                PurchaseSaleTask.code.like(f"%{keyword}%"),
                PurchaseSaleTask.name.like(f"%{keyword}%"),
                PurchaseSaleTask.counterparty.like(f"%{keyword}%"),
            )
        )

    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    tasks = query.order_by(PurchaseSaleTask.created_at.desc()).offset(skip).limit(page_size).all()

    items = []
    for task in tasks:
        t_resp = PurchaseSaleTaskResponse.model_validate(task)
        t_resp.progress_percent = task.progress_percent
        t_resp.is_overdue = task.is_overdue
        items.append(t_resp.model_dump())

    return paginated_response(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/tasks/{id}", response_model=Any)
async def get_purchase_sale_task(
    id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = db.query(PurchaseSaleTask).filter(PurchaseSaleTask.id == id).first()
    if not task:
        raise NotFoundException("购销任务不存在")

    t_resp = PurchaseSaleTaskResponse.model_validate(task)
    t_resp.progress_percent = task.progress_percent
    t_resp.is_overdue = task.is_overdue
    return success_response(data=t_resp.model_dump())


@router.post("/tasks", response_model=Any)
async def create_purchase_sale_task(
    req: PurchaseSaleTaskCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = db.query(RotationPlan).filter(RotationPlan.id == req.rotation_plan_id).first()
    if not plan:
        raise NotFoundException("轮换计划不存在")

    if req.type not in ["purchase", "sale"]:
        raise BadRequestException("任务类型必须是 purchase 或 sale")

    task = PurchaseSaleTask(
        code=generate_order_no("PST"),
        rotation_plan_id=req.rotation_plan_id,
        type=req.type,
        name=req.name,
        grain_type_id=req.grain_type_id,
        grain_type_name=req.grain_type_name,
        grade=req.grade,
        quantity=req.quantity,
        completed_quantity=0,
        unit_price=req.unit_price,
        total_amount=req.total_amount or (req.unit_price or 0) * req.quantity,
        price_tolerance=req.price_tolerance,
        start_date=req.start_date,
        deadline=req.deadline,
        counterparty=req.counterparty,
        contract_no=req.contract_no,
        status="pending",
        responsible_person=req.responsible_person,
        contact_phone=req.contact_phone,
        remark=req.remark,
        created_by=current_user.id,
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    t_resp = PurchaseSaleTaskResponse.model_validate(task)
    t_resp.progress_percent = task.progress_percent
    t_resp.is_overdue = task.is_overdue
    return success_response(
        data=t_resp.model_dump(),
        message="购销任务创建成功",
    )


@router.put("/tasks/{id}", response_model=Any)
async def update_purchase_sale_task(
    id: str,
    req: PurchaseSaleTaskUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = db.query(PurchaseSaleTask).filter(PurchaseSaleTask.id == id).first()
    if not task:
        raise NotFoundException("购销任务不存在")

    update_data = req.model_dump(exclude_unset=True)

    if "completed_quantity" in update_data:
        if update_data["completed_quantity"] < 0:
            raise BadRequestException("完成数量不能为负数")
        if update_data["completed_quantity"] > task.quantity:
            raise BadRequestException("完成数量不能超过任务总量")

    for key, value in update_data.items():
        setattr(task, key, value)

    if "completed_quantity" in update_data and "status" not in update_data:
        if task.completed_quantity >= task.quantity:
            task.status = "completed"
        elif task.completed_quantity > 0:
            task.status = "in_progress"

    if "unit_price" in update_data and "total_amount" not in update_data:
        task.total_amount = (task.unit_price or 0) * (task.completed_quantity or task.quantity)

    db.commit()
    db.refresh(task)

    t_resp = PurchaseSaleTaskResponse.model_validate(task)
    t_resp.progress_percent = task.progress_percent
    t_resp.is_overdue = task.is_overdue
    return success_response(
        data=t_resp.model_dump(),
        message="更新成功",
    )
