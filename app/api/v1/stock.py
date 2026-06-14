from typing import Any, List, Optional
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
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
from app.models.stock import (
    StockIn,
    StockInItem,
    StockOut,
    StockOutItem,
    LossReview,
    ReplenishmentRequest,
)
from app.models.base_data import (
    Warehouse,
    GrainPile,
    GrainType,
    GrainRecord,
    SafetyStock,
)
from app.schemas.stock import (
    StockInCreate,
    StockInUpdateStatus,
    StockInResponse,
    StockInAllocationResponse,
    WarehouseAllocationSuggestion,
    StockOutCreate,
    StockOutFIFOSuggestionRequest,
    StockOutFIFOSuggestionResponse,
    StockOutFIFOSuggestionItem,
    StockOutResponse,
    LossReviewCreate,
    LossReviewReview,
    LossReviewApprove,
    LossReviewResponse,
    ReplenishmentCreate,
    ReplenishmentReview,
    ReplenishmentApprove,
    ReplenishmentResponse,
)
from app.core.config import settings
from app.utils.common import generate_order_no, calculate_loss_rate
from app.core.notification import notification_manager

router = APIRouter(prefix="/stock", tags=["出入库管理"])


class StockService:
    def __init__(self, db: Session):
        self.db = db

    def suggest_warehouse_allocation(
        self,
        grain_type_id: str,
        grain_type_name: str,
        net_weight: float,
        preferred_warehouse_id: Optional[str] = None,
    ) -> WarehouseAllocationSuggestion:
        if preferred_warehouse_id:
            wh = self.db.query(Warehouse).filter(Warehouse.id == preferred_warehouse_id).first()
            if wh and wh.available_capacity >= net_weight:
                return WarehouseAllocationSuggestion(
                    grain_type_id=grain_type_id,
                    grain_type_name=grain_type_name,
                    net_weight=net_weight,
                    suggested_warehouse_id=wh.id,
                    suggested_warehouse_name=wh.name,
                    suggested_warehouse_code=wh.code,
                    available_capacity=round(wh.available_capacity, 2),
                    allocation_score=1.0,
                    reason="指定仓房容量充足",
                )

        warehouses = self.db.query(Warehouse).filter(
            Warehouse.status == "normal",
            Warehouse.available_capacity > 0,
        ).all()

        best_wh = None
        best_score = -1
        best_reason = ""

        for wh in warehouses:
            if wh.available_capacity < net_weight:
                continue

            score = 0
            reasons = []

            existing_piles = [p for p in wh.grain_piles if p.grain_type_id == grain_type_id and p.status == "stored"]
            if existing_piles:
                score += 0.4
                reasons.append("同品种粮堆可合并")

            usage_rate = wh.usage_rate or 0
            if 30 <= usage_rate <= 70:
                score += 0.3
                reasons.append("仓房利用率适中")
            elif usage_rate < 30:
                score += 0.15
                reasons.append("仓房利用率较低")

            has_temp_control = getattr(wh, "has_temperature_control", False)
            if has_temp_control:
                score += 0.2
                reasons.append("具备控温设施")

            has_fumigation = getattr(wh, "has_fumigation", True)
            if has_fumigation:
                score += 0.1
                reasons.append("具备熏蒸能力")

            if score > best_score:
                best_score = score
                best_wh = wh
                best_reason = "、".join(reasons) if reasons else "容量充足"

        if best_wh is None:
            for wh in warehouses:
                if wh.available_capacity >= net_weight:
                    best_wh = wh
                    best_score = 0.1
                    best_reason = "唯一可用仓房"
                    break

        if best_wh is None:
            return WarehouseAllocationSuggestion(
                grain_type_id=grain_type_id,
                grain_type_name=grain_type_name,
                net_weight=net_weight,
                suggested_warehouse_id="",
                suggested_warehouse_name="",
                suggested_warehouse_code="",
                available_capacity=0,
                allocation_score=0,
                reason="无可用仓房，容量不足",
            )

        return WarehouseAllocationSuggestion(
            grain_type_id=grain_type_id,
            grain_type_name=grain_type_name,
            net_weight=net_weight,
            suggested_warehouse_id=best_wh.id,
            suggested_warehouse_name=best_wh.name,
            suggested_warehouse_code=best_wh.code,
            available_capacity=round(best_wh.available_capacity, 2),
            allocation_score=round(best_score, 4),
            reason=best_reason,
        )

    def create_grain_pile_and_record(
        self,
        warehouse_id: str,
        grain_type_id: str,
        net_weight: float,
        item_data: dict,
        operator_id: str,
    ) -> GrainPile:
        warehouse = self.db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
        grain_type = self.db.query(GrainType).filter(GrainType.id == grain_type_id).first()

        pile = GrainPile(
            code=generate_order_no("GP"),
            warehouse_id=warehouse_id,
            grain_type_id=grain_type_id,
            grade=item_data.get("grade"),
            production_year=item_data.get("production_year"),
            origin=item_data.get("origin"),
            moisture_content=item_data.get("moisture_content", 0),
            impurity_content=item_data.get("impurity_content", 0),
            weight=net_weight,
            initial_weight=net_weight,
            position=item_data.get("position"),
            status="stored",
            intake_date=datetime.utcnow(),
            quality_score=item_data.get("quality_score"),
        )
        self.db.add(pile)
        self.db.flush()

        warehouse.used_capacity = (warehouse.used_capacity or 0) + net_weight

        record = GrainRecord(
            grain_pile_id=pile.id,
            record_type="intake",
            record_date=datetime.utcnow(),
            moisture_content=pile.moisture_content,
            impurity_content=pile.impurity_content,
            quality_score=pile.quality_score,
            operator_id=operator_id,
            remark="入库初始记录",
        )
        self.db.add(record)

        return pile

    def update_warehouse_capacity_out(self, warehouse_id: str, weight: float):
        warehouse = self.db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
        if warehouse:
            warehouse.used_capacity = max(0, (warehouse.used_capacity or 0) - weight)


@router.post("/stock-ins/pre-allocation", response_model=Any)
async def pre_allocation_stock_in(
    req: StockInCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stock_service = StockService(db)
    suggestions = []
    total_available = 0
    can_allocate = True

    for item in req.items:
        grain_type = db.query(GrainType).filter(GrainType.id == item.grain_type_id).first()
        if not grain_type:
            raise NotFoundException(f"粮食品种ID {item.grain_type_id} 不存在")

        gt_name = item.grain_type_name or grain_type.name
        suggestion = stock_service.suggest_warehouse_allocation(
            grain_type_id=item.grain_type_id,
            grain_type_name=gt_name,
            net_weight=item.net_weight,
            preferred_warehouse_id=item.warehouse_id,
        )
        suggestions.append(suggestion)
        total_available += suggestion.available_capacity

        if not suggestion.suggested_warehouse_id:
            can_allocate = False

    response = StockInAllocationResponse(
        suggestions=suggestions,
        can_allocate=can_allocate,
        total_available_capacity=round(total_available, 2),
    )
    return success_response(data=response.model_dump())


@router.get("/stock-ins", response_model=Any)
async def list_stock_ins(
    status: Optional[str] = Query(None, description="状态筛选"),
    type: Optional[str] = Query(None, description="类型筛选"),
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    start_date: Optional[str] = Query(None, description="开始日期"),
    end_date: Optional[str] = Query(None, description="结束日期"),
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(StockIn)

    if status:
        query = query.filter(StockIn.status == status)
    if type:
        query = query.filter(StockIn.type == type)
    if keyword:
        query = query.filter(
            or_(
                StockIn.code.like(f"%{keyword}%"),
                StockIn.source_name.like(f"%{keyword}%"),
                StockIn.contract_no.like(f"%{keyword}%"),
                StockIn.vehicle_no.like(f"%{keyword}%"),
            )
        )
    if start_date:
        start = datetime.strptime(start_date, "%Y-%m-%d")
        query = query.filter(StockIn.created_at >= start)
    if end_date:
        end = datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1)
        query = query.filter(StockIn.created_at < end)

    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(StockIn.created_at.desc()).offset(skip).limit(page_size).all()

    return paginated_response(
        items=[StockInResponse.model_validate(item).model_dump() for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/stock-ins/{id}", response_model=Any)
async def get_stock_in(
    id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stock_in = db.query(StockIn).filter(StockIn.id == id).first()
    if not stock_in:
        raise NotFoundException("入库单不存在")
    return success_response(data=StockInResponse.model_validate(stock_in).model_dump())


@router.post("/stock-ins", response_model=Any)
async def create_stock_in(
    req: StockInCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stock_service = StockService(db)

    code = generate_order_no("SI")
    stock_in = StockIn(
        code=code,
        type=req.type,
        source_type=req.source_type,
        source_name=req.source_name,
        contract_no=req.contract_no,
        vehicle_no=req.vehicle_no,
        driver_name=req.driver_name,
        driver_phone=req.driver_phone,
        total_weight=req.total_weight,
        net_weight=req.net_weight,
        tare_weight=req.tare_weight,
        total_items=len(req.items),
        status="draft",
        is_auto_allocated=req.is_auto_allocated,
        allocation_note=req.allocation_note,
        operator_id=current_user.id,
        remark=req.remark,
    )
    db.add(stock_in)
    db.flush()

    for idx, item in enumerate(req.items):
        grain_type = db.query(GrainType).filter(GrainType.id == item.grain_type_id).first()
        if not grain_type:
            db.rollback()
            raise NotFoundException(f"粮食品种ID {item.grain_type_id} 不存在")

        warehouse_id = item.warehouse_id
        if req.is_auto_allocated and not warehouse_id:
            suggestion = stock_service.suggest_warehouse_allocation(
                grain_type_id=item.grain_type_id,
                grain_type_name=item.grain_type_name or grain_type.name,
                net_weight=item.net_weight,
            )
            if not suggestion.suggested_warehouse_id:
                db.rollback()
                raise BadRequestException(f"第{idx+1}行：{suggestion.reason}")
            warehouse_id = suggestion.suggested_warehouse_id

        warehouse = db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
        if not warehouse:
            db.rollback()
            raise NotFoundException(f"仓房ID {warehouse_id} 不存在")

        si_item = StockInItem(
            stock_in_id=stock_in.id,
            grain_type_id=item.grain_type_id,
            grain_type_name=item.grain_type_name or grain_type.name,
            grade=item.grade,
            production_year=item.production_year,
            origin=item.origin,
            moisture_content=item.moisture_content,
            impurity_content=item.impurity_content,
            gross_weight=item.gross_weight,
            net_weight=item.net_weight,
            tare_weight=item.tare_weight,
            unit_price=item.unit_price,
            total_price=(item.unit_price or 0) * item.net_weight if item.unit_price else None,
            warehouse_id=warehouse_id,
            warehouse_name=warehouse.name,
            quality_score=item.quality_score,
            inspection_note=item.inspection_note,
        )

        if req.is_auto_allocated:
            item_data = {
                "grade": item.grade,
                "production_year": item.production_year,
                "origin": item.origin,
                "moisture_content": item.moisture_content,
                "impurity_content": item.impurity_content,
                "quality_score": item.quality_score,
            }
            pile = stock_service.create_grain_pile_and_record(
                warehouse_id=warehouse_id,
                grain_type_id=item.grain_type_id,
                net_weight=item.net_weight,
                item_data=item_data,
                operator_id=current_user.id,
            )
            si_item.grain_pile_id = pile.id
            si_item.grain_pile_code = pile.code
            si_item.position = pile.position

        db.add(si_item)

    db.commit()
    db.refresh(stock_in)

    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            asyncio.ensure_future(notification_manager.create_notification(
                user_ids=[current_user.id],
                title="入库单创建成功",
                content=f"入库单 {stock_in.code} 已创建，状态：{stock_in.status}",
                notification_type="stock",
                related_id=stock_in.id,
                related_type="stock_in",
            ))
    except Exception:
        pass

    return success_response(
        data=StockInResponse.model_validate(stock_in).model_dump(),
        message="入库单创建成功",
    )


@router.put("/stock-ins/{id}/status", response_model=Any)
async def update_stock_in_status(
    id: str,
    req: StockInUpdateStatus,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stock_in = db.query(StockIn).filter(StockIn.id == id).first()
    if not stock_in:
        raise NotFoundException("入库单不存在")

    old_status = stock_in.status
    new_status = req.status

    valid_transitions = {
        "draft": ["inspecting", "cancelled"],
        "inspecting": ["approved", "draft"],
        "approved": ["completed", "draft"],
        "completed": [],
        "cancelled": [],
    }

    if new_status not in valid_transitions.get(old_status, []):
        raise BadRequestException(f"不允许从 {old_status} 变更为 {new_status}")

    now = datetime.utcnow()

    if new_status == "inspecting":
        stock_in.inspected_by = current_user.id
        stock_in.inspected_at = now
        user_roles = [r.code for r in current_user.roles]
        if "quality_inspector" not in user_roles and "superadmin" not in user_roles and "director" not in user_roles:
            raise ForbiddenException("需要质检员角色才能进行质检")

    elif new_status == "approved":
        stock_in.approved_by = current_user.id
        stock_in.approved_at = now
        user_roles = [r.code for r in current_user.roles]
        if "director" not in user_roles and "superadmin" not in user_roles:
            raise ForbiddenException("需要粮库主任角色才能审批")

        if not stock_in.is_auto_allocated:
            stock_service = StockService(db)
            for item in stock_in.items:
                if not item.grain_pile_id:
                    item_data = {
                        "grade": item.grade,
                        "production_year": item.production_year,
                        "origin": item.origin,
                        "moisture_content": item.moisture_content,
                        "impurity_content": item.impurity_content,
                        "quality_score": item.quality_score,
                    }
                    pile = stock_service.create_grain_pile_and_record(
                        warehouse_id=item.warehouse_id,
                        grain_type_id=item.grain_type_id,
                        net_weight=item.net_weight,
                        item_data=item_data,
                        operator_id=stock_in.operator_id or current_user.id,
                    )
                    item.grain_pile_id = pile.id
                    item.grain_pile_code = pile.code
                    item.position = pile.position

    elif new_status == "completed":
        stock_in.completed_at = now

    stock_in.status = new_status
    db.commit()
    db.refresh(stock_in)

    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            notify_users = [stock_in.operator_id] if stock_in.operator_id else []
            asyncio.ensure_future(notification_manager.create_notification(
                user_ids=[u for u in notify_users if u],
                title=f"入库单状态变更",
                content=f"入库单 {stock_in.code} 状态从 {old_status} 变更为 {new_status}",
                notification_type="stock",
                related_id=stock_in.id,
                related_type="stock_in",
            ))
    except Exception:
        pass

    return success_response(
        data=StockInResponse.model_validate(stock_in).model_dump(),
        message="状态更新成功",
    )


@router.post("/stock-outs/fifo-suggestion", response_model=Any)
async def get_fifo_suggestion(
    req: StockOutFIFOSuggestionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(GrainPile).filter(
        GrainPile.grain_type_id == req.grain_type_id,
        GrainPile.status == "stored",
        GrainPile.weight > 0,
    )
    if req.warehouse_id:
        query = query.filter(GrainPile.warehouse_id == req.warehouse_id)

    piles = query.order_by(GrainPile.intake_date.asc()).all()

    if not piles:
        return success_response(data=StockOutFIFOSuggestionResponse(
            can_fulfill=False,
            total_available_weight=0,
            total_suggested_weight=0,
            suggestions=[],
            total_initial_weight=0,
            estimated_loss_amount=0,
            estimated_loss_rate=0,
        ).model_dump())

    total_available = sum(p.weight or 0 for p in piles)
    suggestions = []
    remaining = req.required_weight
    total_suggested = 0
    total_initial = 0

    for pile in piles:
        if remaining <= 0:
            break

        out_weight = min(p.weight, remaining)
        remaining -= out_weight
        total_suggested += out_weight
        total_initial += (pile.initial_weight or 0) * (out_weight / pile.weight) if pile.weight > 0 else 0

        loss_rate = pile.loss_rate or 0
        item = StockOutFIFOSuggestionItem(
            grain_pile_id=pile.id,
            grain_pile_code=pile.code,
            warehouse_id=pile.warehouse_id,
            warehouse_name=pile.warehouse.name if pile.warehouse else "",
            grain_type_name=pile.grain_type.name if pile.grain_type else "",
            grade=pile.grade,
            production_year=pile.production_year,
            intake_date=pile.intake_date or datetime.utcnow(),
            storage_days=pile.storage_days or 0,
            current_weight=round(p.weight, 4),
            suggested_out_weight=round(out_weight, 4),
            quality_score=pile.quality_score,
            weight_loss_rate=round(loss_rate, 6),
        )
        suggestions.append(item)

    can_fulfill = remaining <= 0
    estimated_loss_rate = settings.STANDARD_LOSS_RATE
    estimated_loss_amount = total_suggested * estimated_loss_rate

    response = StockOutFIFOSuggestionResponse(
        can_fulfill=can_fulfill,
        total_available_weight=round(total_available, 4),
        total_suggested_weight=round(total_suggested, 4),
        suggestions=suggestions,
        total_initial_weight=round(total_initial, 4),
        estimated_loss_amount=round(estimated_loss_amount, 4),
        estimated_loss_rate=round(estimated_loss_rate, 6),
    )
    return success_response(data=response.model_dump())


@router.get("/stock-outs", response_model=Any)
async def list_stock_outs(
    status: Optional[str] = Query(None, description="状态筛选"),
    type: Optional[str] = Query(None, description="类型筛选"),
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    start_date: Optional[str] = Query(None, description="开始日期"),
    end_date: Optional[str] = Query(None, description="结束日期"),
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(StockOut)

    if status:
        query = query.filter(StockOut.status == status)
    if type:
        query = query.filter(StockOut.type == type)
    if keyword:
        query = query.filter(
            or_(
                StockOut.code.like(f"%{keyword}%"),
                StockOut.contract_no.like(f"%{keyword}%"),
                StockOut.receiver.like(f"%{keyword}%"),
                StockOut.destination.like(f"%{keyword}%"),
            )
        )
    if start_date:
        start = datetime.strptime(start_date, "%Y-%m-%d")
        query = query.filter(StockOut.created_at >= start)
    if end_date:
        end = datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1)
        query = query.filter(StockOut.created_at < end)

    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(StockOut.created_at.desc()).offset(skip).limit(page_size).all()

    return paginated_response(
        items=[StockOutResponse.model_validate(item).model_dump() for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/stock-outs/{id}", response_model=Any)
async def get_stock_out(
    id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stock_out = db.query(StockOut).filter(StockOut.id == id).first()
    if not stock_out:
        raise NotFoundException("出库单不存在")
    return success_response(data=StockOutResponse.model_validate(stock_out).model_dump())


@router.post("/stock-outs", response_model=Any)
async def create_stock_out(
    req: StockOutCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stock_service = StockService(db)

    code = generate_order_no("SO")
    stock_out = StockOut(
        code=code,
        type=req.type,
        purpose=req.purpose,
        destination=req.destination,
        receiver=req.receiver,
        receiver_phone=req.receiver_phone,
        contract_no=req.contract_no,
        rotation_plan_id=req.rotation_plan_id,
        total_weight=req.total_weight,
        net_weight=req.net_weight,
        tare_weight=req.tare_weight,
        total_items=len(req.items),
        status="draft",
        use_fifo=req.use_fifo,
        standard_loss_rate=settings.STANDARD_LOSS_RATE,
        operator_id=current_user.id,
        remark=req.remark,
    )
    db.add(stock_out)
    db.flush()

    total_initial_weight = 0
    total_loss_amount = 0

    for item in req.items:
        pile = db.query(GrainPile).filter(GrainPile.id == item.grain_pile_id).first()
        if not pile:
            db.rollback()
            raise NotFoundException(f"粮堆ID {item.grain_pile_id} 不存在")
        if pile.weight < item.planned_weight:
            db.rollback()
            raise BadRequestException(f"粮堆 {pile.code} 库存不足，当前 {pile.weight} 吨，需求 {item.planned_weight} 吨")

        actual_weight = item.actual_weight if item.actual_weight is not None else item.planned_weight
        initial_weight = (pile.initial_weight or pile.weight) * (actual_weight / pile.weight) if pile.weight > 0 else actual_weight
        loss_amount_item = initial_weight - actual_weight
        loss_rate_item = calculate_loss_rate(initial_weight, actual_weight)

        total_initial_weight += initial_weight
        total_loss_amount += loss_amount_item

        is_abnormal = loss_rate_item > (settings.STANDARD_LOSS_RATE * 1.5)

        so_item = StockOutItem(
            stock_out_id=stock_out.id,
            grain_type_id=pile.grain_type_id,
            grain_type_name=pile.grain_type.name if pile.grain_type else "",
            grade=pile.grade,
            production_year=pile.production_year,
            origin=pile.origin,
            moisture_content=pile.moisture_content,
            planned_weight=item.planned_weight,
            actual_weight=actual_weight,
            initial_weight=round(initial_weight, 4),
            unit_price=item.unit_price,
            total_price=(item.unit_price or 0) * actual_weight if item.unit_price else None,
            warehouse_id=pile.warehouse_id,
            warehouse_name=pile.warehouse.name if pile.warehouse else "",
            grain_pile_id=pile.id,
            grain_pile_code=pile.code,
            position=pile.position,
            intake_date=pile.intake_date,
            storage_days=pile.storage_days,
            quality_score=pile.quality_score,
            loss_rate=round(loss_rate_item, 6),
            loss_amount=round(loss_amount_item, 4),
            is_loss_abnormal=is_abnormal,
        )
        db.add(so_item)

    actual_loss_rate = 0
    if total_initial_weight > 0:
        actual_loss_rate = total_loss_amount / total_initial_weight
    stock_out.actual_loss_rate = round(actual_loss_rate, 6)
    stock_out.loss_amount = round(total_loss_amount, 4)
    stock_out.is_loss_abnormal = actual_loss_rate > (settings.STANDARD_LOSS_RATE * 1.5)

    db.commit()
    db.refresh(stock_out)

    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            asyncio.ensure_future(notification_manager.create_notification(
                user_ids=[current_user.id],
                title="出库单创建成功",
                content=f"出库单 {stock_out.code} 已创建，状态：{stock_out.status}",
                notification_type="stock",
                related_id=stock_out.id,
                related_type="stock_out",
            ))

            if stock_out.is_loss_abnormal:
                role_codes = ["quality_inspector", "director"]
                users = db.query(User).join(User.roles).filter(
                    User.is_active == True,
                    Role.code.in_(role_codes),
                ).all()
                user_ids = [u.id for u in users]
                asyncio.ensure_future(notification_manager.create_notification(
                    user_ids=user_ids,
                    title="【损耗】出库损耗异常需复核",
                    content=f"出库单 {stock_out.code} 实际损耗率 {round(actual_loss_rate*100, 4)}% 超过标准 {round(settings.STANDARD_LOSS_RATE*100, 4)}%，请及时复核",
                    notification_type="loss_review",
                    related_id=stock_out.id,
                    related_type="stock_out",
                    priority="high",
                ))
    except Exception:
        pass

    return success_response(
        data=StockOutResponse.model_validate(stock_out).model_dump(),
        message="出库单创建成功",
    )


@router.put("/stock-outs/{id}/status", response_model=Any)
async def update_stock_out_status(
    id: str,
    req: StockInUpdateStatus,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stock_out = db.query(StockOut).filter(StockOut.id == id).first()
    if not stock_out:
        raise NotFoundException("出库单不存在")

    old_status = stock_out.status
    new_status = req.status

    valid_transitions = {
        "draft": ["approved", "cancelled"],
        "approved": ["completed", "draft"],
        "completed": [],
        "cancelled": [],
    }

    if new_status not in valid_transitions.get(old_status, []):
        raise BadRequestException(f"不允许从 {old_status} 变更为 {new_status}")

    stock_service = StockService(db)
    now = datetime.utcnow()

    if new_status == "approved":
        stock_out.approved_by = current_user.id
        stock_out.approved_at = now
        user_roles = [r.code for r in current_user.roles]
        if "director" not in user_roles and "superadmin" not in user_roles and "keeper" not in user_roles:
            raise ForbiddenException("需要保管员或粮库主任角色才能审批")

    elif new_status == "completed":
        stock_out.completed_at = now
        for item in stock_out.items:
            pile = db.query(GrainPile).filter(GrainPile.id == item.grain_pile_id).first()
            if pile:
                pile.weight = max(0, pile.weight - item.actual_weight)
                if pile.weight <= 0:
                    pile.status = "out"
                stock_service.update_warehouse_capacity_out(item.warehouse_id, item.actual_weight)

                record = GrainRecord(
                    grain_pile_id=pile.id,
                    record_type="outtake",
                    record_date=now,
                    moisture_content=pile.moisture_content,
                    impurity_content=pile.impurity_content,
                    quality_score=pile.quality_score,
                    operator_id=current_user.id,
                    remark=f"出库，重量：{item.actual_weight}吨",
                )
                db.add(record)

    stock_out.status = new_status
    db.commit()
    db.refresh(stock_out)

    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            notify_users = [stock_out.operator_id] if stock_out.operator_id else []
            asyncio.ensure_future(notification_manager.create_notification(
                user_ids=[u for u in notify_users if u],
                title=f"出库单状态变更",
                content=f"出库单 {stock_out.code} 状态从 {old_status} 变更为 {new_status}",
                notification_type="stock",
                related_id=stock_out.id,
                related_type="stock_out",
            ))
    except Exception:
        pass

    return success_response(
        data=StockOutResponse.model_validate(stock_out).model_dump(),
        message="状态更新成功",
    )


@router.get("/stock-outs/{id}/loss-review", response_model=Any)
async def get_loss_review(
    id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stock_out = db.query(StockOut).filter(StockOut.id == id).first()
    if not stock_out:
        raise NotFoundException("出库单不存在")

    loss_review = db.query(LossReview).filter(LossReview.stock_out_id == id).first()
    if loss_review:
        return success_response(data=LossReviewResponse.model_validate(loss_review).model_dump())

    excess_rate = 0
    excess_amount = 0
    if stock_out.actual_loss_rate and stock_out.standard_loss_rate:
        excess_rate = max(0, stock_out.actual_loss_rate - stock_out.standard_loss_rate)
        excess_amount = max(0, (stock_out.actual_loss_rate - stock_out.standard_loss_rate)) * (stock_out.total_weight or 0)

    review = LossReview(
        stock_out_id=stock_out.id,
        code=generate_order_no("LR"),
        standard_loss_rate=stock_out.standard_loss_rate or 0,
        actual_loss_rate=stock_out.actual_loss_rate or 0,
        excess_rate=round(excess_rate, 6),
        total_loss_amount=round(stock_out.loss_amount or 0, 4),
        excess_loss_amount=round(excess_amount, 4),
        reason="待填写损耗原因",
        status="pending",
        filed_by=current_user.id,
    )
    return success_response(data=LossReviewResponse.model_validate(review).model_dump())


@router.post("/loss-reviews", response_model=Any)
async def create_loss_review(
    req: LossReviewCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stock_out = db.query(StockOut).filter(StockOut.id == req.stock_out_id).first()
    if not stock_out:
        raise NotFoundException("出库单不存在")

    existing = db.query(LossReview).filter(LossReview.stock_out_id == req.stock_out_id).first()
    if existing:
        raise ConflictException("该出库单已存在损耗复核单")

    excess_rate = 0
    excess_amount = 0
    if stock_out.actual_loss_rate and stock_out.standard_loss_rate:
        excess_rate = max(0, stock_out.actual_loss_rate - stock_out.standard_loss_rate)
        excess_amount = max(0, (stock_out.actual_loss_rate - stock_out.standard_loss_rate)) * (stock_out.total_weight or 0)

    review = LossReview(
        stock_out_id=req.stock_out_id,
        code=generate_order_no("LR"),
        standard_loss_rate=stock_out.standard_loss_rate or 0,
        actual_loss_rate=stock_out.actual_loss_rate or 0,
        excess_rate=round(excess_rate, 6),
        total_loss_amount=round(stock_out.loss_amount or 0, 4),
        excess_loss_amount=round(excess_amount, 4),
        reason=req.reason,
        cause_category=req.cause_category,
        measures=req.measures,
        responsible_person=req.responsible_person,
        status="pending",
        filed_by=current_user.id,
    )
    db.add(review)
    db.commit()
    db.refresh(review)

    if stock_out:
        stock_out.loss_review_id = review.id
        db.commit()

    return success_response(
        data=LossReviewResponse.model_validate(review).model_dump(),
        message="损耗复核单创建成功",
    )


@router.put("/loss-reviews/{id}/review", response_model=Any)
async def review_loss_review(
    id: str,
    req: LossReviewReview,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    review = db.query(LossReview).filter(LossReview.id == id).first()
    if not review:
        raise NotFoundException("损耗复核单不存在")
    if review.status != "pending":
        raise BadRequestException("当前状态不可审核")

    user_roles = [r.code for r in current_user.roles]
    if "quality_inspector" not in user_roles and "superadmin" not in user_roles:
        raise ForbiddenException("需要质检员角色才能审核")

    review.reviewed_by = current_user.id
    review.reviewed_at = datetime.utcnow()
    review.review_result = req.review_result
    review.review_note = req.review_note

    if req.review_result == "approved":
        review.status = "reviewed"
    else:
        review.status = "rejected"

    db.commit()
    db.refresh(review)

    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running() and review.filed_by:
            asyncio.ensure_future(notification_manager.create_notification(
                user_ids=[review.filed_by],
                title=f"损耗复核审核完成",
                content=f"损耗复核单 {review.code} 审核结果：{req.review_result}",
                notification_type="loss_review",
                related_id=review.id,
                related_type="loss_review",
            ))
    except Exception:
        pass

    return success_response(
        data=LossReviewResponse.model_validate(review).model_dump(),
        message="审核完成",
    )


@router.put("/loss-reviews/{id}/approve", response_model=Any)
async def approve_loss_review(
    id: str,
    req: LossReviewApprove,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    review = db.query(LossReview).filter(LossReview.id == id).first()
    if not review:
        raise NotFoundException("损耗复核单不存在")
    if review.status != "reviewed":
        raise BadRequestException("当前状态不可审批，请先完成审核")

    user_roles = [r.code for r in current_user.roles]
    if "director" not in user_roles and "superadmin" not in user_roles:
        raise ForbiddenException("需要粮库主任角色才能审批")

    review.approved_by = current_user.id
    review.approved_at = datetime.utcnow()
    review.approval_note = req.approval_note
    review.status = "approved"

    db.commit()
    db.refresh(review)

    return success_response(
        data=LossReviewResponse.model_validate(review).model_dump(),
        message="审批完成",
    )


@router.get("/replenishments", response_model=Any)
async def list_replenishments(
    status: Optional[str] = Query(None, description="状态筛选"),
    grain_type_id: Optional[str] = Query(None, description="粮食品种筛选"),
    warehouse_id: Optional[str] = Query(None, description="仓房筛选"),
    urgency: Optional[str] = Query(None, description="紧急程度"),
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(ReplenishmentRequest)

    if status:
        query = query.filter(ReplenishmentRequest.status == status)
    if grain_type_id:
        query = query.filter(ReplenishmentRequest.grain_type_id == grain_type_id)
    if warehouse_id:
        query = query.filter(ReplenishmentRequest.warehouse_id == warehouse_id)
    if urgency:
        query = query.filter(ReplenishmentRequest.urgency == urgency)

    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(ReplenishmentRequest.created_at.desc()).offset(skip).limit(page_size).all()

    return paginated_response(
        items=[ReplenishmentResponse.model_validate(item).model_dump() for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/replenishments/{id}", response_model=Any)
async def get_replenishment(
    id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    req_obj = db.query(ReplenishmentRequest).filter(ReplenishmentRequest.id == id).first()
    if not req_obj:
        raise NotFoundException("补库申请不存在")
    return success_response(data=ReplenishmentResponse.model_validate(req_obj).model_dump())


@router.post("/replenishments", response_model=Any)
async def create_replenishment(
    req: ReplenishmentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    grain_type = db.query(GrainType).filter(GrainType.id == req.grain_type_id).first()
    if not grain_type:
        raise NotFoundException("粮食品种不存在")
    warehouse = db.query(Warehouse).filter(Warehouse.id == req.warehouse_id).first()
    if not warehouse:
        raise NotFoundException("仓房不存在")

    current_piles = db.query(GrainPile).filter(
        GrainPile.warehouse_id == req.warehouse_id,
        GrainPile.grain_type_id == req.grain_type_id,
        GrainPile.status == "stored",
    ).all()
    current_stock = sum(p.weight or 0 for p in current_piles)

    safety_stock = db.query(SafetyStock).filter(
        SafetyStock.warehouse_id == req.warehouse_id,
        SafetyStock.grain_type_id == req.grain_type_id,
    ).first()
    safety_qty = safety_stock.min_quantity if safety_stock else current_stock * 0.2

    shortage = max(0, safety_qty - current_stock)
    recommended = max(req.requested_amount, shortage) * 1.2

    replenishment = ReplenishmentRequest(
        code=generate_order_no("RP"),
        grain_type_id=req.grain_type_id,
        grain_type_name=req.grain_type_id and grain_type.name,
        warehouse_id=req.warehouse_id,
        warehouse_name=warehouse.name,
        current_stock=round(current_stock, 2),
        safety_stock=round(safety_qty, 2),
        shortage_amount=round(shortage, 2),
        recommended_amount=round(recommended, 2),
        requested_amount=req.requested_amount,
        urgency=req.urgency,
        expected_date=req.expected_date,
        reason=req.reason,
        status="pending",
        trigger_type="manual",
        created_by=current_user.id,
    )
    db.add(replenishment)
    db.commit()
    db.refresh(replenishment)

    return success_response(
        data=ReplenishmentResponse.model_validate(replenishment).model_dump(),
        message="补库申请创建成功",
    )


@router.put("/replenishments/{id}/review", response_model=Any)
async def review_replenishment(
    id: str,
    req: ReplenishmentReview,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    replenishment = db.query(ReplenishmentRequest).filter(ReplenishmentRequest.id == id).first()
    if not replenishment:
        raise NotFoundException("补库申请不存在")
    if replenishment.status != "pending":
        raise BadRequestException("当前状态不可审核")

    user_roles = [r.code for r in current_user.roles]
    if "quality_inspector" not in user_roles and "superadmin" not in user_roles and "director" not in user_roles:
        raise ForbiddenException("需要质检员或粮库主任角色才能审核")

    replenishment.reviewed_by = current_user.id
    replenishment.reviewed_at = datetime.utcnow()
    replenishment.review_result = req.review_result
    replenishment.review_note = req.review_note

    if req.review_result == "approved":
        replenishment.status = "reviewed"
        if req.adjusted_amount is not None:
            replenishment.requested_amount = req.adjusted_amount
    else:
        replenishment.status = "rejected"

    db.commit()
    db.refresh(replenishment)

    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running() and replenishment.created_by:
            asyncio.ensure_future(notification_manager.create_notification(
                user_ids=[replenishment.created_by],
                title=f"补库申请审核完成",
                content=f"补库申请 {replenishment.code} 审核结果：{req.review_result}",
                notification_type="replenishment",
                related_id=replenishment.id,
                related_type="replenishment",
            ))
    except Exception:
        pass

    return success_response(
        data=ReplenishmentResponse.model_validate(replenishment).model_dump(),
        message="审核完成",
    )


@router.put("/replenishments/{id}/approve", response_model=Any)
async def approve_replenishment(
    id: str,
    req: ReplenishmentApprove,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    replenishment = db.query(ReplenishmentRequest).filter(ReplenishmentRequest.id == id).first()
    if not replenishment:
        raise NotFoundException("补库申请不存在")
    if replenishment.status != "reviewed":
        raise BadRequestException("当前状态不可审批，请先完成审核")

    user_roles = [r.code for r in current_user.roles]
    if "director" not in user_roles and "superadmin" not in user_roles and "regulator" not in user_roles:
        raise ForbiddenException("需要粮库主任或监管员角色才能审批")

    replenishment.approved_by = current_user.id
    replenishment.approved_at = datetime.utcnow()
    replenishment.approval_note = req.approval_note
    replenishment.related_purchase_order = req.related_purchase_order
    replenishment.status = "approved"

    db.commit()
    db.refresh(replenishment)

    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running() and replenishment.created_by:
            asyncio.ensure_future(notification_manager.create_notification(
                user_ids=[replenishment.created_by],
                title="补库申请审批完成",
                content=f"补库申请 {replenishment.code} 已审批通过",
                notification_type="replenishment",
                related_id=replenishment.id,
                related_type="replenishment",
            ))
    except Exception:
        pass

    return success_response(
        data=ReplenishmentResponse.model_validate(replenishment).model_dump(),
        message="审批完成",
    )
