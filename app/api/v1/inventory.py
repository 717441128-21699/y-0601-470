from typing import Any, List, Optional
from datetime import datetime, date
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.core.exceptions import (
    NotFoundException,
    BadRequestException,
    ForbiddenException,
)
from app.utils.response import success_response, paginated_response
from app.core.dependencies import get_pagination_params
from app.models.user import User, Role
from app.models.base_data import GrainType, Warehouse, GrainPile, SafetyStock
from app.models.stock import ReplenishmentRequest, StockIn, StockOut
from app.models.warning_workorder import Workorder
from app.models.report import DailyReport
from app.models.rotation import RotationPlan
from app.schemas.stock import (
    ReplenishmentCreate,
    ReplenishmentResponse,
    ReplenishmentReview,
    ReplenishmentApprove,
)
from app.schemas.report import (
    InventorySummaryResponse,
    InventorySummaryItem,
    TrendResponse,
    TrendDataPoint,
)
from app.services.inventory_service import InventoryService

router = APIRouter(prefix="/inventory", tags=["库存管理"])


@router.get("/summary", response_model=Any)
async def get_inventory_summary(
    warehouse_id: Optional[str] = Query(None, description="仓房ID"),
    grain_type_id: Optional[str] = Query(None, description="粮食品种ID"),
    current_user: User = Depends(require_roles("keeper", "director", "quality_inspector", "regulator", "purchaser")),
    db: Session = Depends(get_db),
):
    service = InventoryService(db)
    result = service.get_inventory_summary(warehouse_id, grain_type_id)
    return success_response(data=result)


@router.get("/overview", response_model=Any)
async def get_inventory_overview(
    current_user: User = Depends(require_roles("keeper", "director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    total_warehouses = db.query(Warehouse).filter(Warehouse.status == "normal").count()
    total_grain_piles = db.query(GrainPile).filter(GrainPile.status == "stored").count()
    total_capacity = db.query(func.sum(Warehouse.capacity)).scalar() or 0
    total_stock = db.query(func.sum(GrainPile.weight)).filter(GrainPile.status == "stored").scalar() or 0
    usage_rate = (total_stock / total_capacity * 100) if total_capacity > 0 else 0

    below_safety_count = 0
    safety_stocks = db.query(SafetyStock).all()
    for ss in safety_stocks:
        current = (
            db.query(func.sum(GrainPile.weight))
            .filter(
                GrainPile.warehouse_id == ss.warehouse_id,
                GrainPile.grain_type_id == ss.grain_type_id,
                GrainPile.status == "stored",
            )
            .scalar()
            or 0
        )
        if current < ss.warning_quantity:
            below_safety_count += 1

    pending_warnings = db.query(Workorder).filter(
        Workorder.status.in_(["pending", "processing"])
    ).count()

    active_grain_types = (
        db.query(GrainType)
        .join(GrainPile, GrainPile.grain_type_id == GrainType.id)
        .filter(GrainPile.status == "stored", GrainType.is_active == True)
        .distinct()
        .count()
    )

    return success_response(
        data={
            "total_warehouses": total_warehouses,
            "total_grain_piles": total_grain_piles,
            "active_grain_types": active_grain_types,
            "total_capacity": total_capacity,
            "total_stock": total_stock,
            "usage_rate": round(usage_rate, 2),
            "below_safety_count": below_safety_count,
            "pending_workorders": pending_warnings,
            "capacity_unit": "吨",
        }
    )


@router.get("/by-grain-type", response_model=Any)
async def get_inventory_by_grain_type(
    current_user: User = Depends(require_roles("keeper", "director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    results = (
        db.query(
            GrainType.id,
            GrainType.name,
            GrainType.code,
            GrainType.category,
            GrainType.standard_moisture,
            func.sum(GrainPile.weight).label("total_weight"),
            func.count(GrainPile.id).label("pile_count"),
        )
        .join(GrainPile, GrainPile.grain_type_id == GrainType.id)
        .filter(GrainPile.status == "stored")
        .group_by(GrainType.id)
        .order_by(func.sum(GrainPile.weight).desc())
        .all()
    )

    data = []
    for r in results:
        safety_stock = (
            db.query(func.sum(SafetyStock.warning_quantity))
            .filter(SafetyStock.grain_type_id == r.id)
            .scalar()
            or 0
        )
        data.append(
            {
                "grain_type_id": r.id,
                "grain_type_name": r.name,
                "grain_type_code": r.code,
                "category": r.category,
                "standard_moisture": r.standard_moisture,
                "total_weight": r.total_weight or 0,
                "pile_count": r.pile_count or 0,
                "safety_stock": safety_stock,
                "shortage": max(0, safety_stock - (r.total_weight or 0)),
                "below_safety": (r.total_weight or 0) < safety_stock,
            }
        )

    return success_response(data=data)


@router.get("/by-warehouse", response_model=Any)
async def get_inventory_by_warehouse(
    current_user: User = Depends(require_roles("keeper", "director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    warehouses = db.query(Warehouse).filter(Warehouse.status == "normal").order_by(Warehouse.code).all()
    data = []
    for wh in warehouses:
        piles = (
            db.query(GrainPile)
            .filter(GrainPile.warehouse_id == wh.id, GrainPile.status == "stored")
            .all()
        )
        grain_types = {}
        for p in piles:
            gt_name = p.grain_type.name if p.grain_type else "未知"
            if gt_name not in grain_types:
                grain_types[gt_name] = 0
            grain_types[gt_name] += p.weight

        data.append(
            {
                "warehouse_id": wh.id,
                "warehouse_code": wh.code,
                "warehouse_name": wh.name,
                "type": wh.type,
                "capacity": wh.capacity,
                "used_capacity": wh.used_capacity,
                "available_capacity": wh.available_capacity,
                "usage_rate": round(wh.usage_rate, 2),
                "pile_count": len(piles),
                "total_weight": sum(p.weight for p in piles),
                "grain_types": grain_types,
                "manager_name": wh.manager.real_name if wh.manager else None,
                "manager_phone": wh.manager.phone if wh.manager else None,
            }
        )

    return success_response(data=data)


@router.get("/grain-piles/expiring", response_model=Any)
async def get_expiring_grain_piles(
    days: int = Query(90, ge=1, le=365, description="距离到期天数"),
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(require_roles("keeper", "director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    from datetime import timedelta

    now = datetime.utcnow()
    query = (
        db.query(GrainPile)
        .join(GrainType, GrainPile.grain_type_id == GrainType.id)
        .filter(GrainPile.status == "stored")
    )

    expiring_piles = []
    all_piles = query.all()
    for pile in all_piles:
        storage_years = pile.storage_days / 365.0 if pile.intake_date else 0
        rotation_years = pile.grain_type.rotation_years if pile.grain_type else 3
        remaining_days = (rotation_years * 365) - pile.storage_days
        if 0 <= remaining_days <= days or storage_years >= rotation_years * 0.8:
            expiring_piles.append(
                {
                    "grain_pile_id": pile.id,
                    "grain_pile_code": pile.code,
                    "warehouse_id": pile.warehouse_id,
                    "warehouse_name": pile.warehouse.name if pile.warehouse else None,
                    "grain_type_id": pile.grain_type_id,
                    "grain_type_name": pile.grain_type.name if pile.grain_type else None,
                    "grade": pile.grade,
                    "weight": pile.weight,
                    "intake_date": pile.intake_date,
                    "storage_days": pile.storage_days,
                    "rotation_years": rotation_years,
                    "remaining_days": remaining_days,
                    "storage_ratio": round(storage_years / rotation_years * 100, 2) if rotation_years > 0 else 0,
                    "quality_score": pile.quality_score,
                    "need_rotation": remaining_days <= 0 or storage_years >= rotation_years * 0.8,
                }
            )

    expiring_piles.sort(key=lambda x: x["remaining_days"])
    total = len(expiring_piles)
    skip, _ = get_pagination_params(page, page_size)
    page_items = expiring_piles[skip : skip + page_size]

    return paginated_response(items=page_items, total=total, page=page, page_size=page_size)


@router.get("/trend/stock", response_model=Any)
async def get_stock_trend(
    days: int = Query(30, ge=7, le=365, description="天数"),
    grain_type_id: Optional[str] = Query(None, description="粮食品种ID"),
    current_user: User = Depends(require_roles("keeper", "director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    from datetime import timedelta

    end_date = date.today()
    start_date = end_date - timedelta(days=days)

    daily_data = []
    current = start_date
    while current <= end_date:
        day_start = datetime.combine(current, datetime.min.time())
        day_end = day_start + timedelta(days=1)

        stock_in = (
            db.query(func.sum(StockIn.net_weight))
            .filter(
                StockIn.status == "completed",
                StockIn.completed_at >= day_start,
                StockIn.completed_at < day_end,
            )
            .scalar()
            or 0
        )
        stock_out = (
            db.query(func.sum(StockOut.net_weight))
            .filter(
                StockOut.status == "completed",
                StockOut.completed_at >= day_start,
                StockOut.completed_at < day_end,
            )
            .scalar()
            or 0
        )

        daily_data.append(
            {
                "date": current.isoformat(),
                "stock_in": round(stock_in, 2),
                "stock_out": round(stock_out, 2),
                "net_change": round(stock_in - stock_out, 2),
            }
        )
        current += timedelta(days=1)

    total_in = sum(d["stock_in"] for d in daily_data)
    total_out = sum(d["stock_out"] for d in daily_data)

    return success_response(
        data={
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "days": days,
            "total_stock_in": round(total_in, 2),
            "total_stock_out": round(total_out, 2),
            "net_change": round(total_in - total_out, 2),
            "daily_data": daily_data,
            "unit": "吨",
        }
    )


@router.get("/replenishments", response_model=Any)
async def list_replenishment_requests(
    status: Optional[str] = Query(None, description="状态"),
    grain_type_id: Optional[str] = Query(None, description="粮食品种ID"),
    warehouse_id: Optional[str] = Query(None, description="仓房ID"),
    trigger_type: Optional[str] = Query(None, description="触发类型"),
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(require_roles("keeper", "director", "quality_inspector", "regulator", "purchaser")),
    db: Session = Depends(get_db),
):
    query = db.query(ReplenishmentRequest)
    if status:
        query = query.filter(ReplenishmentRequest.status == status)
    if grain_type_id:
        query = query.filter(ReplenishmentRequest.grain_type_id == grain_type_id)
    if warehouse_id:
        query = query.filter(ReplenishmentRequest.warehouse_id == warehouse_id)
    if trigger_type:
        query = query.filter(ReplenishmentRequest.trigger_type == trigger_type)

    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(ReplenishmentRequest.created_at.desc()).offset(skip).limit(page_size).all()

    return paginated_response(
        items=[ReplenishmentResponse.model_validate(r).model_dump() for r in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/replenishments/{id}", response_model=Any)
async def get_replenishment_detail(
    id: str,
    current_user: User = Depends(require_roles("keeper", "director", "quality_inspector", "regulator", "purchaser")),
    db: Session = Depends(get_db),
):
    r = db.query(ReplenishmentRequest).filter(ReplenishmentRequest.id == id).first()
    if not r:
        raise NotFoundException("补库申请不存在")
    return success_response(data=ReplenishmentResponse.model_validate(r))


@router.post("/replenishments", response_model=Any)
async def create_replenishment_request(
    req: ReplenishmentCreate,
    current_user: User = Depends(require_roles("director", "keeper", "purchaser")),
    db: Session = Depends(get_db),
):
    from app.utils.common import generate_order_no

    gt = db.query(GrainType).filter(GrainType.id == req.grain_type_id).first()
    if not gt:
        raise BadRequestException("粮食品种不存在")
    wh = db.query(Warehouse).filter(Warehouse.id == req.warehouse_id).first()
    if not wh:
        raise BadRequestException("仓房不存在")

    current_stock = (
        db.query(func.sum(GrainPile.weight))
        .filter(
            GrainPile.warehouse_id == req.warehouse_id,
            GrainPile.grain_type_id == req.grain_type_id,
            GrainPile.status == "stored",
        )
        .scalar()
        or 0
    )
    safety_stock = (
        db.query(func.sum(SafetyStock.warning_quantity))
        .filter(
            SafetyStock.warehouse_id == req.warehouse_id,
            SafetyStock.grain_type_id == req.grain_type_id,
        )
        .scalar()
        or 0
    )
    shortage = max(0, safety_stock - current_stock)

    r = ReplenishmentRequest(
        code=generate_order_no("RP"),
        grain_type_id=req.grain_type_id,
        grain_type_name=gt.name,
        warehouse_id=req.warehouse_id,
        warehouse_name=wh.name,
        current_stock=current_stock,
        safety_stock=safety_stock,
        shortage_amount=shortage,
        recommended_amount=shortage * 1.2 if shortage > 0 else req.requested_amount,
        requested_amount=req.requested_amount,
        urgency=req.urgency,
        expected_date=req.expected_date,
        reason=req.reason,
        status="pending",
        trigger_type="manual",
        created_by=str(current_user.id),
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return success_response(data=ReplenishmentResponse.model_validate(r), message="补库申请创建成功")


@router.put("/replenishments/{id}/review", response_model=Any)
async def review_replenishment_request(
    id: str,
    req: ReplenishmentReview,
    current_user: User = Depends(require_roles("quality_inspector", "director")),
    db: Session = Depends(get_db),
):
    r = db.query(ReplenishmentRequest).filter(ReplenishmentRequest.id == id).first()
    if not r:
        raise NotFoundException("补库申请不存在")
    if r.status != "pending":
        raise BadRequestException(f"当前状态 {r.status} 不能审核")

    r.reviewed_by = str(current_user.id)
    r.reviewed_at = datetime.utcnow()
    r.review_result = req.review_result
    r.review_note = req.review_note
    if req.adjusted_amount:
        r.requested_amount = req.adjusted_amount

    if req.review_result == "pass":
        r.status = "reviewed"
    else:
        r.status = "rejected"

    db.commit()
    return success_response(message=f"审核结果：{req.review_result}")


@router.put("/replenishments/{id}/approve", response_model=Any)
async def approve_replenishment_request(
    id: str,
    req: ReplenishmentApprove,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    r = db.query(ReplenishmentRequest).filter(ReplenishmentRequest.id == id).first()
    if not r:
        raise NotFoundException("补库申请不存在")
    if r.status != "reviewed":
        raise BadRequestException(f"当前状态 {r.status} 不能审批，请先审核")

    r.approved_by = str(current_user.id)
    r.approved_at = datetime.utcnow()
    r.approval_note = req.approval_note
    r.related_purchase_order = req.related_purchase_order
    r.status = "approved"

    db.commit()
    return success_response(message="审批通过，已推送至采购")


@router.get("/safety-stocks/health", response_model=Any)
async def get_safety_stock_health(
    current_user: User = Depends(require_roles("director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    safety_stocks = db.query(SafetyStock).all()
    results = []
    normal_count = 0
    warning_count = 0
    critical_count = 0

    for ss in safety_stocks:
        current = (
            db.query(func.sum(GrainPile.weight))
            .filter(
                GrainPile.warehouse_id == ss.warehouse_id,
                GrainPile.grain_type_id == ss.grain_type_id,
                GrainPile.status == "stored",
            )
            .scalar()
            or 0
        )
        ratio = current / ss.warning_quantity if ss.warning_quantity > 0 else 1
        if ratio >= 1:
            status = "normal"
            normal_count += 1
        elif ratio >= 0.5:
            status = "warning"
            warning_count += 1
        else:
            status = "critical"
            critical_count += 1

        wh = db.query(Warehouse).filter(Warehouse.id == ss.warehouse_id).first()
        gt = db.query(GrainType).filter(GrainType.id == ss.grain_type_id).first()

        results.append(
            {
                "id": ss.id,
                "warehouse_id": ss.warehouse_id,
                "warehouse_name": wh.name if wh else None,
                "grain_type_id": ss.grain_type_id,
                "grain_type_name": gt.name if gt else None,
                "current_stock": round(current, 2),
                "warning_quantity": ss.warning_quantity,
                "min_quantity": ss.min_quantity,
                "shortage": round(max(0, ss.warning_quantity - current), 2),
                "ratio": round(ratio * 100, 2),
                "status": status,
            }
        )

    return success_response(
        data={
            "total": len(safety_stocks),
            "normal_count": normal_count,
            "warning_count": warning_count,
            "critical_count": critical_count,
            "items": sorted(results, key=lambda x: x["ratio"]),
        }
    )
