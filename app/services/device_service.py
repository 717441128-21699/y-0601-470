import json
from typing import Any, Dict, List, Optional
from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundException, BadRequestException
from app.models.sensor import Device, DeviceOperationLog
from app.models.warning_workorder import Warning
from app.models.base_data import Warehouse


class DeviceService:

    @staticmethod
    def control_device(
        db: Session,
        device_id: str,
        action: str,
        operator_id: Optional[str] = None,
        trigger_type: str = "manual",
        warning_id: Optional[str] = None,
        settings: Optional[dict] = None,
        duration_minutes: Optional[int] = None,
    ) -> Dict[str, Any]:
        device = db.query(Device).filter(Device.id == device_id).first()
        if not device:
            raise NotFoundException("设备不存在")

        before_status = device.status
        settings_before = device.current_setting
        settings_after_str = json.dumps(settings, ensure_ascii=False) if settings else None

        if action == "start":
            if device.is_running:
                return {
                    "device_id": device.id,
                    "action": action,
                    "status": "already_running",
                    "message": "设备已经在运行中",
                }
            device.status = "running"
            device.is_running = True
            device.last_start_time = datetime.utcnow()
            if settings:
                device.current_setting = settings_after_str
        elif action == "stop":
            if not device.is_running:
                return {
                    "device_id": device.id,
                    "action": action,
                    "status": "already_stopped",
                    "message": "设备已经处于停止状态",
                }
            if device.last_start_time:
                run_hours = (datetime.utcnow() - device.last_start_time).total_seconds() / 3600.0
                device.total_run_hours = (device.total_run_hours or 0) + run_hours
            device.status = "stopped"
            device.is_running = False
            device.last_stop_time = datetime.utcnow()
        else:
            raise BadRequestException(f"不支持的操作类型: {action}")

        after_status = device.status
        log = DeviceOperationLog(
            device_id=device.id,
            operation_type=action,
            trigger_type=trigger_type,
            operator_id=operator_id,
            related_warning_id=warning_id,
            operation_time=datetime.utcnow(),
            before_status=before_status,
            after_status=after_status,
            duration_minutes=duration_minutes,
            settings_before=settings_before,
            settings_after=settings_after_str,
            result="success",
        )
        db.add(log)
        db.commit()
        db.refresh(device)

        return {
            "device_id": device.id,
            "device_code": device.code,
            "action": action,
            "trigger_type": trigger_type,
            "before_status": before_status,
            "after_status": after_status,
            "duration_minutes": duration_minutes,
        }

    @staticmethod
    def auto_trigger_by_warning(
        db: Session,
        warning_id: str,
        warehouse_id: str,
        warning_type: str,
        level: str,
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        devices = db.query(Device).filter(Device.warehouse_id == warehouse_id).all()
        if not devices:
            return results

        actions_map: Dict[str, List[str]] = {}

        if warning_type == "temperature":
            actions_map["ventilation"] = ["start"]
            if level in ["urgent", "critical"]:
                actions_map["temperature_control"] = ["start"]
        elif warning_type == "humidity":
            actions_map["ventilation"] = ["start"]
            actions_map["temperature_control"] = ["start"]
        elif warning_type == "pest":
            actions_map["fumigation"] = ["start"]

        if not actions_map:
            return results

        for device in devices:
            device_type = device.type
            if device_type not in actions_map:
                continue
            for action in actions_map[device_type]:
                result = DeviceService.control_device(
                    db=db,
                    device_id=device.id,
                    action=action,
                    operator_id=None,
                    trigger_type="auto",
                    warning_id=warning_id,
                    settings=None,
                    duration_minutes=None,
                )
                results.append(result)

        if results:
            warning = db.query(Warning).filter(Warning.id == warning_id).first()
            if warning:
                warning.auto_handled = True
                db.commit()

        return results
