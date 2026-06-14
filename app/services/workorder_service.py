import logging
from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import and_, func

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.user import User, Role
from app.models.warning_workorder import Warning, Workorder, WorkorderRecord
from app.models.base_data import Warehouse, GrainPile, GrainRecord
from app.utils.common import generate_order_no, haversine_distance

logger = logging.getLogger(__name__)


class WorkorderService:
    def __init__(self, db: Session):
        self.db = db

    def create_workorder(self, data: Dict[str, Any]) -> Workorder:
        code = generate_order_no("WO")

        workorder = Workorder(
            code=code,
            type=data.get("type", "other"),
            subtype=data.get("subtype"),
            priority=data.get("priority", "normal"),
            title=data.get("title"),
            description=data.get("description"),
            warehouse_id=data.get("warehouse_id"),
            grain_pile_id=data.get("grain_pile_id"),
            location=data.get("location"),
            latitude=data.get("latitude"),
            longitude=data.get("longitude"),
            warning_id=data.get("warning_id"),
            assigned_keeper_id=data.get("assigned_keeper_id"),
            issue_category=data.get("issue_category"),
            expected_finish_at=data.get("expected_finish_at"),
            created_by=data.get("created_by"),
            status="pending",
        )

        if data.get("assigned_keeper_id"):
            workorder.status = "assigned"

        self.db.add(workorder)
        self.db.commit()
        self.db.refresh(workorder)

        if data.get("assigned_keeper_id"):
            record = WorkorderRecord(
                workorder_id=workorder.id,
                action="create_assign",
                record_type="status",
                handled_by=data.get("created_by"),
                before_status="pending",
                after_status="assigned",
                description="工单创建并自动派单",
            )
        else:
            record = WorkorderRecord(
                workorder_id=workorder.id,
                action="create",
                record_type="status",
                handled_by=data.get("created_by"),
                before_status=None,
                after_status="pending",
                description="工单创建，等待派单",
            )
        self.db.add(record)
        self.db.commit()

        return workorder

    def create_workorder_from_warning(self, warning: Warning, creator_id: str) -> Workorder:
        priority_map = {
            "notice": "low",
            "warning": "normal",
            "urgent": "high",
            "critical": "urgent",
        }

        nearest_keeper = self.find_nearest_keeper(
            warehouse_id=warning.warehouse_id,
            latitude=warning.grain_pile.warehouse.latitude if warning.grain_pile and warning.grain_pile.warehouse else None,
            longitude=warning.grain_pile.warehouse.longitude if warning.grain_pile and warning.grain_pile.warehouse else None,
        )

        data = {
            "type": warning.type,
            "subtype": warning.subtype,
            "priority": priority_map.get(warning.level, "normal"),
            "title": f"[预警处理] {warning.title}",
            "description": f"由预警 {warning.code} 生成\n{warning.description or ''}",
            "warehouse_id": warning.warehouse_id,
            "grain_pile_id": warning.grain_pile_id,
            "location": warning.location,
            "latitude": warning.grain_pile.warehouse.latitude if warning.grain_pile and warning.grain_pile.warehouse else None,
            "longitude": warning.grain_pile.warehouse.longitude if warning.grain_pile and warning.grain_pile.warehouse else None,
            "warning_id": warning.id,
            "assigned_keeper_id": nearest_keeper.id if nearest_keeper else None,
            "issue_category": warning.subtype or warning.type,
            "created_by": creator_id,
        }

        return self.create_workorder(data)

    def find_nearest_keeper(
        self,
        warehouse_id: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
    ) -> Optional[User]:
        warehouse = self.db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
        if not warehouse:
            return None

        target_lat = latitude if latitude is not None else warehouse.latitude
        target_lon = longitude if longitude is not None else warehouse.longitude

        keepers = self.db.query(User).join(User.roles).filter(
            User.is_active == True,
            Role.code == "keeper",
        ).all()

        if not keepers:
            return None

        keeper_distances = []
        for keeper in keepers:
            if target_lat is not None and target_lon is not None and keeper.latitude is not None and keeper.longitude is not None:
                dist = haversine_distance(target_lat, target_lon, keeper.latitude, keeper.longitude)
            else:
                dist = float("inf")

            incomplete_count = self.db.query(Workorder).filter(
                Workorder.assigned_keeper_id == keeper.id,
                Workorder.status.in_(["pending", "assigned", "in_progress"]),
            ).count()

            keeper_distances.append((keeper, dist, incomplete_count))

        keeper_distances.sort(key=lambda x: (x[1], x[2]))

        return keeper_distances[0][0] if keeper_distances else None

    def check_response_timeout(self, response_hours: int) -> List[Workorder]:
        timeout_threshold = datetime.utcnow() - timedelta(hours=response_hours)
        timeout_workorders = self.db.query(Workorder).filter(
            Workorder.status.in_(["pending", "assigned"]),
            Workorder.first_response_at == None,
            Workorder.created_at <= timeout_threshold,
        ).all()

        escalated = []
        for workorder in timeout_workorders:
            old_priority = workorder.priority
            priority_upgrade = {
                "low": "normal",
                "normal": "high",
                "high": "urgent",
                "urgent": "urgent",
            }
            workorder.priority = priority_upgrade.get(old_priority, "high")

            record = WorkorderRecord(
                workorder_id=workorder.id,
                action="timeout_escalate",
                record_type="status",
                handled_by="system",
                before_status=workorder.status,
                after_status=workorder.status,
                description=f"响应超时（超过{response_hours}小时），优先级从 {old_priority} 升级为 {workorder.priority}",
            )
            self.db.add(record)
            escalated.append(workorder)

        self.db.commit()

        if escalated:
            import asyncio
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.ensure_future(self._notify_timeout_escalation(escalated))
                else:
                    loop.run_until_complete(self._notify_timeout_escalation(escalated))
            except Exception as e:
                logger.error(f"发送超时升级通知失败: {e}")

        return escalated

    async def _notify_timeout_escalation(self, workorders: List[Workorder]):
        from app.core.notification import notification_manager

        directors = self.db.query(User).join(User.roles).filter(
            User.is_active == True,
            Role.code == "director",
        ).all()
        director_ids = [str(d.id) for d in directors]

        for workorder in workorders:
            await notification_manager.create_notification(
                user_ids=director_ids,
                title="工单响应超时告警",
                content=f"工单 {workorder.code} ({workorder.title}) 响应超时，优先级已升级为 {workorder.priority}，请及时处理",
                notification_type="urgent",
                related_id=workorder.id,
                related_type="workorder",
                priority="urgent",
            )
            if workorder.assigned_keeper_id:
                await notification_manager.create_notification(
                    user_ids=[str(workorder.assigned_keeper_id)],
                    title="工单响应超时提醒",
                    content=f"您负责的工单 {workorder.code} ({workorder.title}) 已响应超时，请尽快处理",
                    notification_type="warning",
                    related_id=workorder.id,
                    related_type="workorder",
                    priority="high",
                )

    def check_stubborn_issues(self, days: int = 30) -> List[Workorder]:
        since_date = datetime.utcnow() - timedelta(days=days)

        results = self.db.query(
            Workorder.grain_pile_id,
            Workorder.issue_category,
            func.count(Workorder.id).label("count"),
        ).filter(
            Workorder.status == "completed",
            Workorder.completed_at >= since_date,
            Workorder.grain_pile_id.isnot(None),
            Workorder.issue_category.isnot(None),
        ).group_by(
            Workorder.grain_pile_id,
            Workorder.issue_category,
        ).having(
            func.count(Workorder.id) >= 3,
        ).all()

        stubborn_workorders = []
        for grain_pile_id, issue_category, count in results:
            workorders = self.db.query(Workorder).filter(
                Workorder.grain_pile_id == grain_pile_id,
                Workorder.issue_category == issue_category,
                Workorder.is_stubborn == False,
            ).order_by(Workorder.created_at.desc()).all()

            for workorder in workorders:
                workorder.is_stubborn = True
                if not workorder.stubborn_notified:
                    workorder.stubborn_notified = True
                stubborn_workorders.append(workorder)

                record = WorkorderRecord(
                    workorder_id=workorder.id,
                    action="mark_stubborn_auto",
                    record_type="status",
                    handled_by="system",
                    before_status=workorder.status,
                    after_status=workorder.status,
                    description=f"系统自动标记为顽固隐患：{days}天内同一问题出现{count}次",
                )
                self.db.add(record)

        self.db.commit()

        if stubborn_workorders:
            import asyncio
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.ensure_future(self._notify_stubborn_issues(stubborn_workorders))
                else:
                    loop.run_until_complete(self._notify_stubborn_issues(stubborn_workorders))
            except Exception as e:
                logger.error(f"发送顽固隐患通知失败: {e}")

        return stubborn_workorders

    async def _notify_stubborn_issues(self, workorders: List[Workorder]):
        from app.core.notification import notification_manager

        directors = self.db.query(User).join(User.roles).filter(
            User.is_active == True,
            Role.code == "director",
        ).all()
        director_ids = [str(d.id) for d in directors]

        seen = set()
        for workorder in workorders:
            key = (workorder.grain_pile_id, workorder.issue_category)
            if key in seen:
                continue
            seen.add(key)

            grain_pile = self.db.query(GrainPile).filter(GrainPile.id == workorder.grain_pile_id).first()
            grain_pile_code = grain_pile.code if grain_pile else "未知"

            await notification_manager.create_notification(
                user_ids=director_ids,
                title="顽固隐患自动检测告警",
                content=f"粮堆 {grain_pile_code} 的 {workorder.issue_category} 问题在30天内多次出现，已自动标记为顽固隐患，请重点关注并制定专项方案",
                notification_type="urgent",
                related_id=workorder.id,
                related_type="workorder",
                priority="urgent",
            )

    def complete_workorder(
        self,
        workorder_id: str,
        keeper_id: str,
        data: Dict[str, Any],
    ) -> Workorder:
        workorder = self.db.query(Workorder).filter(Workorder.id == workorder_id).first()
        if not workorder:
            raise ValueError("工单不存在")

        old_status = workorder.status
        workorder.status = "pending_review"
        workorder.completed_at = datetime.utcnow()

        record = WorkorderRecord(
            workorder_id=workorder.id,
            action="complete",
            record_type="status",
            handled_by=keeper_id,
            before_status=old_status,
            after_status="pending_review",
            description=f"完成处理: {data.get('description', '')}\n结果: {data.get('result', 'resolved')}",
            temperature=data.get("temperature"),
            humidity=data.get("humidity"),
            moisture_content=data.get("moisture_content"),
            pest_count=data.get("pest_count"),
            attachments=data.get("attachments"),
        )
        self.db.add(record)

        if workorder.warning_id:
            warning = self.db.query(Warning).filter(Warning.id == workorder.warning_id).first()
            if warning and warning.status != "resolved":
                warning.status = "resolved"
                warning.resolved_at = datetime.utcnow()
                warning.resolved_by = keeper_id
                warning.resolution_note = data.get("description", "")

        if workorder.grain_pile_id and (data.get("temperature") or data.get("humidity") or data.get("moisture_content")):
            grain_pile = self.db.query(GrainPile).filter(GrainPile.id == workorder.grain_pile_id).first()
            if grain_pile:
                grain_record = GrainRecord(
                    grain_pile_id=grain_pile.id,
                    record_type="inspection",
                    record_date=datetime.utcnow(),
                    temperature=data.get("temperature"),
                    humidity=data.get("humidity"),
                    moisture_content=data.get("moisture_content"),
                    pest_count=data.get("pest_count", 0),
                    operator_id=keeper_id,
                    remark=f"工单 {workorder.code} 处理后检测数据",
                )
                self.db.add(grain_record)

                if data.get("temperature") is not None:
                    pass
                if data.get("moisture_content") is not None:
                    grain_pile.moisture_content = data["moisture_content"]

        self.db.commit()
        self.db.refresh(workorder)

        return workorder
