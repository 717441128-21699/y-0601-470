import logging
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import and_, func, or_

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.user import User, Role
from app.models.base_data import GrainType, Warehouse, GrainPile, SafetyStock
from app.models.stock import ReplenishmentRequest
from app.utils.common import generate_order_no

logger = logging.getLogger(__name__)


class InventoryService:
    def __init__(self, db: Session):
        self.db = db

    def _calculate_warehouse_stock(self, warehouse_id: str, grain_type_id: Optional[str] = None) -> Dict[str, float]:
        query = self.db.query(
            GrainPile.grain_type_id,
            func.sum(GrainPile.weight).label("total_weight"),
        ).filter(
            GrainPile.warehouse_id == warehouse_id,
            GrainPile.status.in_(["stored", "partial_out"]),
        )
        if grain_type_id:
            query = query.filter(GrainPile.grain_type_id == grain_type_id)

        results = query.group_by(GrainPile.grain_type_id).all()
        return {str(r.grain_type_id): float(r.total_weight or 0) for r in results}

    def check_safety_stock(self) -> List[ReplenishmentRequest]:
        safety_stocks = self.db.query(SafetyStock).options(
            SafetyStock.warehouse,
            SafetyStock.grain_type,
        ).all()

        created_requests = []

        for ss in safety_stocks:
            current_stock_map = self._calculate_warehouse_stock(ss.warehouse_id, ss.grain_type_id)
            current_stock = current_stock_map.get(str(ss.grain_type_id), 0.0)
            ss.current_quantity = current_stock

            if current_stock < ss.warning_quantity:
                existing = self.db.query(ReplenishmentRequest).filter(
                    ReplenishmentRequest.warehouse_id == ss.warehouse_id,
                    ReplenishmentRequest.grain_type_id == ss.grain_type_id,
                    ReplenishmentRequest.status.in_(["pending", "reviewing", "approved"]),
                ).first()

                if existing:
                    continue

                shortage = ss.warning_quantity - current_stock
                recommended = max(shortage, ss.min_quantity * 0.5)

                if current_stock < ss.min_quantity:
                    urgency = "urgent"
                elif current_stock < ss.warning_quantity * 0.7:
                    urgency = "high"
                else:
                    urgency = "normal"

                code = generate_order_no("RR")
                request = ReplenishmentRequest(
                    code=code,
                    grain_type_id=ss.grain_type_id,
                    grain_type_name=ss.grain_type.name if ss.grain_type else None,
                    warehouse_id=ss.warehouse_id,
                    warehouse_name=ss.warehouse.name if ss.warehouse else None,
                    current_stock=current_stock,
                    safety_stock=ss.warning_quantity,
                    shortage_amount=shortage,
                    recommended_amount=recommended,
                    requested_amount=recommended,
                    urgency=urgency,
                    expected_date=datetime.utcnow() + timedelta(days=7),
                    reason=f"当前库存 {current_stock:.2f} 吨低于安全库存预警线 {ss.warning_quantity:.2f} 吨，短缺 {shortage:.2f} 吨",
                    status="pending",
                    trigger_type="auto",
                    created_by=None,
                )
                self.db.add(request)
                created_requests.append(request)

        self.db.commit()

        for req in created_requests:
            self.db.refresh(req)

        if created_requests:
            import asyncio
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.ensure_future(self._notify_stock_alerts(created_requests))
                else:
                    loop.run_until_complete(self._notify_stock_alerts(created_requests))
            except Exception as e:
                logger.error(f"发送库存告警通知失败: {e}")

        return created_requests

    async def _notify_stock_alerts(self, requests: List[ReplenishmentRequest]):
        from app.core.notification import notification_manager

        target_users = self.db.query(User).join(User.roles).filter(
            User.is_active == True,
            Role.code.in_(["director", "purchaser", "regulator"]),
        ).all()
        user_ids = [str(u.id) for u in target_users]

        for req in requests:
            await notification_manager.create_notification(
                user_ids=user_ids,
                title="库存安全预警",
                content=f"{req.warehouse_name} - {req.grain_type_name} 当前库存 {req.current_stock:.2f} 吨，低于安全线 {req.safety_stock:.2f} 吨，已自动生成补库申请 {req.code}",
                notification_type="stock_alert",
                related_id=req.id,
                related_type="replenishment",
                priority=req.urgency,
            )

            await notification_manager.broadcast_stock_alert(
                grain_type=req.grain_type_name or "未知品种",
                current_stock=req.current_stock,
                safety_stock=req.safety_stock,
            )

    def get_inventory_summary(
        self,
        warehouse_id: Optional[str] = None,
        grain_type_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        query = self.db.query(GrainPile).filter(
            GrainPile.status.in_(["stored", "partial_out"]),
        )

        if warehouse_id:
            query = query.filter(GrainPile.warehouse_id == warehouse_id)
        if grain_type_id:
            query = query.filter(GrainPile.grain_type_id == grain_type_id)

        grain_piles = query.options(
            GrainPile.warehouse,
            GrainPile.grain_type,
        ).all()

        total_weight = sum(p.weight for p in grain_piles)

        by_grain_type: Dict[str, Dict[str, Any]] = {}
        by_warehouse: Dict[str, Dict[str, Any]] = {}

        for pile in grain_piles:
            gt_key = str(pile.grain_type_id)
            if gt_key not in by_grain_type:
                by_grain_type[gt_key] = {
                    "grain_type_id": pile.grain_type_id,
                    "grain_type_name": pile.grain_type.name if pile.grain_type else "未知",
                    "total_weight": 0.0,
                    "pile_count": 0,
                }
            by_grain_type[gt_key]["total_weight"] += pile.weight
            by_grain_type[gt_key]["pile_count"] += 1

            wh_key = str(pile.warehouse_id)
            if wh_key not in by_warehouse:
                by_warehouse[wh_key] = {
                    "warehouse_id": pile.warehouse_id,
                    "warehouse_name": pile.warehouse.name if pile.warehouse else "未知",
                    "total_weight": 0.0,
                    "pile_count": 0,
                    "capacity": pile.warehouse.capacity if pile.warehouse else 0,
                    "used_capacity": pile.warehouse.used_capacity if pile.warehouse else 0,
                }
            by_warehouse[wh_key]["total_weight"] += pile.weight
            by_warehouse[wh_key]["pile_count"] += 1

        now = datetime.utcnow()
        expired_pile_count = 0
        for pile in grain_piles:
            if pile.grain_type and pile.intake_date:
                storage_years = (now - pile.intake_date).days / 365.25
                if storage_years > pile.grain_type.rotation_years:
                    expired_pile_count += 1

        below_safety_count = 0
        ss_query = self.db.query(SafetyStock)
        if warehouse_id:
            ss_query = ss_query.filter(SafetyStock.warehouse_id == warehouse_id)
        if grain_type_id:
            ss_query = ss_query.filter(SafetyStock.grain_type_id == grain_type_id)

        for ss in ss_query.all():
            stock_map = self._calculate_warehouse_stock(ss.warehouse_id, ss.grain_type_id)
            current = stock_map.get(str(ss.grain_type_id), 0.0)
            if current < ss.warning_quantity:
                below_safety_count += 1

        return {
            "total_weight": round(total_weight, 2),
            "total_pile_count": len(grain_piles),
            "by_grain_type": list(by_grain_type.values()),
            "by_warehouse": list(by_warehouse.values()),
            "expired_pile_count": expired_pile_count,
            "below_safety_stock_count": below_safety_count,
            "generated_at": now,
        }

    def get_grain_piles_needing_rotation(self) -> List[Dict[str, Any]]:
        now = datetime.utcnow()
        quality_threshold = 70.0

        piles = self.db.query(GrainPile).options(
            GrainPile.warehouse,
            GrainPile.grain_type,
        ).filter(
            GrainPile.status.in_(["stored", "partial_out"]),
        ).all()

        needing_rotation = []

        for pile in piles:
            if not pile.grain_type:
                continue

            reasons = []
            rotation_score = 0.0
            storage_days = (now - pile.intake_date).days if pile.intake_date else 0
            storage_years_ratio = 0.0

            if pile.intake_date and pile.grain_type.rotation_years > 0:
                max_storage_days = pile.grain_type.rotation_years * 365.25
                storage_years_ratio = storage_days / max_storage_days
                if storage_years_ratio >= 0.8:
                    reasons.append(f"存储年限已达 {storage_years_ratio * 100:.1f}%（{storage_days}天 / {int(max_storage_days)}天）")
                    rotation_score += min(storage_years_ratio, 1.5) * 50

            if pile.quality_score is not None and pile.quality_score < quality_threshold:
                reasons.append(f"品质评分 {pile.quality_score:.1f} 低于阈值 {quality_threshold}")
                quality_factor = (quality_threshold - pile.quality_score) / quality_threshold
                rotation_score += quality_factor * 50

            if pile.loss_rate and pile.loss_rate > settings.STANDARD_LOSS_RATE * 2:
                reasons.append(f"损耗率 {pile.loss_rate * 100:.3f}% 异常偏高")
                rotation_score += 20

            if not reasons:
                continue

            urgency = "low"
            if rotation_score >= 70:
                urgency = "urgent"
            elif rotation_score >= 40:
                urgency = "high"
            elif rotation_score >= 20:
                urgency = "normal"

            needing_rotation.append({
                "grain_pile_id": pile.id,
                "grain_pile_code": pile.code,
                "warehouse_id": pile.warehouse_id,
                "warehouse_name": pile.warehouse.name if pile.warehouse else None,
                "grain_type_id": pile.grain_type_id,
                "grain_type_name": pile.grain_type.name if pile.grain_type else None,
                "weight": pile.weight,
                "initial_weight": pile.initial_weight,
                "grade": pile.grade,
                "production_year": pile.production_year,
                "intake_date": pile.intake_date,
                "storage_days": storage_days,
                "storage_years_ratio": round(storage_years_ratio, 4),
                "quality_score": pile.quality_score,
                "loss_rate": round(pile.loss_rate, 6),
                "rotation_score": round(rotation_score, 2),
                "urgency": urgency,
                "reasons": reasons,
                "position": pile.position,
                "estimated_loss_amount": round((pile.initial_weight - pile.weight), 2),
            })

        needing_rotation.sort(key=lambda x: x["rotation_score"], reverse=True)

        return needing_rotation
