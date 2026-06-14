import asyncio
from typing import Any, Dict, List, Optional, Tuple
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_

from app.core.config import settings
from app.models.sensor import Sensor, SensorData
from app.models.warning_workorder import Warning, Workorder
from app.models.user import User, Role
from app.models.base_data import Warehouse
from app.utils.common import generate_uuid, generate_order_no, haversine_distance
from app.core.notification import notification_manager
from app.services.device_service import DeviceService


class WarningEngine:

    @staticmethod
    def _get_thresholds(sensor: Sensor) -> Tuple[Optional[float], Optional[float]]:
        sensor_type = sensor.type
        warning_upper = sensor.warning_upper
        warning_lower = sensor.warning_lower

        if warning_upper is None:
            if sensor_type == "temperature":
                warning_upper = settings.TEMPERATURE_HIGH_THRESHOLD
            elif sensor_type == "humidity":
                warning_upper = settings.HUMIDITY_HIGH_THRESHOLD

        if warning_lower is None:
            if sensor_type == "temperature":
                warning_lower = settings.TEMPERATURE_LOW_THRESHOLD
            elif sensor_type == "humidity":
                warning_lower = settings.HUMIDITY_LOW_THRESHOLD

        return warning_upper, warning_lower

    @staticmethod
    def _determine_level(
        sensor_type: str,
        value: float,
        threshold: float,
        is_upper: bool,
    ) -> str:
        if sensor_type == "temperature":
            diff = abs(value - threshold)
            if is_upper:
                if diff >= 8:
                    return "critical"
                elif diff >= 5:
                    return "urgent"
                elif diff >= 3:
                    return "warning"
                else:
                    return "notice"
            else:
                if diff >= 8:
                    return "critical"
                elif diff >= 5:
                    return "urgent"
                elif diff >= 3:
                    return "warning"
                else:
                    return "notice"
        elif sensor_type == "humidity":
            diff = abs(value - threshold)
            if is_upper:
                if diff >= 20:
                    return "critical"
                elif diff >= 15:
                    return "urgent"
                elif diff >= 10:
                    return "warning"
                else:
                    return "notice"
            else:
                if diff >= 20:
                    return "critical"
                elif diff >= 15:
                    return "urgent"
                elif diff >= 10:
                    return "warning"
                else:
                    return "notice"
        elif sensor_type == "pest":
            if value >= 10:
                return "critical"
            elif value >= 5:
                return "urgent"
            elif value >= 2:
                return "warning"
            else:
                return "notice"
        return "warning"

    @staticmethod
    def process_sensor_data(
        db: Session,
        sensor_data: SensorData,
        sensor: Sensor,
    ) -> Optional[Warning]:
        sensor_type = sensor.type
        value = sensor_data.value
        warning_upper, warning_lower = WarningEngine._get_thresholds(sensor)

        is_warning = False
        warning_type: Optional[str] = None
        level: Optional[str] = None
        threshold_value: Optional[float] = None
        title: Optional[str] = None
        description: Optional[str] = None

        if sensor_type in ["temperature", "humidity"]:
            if warning_upper is not None and value > warning_upper:
                is_warning = True
                warning_type = sensor_type
                threshold_value = warning_upper
                level = WarningEngine._determine_level(sensor_type, value, warning_upper, True)
                title = f"{'温度' if sensor_type == 'temperature' else '湿度'}过高预警"
                description = (
                    f"传感器 {sensor.name}({sensor.code}) 检测到"
                    f"{'温度' if sensor_type == 'temperature' else '湿度'}值 {value}"
                    f"{'℃' if sensor_type == 'temperature' else '%RH'}，"
                    f"超过阈值 {warning_upper}{'℃' if sensor_type == 'temperature' else '%RH'}"
                )
            elif warning_lower is not None and value < warning_lower:
                is_warning = True
                warning_type = sensor_type
                threshold_value = warning_lower
                level = WarningEngine._determine_level(sensor_type, value, warning_lower, False)
                title = f"{'温度' if sensor_type == 'temperature' else '湿度'}过低预警"
                description = (
                    f"传感器 {sensor.name}({sensor.code}) 检测到"
                    f"{'温度' if sensor_type == 'temperature' else '湿度'}值 {value}"
                    f"{'℃' if sensor_type == 'temperature' else '%RH'}，"
                    f"低于阈值 {warning_lower}{'℃' if sensor_type == 'temperature' else '%RH'}"
                )
        elif sensor_type == "pest":
            pest_threshold = 1.0
            if value >= pest_threshold:
                is_warning = True
                warning_type = "pest"
                threshold_value = pest_threshold
                level = WarningEngine._determine_level(sensor_type, value, pest_threshold, True)
                title = "虫害预警"
                description = (
                    f"传感器 {sensor.name}({sensor.code}) 检测到害虫密度 {value} 头/公斤，"
                    f"超过阈值 {pest_threshold} 头/公斤"
                )

        sensor_data.is_warning = is_warning
        sensor_data.warning_level = level
        sensor_data.warning_type = warning_type

        if not is_warning:
            return None

        warning_data: Dict[str, Any] = {
            "type": warning_type,
            "level": level,
            "title": title,
            "description": description,
            "warehouse_id": sensor.warehouse_id,
            "grain_pile_id": sensor.grain_pile_id,
            "sensor_id": sensor.id,
            "sensor_value": value,
            "threshold_value": threshold_value,
            "temperature": sensor_data.temperature,
            "humidity": sensor_data.humidity,
            "pest_density": sensor_data.pest_density,
            "location": sensor.install_location,
        }

        warning = WarningEngine.create_warning(db, warning_data)

        if level in ["urgent", "critical"]:
            DeviceService.auto_trigger_by_warning(
                db=db,
                warning_id=warning.id,
                warehouse_id=sensor.warehouse_id,
                warning_type=warning_type,
                level=level,
            )

        if level in ["urgent", "critical"] and not warning.has_workorder:
            workorder = WarningEngine.generate_workorder_for_warning(db, warning)
            if workorder:
                WarningEngine.notify_warning_and_workorder(db, warning, workorder)
        else:
            asyncio.create_task(notification_manager.notify_warning(
                warning_id=warning.id,
                title=warning.title,
                content=warning.description or "",
            ))

        return warning

    @staticmethod
    def create_warning(
        db: Session,
        warning_data: Dict[str, Any],
    ) -> Warning:
        warehouse_id = warning_data.get("warehouse_id")
        warning_type = warning_data.get("type")
        sensor_id = warning_data.get("sensor_id")

        existing = db.query(Warning).filter(
            and_(
                Warning.warehouse_id == warehouse_id,
                Warning.type == warning_type,
                or_(Warning.sensor_id == sensor_id, sensor_id is None),
                Warning.status.in_(["pending", "acknowledged"]),
            )
        ).order_by(Warning.created_at.desc()).first()

        if existing:
            existing.warning_count += 1
            existing.last_warning_time = datetime.utcnow()
            existing.sensor_value = warning_data.get("sensor_value", existing.sensor_value)
            existing.temperature = warning_data.get("temperature", existing.temperature)
            existing.humidity = warning_data.get("humidity", existing.humidity)
            existing.pest_density = warning_data.get("pest_density", existing.pest_density)
            if warning_data.get("level") in ["urgent", "critical"]:
                existing.level = warning_data["level"]
            db.commit()
            db.refresh(existing)
            return existing

        level = warning_data.get("level", "warning")
        code = generate_order_no("WARN")
        warning = Warning(
            code=code,
            type=warning_data.get("type"),
            level=level,
            title=warning_data.get("title"),
            description=warning_data.get("description"),
            warehouse_id=warehouse_id,
            grain_pile_id=warning_data.get("grain_pile_id"),
            sensor_id=warning_data.get("sensor_id"),
            sensor_value=warning_data.get("sensor_value"),
            threshold_value=warning_data.get("threshold_value"),
            temperature=warning_data.get("temperature"),
            humidity=warning_data.get("humidity"),
            pest_density=warning_data.get("pest_density"),
            location=warning_data.get("location"),
            status="pending",
            warning_count=1,
        )
        db.add(warning)
        db.commit()
        db.refresh(warning)
        return warning

    @staticmethod
    def generate_workorder_for_warning(
        db: Session,
        warning: Warning,
    ) -> Optional[Workorder]:
        warehouse = db.query(Warehouse).filter(Warehouse.id == warning.warehouse_id).first()
        if not warehouse:
            return None

        keepers = db.query(User).join(User.roles).filter(
            User.is_active == True,
            Role.code == "keeper",
        ).all()

        if not keepers:
            return None

        keeper_scores: List[Tuple[User, float, int]] = []
        for keeper in keepers:
            distance = 0.0
            if keeper.latitude and keeper.longitude and warehouse.latitude and warehouse.longitude:
                distance = haversine_distance(
                    keeper.latitude, keeper.longitude,
                    warehouse.latitude, warehouse.longitude,
                )
            workload = db.query(Workorder).filter(
                Workorder.assigned_keeper_id == keeper.id,
                Workorder.status.in_(["pending", "in_progress"]),
            ).count()
            keeper_scores.append((keeper, distance, workload))

        keeper_scores.sort(key=lambda x: (x[1], x[2]))
        best_keeper = keeper_scores[0][0]

        priority_map = {
            "notice": "low",
            "warning": "normal",
            "urgent": "high",
            "critical": "urgent",
        }
        priority = priority_map.get(warning.level, "normal")

        type_map = {
            "temperature": "treatment",
            "humidity": "treatment",
            "pest": "treatment",
        }
        workorder_type = type_map.get(warning.type, "inspection")

        workorder = Workorder(
            code=generate_order_no("WO"),
            type=workorder_type,
            priority=priority,
            title=f"【预警处理】{warning.title}",
            description=(
                f"{warning.description or ''}\n"
                f"预警级别: {warning.level}\n"
                f"预警次数: {warning.warning_count}\n"
                f"预警位置: {warning.location or '-'}\n"
                f"传感器值: {warning.sensor_value}\n"
                f"阈值: {warning.threshold_value}"
            ),
            warehouse_id=warning.warehouse_id,
            grain_pile_id=warning.grain_pile_id,
            location=warning.location,
            latitude=warehouse.latitude,
            longitude=warehouse.longitude,
            warning_id=warning.id,
            assigned_keeper_id=best_keeper.id,
            status="pending",
            expected_finish_at=datetime.utcnow() + timedelta(hours=settings.WORKORDER_RESPONSE_HOURS * 2),
        )
        db.add(workorder)
        db.flush()

        warning.has_workorder = True
        warning.workorder_id = workorder.id
        db.commit()
        db.refresh(workorder)
        return workorder

    @staticmethod
    def notify_warning_and_workorder(
        db: Session,
        warning: Warning,
        workorder: Workorder,
    ) -> None:
        asyncio.create_task(notification_manager.notify_warning(
            warning_id=warning.id,
            title=warning.title,
            content=warning.description or "",
        ))
        asyncio.create_task(notification_manager.notify_workorder(
            workorder_id=workorder.id,
            title=workorder.title,
            content=workorder.description or "",
            keeper_id=workorder.assigned_keeper_id,
        ))
