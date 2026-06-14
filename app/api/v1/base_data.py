from typing import Any, List, Optional
from datetime import datetime
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, and_

from app.core.database import get_db
from app.core.security import require_roles, get_current_user
from app.core.exceptions import (
    NotFoundException,
    BadRequestException,
    ConflictException,
)
from app.utils.response import success_response, paginated_response
from app.core.dependencies import get_pagination_params
from app.models.base_data import GrainType, Warehouse, GrainPile, GrainRecord, SafetyStock
from app.models.user import User
from app.schemas.base_data import (
    GrainTypeCreate,
    GrainTypeUpdate,
    GrainTypeResponse,
    WarehouseCreate,
    WarehouseUpdate,
    WarehouseResponse,
    GrainPileCreate,
    GrainPileUpdate,
    GrainPileResponse,
    GrainRecordCreate,
    GrainRecordResponse,
    SafetyStockCreate,
    SafetyStockUpdate,
    SafetyStockResponse,
)

router = APIRouter(prefix="/base-data", tags=["基础数据管理"])


@router.get("/grain-types", response_model=Any)
async def list_grain_types(
    keyword: Optional[str] = None,
    is_active: Optional[bool] = None,
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    query = db.query(GrainType)
    if keyword:
        query = query.filter(
            (GrainType.name.like(f"%{keyword}%")) |
            (GrainType.code.like(f"%{keyword}%")) |
            (GrainType.category.like(f"%{keyword}%"))
        )
    if is_active is not None:
        query = query.filter(GrainType.is_active == is_active)
    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(GrainType.created_at.desc()).offset(skip).limit(page_size).all()
    return paginated_response(
        items=[GrainTypeResponse.model_validate(item).model_dump() for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/grain-types/{grain_type_id}", response_model=Any)
async def get_grain_type(
    grain_type_id: str,
    current_user: User = Depends(require_roles("director", "regulator", "keeper")),
    db: Session = Depends(get_db),
):
    grain_type = db.query(GrainType).filter(GrainType.id == grain_type_id).first()
    if not grain_type:
        raise NotFoundException("粮食品种不存在")
    return success_response(data=GrainTypeResponse.model_validate(grain_type))


@router.post("/grain-types", response_model=Any)
async def create_grain_type(
    req: GrainTypeCreate,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    if db.query(GrainType).filter(GrainType.code == req.code).first():
        raise ConflictException("粮食品种编码已存在")
    grain_type = GrainType(**req.model_dump())
    db.add(grain_type)
    db.commit()
    db.refresh(grain_type)
    return success_response(data=GrainTypeResponse.model_validate(grain_type), message="粮食品种创建成功")


@router.put("/grain-types/{grain_type_id}", response_model=Any)
async def update_grain_type(
    grain_type_id: str,
    req: GrainTypeUpdate,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    grain_type = db.query(GrainType).filter(GrainType.id == grain_type_id).first()
    if not grain_type:
        raise NotFoundException("粮食品种不存在")
    update_data = req.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(grain_type, key, value)
    grain_type.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(grain_type)
    return success_response(data=GrainTypeResponse.model_validate(grain_type), message="粮食品种更新成功")


@router.delete("/grain-types/{grain_type_id}", response_model=Any)
async def delete_grain_type(
    grain_type_id: str,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    grain_type = db.query(GrainType).filter(GrainType.id == grain_type_id).first()
    if not grain_type:
        raise NotFoundException("粮食品种不存在")
    pile_count = db.query(GrainPile).filter(GrainPile.grain_type_id == grain_type_id).count()
    if pile_count > 0:
        raise BadRequestException("该品种下存在粮堆记录，无法删除")
    db.delete(grain_type)
    db.commit()
    return success_response(message="粮食品种删除成功")


@router.get("/warehouses", response_model=Any)
async def list_warehouses(
    keyword: Optional[str] = None,
    type: Optional[str] = None,
    status: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(require_roles("director", "regulator", "keeper")),
    db: Session = Depends(get_db),
):
    query = db.query(Warehouse)
    if keyword:
        query = query.filter(
            (Warehouse.name.like(f"%{keyword}%")) |
            (Warehouse.code.like(f"%{keyword}%")) |
            (Warehouse.address.like(f"%{keyword}%"))
        )
    if type:
        query = query.filter(Warehouse.type == type)
    if status:
        query = query.filter(Warehouse.status == status)
    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(Warehouse.created_at.desc()).offset(skip).limit(page_size).all()
    result = []
    for item in items:
        resp = WarehouseResponse.model_validate(item, from_attributes=True).model_dump()
        resp["available_capacity"] = item.available_capacity
        resp["usage_rate"] = item.usage_rate
        if item.manager:
            resp["manager"] = {
                "id": item.manager.id,
                "username": item.manager.username,
                "real_name": item.manager.real_name,
                "phone": item.manager.phone,
                "position": item.manager.position,
                "department": item.manager.department,
            }
        result.append(resp)
    return paginated_response(
        items=result,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/warehouses/capacity-stats", response_model=Any)
async def get_warehouse_capacity_stats(
    current_user: User = Depends(require_roles("director", "regulator", "keeper")),
    db: Session = Depends(get_db),
):
    stats = db.query(
        func.count(Warehouse.id).label("total_warehouses"),
        func.sum(Warehouse.capacity).label("total_capacity"),
        func.sum(Warehouse.used_capacity).label("total_used_capacity"),
    ).first()
    total_capacity = stats.total_capacity or 0
    total_used_capacity = stats.total_used_capacity or 0
    overall_usage_rate = (total_used_capacity / total_capacity * 100) if total_capacity > 0 else 0
    warehouses = db.query(Warehouse).order_by(Warehouse.code.asc()).all()
    warehouse_stats = []
    for wh in warehouses:
        warehouse_stats.append({
            "warehouse_id": wh.id,
            "warehouse_code": wh.code,
            "warehouse_name": wh.name,
            "capacity": wh.capacity,
            "used_capacity": wh.used_capacity,
            "available_capacity": wh.available_capacity,
            "usage_rate": wh.usage_rate,
            "status": wh.status,
            "grain_pile_count": len(wh.grain_piles),
        })
    return success_response(data={
        "total_warehouses": stats.total_warehouses,
        "total_capacity": total_capacity,
        "total_used_capacity": total_used_capacity,
        "total_available_capacity": total_capacity - total_used_capacity,
        "overall_usage_rate": overall_usage_rate,
        "warehouse_stats": warehouse_stats,
    })


@router.get("/warehouses/{warehouse_id}", response_model=Any)
async def get_warehouse(
    warehouse_id: str,
    current_user: User = Depends(require_roles("director", "regulator", "keeper")),
    db: Session = Depends(get_db),
):
    warehouse = db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
    if not warehouse:
        raise NotFoundException("仓房不存在")
    resp = WarehouseResponse.model_validate(warehouse, from_attributes=True).model_dump()
    resp["available_capacity"] = warehouse.available_capacity
    resp["usage_rate"] = warehouse.usage_rate
    if warehouse.manager:
        resp["manager"] = {
            "id": warehouse.manager.id,
            "username": warehouse.manager.username,
            "real_name": warehouse.manager.real_name,
            "phone": warehouse.manager.phone,
            "position": warehouse.manager.position,
            "department": warehouse.manager.department,
        }
    return success_response(data=resp)


@router.post("/warehouses", response_model=Any)
async def create_warehouse(
    req: WarehouseCreate,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    if db.query(Warehouse).filter(Warehouse.code == req.code).first():
        raise ConflictException("仓房编号已存在")
    warehouse = Warehouse(**req.model_dump())
    db.add(warehouse)
    db.commit()
    db.refresh(warehouse)
    resp = WarehouseResponse.model_validate(warehouse).model_dump()
    resp["available_capacity"] = warehouse.available_capacity
    resp["usage_rate"] = warehouse.usage_rate
    return success_response(data=resp, message="仓房创建成功")


@router.put("/warehouses/{warehouse_id}", response_model=Any)
async def update_warehouse(
    warehouse_id: str,
    req: WarehouseUpdate,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    warehouse = db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
    if not warehouse:
        raise NotFoundException("仓房不存在")
    update_data = req.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(warehouse, key, value)
    warehouse.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(warehouse)
    resp = WarehouseResponse.model_validate(warehouse).model_dump()
    resp["available_capacity"] = warehouse.available_capacity
    resp["usage_rate"] = warehouse.usage_rate
    return success_response(data=resp, message="仓房更新成功")


@router.delete("/warehouses/{warehouse_id}", response_model=Any)
async def delete_warehouse(
    warehouse_id: str,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    warehouse = db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
    if not warehouse:
        raise NotFoundException("仓房不存在")
    pile_count = db.query(GrainPile).filter(GrainPile.warehouse_id == warehouse_id).count()
    if pile_count > 0:
        raise BadRequestException("该仓房下存在粮堆记录，无法删除")
    db.delete(warehouse)
    db.commit()
    return success_response(message="仓房删除成功")


@router.get("/grain-piles", response_model=Any)
async def list_grain_piles(
    keyword: Optional[str] = None,
    warehouse_id: Optional[str] = None,
    grain_type_id: Optional[str] = None,
    status: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(require_roles("director", "regulator", "keeper")),
    db: Session = Depends(get_db),
):
    query = db.query(GrainPile)
    if keyword:
        query = query.filter(
            (GrainPile.code.like(f"%{keyword}%")) |
            (GrainPile.position.like(f"%{keyword}%"))
        )
    if warehouse_id:
        query = query.filter(GrainPile.warehouse_id == warehouse_id)
    if grain_type_id:
        query = query.filter(GrainPile.grain_type_id == grain_type_id)
    if status:
        query = query.filter(GrainPile.status == status)
    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(GrainPile.created_at.desc()).offset(skip).limit(page_size).all()
    result = []
    for item in items:
        resp = GrainPileResponse.model_validate(item).model_dump()
        resp["storage_days"] = item.storage_days
        resp["loss_rate"] = item.loss_rate
        result.append(resp)
    return paginated_response(
        items=result,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/grain-piles/{grain_pile_id}", response_model=Any)
async def get_grain_pile(
    grain_pile_id: str,
    current_user: User = Depends(require_roles("director", "regulator", "keeper")),
    db: Session = Depends(get_db),
):
    grain_pile = db.query(GrainPile).filter(GrainPile.id == grain_pile_id).first()
    if not grain_pile:
        raise NotFoundException("粮堆不存在")
    resp = GrainPileResponse.model_validate(grain_pile).model_dump()
    resp["storage_days"] = grain_pile.storage_days
    resp["loss_rate"] = grain_pile.loss_rate
    return success_response(data=resp)


@router.post("/grain-piles", response_model=Any)
async def create_grain_pile(
    req: GrainPileCreate,
    current_user: User = Depends(require_roles("director", "keeper")),
    db: Session = Depends(get_db),
):
    warehouse = db.query(Warehouse).filter(Warehouse.id == req.warehouse_id).first()
    if not warehouse:
        raise NotFoundException("仓房不存在")
    grain_type = db.query(GrainType).filter(GrainType.id == req.grain_type_id).first()
    if not grain_type:
        raise NotFoundException("粮食品种不存在")
    if warehouse.available_capacity < req.weight:
        raise BadRequestException(f"仓房剩余容量不足，剩余{warehouse.available_capacity}吨")
    from app.utils.common import generate_order_no
    grain_pile = GrainPile(
        **req.model_dump(),
        code=generate_order_no("GP"),
        initial_weight=req.weight,
    )
    db.add(grain_pile)
    warehouse.used_capacity += req.weight
    warehouse.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(grain_pile)
    resp = GrainPileResponse.model_validate(grain_pile).model_dump()
    resp["storage_days"] = grain_pile.storage_days
    resp["loss_rate"] = grain_pile.loss_rate
    return success_response(data=resp, message="粮堆创建成功")


@router.put("/grain-piles/{grain_pile_id}", response_model=Any)
async def update_grain_pile(
    grain_pile_id: str,
    req: GrainPileUpdate,
    current_user: User = Depends(require_roles("director", "keeper")),
    db: Session = Depends(get_db),
):
    grain_pile = db.query(GrainPile).filter(GrainPile.id == grain_pile_id).first()
    if not grain_pile:
        raise NotFoundException("粮堆不存在")
    update_data = req.model_dump(exclude_unset=True)
    if "weight" in update_data:
        new_weight = update_data["weight"]
        weight_diff = new_weight - grain_pile.weight
        warehouse = db.query(Warehouse).filter(Warehouse.id == grain_pile.warehouse_id).first()
        if warehouse:
            if weight_diff > 0 and warehouse.available_capacity < weight_diff:
                raise BadRequestException(f"仓房剩余容量不足，剩余{warehouse.available_capacity}吨")
            warehouse.used_capacity += weight_diff
            warehouse.updated_at = datetime.utcnow()
    for key, value in update_data.items():
        setattr(grain_pile, key, value)
    grain_pile.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(grain_pile)
    resp = GrainPileResponse.model_validate(grain_pile).model_dump()
    resp["storage_days"] = grain_pile.storage_days
    resp["loss_rate"] = grain_pile.loss_rate
    return success_response(data=resp, message="粮堆更新成功")


@router.delete("/grain-piles/{grain_pile_id}", response_model=Any)
async def delete_grain_pile(
    grain_pile_id: str,
    current_user: User = Depends(require_roles("director", "keeper")),
    db: Session = Depends(get_db),
):
    grain_pile = db.query(GrainPile).filter(GrainPile.id == grain_pile_id).first()
    if not grain_pile:
        raise NotFoundException("粮堆不存在")
    if grain_pile.status not in ["draft", "empty"]:
        raise BadRequestException("只有草稿或清空状态的粮堆可以删除")
    warehouse = db.query(Warehouse).filter(Warehouse.id == grain_pile.warehouse_id).first()
    if warehouse:
        warehouse.used_capacity -= grain_pile.weight
        warehouse.updated_at = datetime.utcnow()
    db.delete(grain_pile)
    db.commit()
    return success_response(message="粮堆删除成功")


@router.get("/grain-piles/{grain_pile_id}/records", response_model=Any)
async def get_grain_pile_records(
    grain_pile_id: str,
    record_type: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(require_roles("director", "regulator", "keeper")),
    db: Session = Depends(get_db),
):
    grain_pile = db.query(GrainPile).filter(GrainPile.id == grain_pile_id).first()
    if not grain_pile:
        raise NotFoundException("粮堆不存在")
    query = db.query(GrainRecord).filter(GrainRecord.grain_pile_id == grain_pile_id)
    if record_type:
        query = query.filter(GrainRecord.record_type == record_type)
    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(GrainRecord.record_date.desc()).offset(skip).limit(page_size).all()
    return paginated_response(
        items=[GrainRecordResponse.model_validate(item).model_dump() for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/grain-records", response_model=Any)
async def create_grain_record(
    req: GrainRecordCreate,
    current_user: User = Depends(require_roles("director", "keeper")),
    db: Session = Depends(get_db),
):
    grain_pile = db.query(GrainPile).filter(GrainPile.id == req.grain_pile_id).first()
    if not grain_pile:
        raise NotFoundException("粮堆不存在")
    grain_record = GrainRecord(
        **req.model_dump(),
        operator_id=current_user.id,
        record_date=datetime.utcnow(),
    )
    db.add(grain_record)
    grain_pile.last_check_date = datetime.utcnow()
    if req.quality_score is not None:
        grain_pile.quality_score = req.quality_score
    if req.moisture_content is not None:
        grain_pile.moisture_content = req.moisture_content
    if req.impurity_content is not None:
        grain_pile.impurity_content = req.impurity_content
    grain_pile.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(grain_record)
    return success_response(data=GrainRecordResponse.model_validate(grain_record), message="粮情记录创建成功")


@router.get("/safety-stocks", response_model=Any)
async def list_safety_stocks(
    warehouse_id: Optional[str] = None,
    grain_type_id: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    query = db.query(SafetyStock)
    if warehouse_id:
        query = query.filter(SafetyStock.warehouse_id == warehouse_id)
    if grain_type_id:
        query = query.filter(SafetyStock.grain_type_id == grain_type_id)
    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(SafetyStock.created_at.desc()).offset(skip).limit(page_size).all()
    result = []
    for item in items:
        current_qty = db.query(func.coalesce(func.sum(GrainPile.weight), 0)).filter(
            and_(
                GrainPile.warehouse_id == item.warehouse_id,
                GrainPile.grain_type_id == item.grain_type_id,
                GrainPile.status == "stored",
            )
        ).scalar() or 0
        resp = SafetyStockResponse.model_validate(item).model_dump()
        resp["current_quantity"] = current_qty
        result.append(resp)
    return paginated_response(
        items=result,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/safety-stocks/{safety_stock_id}", response_model=Any)
async def get_safety_stock(
    safety_stock_id: str,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    safety_stock = db.query(SafetyStock).filter(SafetyStock.id == safety_stock_id).first()
    if not safety_stock:
        raise NotFoundException("安全库存配置不存在")
    current_qty = db.query(func.coalesce(func.sum(GrainPile.weight), 0)).filter(
        and_(
            GrainPile.warehouse_id == safety_stock.warehouse_id,
            GrainPile.grain_type_id == safety_stock.grain_type_id,
            GrainPile.status == "stored",
        )
    ).scalar() or 0
    resp = SafetyStockResponse.model_validate(safety_stock).model_dump()
    resp["current_quantity"] = current_qty
    return success_response(data=resp)


@router.post("/safety-stocks", response_model=Any)
async def create_safety_stock(
    req: SafetyStockCreate,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    warehouse = db.query(Warehouse).filter(Warehouse.id == req.warehouse_id).first()
    if not warehouse:
        raise NotFoundException("仓房不存在")
    grain_type = db.query(GrainType).filter(GrainType.id == req.grain_type_id).first()
    if not grain_type:
        raise NotFoundException("粮食品种不存在")
    existing = db.query(SafetyStock).filter(
        and_(
            SafetyStock.warehouse_id == req.warehouse_id,
            SafetyStock.grain_type_id == req.grain_type_id,
        )
    ).first()
    if existing:
        raise ConflictException("该仓房该品种的安全库存配置已存在")
    safety_stock = SafetyStock(**req.model_dump())
    db.add(safety_stock)
    db.commit()
    db.refresh(safety_stock)
    current_qty = db.query(func.coalesce(func.sum(GrainPile.weight), 0)).filter(
        and_(
            GrainPile.warehouse_id == safety_stock.warehouse_id,
            GrainPile.grain_type_id == safety_stock.grain_type_id,
            GrainPile.status == "stored",
        )
    ).scalar() or 0
    resp = SafetyStockResponse.model_validate(safety_stock).model_dump()
    resp["current_quantity"] = current_qty
    return success_response(data=resp, message="安全库存配置创建成功")


@router.put("/safety-stocks/{safety_stock_id}", response_model=Any)
async def update_safety_stock(
    safety_stock_id: str,
    req: SafetyStockUpdate,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    safety_stock = db.query(SafetyStock).filter(SafetyStock.id == safety_stock_id).first()
    if not safety_stock:
        raise NotFoundException("安全库存配置不存在")
    update_data = req.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(safety_stock, key, value)
    safety_stock.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(safety_stock)
    current_qty = db.query(func.coalesce(func.sum(GrainPile.weight), 0)).filter(
        and_(
            GrainPile.warehouse_id == safety_stock.warehouse_id,
            GrainPile.grain_type_id == safety_stock.grain_type_id,
            GrainPile.status == "stored",
        )
    ).scalar() or 0
    resp = SafetyStockResponse.model_validate(safety_stock).model_dump()
    resp["current_quantity"] = current_qty
    return success_response(data=resp, message="安全库存配置更新成功")


@router.delete("/safety-stocks/{safety_stock_id}", response_model=Any)
async def delete_safety_stock(
    safety_stock_id: str,
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    safety_stock = db.query(SafetyStock).filter(SafetyStock.id == safety_stock_id).first()
    if not safety_stock:
        raise NotFoundException("安全库存配置不存在")
    db.delete(safety_stock)
    db.commit()
    return success_response(message="安全库存配置删除成功")
