from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
import random

from app.core.config import settings
from app.core.notification import notification_manager
from app.models.rotation import (
    RotationPlan,
    RotationPlanPile,
    RotationApproval,
    PurchaseSaleTask,
)
from app.models.base_data import GrainPile, GrainType
from app.models.user import User
from app.models.user import Role
from app.utils.common import generate_order_no


APPROVAL_LEVEL_ROLE_MAP = {
    1: "keeper",
    2: "quality_inspector",
    3: "director",
    4: "regulator",
}

APPROVAL_LEVEL_NAME_MAP = {
    1: "保管员审核",
    2: "质检员审核",
    3: "粮库主任审批",
    4: "储备局审批",
}


class RotationService:
    def __init__(self, db: Session):
        self.db = db

    def generate_rotation_suggestions(self) -> List[Dict[str, Any]]:
        grain_types = self.db.query(GrainType).filter(GrainType.is_active == True).all()
        all_suggestions = []

        for grain_type in grain_types:
            rotation_years_days = grain_type.rotation_years * 365
            threshold_80 = rotation_years_days * 0.8

            grain_piles = (
                self.db.query(GrainPile)
                .filter(
                    GrainPile.grain_type_id == grain_type.id,
                    GrainPile.status == "stored",
                    GrainPile.weight > 0,
                )
                .all()
            )

            type_suggestions = []
            total_weight = 0
            need_rotation_weight = 0
            need_rotation_piles = 0

            for pile in grain_piles:
                storage_days = pile.storage_days or 0
                total_weight += pile.weight

                storage_age_ratio = min(storage_days / rotation_years_days, 1.0) if rotation_years_days > 0 else 0

                storage_age_score = 0
                if storage_days >= threshold_80:
                    over_ratio = (storage_days - threshold_80) / (rotation_years_days - threshold_80) if rotation_years_days > threshold_80 else 1
                    storage_age_score = min(over_ratio * 0.4, 0.4)

                quality_drop_rate = 0
                if pile.quality_score is not None and pile.quality_score < 90:
                    quality_drop_rate = (90 - pile.quality_score) / 90
                quality_score = min(quality_drop_rate * 0.3, 0.3)

                base_market = 0.5
                market_fluctuation = random.uniform(-0.1, 0.15)
                market_factor = max(0, min(base_market + market_fluctuation, 1.0))
                market_score = market_factor * 0.3

                suggestion_score = round(storage_age_score + quality_score + market_score, 4)

                reasons = []
                if storage_days >= threshold_80:
                    pct = round(storage_age_ratio * 100, 1)
                    reasons.append(f"存储年限达{pct}%")
                if pile.quality_score is not None and pile.quality_score < 85:
                    reasons.append(f"品质评分{pile.quality_score}偏低")
                if market_factor > 0.6:
                    reasons.append("市场行情有利")

                suggestion_reason = "、".join(reasons) if reasons else "综合评估建议轮换"

                if suggestion_score >= 0.4:
                    priority = "high" if suggestion_score >= 0.7 else "medium" if suggestion_score >= 0.55 else "low"
                    recommended_action = "立即轮换" if suggestion_score >= 0.7 else "计划内轮换" if suggestion_score >= 0.55 else "关注"

                    type_suggestions.append({
                        "grain_pile_id": pile.id,
                        "grain_pile_code": pile.code,
                        "warehouse_id": pile.warehouse_id,
                        "warehouse_name": pile.warehouse.name if pile.warehouse else "",
                        "grain_type_id": grain_type.id,
                        "grain_type_name": grain_type.name,
                        "grade": pile.grade,
                        "production_year": pile.production_year,
                        "current_weight": pile.weight,
                        "intake_date": pile.intake_date,
                        "storage_days": storage_days,
                        "storage_age_ratio": round(storage_age_ratio, 4),
                        "quality_score": pile.quality_score,
                        "quality_drop_rate": round(quality_drop_rate, 4),
                        "market_factor": round(market_factor, 4),
                        "suggestion_score": suggestion_score,
                        "suggestion_reason": suggestion_reason,
                        "recommended_action": recommended_action,
                        "priority_level": priority,
                    })
                    need_rotation_weight += pile.weight
                    need_rotation_piles += 1

            type_suggestions.sort(key=lambda x: x["suggestion_score"], reverse=True)

            all_suggestions.append({
                "grain_type_id": grain_type.id,
                "grain_type_name": grain_type.name,
                "total_piles": len(grain_piles),
                "total_weight": round(total_weight, 2),
                "need_rotation_piles": need_rotation_piles,
                "need_rotation_weight": round(need_rotation_weight, 2),
                "suggestions": type_suggestions,
            })

        return all_suggestions

    def check_approval_timeout(self, timeout_hours: int = 48) -> List[RotationApproval]:
        now = datetime.utcnow()
        timeout_delta = timedelta(hours=timeout_hours)

        pending_approvals = (
            self.db.query(RotationApproval)
            .filter(RotationApproval.status == "pending")
            .all()
        )

        timeout_approvals = []
        for approval in pending_approvals:
            start_time = approval.assigned_at or approval.created_at
            if start_time and (now - start_time) > timeout_delta:
                approval.reminded_count = (approval.reminded_count or 0) + 1
                approval.last_reminded_at = now
                timeout_approvals.append(approval)

                rotation_plan = self.db.query(RotationPlan).filter(
                    RotationPlan.id == approval.rotation_plan_id
                ).first()

                approver_name = ""
                if approval.approver:
                    approver_name = approval.approver.real_name
                    import asyncio
                    try:
                        loop = asyncio.get_event_loop()
                        if loop.is_running():
                            asyncio.ensure_future(notification_manager.create_notification(
                                user_ids=[approval.approver_id],
                                title=f"【催办】轮换计划审批超时",
                                content=f"轮换计划 {rotation_plan.code if rotation_plan else ''} 审批已超时，请尽快处理！",
                                notification_type="rotation",
                                related_id=approval.rotation_plan_id,
                                related_type="rotation_approval",
                                priority="urgent",
                            ))
                    except Exception:
                        pass

                if rotation_plan:
                    import asyncio
                    try:
                        loop = asyncio.get_event_loop()
                        if loop.is_running():
                            asyncio.ensure_future(notification_manager.notify_rotation(
                                rotation_id=rotation_plan.id,
                                title="审批超时催办",
                                content=f"计划 {rotation_plan.code} 在{approval.level_name}环节超时，审批人：{approver_name}",
                            ))
                    except Exception:
                        pass

        self.db.commit()
        return timeout_approvals

    def create_approval_chain(self, rotation_plan_id: str) -> List[RotationApproval]:
        existing = self.db.query(RotationApproval).filter(
            RotationApproval.rotation_plan_id == rotation_plan_id
        ).first()
        if existing:
            return self.db.query(RotationApproval).filter(
                RotationApproval.rotation_plan_id == rotation_plan_id
            ).order_by(RotationApproval.level).all()

        approvals = []
        for level in range(1, 5):
            role_code = APPROVAL_LEVEL_ROLE_MAP[level]
            role_name = APPROVAL_LEVEL_NAME_MAP[level]
            approval = RotationApproval(
                rotation_plan_id=rotation_plan_id,
                level=level,
                role_name=role_name,
                status="pending",
            )
            approvals.append(approval)
            self.db.add(approval)

        self.db.commit()
        for approval in approvals:
            self.db.refresh(approval)
        return approvals

    def _get_user_by_role(self, role_code: str) -> Optional[User]:
        user = (
            self.db.query(User)
            .join(User.roles)
            .filter(
                User.is_active == True,
                Role.code == role_code,
            )
            .first()
        )
        return user

    def process_approval(
        self,
        approval_id: str,
        approver_id: str,
        action: str,
        note: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        approval = self.db.query(RotationApproval).filter(
            RotationApproval.id == approval_id
        ).first()
        if not approval:
            return {"success": False, "message": "审批记录不存在"}

        if approval.status != "pending":
            return {"success": False, "message": "该审批已处理"}

        if approval.approver_id and approval.approver_id != approver_id:
            return {"success": False, "message": "您不是该环节的审批人"}

        role_code = APPROVAL_LEVEL_ROLE_MAP.get(approval.level)
        if role_code:
            approver = self.db.query(User).filter(User.id == approver_id).first()
            if approver:
                approver_roles = [r.code for r in approver.roles]
                if role_code not in approver_roles and "superadmin" not in approver_roles:
                    return {"success": False, "message": f"需要{approval.role_name}角色权限"}

        rotation_plan = self.db.query(RotationPlan).filter(
            RotationPlan.id == approval.rotation_plan_id
        ).first()
        if not rotation_plan:
            return {"success": False, "message": "轮换计划不存在"}

        now = datetime.utcnow()

        if action == "approve":
            approval.status = "approved"
            approval.approver_id = approver_id
            approval.approval_note = note
            approval.approved_at = now

            next_level = approval.level + 1
            if next_level <= 4:
                next_approval = self.db.query(RotationApproval).filter(
                    RotationApproval.rotation_plan_id == rotation_plan.id,
                    RotationApproval.level == next_level,
                ).first()
                if next_approval:
                    next_role_code = APPROVAL_LEVEL_ROLE_MAP.get(next_level)
                    next_approver = self._get_user_by_role(next_role_code) if next_role_code else None
                    if next_approver:
                        next_approval.approver_id = next_approver.id
                    next_approval.assigned_at = now

                rotation_plan.current_approval_level = next_level
                rotation_plan.status = "approving"

                if next_approver:
                    import asyncio
                    try:
                        loop = asyncio.get_event_loop()
                        if loop.is_running():
                            asyncio.ensure_future(notification_manager.create_notification(
                                user_ids=[next_approver.id],
                                title=f"【审批】轮换计划待{APPROVAL_LEVEL_NAME_MAP[next_level]}",
                                content=f"计划 {rotation_plan.code} 等待您审批",
                                notification_type="rotation",
                                related_id=rotation_plan.id,
                                related_type="rotation_plan",
                                priority="high",
                            ))
                    except Exception:
                        pass
            else:
                rotation_plan.status = "approved"
                rotation_plan.current_approval_level = 4
                self.generate_purchase_sale_tasks(rotation_plan.id)

                import asyncio
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        asyncio.ensure_future(notification_manager.notify_rotation(
                            rotation_id=rotation_plan.id,
                            title="轮换计划审批通过",
                            content=f"计划 {rotation_plan.code} 已通过全部审批，可开始执行",
                        ))
                except Exception:
                    pass

        elif action == "reject":
            approval.status = "rejected"
            approval.approver_id = approver_id
            approval.approval_note = note
            approval.rejection_reason = reason
            approval.rejected_at = now

            rotation_plan.status = "draft"
            rotation_plan.current_approval_level = 0

            all_approvals = self.db.query(RotationApproval).filter(
                RotationApproval.rotation_plan_id == rotation_plan.id
            ).all()
            for ap in all_approvals:
                if ap.level > approval.level:
                    ap.status = "pending"
                    ap.approver_id = None
                    ap.assigned_at = None
                    ap.approval_note = None
                    ap.rejection_reason = None
                    ap.approved_at = None
                    ap.rejected_at = None

            if rotation_plan.created_by:
                import asyncio
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        asyncio.ensure_future(notification_manager.create_notification(
                            user_ids=[rotation_plan.created_by],
                            title=f"【驳回】轮换计划被驳回",
                            content=f"计划 {rotation_plan.code} 在{approval.level_name}被驳回，原因：{reason or note or '无'}",
                            notification_type="rotation",
                            related_id=rotation_plan.id,
                            related_type="rotation_plan",
                            priority="high",
                        ))
                except Exception:
                    pass
        else:
            return {"success": False, "message": "无效的操作类型"}

        self.db.commit()
        self.db.refresh(rotation_plan)
        self.db.refresh(approval)

        return {
            "success": True,
            "rotation_plan": rotation_plan,
            "approval": approval,
        }

    def generate_purchase_sale_tasks(self, rotation_plan_id: str) -> List[PurchaseSaleTask]:
        rotation_plan = self.db.query(RotationPlan).filter(
            RotationPlan.id == rotation_plan_id
        ).first()
        if not rotation_plan:
            return []

        existing_tasks = self.db.query(PurchaseSaleTask).filter(
            PurchaseSaleTask.rotation_plan_id == rotation_plan_id
        ).all()
        if existing_tasks:
            return existing_tasks

        tasks = []

        sale_task = PurchaseSaleTask(
            code=generate_order_no("SALE"),
            rotation_plan_id=rotation_plan_id,
            type="sale",
            name=f"{rotation_plan.name}-销售出库",
            grain_type_id=rotation_plan.grain_type_id,
            grain_type_name=rotation_plan.grain_type_name,
            quantity=rotation_plan.total_out_amount,
            completed_quantity=0,
            unit_price=rotation_plan.market_price_estimation,
            total_amount=(rotation_plan.market_price_estimation or 0) * rotation_plan.total_out_amount,
            start_date=rotation_plan.estimated_start_date,
            deadline=rotation_plan.estimated_end_date,
            status="pending",
            created_by=rotation_plan.created_by,
        )
        tasks.append(sale_task)
        self.db.add(sale_task)

        purchase_task = PurchaseSaleTask(
            code=generate_order_no("PUR"),
            rotation_plan_id=rotation_plan_id,
            type="purchase",
            name=f"{rotation_plan.name}-采购补库",
            grain_type_id=rotation_plan.grain_type_id,
            grain_type_name=rotation_plan.grain_type_name,
            quantity=rotation_plan.total_in_amount,
            completed_quantity=0,
            unit_price=rotation_plan.market_price_estimation,
            total_amount=(rotation_plan.market_price_estimation or 0) * rotation_plan.total_in_amount,
            start_date=rotation_plan.estimated_start_date,
            deadline=rotation_plan.estimated_end_date,
            status="pending",
            created_by=rotation_plan.created_by,
        )
        tasks.append(purchase_task)
        self.db.add(purchase_task)

        self.db.commit()
        for task in tasks:
            self.db.refresh(task)
        return tasks

    def submit_for_approval(self, rotation_plan_id: str, submitter_id: str) -> Dict[str, Any]:
        rotation_plan = self.db.query(RotationPlan).filter(
            RotationPlan.id == rotation_plan_id
        ).first()
        if not rotation_plan:
            return {"success": False, "message": "轮换计划不存在"}

        if rotation_plan.status not in ["draft", "rejected"]:
            return {"success": False, "message": "当前状态不可提交审批"}

        approvals = self.create_approval_chain(rotation_plan_id)
        for approval in approvals:
            if approval.status != "pending":
                approval.status = "pending"
                approval.approver_id = None
                approval.assigned_at = None
                approval.approval_note = None
                approval.rejection_reason = None
                approval.approved_at = None
                approval.rejected_at = None

        first_approval = approvals[0] if approvals else None
        if first_approval:
            first_role_code = APPROVAL_LEVEL_ROLE_MAP.get(1)
            first_approver = self._get_user_by_role(first_role_code) if first_role_code else None
            if first_approver:
                first_approval.approver_id = first_approver.id
            first_approval.assigned_at = datetime.utcnow()

        rotation_plan.status = "awaiting_approval"
        rotation_plan.current_approval_level = 1

        self.db.commit()
        self.db.refresh(rotation_plan)

        if first_approver:
            import asyncio
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.ensure_future(notification_manager.create_notification(
                        user_ids=[first_approver.id],
                        title="【审批】轮换计划待审核",
                        content=f"计划 {rotation_plan.code} 已提交，等待您的{APPROVAL_LEVEL_NAME_MAP[1]}",
                        notification_type="rotation",
                        related_id=rotation_plan.id,
                        related_type="rotation_plan",
                        priority="high",
                    ))
            except Exception:
                pass

        return {"success": True, "rotation_plan": rotation_plan}

    def get_pending_approvals(self, user_id: str) -> List[RotationApproval]:
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user:
            return []

        user_role_codes = [r.code for r in user.roles]

        pending_approvals = (
            self.db.query(RotationApproval)
            .join(RotationPlan, RotationApproval.rotation_plan_id == RotationPlan.id)
            .filter(RotationApproval.status == "pending")
            .all()
        )

        result = []
        for approval in pending_approvals:
            role_code = APPROVAL_LEVEL_ROLE_MAP.get(approval.level)
            if role_code in user_role_codes or "superadmin" in user_role_codes:
                if approval.approver_id is None or approval.approver_id == user_id:
                    result.append(approval)

        return result
