from typing import List, Dict, Any, Optional
from datetime import datetime, date, timedelta
from io import BytesIO
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_

from app.core.config import settings
from app.models.report import (
    DailyReport,
    DailyReportGrain,
    DailyReportWarehouse,
    OperationStats,
)
from app.models.stock import StockIn, StockOut, LossReview, ReplenishmentRequest
from app.models.rotation import (
    RotationPlan,
    PurchaseSaleTask,
)
from app.models.base_data import (
    Warehouse,
    GrainPile,
    GrainType,
    GrainRecord,
    SafetyStock,
)
from app.models.warning_workorder import Warning, Workorder
from app.models.sensor import Sensor, SensorData
from app.utils.common import generate_order_no, get_date_range, round_decimal, format_date, format_datetime
from app.utils.excel_exporter import ExcelExporter


class ReportService:
    def __init__(self, db: Session):
        self.db = db

    def _get_date_start_end(self, report_date: date) -> tuple:
        start = datetime.combine(report_date, datetime.min.time())
        end = datetime.combine(report_date, datetime.max.time())
        return start, end

    def generate_daily_report(self, report_date: date) -> DailyReport:
        existing = self.db.query(DailyReport).filter(
            DailyReport.report_date == report_date
        ).first()
        if existing:
            return existing

        start_dt, end_dt = self._get_date_start_end(report_date)

        report_code = generate_order_no(f"RPT{report_date.strftime('%Y%m%d')}")

        report = DailyReport(
            report_date=report_date,
            report_code=report_code,
            status="generated",
        )

        warehouses = self.db.query(Warehouse).all()
        grain_types = self.db.query(GrainType).filter(GrainType.is_active == True).all()

        report.warehouse_count = len(warehouses)
        grain_piles = self.db.query(GrainPile).filter(GrainPile.status == "stored").all()
        report.grain_pile_count = len(grain_piles)

        total_capacity = sum(w.capacity or 0 for w in warehouses)
        total_stock = sum(p.weight or 0 for p in grain_piles)
        report.total_capacity = round(total_capacity, 2)
        report.total_stock = round(total_stock, 2)
        report.capacity_usage_rate = round((total_stock / total_capacity * 100), 2) if total_capacity > 0 else 0

        stock_ins = self.db.query(StockIn).filter(
            and_(StockIn.created_at >= start_dt, StockIn.created_at <= end_dt)
        ).all()
        report.stock_in_count = len(stock_ins)
        report.stock_in_weight = round(sum(si.net_weight or 0 for si in stock_ins), 2)

        stock_outs = self.db.query(StockOut).filter(
            and_(StockOut.created_at >= start_dt, StockOut.created_at <= end_dt)
        ).all()
        report.stock_out_count = len(stock_outs)
        report.stock_out_weight = round(sum(so.net_weight or 0 for so in stock_outs), 2)

        completed_outs = [so for so in stock_outs if so.status == "completed"]
        total_loss_amount = sum(so.loss_amount or 0 for so in completed_outs)
        avg_loss_rate = 0
        total_initial = sum(sum(item.initial_weight or 0 for item in so.items) for so in completed_outs)
        if total_initial > 0:
            avg_loss_rate = (total_loss_amount / total_initial) * 100
        report.total_loss_amount = round(total_loss_amount, 2)
        report.avg_loss_rate = round(avg_loss_rate, 4)
        report.abnormal_loss_count = sum(1 for so in completed_outs if so.is_loss_abnormal)

        sensors = self.db.query(Sensor).all()
        report.sensor_count = len(sensors)
        report.online_sensor_count = sum(1 for s in sensors if s.status == "online")

        sensor_data = self.db.query(SensorData).filter(
            and_(SensorData.created_at >= start_dt, SensorData.created_at <= end_dt)
        ).count()
        report.sensor_report_count = sensor_data

        warnings = self.db.query(Warning).filter(
            and_(Warning.created_at >= start_dt, Warning.created_at <= end_dt)
        ).all()
        report.warning_count = len(warnings)
        report.pending_warning_count = sum(1 for w in warnings if w.status == "pending")
        report.resolved_warning_count = sum(1 for w in warnings if w.status == "resolved")
        report.temperature_warning_count = sum(1 for w in warnings if w.type == "temperature")
        report.humidity_warning_count = sum(1 for w in warnings if w.type == "humidity")
        report.pest_warning_count = sum(1 for w in warnings if w.type == "pest")
        report.other_warning_count = report.warning_count - (
            report.temperature_warning_count + report.humidity_warning_count + report.pest_warning_count
        )

        workorders = self.db.query(Workorder).filter(
            and_(Workorder.created_at >= start_dt, Workorder.created_at <= end_dt)
        ).all()
        report.workorder_count = len(workorders)
        report.pending_workorder_count = sum(1 for w in workorders if w.status == "pending")
        report.processing_workorder_count = sum(1 for w in workorders if w.status == "processing")
        report.completed_workorder_count = sum(1 for w in workorders if w.status == "completed")
        report.stubborn_workorder_count = sum(1 for w in workorders if w.is_stubborn)

        response_times = [w.response_time_minutes for w in workorders if w.response_time_minutes is not None]
        report.avg_response_time_minutes = round(sum(response_times) / len(response_times), 2) if response_times else None

        handling_times = [w.handling_time_minutes for w in workorders if w.handling_time_minutes is not None]
        report.avg_handling_time_minutes = round(sum(handling_times) / len(handling_times), 2) if handling_times else None

        temp_values = []
        hum_values = []
        temp_compliant = 0
        hum_compliant = 0
        sensor_records = self.db.query(SensorData).filter(
            and_(SensorData.created_at >= start_dt, SensorData.created_at <= end_dt)
        ).all()
        for sd in sensor_records:
            if sd.temperature is not None:
                temp_values.append(sd.temperature)
                if settings.TEMPERATURE_LOW_THRESHOLD <= sd.temperature <= settings.TEMPERATURE_HIGH_THRESHOLD:
                    temp_compliant += 1
            if sd.humidity is not None:
                hum_values.append(sd.humidity)
                if settings.HUMIDITY_LOW_THRESHOLD <= sd.humidity <= settings.HUMIDITY_HIGH_THRESHOLD:
                    hum_compliant += 1

        if temp_values:
            report.temperature_avg = round(sum(temp_values) / len(temp_values), 2)
            report.temperature_max = round(max(temp_values), 2)
            report.temperature_min = round(min(temp_values), 2)
            report.temperature_compliant_count = temp_compliant
            report.temperature_compliance_rate = round((temp_compliant / len(temp_values) * 100), 2) if temp_values else 0

        if hum_values:
            report.humidity_avg = round(sum(hum_values) / len(hum_values), 2)
            report.humidity_max = round(max(hum_values), 2)
            report.humidity_min = round(min(hum_values), 2)
            report.humidity_compliant_count = hum_compliant
            report.humidity_compliance_rate = round((hum_compliant / len(hum_values) * 100), 2) if hum_values else 0

        rotations = self.db.query(RotationPlan).all()
        report.rotation_plan_count = len(rotations)
        report.pending_rotation_count = sum(1 for r in rotations if r.status in ["draft", "awaiting_approval"])
        report.approving_rotation_count = sum(1 for r in rotations if r.status == "approving")
        report.approved_rotation_count = sum(1 for r in rotations if r.status == "approved")

        tasks = self.db.query(PurchaseSaleTask).all()
        report.purchase_task_count = sum(1 for t in tasks if t.type == "purchase")
        report.sale_task_count = sum(1 for t in tasks if t.type == "sale")

        replenishments = self.db.query(ReplenishmentRequest).all()
        report.replenishment_count = len(replenishments)
        report.pending_replenishment_count = sum(1 for r in replenishments if r.status in ["pending", "reviewed"])

        self.db.add(report)
        self.db.flush()

        for gt in grain_types:
            gt_piles = [p for p in grain_piles if p.grain_type_id == gt.id]
            current_stock = sum(p.weight or 0 for p in gt_piles)
            si_weight = sum(
                sum(item.net_weight or 0 for item in si.items if item.grain_type_id == gt.id)
                for si in stock_ins
            )
            so_weight = sum(
                sum(item.actual_weight or 0 for item in so.items if item.grain_type_id == gt.id)
                for so in stock_outs
            )
            avg_storage_days = 0
            if gt_piles:
                avg_storage_days = int(sum(p.storage_days or 0 for p in gt_piles) / len(gt_piles))
            quality_scores = [p.quality_score for p in gt_piles if p.quality_score is not None]
            avg_quality = round(sum(quality_scores) / len(quality_scores), 2) if quality_scores else None

            rotation_threshold = gt.rotation_years * 365 * 0.8
            need_rotation = sum(1 for p in gt_piles if (p.storage_days or 0) >= rotation_threshold)

            safety_stock = self.db.query(SafetyStock).filter(
                SafetyStock.grain_type_id == gt.id
            ).first()
            safety_qty = safety_stock.min_quantity if safety_stock else current_stock * settings.SAFETY_STOCK_RATIO

            loss_amt = 0
            loss_rate = 0
            total_init = 0
            for so in stock_outs:
                for item in so.items:
                    if item.grain_type_id == gt.id:
                        if item.initial_weight:
                            total_init += item.initial_weight
                            loss_amt += (item.initial_weight - item.actual_weight)
            if total_init > 0:
                loss_rate = (loss_amt / total_init) * 100

            warning_count = sum(
                1 for w in warnings
                if w.grain_pile_id in [p.id for p in gt_piles]
            )

            detail = DailyReportGrain(
                report_id=report.id,
                grain_type_id=gt.id,
                grain_type_name=gt.name,
                category=gt.category,
                current_stock=round(current_stock, 2),
                safety_stock=round(safety_qty, 2),
                stock_in_weight=round(si_weight, 2),
                stock_out_weight=round(so_weight, 2),
                grain_pile_count=len(gt_piles),
                avg_storage_days=avg_storage_days,
                avg_quality_score=avg_quality,
                need_rotation_count=need_rotation,
                loss_amount=round(loss_amt, 2),
                avg_loss_rate=round(loss_rate, 4),
                warning_count=warning_count,
            )
            self.db.add(detail)

        for wh in warehouses:
            wh_piles = [p for p in grain_piles if p.warehouse_id == wh.id]
            used_cap = sum(p.weight or 0 for p in wh_piles)
            usage_rate = (used_cap / wh.capacity * 100) if wh.capacity > 0 else 0

            si_weight = sum(
                sum(item.net_weight or 0 for item in si.items if item.warehouse_id == wh.id)
                for si in stock_ins
            )
            so_weight = sum(
                sum(item.actual_weight or 0 for item in so.items if item.warehouse_id == wh.id)
                for so in stock_outs
            )

            wh_sensors = [s for s in sensors if s.warehouse_id == wh.id]
            online_sensors = sum(1 for s in wh_sensors if s.status == "online")

            wh_warnings = [w for w in warnings if w.warehouse_id == wh.id]
            pending_warnings = sum(1 for w in wh_warnings if w.status == "pending")

            wh_workorders = [w for w in workorders if w.warehouse_id == wh.id]
            pending_workorders = sum(1 for w in wh_workorders if w.status == "pending")

            wh_sensor_data = [sd for sd in sensor_records if sd.sensor and sd.sensor.warehouse_id == wh.id]
            temps = [sd.temperature for sd in wh_sensor_data if sd.temperature is not None]
            hums = [sd.humidity for sd in wh_sensor_data if sd.humidity is not None]
            avg_temp = round(sum(temps) / len(temps), 2) if temps else None
            avg_hum = round(sum(hums) / len(hums), 2) if hums else None

            temp_ok = 0
            for t in temps:
                if settings.TEMPERATURE_LOW_THRESHOLD <= t <= settings.TEMPERATURE_HIGH_THRESHOLD:
                    temp_ok += 1
            temp_rate = round((temp_ok / len(temps) * 100), 2) if temps else 0

            hum_ok = 0
            for h in hums:
                if settings.HUMIDITY_LOW_THRESHOLD <= h <= settings.HUMIDITY_HIGH_THRESHOLD:
                    hum_ok += 1
            hum_rate = round((hum_ok / len(hums) * 100), 2) if hums else 0

            wh_detail = DailyReportWarehouse(
                report_id=report.id,
                warehouse_id=wh.id,
                warehouse_name=wh.name,
                warehouse_code=wh.code,
                capacity=wh.capacity or 0,
                used_capacity=round(used_cap, 2),
                usage_rate=round(usage_rate, 2),
                grain_pile_count=len(wh_piles),
                stock_in_weight=round(si_weight, 2),
                stock_out_weight=round(so_weight, 2),
                sensor_count=len(wh_sensors),
                online_sensor_count=online_sensors,
                warning_count=len(wh_warnings),
                pending_warning_count=pending_warnings,
                workorder_count=len(wh_workorders),
                pending_workorder_count=pending_workorders,
                avg_temperature=avg_temp,
                avg_humidity=avg_hum,
                temperature_compliance_rate=temp_rate,
                humidity_compliance_rate=hum_rate,
            )
            self.db.add(wh_detail)

        self.db.commit()
        self.db.refresh(report)
        return report

    def get_inventory_summary(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        grain_type_id: Optional[str] = None,
        warehouse_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        query = self.db.query(GrainPile).filter(GrainPile.status == "stored")

        if grain_type_id:
            query = query.filter(GrainPile.grain_type_id == grain_type_id)
        if warehouse_id:
            query = query.filter(GrainPile.warehouse_id == warehouse_id)

        grain_piles = query.all()

        total_weight = sum(p.weight or 0 for p in grain_piles)
        total_piles = len(grain_piles)

        warehouses_query = self.db.query(Warehouse)
        if warehouse_id:
            warehouses_query = warehouses_query.filter(Warehouse.id == warehouse_id)
        warehouses = warehouses_query.all()
        total_capacity = sum(w.capacity or 0 for w in warehouses)
        usage_rate = round((total_weight / total_capacity * 100), 2) if total_capacity > 0 else 0

        grain_type_map: Dict[str, Dict[str, Any]] = {}
        for pile in grain_piles:
            gt = pile.grain_type
            if not gt:
                continue
            if grain_type_id and gt.id != grain_type_id:
                continue

            key = gt.id
            if key not in grain_type_map:
                rotation_threshold = gt.rotation_years * 365 * 0.8
                safety_stock = self.db.query(SafetyStock).filter(
                    SafetyStock.grain_type_id == gt.id
                ).first()
                grain_type_map[key] = {
                    "grain_type_id": gt.id,
                    "grain_type_name": gt.name,
                    "category": gt.category,
                    "pile_count": 0,
                    "warehouse_ids": set(),
                    "total_weight": 0,
                    "moisture_values": [],
                    "storage_days_list": [],
                    "safety_stock": safety_stock.min_quantity if safety_stock else 0,
                    "need_rotation_count": 0,
                    "rotation_threshold": rotation_threshold,
                }

            entry = grain_type_map[key]
            entry["pile_count"] += 1
            entry["warehouse_ids"].add(pile.warehouse_id)
            entry["total_weight"] += pile.weight or 0
            if pile.moisture_content is not None:
                entry["moisture_values"].append(pile.moisture_content)
            if pile.storage_days is not None:
                entry["storage_days_list"].append(pile.storage_days)
            if (pile.storage_days or 0) >= entry["rotation_threshold"]:
                entry["need_rotation_count"] += 1

        items = []
        for key, entry in grain_type_map.items():
            avg_moisture = None
            if entry["moisture_values"]:
                avg_moisture = round(sum(entry["moisture_values"]) / len(entry["moisture_values"]), 2)
            avg_storage = 0
            if entry["storage_days_list"]:
                avg_storage = int(sum(entry["storage_days_list"]) / len(entry["storage_days_list"]))

            shortage = max(0, entry["safety_stock"] - entry["total_weight"])
            below_safety = entry["total_weight"] < entry["safety_stock"]

            items.append({
                "grain_type_id": entry["grain_type_id"],
                "grain_type_name": entry["grain_type_name"],
                "category": entry["category"],
                "pile_count": entry["pile_count"],
                "warehouse_count": len(entry["warehouse_ids"]),
                "total_weight": round(entry["total_weight"], 2),
                "avg_moisture": avg_moisture,
                "avg_storage_days": avg_storage,
                "safety_stock": round(entry["safety_stock"], 2),
                "shortage": round(shortage, 2),
                "need_rotation_count": entry["need_rotation_count"],
                "below_safety": below_safety,
            })

        warehouse_summary = []
        for wh in warehouses:
            wh_piles = [p for p in grain_piles if p.warehouse_id == wh.id]
            wh_weight = sum(p.weight or 0 for p in wh_piles)
            usage = (wh_weight / wh.capacity * 100) if wh.capacity > 0 else 0

            wh_gt_map = {}
            for p in wh_piles:
                gt_name = p.grain_type.name if p.grain_type else "未知"
                if gt_name not in wh_gt_map:
                    wh_gt_map[gt_name] = 0
                wh_gt_map[gt_name] += p.weight or 0

            warehouse_summary.append({
                "warehouse_id": wh.id,
                "warehouse_code": wh.code,
                "warehouse_name": wh.name,
                "capacity": wh.capacity,
                "used_capacity": round(wh_weight, 2),
                "usage_rate": round(usage, 2),
                "pile_count": len(wh_piles),
                "by_grain_type": {k: round(v, 2) for k, v in wh_gt_map.items()},
            })

        return {
            "total_piles": total_piles,
            "total_weight": round(total_weight, 2),
            "total_capacity": round(total_capacity, 2),
            "usage_rate": usage_rate,
            "warehouse_count": len(warehouses),
            "grain_type_count": len(grain_type_map),
            "items": items,
            "by_warehouse": warehouse_summary,
        }

    def get_warning_stats(self, period: str = "7d") -> Dict[str, Any]:
        days = int(period.replace("d", "")) if period.endswith("d") else 7
        start, end = get_date_range(days)

        warnings = self.db.query(Warning).filter(
            and_(Warning.created_at >= start, Warning.created_at <= end)
        ).all()

        total_count = len(warnings)
        pending_count = sum(1 for w in warnings if w.status == "pending")
        resolved_count = sum(1 for w in warnings if w.status == "resolved")

        resolve_durations = []
        for w in warnings:
            if w.status == "resolved" and w.resolved_at and w.first_warning_time:
                resolve_durations.append(int((w.resolved_at - w.first_warning_time).total_seconds() / 60))
        avg_resolve = round(sum(resolve_durations) / len(resolve_durations), 2) if resolve_durations else None

        by_level = {}
        for w in warnings:
            lvl = w.level or "unknown"
            by_level[lvl] = by_level.get(lvl, 0) + 1

        by_type = {}
        for w in warnings:
            typ = w.type or "other"
            by_type[typ] = by_type.get(typ, 0) + 1

        by_warehouse = {}
        for w in warnings:
            wh_name = w.warehouse.name if w.warehouse else "未知"
            by_warehouse[wh_name] = by_warehouse.get(wh_name, 0) + 1

        trend = []
        for i in range(days, -1, -1):
            day = (end - timedelta(days=i)).date()
            day_start = datetime.combine(day, datetime.min.time())
            day_end = datetime.combine(day, datetime.max.time())
            day_count = sum(
                1 for w in warnings
                if day_start <= w.created_at <= day_end
            )
            trend.append({
                "date": day,
                "count": day_count,
            })

        return {
            "period": period,
            "total_count": total_count,
            "pending_count": pending_count,
            "resolved_count": resolved_count,
            "avg_resolve_minutes": avg_resolve,
            "by_level": by_level,
            "by_type": by_type,
            "by_warehouse": by_warehouse,
            "trend": trend,
        }

    def get_workorder_stats(self, period: str = "7d") -> Dict[str, Any]:
        days = int(period.replace("d", "")) if period.endswith("d") else 7
        start, end = get_date_range(days)

        workorders = self.db.query(Workorder).filter(
            and_(Workorder.created_at >= start, Workorder.created_at <= end)
        ).all()

        total_count = len(workorders)
        pending_count = sum(1 for w in workorders if w.status == "pending")
        processing_count = sum(1 for w in workorders if w.status == "processing")
        completed_count = sum(1 for w in workorders if w.status == "completed")
        stubborn_count = sum(1 for w in workorders if w.is_stubborn)

        completion_rate = round((completed_count / total_count * 100), 2) if total_count > 0 else 0

        response_times = [w.response_time_minutes for w in workorders if w.response_time_minutes is not None]
        avg_response = round(sum(response_times) / len(response_times), 2) if response_times else None

        handling_times = [w.handling_time_minutes for w in workorders if w.handling_time_minutes is not None]
        avg_handling = round(sum(handling_times) / len(handling_times), 2) if handling_times else None

        by_priority = {}
        for w in workorders:
            pri = w.priority or "normal"
            by_priority[pri] = by_priority.get(pri, 0) + 1

        by_type = {}
        for w in workorders:
            typ = w.type or "other"
            by_type[typ] = by_type.get(typ, 0) + 1

        by_warehouse = {}
        for w in workorders:
            wh_name = w.warehouse.name if w.warehouse else "未知"
            by_warehouse[wh_name] = by_warehouse.get(wh_name, 0) + 1

        by_keeper = {}
        for w in workorders:
            if w.assigned_keeper:
                keeper_name = w.assigned_keeper.real_name
                if keeper_name not in by_keeper:
                    by_keeper[keeper_name] = {
                        "keeper_name": keeper_name,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "avg_response_minutes": [],
                    }
                by_keeper[keeper_name]["total"] += 1
                if w.status == "pending":
                    by_keeper[keeper_name]["pending"] += 1
                if w.status == "completed":
                    by_keeper[keeper_name]["completed"] += 1
                if w.response_time_minutes is not None:
                    by_keeper[keeper_name]["avg_response_minutes"].append(w.response_time_minutes)

        keeper_list = []
        for name, data in by_keeper.items():
            avg_r = None
            if data["avg_response_minutes"]:
                avg_r = round(sum(data["avg_response_minutes"]) / len(data["avg_response_minutes"]), 2)
            keeper_list.append({
                "keeper_name": name,
                "total": data["total"],
                "pending": data["pending"],
                "completed": data["completed"],
                "avg_response_minutes": avg_r,
            })

        return {
            "period": period,
            "total_count": total_count,
            "pending_count": pending_count,
            "processing_count": processing_count,
            "completed_count": completed_count,
            "stubborn_count": stubborn_count,
            "avg_response_minutes": avg_response,
            "avg_handling_minutes": avg_handling,
            "completion_rate": completion_rate,
            "by_priority": by_priority,
            "by_type": by_type,
            "by_warehouse": by_warehouse,
            "by_keeper": keeper_list,
        }

    def generate_excel_report(
        self,
        report_type: str = "summary",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        grain_type_id: Optional[str] = None,
        warehouse_id: Optional[str] = None,
    ) -> BytesIO:
        exporter = ExcelExporter()

        inv_summary = self.get_inventory_summary(start_date, end_date, grain_type_id, warehouse_id)

        overview_headers = ["指标", "数值", "单位"]
        overview_data = [
            ["仓房总数", inv_summary["warehouse_count"], "个"],
            ["粮堆总数", inv_summary["total_piles"], "个"],
            ["粮食品种数", inv_summary["grain_type_count"], "种"],
            ["总仓容", inv_summary["total_capacity"], "吨"],
            ["当前总库存", inv_summary["total_weight"], "吨"],
            ["库容使用率", inv_summary["usage_rate"], "%"],
        ]
        exporter.create_sheet("总览", overview_headers, overview_data, [25, 20, 15])

        inv_headers = [
            "粮食品种", "分类", "粮堆数", "仓房数", "当前库存(吨)",
            "平均水分(%)", "平均储存天数", "安全库存(吨)", "缺口(吨)",
            "需轮换数", "低于安全线"
        ]
        inv_data = []
        for item in inv_summary["items"]:
            inv_data.append([
                item["grain_type_name"],
                item["category"] or "",
                item["pile_count"],
                item["warehouse_count"],
                item["total_weight"],
                item["avg_moisture"] or "",
                item["avg_storage_days"],
                item["safety_stock"],
                item["shortage"],
                item["need_rotation_count"],
                "是" if item["below_safety"] else "否",
            ])
        exporter.create_sheet("库存明细", inv_headers, inv_data, [15, 12, 10, 10, 15, 12, 15, 15, 12, 12, 12])

        if not start_date:
            start_date = (datetime.now() - timedelta(days=30)).date()
        if not end_date:
            end_date = datetime.now().date()

        start_dt = datetime.combine(start_date, datetime.min.time())
        end_dt = datetime.combine(end_date, datetime.max.time())

        stock_ins = self.db.query(StockIn).filter(
            and_(StockIn.created_at >= start_dt, StockIn.created_at <= end_dt)
        ).all()
        if grain_type_id:
            stock_ins = [si for si in stock_ins if any(item.grain_type_id == grain_type_id for item in si.items)]
        if warehouse_id:
            stock_ins = [si for si in stock_ins if any(item.warehouse_id == warehouse_id for item in si.items)]

        si_headers = [
            "入库单号", "类型", "来源", "总毛重(吨)", "总净重(吨)",
            "状态", "操作人", "创建时间"
        ]
        si_data = []
        for si in stock_ins:
            op_name = si.operator.real_name if si.operator else ""
            si_data.append([
                si.code,
                si.type or "",
                si.source_name or "",
                si.total_weight,
                si.net_weight,
                si.status,
                op_name,
                format_datetime(si.created_at),
            ])
        exporter.create_sheet("入库记录", si_headers, si_data, [20, 12, 20, 15, 15, 12, 12, 20])

        stock_outs = self.db.query(StockOut).filter(
            and_(StockOut.created_at >= start_dt, StockOut.created_at <= end_dt)
        ).all()
        if grain_type_id:
            stock_outs = [so for so in stock_outs if any(item.grain_type_id == grain_type_id for item in so.items)]
        if warehouse_id:
            stock_outs = [so for so in stock_outs if any(item.warehouse_id == warehouse_id for item in so.items)]

        so_headers = [
            "出库单号", "类型", "用途", "计划重量(吨)", "实际净重(吨)",
            "标准损耗率(%)", "实际损耗率(%)", "损耗量(吨)", "状态", "创建时间"
        ]
        so_data = []
        for so in stock_outs:
            actual_loss = so.actual_loss_rate or 0
            so_data.append([
                so.code,
                so.type or "",
                so.purpose or "",
                so.total_weight,
                so.net_weight,
                round(so.standard_loss_rate * 100, 4) if so.standard_loss_rate else 0,
                round(actual_loss * 100, 4) if actual_loss else "",
                so.loss_amount or "",
                so.status,
                format_datetime(so.created_at),
            ])
        exporter.create_sheet("出库记录", so_headers, so_data, [20, 12, 15, 15, 15, 15, 15, 12, 12, 20])

        period_days = (end_date - start_date).days or 7
        ws = self.get_warning_stats(f"{period_days}d")

        warn_headers = ["统计项", "数值"]
        warn_data = [
            ["统计周期", ws["period"]],
            ["预警总数", ws["total_count"]],
            ["待处理预警", ws["pending_count"]],
            ["已解决预警", ws["resolved_count"]],
            ["平均解决时间(分钟)", ws["avg_resolve_minutes"] or "N/A"],
        ]
        for lvl, cnt in ws["by_level"].items():
            warn_data.append([f"{lvl}级预警数", cnt])
        for typ, cnt in ws["by_type"].items():
            warn_data.append([f"{typ}类预警数", cnt])
        exporter.create_sheet("预警统计", warn_headers, warn_data, [30, 20])

        wos = self.get_workorder_stats(f"{period_days}d")

        wo_headers = ["统计项", "数值"]
        wo_data = [
            ["统计周期", wos["period"]],
            ["工单总数", wos["total_count"]],
            ["待处理工单数", wos["pending_count"]],
            ["处理中工单数", wos["processing_count"]],
            ["已完成工单数", wos["completed_count"]],
            ["顽固隐患工单数", wos["stubborn_count"]],
            ["工单完成率(%)", wos["completion_rate"]],
            ["平均响应时间(分钟)", wos["avg_response_minutes"] or "N/A"],
            ["平均处理时间(分钟)", wos["avg_handling_minutes"] or "N/A"],
        ]
        for pri, cnt in wos["by_priority"].items():
            wo_data.append([f"{pri}优先级工单数", cnt])
        for typ, cnt in wos["by_type"].items():
            wo_data.append([f"{typ}类工单数", cnt])
        exporter.create_sheet("工单统计", wo_headers, wo_data, [30, 20])

        loss_headers = [
            "出库单号", "标准损耗率(%)", "实际损耗率(%)", "超额率(%)",
            "总损耗量(吨)", "超额损耗(吨)", "原因分类", "状态", "创建时间"
        ]
        loss_data = []
        for so in stock_outs:
            if so.loss_amount and so.loss_amount > 0:
                std_rate = round((so.standard_loss_rate or 0) * 100, 4)
                act_rate = round((so.actual_loss_rate or 0) * 100, 4)
                excess_rate = round(max(0, act_rate - std_rate), 4)
                excess_amount = round(max(0, (so.actual_loss_rate or 0) - (so.standard_loss_rate or 0)) * (so.total_weight or 0), 4)
                cause_cat = ""
                status = so.status
                if so.loss_reviews:
                    lr = so.loss_reviews[0]
                    cause_cat = lr.cause_category or ""
                    status = lr.status
                loss_data.append([
                    so.code,
                    std_rate,
                    act_rate,
                    excess_rate,
                    round(so.loss_amount, 4),
                    excess_amount,
                    cause_cat,
                    status,
                    format_datetime(so.created_at),
                ])
        exporter.create_sheet("损耗统计", loss_headers, loss_data, [20, 15, 15, 12, 15, 15, 15, 12, 20])

        return exporter.export()
