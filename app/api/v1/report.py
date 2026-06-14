from typing import Any, List, Optional
from datetime import datetime, date, timedelta
from io import BytesIO
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.core.exceptions import (
    NotFoundException,
    BadRequestException,
)
from app.utils.response import success_response, paginated_response
from app.core.dependencies import get_pagination_params
from app.models.user import User
from app.models.report import DailyReport
from app.schemas.report import (
    DailyReportResponse,
    ReportQueryRequest,
    WarningStatsResponse,
    WorkorderStatsResponse,
)
from app.services.report_service import ReportService

router = APIRouter(prefix="/reports", tags=["报表管理"])


@router.get("/daily", response_model=Any)
async def list_daily_reports(
    start_date: Optional[date] = Query(None, description="开始日期"),
    end_date: Optional[date] = Query(None, description="结束日期"),
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(require_roles("director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    query = db.query(DailyReport)
    if start_date:
        query = query.filter(DailyReport.report_date >= start_date)
    if end_date:
        query = query.filter(DailyReport.report_date <= end_date)

    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(DailyReport.report_date.desc()).offset(skip).limit(page_size).all()

    return paginated_response(
        items=[DailyReportResponse.model_validate(r).model_dump() for r in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/daily/{report_date}", response_model=Any)
async def get_daily_report_detail(
    report_date: date,
    current_user: User = Depends(require_roles("director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    report = db.query(DailyReport).filter(DailyReport.report_date == report_date).first()
    if not report:
        raise NotFoundException("该日期报表不存在")
    return success_response(data=DailyReportResponse.model_validate(report))


@router.post("/daily/generate", response_model=Any)
async def generate_daily_report_manually(
    report_date: Optional[date] = Query(None, description="报表日期，默认昨天"),
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    service = ReportService(db)
    target_date = report_date or (date.today() - timedelta(days=1))
    report = service.generate_daily_report(target_date)
    return success_response(
        data=DailyReportResponse.model_validate(report),
        message=f"{target_date.isoformat()} 报表生成成功",
    )


@router.get("/summary", response_model=Any)
async def get_custom_summary_report(
    start_date: date,
    end_date: date,
    grain_type_id: Optional[str] = None,
    warehouse_id: Optional[str] = None,
    report_type: str = Query("summary", description="报表类型: summary/inventory/warning/workorder/loss"),
    current_user: User = Depends(require_roles("director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    if start_date > end_date:
        raise BadRequestException("开始日期不能晚于结束日期")

    service = ReportService(db)
    result = service.get_inventory_summary(start_date, end_date, grain_type_id, warehouse_id)

    if report_type == "warning":
        warning_stats = service.get_warning_stats(str((end_date - start_date).days) + "d")
        result["warning_stats"] = warning_stats
    elif report_type == "workorder":
        workorder_stats = service.get_workorder_stats(str((end_date - start_date).days) + "d")
        result["workorder_stats"] = workorder_stats

    result["query_range"] = {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "days": (end_date - start_date).days + 1,
    }
    return success_response(data=result)


@router.get("/stats/warning", response_model=Any)
async def get_warning_statistics(
    period: str = Query("7d", description="统计周期：7d/30d/90d/1y"),
    current_user: User = Depends(require_roles("director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    service = ReportService(db)
    stats = service.get_warning_stats(period)
    return success_response(data=stats)


@router.get("/stats/workorder", response_model=Any)
async def get_workorder_statistics(
    period: str = Query("7d", description="统计周期：7d/30d/90d/1y"),
    current_user: User = Depends(require_roles("director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    service = ReportService(db)
    stats = service.get_workorder_stats(period)
    return success_response(data=stats)


@router.get("/stats/temperature-humidity", response_model=Any)
async def get_temperature_humidity_stats(
    days: int = Query(30, ge=1, le=365, description="统计天数"),
    warehouse_id: Optional[str] = Query(None, description="仓房ID"),
    grain_type_id: Optional[str] = Query(None, description="粮食品种ID"),
    current_user: User = Depends(require_roles("keeper", "director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    from app.models.sensor import Sensor, SensorData
    from app.models.base_data import Warehouse, GrainPile, GrainType

    end_date = date.today()
    start_date = end_date - timedelta(days=days - 1)

    daily_stats = []
    current = start_date
    while current <= end_date:
        day_start = datetime.combine(current, datetime.min.time())
        day_end = day_start + timedelta(days=1)

        query = db.query(
            func.avg(SensorData.temperature).label("avg_temp"),
            func.max(SensorData.temperature).label("max_temp"),
            func.min(SensorData.temperature).label("min_temp"),
            func.avg(SensorData.humidity).label("avg_hum"),
            func.max(SensorData.humidity).label("max_hum"),
            func.min(SensorData.humidity).label("min_hum"),
            func.count(SensorData.id).label("count"),
        ).filter(
            SensorData.report_time >= day_start,
            SensorData.report_time < day_end,
        )

        if warehouse_id or grain_type_id:
            query = query.join(Sensor, SensorData.sensor_id == Sensor.id)
            if warehouse_id:
                query = query.filter(Sensor.warehouse_id == warehouse_id)
            if grain_type_id:
                query = query.join(GrainPile, Sensor.grain_pile_id == GrainPile.id).filter(
                    GrainPile.grain_type_id == grain_type_id
                )

        result = query.first()
        count = result.count or 0
        compliant_temp = 0
        compliant_hum = 0
        if count > 0:
            from app.core.config import settings

            all_data = (
                db.query(SensorData)
                .filter(
                    SensorData.report_time >= day_start,
                    SensorData.report_time < day_end,
                )
                .all()
            )
            for d in all_data:
                temp_ok = True
                hum_ok = True
                if d.temperature is not None:
                    temp_ok = settings.TEMPERATURE_LOW_THRESHOLD <= d.temperature <= settings.TEMPERATURE_HIGH_THRESHOLD
                if d.humidity is not None:
                    hum_ok = settings.HUMIDITY_LOW_THRESHOLD <= d.humidity <= settings.HUMIDITY_HIGH_THRESHOLD
                if temp_ok:
                    compliant_temp += 1
                if hum_ok:
                    compliant_hum += 1

        daily_stats.append(
            {
                "date": current.isoformat(),
                "temperature": {
                    "avg": round(result.avg_temp, 2) if result.avg_temp else None,
                    "max": round(result.max_temp, 2) if result.max_temp else None,
                    "min": round(result.min_temp, 2) if result.min_temp else None,
                    "compliance_rate": round(compliant_temp / count * 100, 2) if count > 0 else None,
                },
                "humidity": {
                    "avg": round(result.avg_hum, 2) if result.avg_hum else None,
                    "max": round(result.max_hum, 2) if result.max_hum else None,
                    "min": round(result.min_hum, 2) if result.min_hum else None,
                    "compliance_rate": round(compliant_hum / count * 100, 2) if count > 0 else None,
                },
                "sample_count": count,
            }
        )
        current += timedelta(days=1)

    valid_temps = [d["temperature"]["avg"] for d in daily_stats if d["temperature"]["avg"] is not None]
    valid_hums = [d["humidity"]["avg"] for d in daily_stats if d["humidity"]["avg"] is not None]

    return success_response(
        data={
            "period_days": days,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "summary": {
                "temperature": {
                    "period_avg": round(sum(valid_temps) / len(valid_temps), 2) if valid_temps else None,
                    "period_max": max(valid_temps) if valid_temps else None,
                    "period_min": min(valid_temps) if valid_temps else None,
                    "threshold_high": 28,
                    "threshold_low": 5,
                },
                "humidity": {
                    "period_avg": round(sum(valid_hums) / len(valid_hums), 2) if valid_hums else None,
                    "period_max": max(valid_hums) if valid_hums else None,
                    "period_min": min(valid_hums) if valid_hums else None,
                    "threshold_high": 75,
                    "threshold_low": 40,
                },
            },
            "daily_data": daily_stats,
        }
    )


@router.get("/stats/loss", response_model=Any)
async def get_loss_statistics(
    start_date: Optional[date] = Query(None, description="开始日期"),
    end_date: Optional[date] = Query(None, description="结束日期"),
    grain_type_id: Optional[str] = Query(None, description="粮食品种ID"),
    current_user: User = Depends(require_roles("director", "quality_inspector", "regulator")),
    db: Session = Depends(get_db),
):
    from app.models.stock import StockOut, StockOutItem, LossReview
    from app.core.config import settings

    query = db.query(StockOut).filter(StockOut.status == "completed")
    if start_date:
        query = query.filter(StockOut.completed_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        query = query.filter(StockOut.completed_at < datetime.combine(end_date + timedelta(days=1), datetime.min.time()))

    stock_outs = query.all()
    items = []
    for so in stock_outs:
        for item in so.items:
            if grain_type_id and item.grain_type_id != grain_type_id:
                continue
            items.append(item)

    total_weight = sum(i.initial_weight or i.actual_weight for i in items) or 0
    total_loss = sum(i.loss_amount or 0 for i in items)
    avg_loss_rate = (total_loss / total_weight) if total_weight > 0 else 0

    abnormal_count = sum(1 for i in items if i.is_loss_abnormal)
    normal_count = len(items) - abnormal_count

    by_grain_type = {}
    for item in items:
        gt = item.grain_type_name or "未知"
        if gt not in by_grain_type:
            by_grain_type[gt] = {"count": 0, "total_weight": 0, "total_loss": 0, "abnormal": 0}
        by_grain_type[gt]["count"] += 1
        by_grain_type[gt]["total_weight"] += item.initial_weight or item.actual_weight
        by_grain_type[gt]["total_loss"] += item.loss_amount or 0
        if item.is_loss_abnormal:
            by_grain_type[gt]["abnormal"] += 1

    for k in by_grain_type:
        v = by_grain_type[k]
        v["avg_loss_rate"] = (v["total_loss"] / v["total_weight"] * 100) if v["total_weight"] > 0 else 0
        v["abnormal_rate"] = (v["abnormal"] / v["count"] * 100) if v["count"] > 0 else 0

    pending_reviews = db.query(LossReview).filter(LossReview.status == "pending").count()

    return success_response(
        data={
            "query_range": {
                "start_date": start_date.isoformat() if start_date else None,
                "end_date": end_date.isoformat() if end_date else None,
            },
            "standard_loss_rate": settings.STANDARD_LOSS_RATE * 100,
            "summary": {
                "total_out_count": len(stock_outs),
                "total_item_count": len(items),
                "total_out_weight": round(total_weight, 2),
                "total_loss_amount": round(total_loss, 2),
                "avg_loss_rate": round(avg_loss_rate * 100, 4),
                "normal_count": normal_count,
                "abnormal_count": abnormal_count,
                "abnormal_rate": round(abnormal_count / len(items) * 100, 2) if items else 0,
                "pending_loss_reviews": pending_reviews,
            },
            "by_grain_type": by_grain_type,
            "unit": {"weight": "吨", "rate": "%"},
        }
    )


@router.get("/export/excel")
async def export_report_excel(
    report_type: str = Query("daily", description="报表类型: daily/summary/inventory/warning/workorder/loss/full"),
    start_date: Optional[date] = Query(None, description="开始日期"),
    end_date: Optional[date] = Query(None, description="结束日期"),
    grain_type_id: Optional[str] = Query(None, description="粮食品种ID"),
    warehouse_id: Optional[str] = Query(None, description="仓房ID"),
    current_user: User = Depends(require_roles("director", "regulator")),
    db: Session = Depends(get_db),
):
    service = ReportService(db)
    file_data, filename = service.generate_excel_report(
        report_type=report_type,
        start_date=start_date,
        end_date=end_date,
        grain_type_id=grain_type_id,
        warehouse_id=warehouse_id,
    )

    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return StreamingResponse(
        file_data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )


@router.get("/dashboard", response_model=Any)
async def get_dashboard_overview(
    current_user: User = Depends(require_roles("keeper", "director", "quality_inspector", "regulator", "purchaser")),
    db: Session = Depends(get_db),
):
    from app.models.base_data import Warehouse, GrainPile, GrainType
    from app.models.warning_workorder import Warning, Workorder
    from app.models.stock import StockIn, StockOut, ReplenishmentRequest
    from app.models.rotation import RotationPlan
    from app.models.sensor import Sensor

    today = date.today()
    today_start = datetime.combine(today, datetime.min.time())
    today_end = today_start + timedelta(days=1)

    total_capacity = db.query(func.sum(Warehouse.capacity)).scalar() or 0
    total_stock = db.query(func.sum(GrainPile.weight)).filter(GrainPile.status == "stored").scalar() or 0

    today_in = (
        db.query(func.sum(StockIn.net_weight))
        .filter(StockIn.status == "completed", StockIn.completed_at >= today_start, StockIn.completed_at < today_end)
        .scalar()
        or 0
    )
    today_out = (
        db.query(func.sum(StockOut.net_weight))
        .filter(StockOut.status == "completed", StockOut.completed_at >= today_start, StockOut.completed_at < today_end)
        .scalar()
        or 0
    )

    pending_warnings = db.query(Warning).filter(Warning.status.in_(["pending", "acknowledged"])).count()
    critical_warnings = db.query(Warning).filter(
        Warning.status.in_(["pending", "acknowledged"]),
        Warning.level.in_(["urgent", "critical"]),
    ).count()

    pending_workorders = db.query(Workorder).filter(Workorder.status.in_(["pending", "assigned"])).count()
    processing_workorders = db.query(Workorder).filter(Workorder.status == "processing").count()
    stubborn_workorders = db.query(Workorder).filter(Workorder.is_stubborn == True, Workorder.status != "completed").count()

    pending_rotations = db.query(RotationPlan).filter(
        RotationPlan.status.in_(["draft", "awaiting_approval", "approving"])
    ).count()
    approving_rotations = db.query(RotationPlan).filter(RotationPlan.status == "approving").count()

    pending_replenishments = db.query(ReplenishmentRequest).filter(
        ReplenishmentRequest.status.in_(["pending", "reviewed"])
    ).count()

    sensor_count = db.query(Sensor).count()
    online_sensors = db.query(Sensor).filter(Sensor.status == "online").count()

    latest_report = db.query(DailyReport).order_by(DailyReport.report_date.desc()).first()
    report_summary = None
    if latest_report:
        report_summary = {
            "report_date": latest_report.report_date.isoformat(),
            "temp_compliance": latest_report.temperature_compliance_rate,
            "hum_compliance": latest_report.humidity_compliance_rate,
            "loss_rate": latest_report.avg_loss_rate,
        }

    grain_types_data = (
        db.query(
            GrainType.name.label("name"),
            func.coalesce(func.sum(GrainPile.weight), 0).label("weight"),
        )
        .outerjoin(GrainPile, and_(GrainPile.grain_type_id == GrainType.id, GrainPile.status == "stored"))
        .filter(GrainType.is_active == True)
        .group_by(GrainType.id)
        .order_by(func.sum(GrainPile.weight).desc())
        .all()
    )
    stock_distribution = [{"name": g.name, "value": round(float(g.weight or 0), 2)} for g in grain_types_data]

    return success_response(
        data={
            "kpi_cards": [
                {"title": "总容量", "value": round(total_capacity, 2), "unit": "吨", "icon": "warehouse"},
                {"title": "当前库存", "value": round(total_stock, 2), "unit": "吨", "icon": "stack", "trend": round((total_stock / total_capacity * 100) if total_capacity else 0, 2), "trend_suffix": "% 使用率"},
                {"title": "今日入库", "value": round(today_in, 2), "unit": "吨", "icon": "trending_up"},
                {"title": "今日出库", "value": round(today_out, 2), "unit": "吨", "icon": "trending_down"},
                {"title": "待处理预警", "value": pending_warnings, "unit": "条", "icon": "warning", "danger": critical_warnings, "danger_suffix": f"条严重"},
                {"title": "待处理工单", "value": pending_workorders, "unit": "张", "icon": "assignment", "info": processing_workorders, "info_suffix": "张处理中"},
            ],
            "attention_items": {
                "stubborn_workorders": stubborn_workorders,
                "approving_rotations": approving_rotations,
                "pending_rotations": pending_rotations,
                "pending_replenishments": pending_replenishments,
                "online_sensor_rate": round(online_sensors / sensor_count * 100, 2) if sensor_count > 0 else 0,
            },
            "latest_report": report_summary,
            "stock_distribution": stock_distribution,
            "updated_at": datetime.utcnow().isoformat(),
        }
    )
