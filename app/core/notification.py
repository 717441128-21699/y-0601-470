from typing import Dict, List, Any, Optional
from datetime import datetime
import json
from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session
from app.core.database import SessionLocal
from app.models.notification import Notification
from app.models.user import User


class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, List[WebSocket]] = {}

    async def connect(self, user_id: str, websocket: WebSocket):
        await websocket.accept()
        if user_id not in self.active_connections:
            self.active_connections[user_id] = []
        self.active_connections[user_id].append(websocket)

    def disconnect(self, user_id: str, websocket: WebSocket):
        if user_id in self.active_connections:
            self.active_connections[user_id].remove(websocket)
            if not self.active_connections[user_id]:
                del self.active_connections[user_id]

    async def send_personal_message(self, user_id: str, message: Dict[str, Any]):
        if user_id in self.active_connections:
            message_str = json.dumps(message, ensure_ascii=False, default=str)
            for connection in self.active_connections[user_id]:
                try:
                    await connection.send_text(message_str)
                except Exception:
                    pass

    async def send_broadcast(self, message: Dict[str, Any]):
        message_str = json.dumps(message, ensure_ascii=False, default=str)
        for user_id in list(self.active_connections.keys()):
            for connection in self.active_connections[user_id]:
                try:
                    await connection.send_text(message_str)
                except Exception:
                    pass

    async def send_to_roles(self, role_names: List[str], message: Dict[str, Any]):
        db: Session = SessionLocal()
        try:
            users = db.query(User).join(User.roles).filter(
                User.is_active == True,
                User.roles.any(name__in=role_names)
            ).all()
            user_ids = [str(u.id) for u in users]
        finally:
            db.close()

        for user_id in user_ids:
            await self.send_personal_message(user_id, message)


class NotificationManager:
    def __init__(self):
        self.manager = ConnectionManager()

    async def websocket_endpoint(self, websocket: WebSocket, user_id: str):
        await self.manager.connect(user_id, websocket)
        try:
            while True:
                data = await websocket.receive_text()
                try:
                    msg_data = json.loads(data)
                    if msg_data.get("type") == "ping":
                        await websocket.send_text(json.dumps({"type": "pong", "timestamp": str(datetime.now())}))
                except Exception:
                    pass
        except WebSocketDisconnect:
            self.manager.disconnect(user_id, websocket)

    async def create_notification(
        self,
        user_ids: List[str],
        title: str,
        content: str,
        notification_type: str = "info",
        related_id: Optional[str] = None,
        related_type: Optional[str] = None,
        priority: str = "normal",
    ) -> None:
        db: Session = SessionLocal()
        try:
            for user_id in user_ids:
                notification = Notification(
                    user_id=user_id,
                    title=title,
                    content=content,
                    type=notification_type,
                    related_id=related_id,
                    related_type=related_type,
                    priority=priority,
                    is_read=False,
                )
                db.add(notification)
            db.commit()

            msg = {
                "type": "notification",
                "data": {
                    "title": title,
                    "content": content,
                    "notification_type": notification_type,
                    "related_id": related_id,
                    "related_type": related_type,
                    "priority": priority,
                    "timestamp": str(datetime.now()),
                },
            }
            for user_id in user_ids:
                await self.manager.send_personal_message(user_id, msg)
        finally:
            db.close()

    async def notify_workorder(self, workorder_id: str, title: str, content: str, keeper_id: Optional[str] = None) -> None:
        user_ids = []
        if keeper_id:
            user_ids.append(keeper_id)
        role_names = ["keeper", "director", "quality_inspector"]
        await self.manager.send_to_roles(role_names, {
            "type": "workorder",
            "data": {"workorder_id": workorder_id, "title": title, "content": content, "timestamp": str(datetime.now())},
        })
        if user_ids:
            await self.create_notification(
                user_ids=user_ids,
                title=title,
                content=content,
                notification_type="workorder",
                related_id=workorder_id,
                related_type="workorder",
                priority="high",
            )

    async def notify_warning(self, warning_id: str, title: str, content: str, user_ids: Optional[List[str]] = None) -> None:
        role_names = ["keeper", "director", "quality_inspector", "regulator"]
        await self.manager.send_to_roles(role_names, {
            "type": "warning",
            "data": {"warning_id": warning_id, "title": title, "content": content, "timestamp": str(datetime.now())},
        })
        if user_ids:
            await self.create_notification(
                user_ids=user_ids,
                title=title,
                content=content,
                notification_type="warning",
                related_id=warning_id,
                related_type="warning",
                priority="urgent",
            )

    async def notify_rotation(self, rotation_id: str, title: str, content: str, approver_role: Optional[str] = None) -> None:
        role_names = ["keeper", "quality_inspector", "director", "regulator"]
        await self.manager.send_to_roles(role_names, {
            "type": "rotation",
            "data": {"rotation_id": rotation_id, "title": title, "content": content, "timestamp": str(datetime.now())},
        })

    async def notify_status_change(self, entity_type: str, entity_id: str, old_status: str, new_status: str, user_ids: List[str]) -> None:
        await self.create_notification(
            user_ids=user_ids,
            title=f"{entity_type}状态变更",
            content=f"状态从 {old_status} 变更为 {new_status}",
            notification_type="status",
            related_id=entity_id,
            related_type=entity_type.lower(),
        )

    async def broadcast_stock_alert(self, grain_type: str, current_stock: float, safety_stock: float) -> None:
        role_names = ["director", "regulator", "purchaser"]
        content = f"{grain_type} 当前库存 {current_stock} 吨已低于安全库存 {safety_stock} 吨，请及时补库"
        await self.manager.send_to_roles(role_names, {
            "type": "stock_alert",
            "data": {"grain_type": grain_type, "current_stock": current_stock, "safety_stock": safety_stock, "content": content, "timestamp": str(datetime.now())},
        })


notification_manager = NotificationManager()
