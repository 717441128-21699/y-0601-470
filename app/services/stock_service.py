from typing import Any, Dict, List, Optional, Tuple
from datetime import datetime
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_

from app.core.config import settings
from app.core.exceptions import (
    NotFoundException,
    BadRequestException,
    ForbiddenException,
    ConflictException,
)
from app.models.base_data import GrainType, Warehouse, GrainPile
from app.models.stock import (
    StockOut,
    StockOutItem,
    LossReview,
    StockInItem,
)
from app.models.user import User, Role
from app.utils.common import (
    generate_order_no,
    calculate_loss_rate,
    haversine_distance,
    round_decimal,
)


class StockOutService:
    @staticmethod
    def suggest_fifo_allocation(
        db: Session,
        grain_type_id: str,
        required_weight: float,
        warehouse_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        grain_type = db.query(GrainType).filter(GrainType.id == grain_type_id).first()
        if not grain_type:
            raise NotFoundException("粮食品种不存在")

        query = db.query(GrainPile).filter(
            and_(
                GrainPile.grain_type_id == grain_type_id,
                GrainPile.status == "stored",
                GrainPile.weight > 0,
            )
        )
        if warehouse_id:
            warehouse = db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
            if not warehouse:
                raise NotFoundException("仓房不存在")
            query = query.filter(GrainPile.warehouse_id == warehouse_id)

        piles = query.order_by(GrainPile.intake_date.asc(), GrainPile.created_at.asc()).all()

        total_available = sum(p.weight for p in piles)
        total_initial = sum(p.initial_weight for p in piles)
        can_fulfill = total_available >= required_weight

        suggestions = []
        remaining = required_weight
        total_suggested = 0.0
        total_loss_amount = 0.0

        for pile in piles:
            if remaining <= 0:
                break
            out_weight = min(pile.weight, remaining)
            pile_loss_rate = pile.loss_rate or 0.0
            loss_amount = out_weight * pile_loss_rate
            total_loss_amount += loss_amount
            total_suggested += out_weight
            remaining -= out_weight

            warehouse = db.query(Warehouse).filter(Warehouse.id == pile.warehouse_id).first()
            suggestions.append({
                "grain_pile_id": pile.id,
                "grain_pile_code": pile.code,
                "warehouse_id": pile.warehouse_id,
                "warehouse_name": warehouse.name if warehouse else "",
                "grain_type_name": grain_type.name,
                "grade": pile.grade,
                "production_year": pile.production_year,
                "intake_date": pile.intake_date,
                "storage_days": pile.storage_days,
                "current_weight": pile.weight,
                "suggested_out_weight": float(round_decimal(out_weight, 4)),
                "quality_score": pile.quality_score,
                "weight_loss_rate": pile_loss_rate,
            })

        estimated_loss_rate = (total_loss_amount / total_suggested) if total_suggested > 0 else 0.0

        return {
            "can_fulfill": can_fulfill,
            "total_available_weight": float(round_decimal(total_available, 4)),
            "total_suggested_weight": float(round_decimal(total_suggested, 4)),
            "suggestions": suggestions,
            "total_initial_weight": float(round_decimal(total_initial, 4)),
            "estimated_loss_amount": float(round_decimal(total_loss_amount, 4)),
            "estimated_loss_rate": float(round_decimal(estimated_loss_rate, 6)),
        }

    @staticmethod
    def create_stock_out(
        db: Session,
        operator_id: str,
        data: Any,
    ) -> StockOut:
        if not data.items or len(data.items) == 0:
            raise BadRequestException("出库明细不能为空")

        standard_loss_rate = settings.STANDARD_LOSS_RATE
        total_planned = sum(item.planned_weight for item in data.items)
        total_actual = sum((item.actual_weight or item.planned_weight) for item in data.items)

        if abs(data.total_weight - total_planned) > 0.01:
            raise BadRequestException("计划总重量与明细合计不一致")

        stock_out = StockOut(
            code=generate_order_no("SO"),
            type=data.type,
            purpose=data.purpose,
            destination=data.destination,
            receiver=data.receiver,
            receiver_phone=data.receiver_phone,
            contract_no=data.contract_no,
            rotation_plan_id=data.rotation_plan_id,
            total_weight=data.total_weight,
            net_weight=data.net_weight,
            tare_weight=data.tare_weight,
            total_items=len(data.items),
            status="draft",
            use_fifo=data.use_fifo,
            standard_loss_rate=standard_loss_rate,
            operator_id=operator_id,
            remark=data.remark,
        )
        db.add(stock_out)
        db.flush()

        total_initial_weight = 0.0
        total_actual_weight = 0.0
        is_loss_abnormal = False

        for item in data.items:
            pile = db.query(GrainPile).filter(GrainPile.id == item.grain_pile_id).first()
            if not pile:
                raise NotFoundException(f"粮堆 {item.grain_pile_id} 不存在")
            if pile.status != "stored":
                raise BadRequestException(f"粮堆 {pile.code} 状态非存储中，无法出库")
            if pile.weight < item.planned_weight:
                raise BadRequestException(f"粮堆 {pile.code} 重量不足，当前{pile.weight}吨")

            warehouse = db.query(Warehouse).filter(Warehouse.id == pile.warehouse_id).first()
            grain_type = db.query(GrainType).filter(GrainType.id == pile.grain_type_id).first()

            actual_w = item.actual_weight if item.actual_weight is not None else item.planned_weight
            pile_loss_rate = calculate_loss_rate(pile.initial_weight, pile.weight)
            item_loss_rate = calculate_loss_rate(item.planned_weight, actual_w) if actual_w > 0 else 0
            item_loss_amount = item.planned_weight - actual_w
            item_abnormal = item_loss_rate > standard_loss_rate * 1.5

            if item_abnormal:
                is_loss_abnormal = True

            total_initial_weight += item.planned_weight
            total_actual_weight += actual_w

            stock_out_item = StockOutItem(
                stock_out_id=stock_out.id,
                grain_type_id=pile.grain_type_id,
                grain_type_name=grain_type.name if grain_type else "",
                grade=pile.grade,
                production_year=pile.production_year,
                origin=pile.origin,
                moisture_content=pile.moisture_content,
                planned_weight=item.planned_weight,
                actual_weight=actual_w,
                initial_weight=pile.initial_weight,
                unit_price=item.unit_price,
                total_price=(item.unit_price or 0) * actual_w if item.unit_price else None,
                warehouse_id=pile.warehouse_id,
                warehouse_name=warehouse.name if warehouse else "",
                grain_pile_id=pile.id,
                grain_pile_code=pile.code,
                position=pile.position,
                intake_date=pile.intake_date,
                storage_days=pile.storage_days,
                quality_score=pile.quality_score,
                loss_rate=float(round_decimal(item_loss_rate, 6)),
                loss_amount=float(round_decimal(item_loss_amount, 4)),
                is_loss_abnormal=item_abnormal,
            )
            db.add(stock_out_item)

        overall_loss_rate = calculate_loss_rate(total_initial_weight, total_actual_weight)
        overall_loss_amount = total_initial_weight - total_actual_weight

        stock_out.actual_loss_rate = float(round_decimal(overall_loss_rate, 6))
        stock_out.loss_amount = float(round_decimal(overall_loss_amount, 4))
        stock_out.is_loss_abnormal = is_loss_abnormal or (overall_loss_rate > standard_loss_rate * 1.5)

        db.commit()
        db.refresh(stock_out)
        return stock_out

    @staticmethod
    def complete_stock_out(
        db: Session,
        stock_out_id: str,
        data: Any,
    ) -> StockOut:
        stock_out = db.query(StockOut).filter(StockOut.id == stock_out_id).first()
        if not stock_out:
            raise NotFoundException("出库单不存在")
        if stock_out.status in ["completed", "cancelled"]:
            raise ConflictException(f"出库单当前状态为{stock_out.status}，无法完成")

        for item in stock_out.items:
            pile = db.query(GrainPile).filter(GrainPile.id == item.grain_pile_id).first()
            if not pile:
                raise NotFoundException(f"粮堆 {item.grain_pile_id} 不存在")
            if pile.weight < item.actual_weight:
                raise BadRequestException(f"粮堆 {pile.code} 重量不足，当前{pile.weight}吨")

        warehouse_updates: Dict[str, float] = {}

        for item in stock_out.items:
            pile = db.query(GrainPile).filter(GrainPile.id == item.grain_pile_id).first()
            if pile:
                pile.weight -= item.actual_weight
                pile.updated_at = datetime.utcnow()
                if pile.weight <= 0.001:
                    pile.weight = 0
                    pile.status = "empty"
                else:
                    pile.status = "partial_out"
                    pile.is_fifo_marked = True

                if pile.warehouse_id not in warehouse_updates:
                    warehouse_updates[pile.warehouse_id] = 0.0
                warehouse_updates[pile.warehouse_id] += item.actual_weight

        for wh_id, out_weight in warehouse_updates.items():
            warehouse = db.query(Warehouse).filter(Warehouse.id == wh_id).first()
            if warehouse:
                warehouse.used_capacity = max(0, warehouse.used_capacity - out_weight)
                warehouse.updated_at = datetime.utcnow()

        stock_out.status = "completed"
        stock_out.completed_at = datetime.utcnow()
        stock_out.updated_at = datetime.utcnow()

        if hasattr(data, "note") and data.note:
            stock_out.remark = (stock_out.remark or "") + f"\n[完成备注]: {data.note}"

        db.commit()
        db.refresh(stock_out)

        if stock_out.is_loss_abnormal and not stock_out.loss_review_id:
            pass

        return stock_out

    @staticmethod
    def create_loss_review(
        db: Session,
        filed_by: str,
        data: Any,
    ) -> LossReview:
        stock_out = db.query(StockOut).filter(StockOut.id == data.stock_out_id).first()
        if not stock_out:
            raise NotFoundException("出库单不存在")

        existing_review = db.query(LossReview).filter(
            and_(
                LossReview.stock_out_id == data.stock_out_id,
                LossReview.status.in_(["pending", "reviewed"]),
            )
        ).first()
        if existing_review:
            raise ConflictException("该出库单已有待处理的损耗复核单")

        standard_loss_rate = stock_out.standard_loss_rate or settings.STANDARD_LOSS_RATE
        actual_loss_rate = stock_out.actual_loss_rate or 0
        excess_rate = max(0, actual_loss_rate - standard_loss_rate)
        total_loss_amount = stock_out.loss_amount or 0
        excess_loss_amount = total_loss_amount - (stock_out.total_weight * standard_loss_rate)
        excess_loss_amount = max(0, excess_loss_amount)

        loss_review = LossReview(
            stock_out_id=data.stock_out_id,
            code=generate_order_no("LR"),
            standard_loss_rate=float(round_decimal(standard_loss_rate, 6)),
            actual_loss_rate=float(round_decimal(actual_loss_rate, 6)),
            excess_rate=float(round_decimal(excess_rate, 6)),
            total_loss_amount=float(round_decimal(total_loss_amount, 4)),
            excess_loss_amount=float(round_decimal(excess_loss_amount, 4)),
            reason=data.reason,
            cause_category=data.cause_category,
            measures=data.measures,
            responsible_person=data.responsible_person,
            status="pending",
            filed_by=filed_by,
            filed_at=datetime.utcnow(),
        )
        db.add(loss_review)
        db.flush()

        stock_out.loss_review_id = loss_review.id
        stock_out.updated_at = datetime.utcnow()

        db.commit()
        db.refresh(loss_review)
        return loss_review

    @staticmethod
    def approve_loss_review(
        db: Session,
        reviewer_id: str,
        review_id: str,
        result: str,
        note: str,
    ) -> LossReview:
        reviewer = db.query(User).filter(User.id == reviewer_id).first()
        if not reviewer:
            raise NotFoundException("审核人不存在")

        user_role_codes = [r.code for r in reviewer.roles]
        if not reviewer.is_superuser and "quality_inspector" not in user_role_codes and "director" not in user_role_codes:
            raise ForbiddenException("无损耗复核权限，需要质检员或粮库主任角色")

        loss_review = db.query(LossReview).filter(LossReview.id == review_id).first()
        if not loss_review:
            raise NotFoundException("损耗复核单不存在")
        if loss_review.status != "pending":
            raise ConflictException(f"复核单当前状态为{loss_review.status}，无法审核")

        loss_review.status = "reviewed"
        loss_review.reviewed_by = reviewer_id
        loss_review.reviewed_at = datetime.utcnow()
        loss_review.review_result = result
        loss_review.review_note = note

        stock_out = db.query(StockOut).filter(StockOut.id == loss_review.stock_out_id).first()
        if stock_out and result == "passed":
            stock_out.is_loss_abnormal = False
            stock_out.updated_at = datetime.utcnow()

        db.commit()
        db.refresh(loss_review)
        return loss_review

    @staticmethod
    def get_stock_in_allocation(
        db: Session,
        items: List[Any],
    ) -> Dict[str, Any]:
        if not items:
            raise BadRequestException("入库明细不能为空")

        all_warehouses = db.query(Warehouse).filter(
            and_(
                Warehouse.status == "normal",
                Warehouse.available_capacity > 0,
            )
        ).all()

        if not all_warehouses:
            return {
                "can_allocate": False,
                "total_available_capacity": 0,
                "suggestions": [],
            }

        total_available = sum(wh.available_capacity for wh in all_warehouses)
        total_required = sum(item.net_weight for item in items)
        can_allocate = total_available >= total_required

        suggestions = []

        for item in items:
            grain_type = db.query(GrainType).filter(GrainType.id == item.grain_type_id).first()
            if not grain_type:
                raise NotFoundException(f"粮食品种 {item.grain_type_id} 不存在")

            if item.warehouse_id:
                target_wh = db.query(Warehouse).filter(Warehouse.id == item.warehouse_id).first()
                if target_wh and target_wh.status == "normal" and target_wh.available_capacity >= item.net_weight:
                    suggestions.append({
                        "grain_type_id": item.grain_type_id,
                        "grain_type_name": item.grain_type_name or grain_type.name,
                        "net_weight": item.net_weight,
                        "suggested_warehouse_id": target_wh.id,
                        "suggested_warehouse_name": target_wh.name,
                        "suggested_warehouse_code": target_wh.code,
                        "available_capacity": target_wh.available_capacity,
                        "allocation_score": 100.0,
                        "reason": "用户指定仓房",
                    })
                    continue

            scored_warehouses = []
            for wh in all_warehouses:
                if wh.available_capacity < item.net_weight:
                    continue

                score = 0.0
                reasons = []

                capacity_ratio = item.net_weight / wh.capacity if wh.capacity > 0 else 0
                if 0.3 <= capacity_ratio <= 0.8:
                    capacity_score = 40
                    reasons.append("容量利用率合理")
                elif 0.1 <= capacity_ratio < 0.3:
                    capacity_score = 25
                    reasons.append("容量利用率偏低")
                elif capacity_ratio > 0.8:
                    capacity_score = 20
                    reasons.append("接近满仓")
                else:
                    capacity_score = 10
                    reasons.append("容量利用率过低")
                score += capacity_score

                existing_piles_same_type = db.query(GrainPile).filter(
                    and_(
                        GrainPile.warehouse_id == wh.id,
                        GrainPile.grain_type_id == item.grain_type_id,
                        GrainPile.status == "stored",
                    )
                ).count()
                if existing_piles_same_type > 0:
                    match_score = 30
                    reasons.append(f"仓房同品种粮堆({existing_piles_same_type}个)便于管理")
                else:
                    match_score = 15
                    reasons.append("仓房无同品种")
                score += match_score

                vent_score = 0
                if wh.ventilation_type in ["mechanical_updraft", "mechanical_downdraft"]:
                    vent_score = 15
                    reasons.append("机械通风条件优")
                elif wh.ventilation_type == "natural_ventilation":
                    vent_score = 8
                    reasons.append("自然通风")
                else:
                    vent_score = 5
                    reasons.append("通风条件一般")

                if wh.has_temperature_control:
                    vent_score += 3
                    reasons.append("具备控温")
                if wh.has_fumigation:
                    vent_score += 2
                    reasons.append("具备熏蒸")
                score += vent_score

                manager = db.query(User).filter(User.id == wh.manager_id).first()
                if manager and manager.latitude and manager.longitude and wh.latitude and wh.longitude:
                    dist = haversine_distance(
                        manager.latitude, manager.longitude,
                        wh.latitude, wh.longitude
                    )
                    if dist <= 1:
                        loc_score = 10
                        reasons.append(f"保管员距离近({dist:.1f}km)")
                    elif dist <= 5:
                        loc_score = 7
                        reasons.append(f"保管员距离适中({dist:.1f}km)")
                    else:
                        loc_score = 4
                        reasons.append(f"保管员距离远({dist:.1f}km)")
                elif manager:
                    loc_score = 8
                    reasons.append("有指定保管员")
                else:
                    loc_score = 3
                    reasons.append("无指定保管员")
                score += loc_score

                scored_warehouses.append({
                    "warehouse": wh,
                    "score": float(round_decimal(score, 2)),
                    "reasons": reasons,
                })

            if not scored_warehouses:
                suggestions.append({
                    "grain_type_id": item.grain_type_id,
                    "grain_type_name": item.grain_type_name or grain_type.name,
                    "net_weight": item.net_weight,
                    "suggested_warehouse_id": None,
                    "suggested_warehouse_name": "",
                    "suggested_warehouse_code": "",
                    "available_capacity": 0,
                    "allocation_score": 0,
                    "reason": "无可用仓房，容量不足",
                })
                can_allocate = False
                continue

            scored_warehouses.sort(key=lambda x: x["score"], reverse=True)
            best = scored_warehouses[0]
            suggestions.append({
                "grain_type_id": item.grain_type_id,
                "grain_type_name": item.grain_type_name or grain_type.name,
                "net_weight": item.net_weight,
                "suggested_warehouse_id": best["warehouse"].id,
                "suggested_warehouse_name": best["warehouse"].name,
                "suggested_warehouse_code": best["warehouse"].code,
                "available_capacity": best["warehouse"].available_capacity,
                "allocation_score": best["score"],
                "reason": "；".join(best["reasons"]),
            })

        return {
            "suggestions": suggestions,
            "can_allocate": can_allocate,
            "total_available_capacity": float(round_decimal(total_available, 4)),
        }
