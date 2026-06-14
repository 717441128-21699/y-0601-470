from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Float, Text, Date, Index
from sqlalchemy.orm import relationship
from datetime import datetime
from app.core.database import Base
from app.utils.common import generate_uuid


class DailyReport(Base):
    __tablename__ = "daily_reports"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    report_date = Column(Date, nullable=False, unique=True, index=True)
    report_code = Column(String(30), unique=True, nullable=False)
    warehouse_count = Column(Integer, default=0)
    grain_pile_count = Column(Integer, default=0)
    total_capacity = Column(Float, default=0)
    total_stock = Column(Float, default=0)
    capacity_usage_rate = Column(Float, default=0)

    stock_in_count = Column(Integer, default=0)
    stock_in_weight = Column(Float, default=0)
    stock_out_count = Column(Integer, default=0)
    stock_out_weight = Column(Float, default=0)

    total_loss_amount = Column(Float, default=0)
    avg_loss_rate = Column(Float, default=0)
    abnormal_loss_count = Column(Integer, default=0)

    sensor_count = Column(Integer, default=0)
    online_sensor_count = Column(Integer, default=0)
    sensor_report_count = Column(Integer, default=0)

    warning_count = Column(Integer, default=0)
    pending_warning_count = Column(Integer, default=0)
    resolved_warning_count = Column(Integer, default=0)
    temperature_warning_count = Column(Integer, default=0)
    humidity_warning_count = Column(Integer, default=0)
    pest_warning_count = Column(Integer, default=0)
    other_warning_count = Column(Integer, default=0)

    workorder_count = Column(Integer, default=0)
    pending_workorder_count = Column(Integer, default=0)
    processing_workorder_count = Column(Integer, default=0)
    completed_workorder_count = Column(Integer, default=0)
    stubborn_workorder_count = Column(Integer, default=0)
    avg_response_time_minutes = Column(Float)
    avg_handling_time_minutes = Column(Float)

    temperature_avg = Column(Float)
    temperature_max = Column(Float)
    temperature_min = Column(Float)
    temperature_compliant_count = Column(Integer, default=0)
    temperature_compliance_rate = Column(Float, default=0)

    humidity_avg = Column(Float)
    humidity_max = Column(Float)
    humidity_min = Column(Float)
    humidity_compliant_count = Column(Integer, default=0)
    humidity_compliance_rate = Column(Float, default=0)

    rotation_plan_count = Column(Integer, default=0)
    pending_rotation_count = Column(Integer, default=0)
    approving_rotation_count = Column(Integer, default=0)
    approved_rotation_count = Column(Integer, default=0)
    purchase_task_count = Column(Integer, default=0)
    sale_task_count = Column(Integer, default=0)

    replenishment_count = Column(Integer, default=0)
    pending_replenishment_count = Column(Integer, default=0)

    status = Column(String(20), default="generated")
    generated_by = Column(String(36))
    generated_at = Column(DateTime, default=datetime.utcnow)
    reviewed_by = Column(String(36))
    reviewed_at = Column(DateTime)
    remark = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    grain_details = relationship("DailyReportGrain", back_populates="report", cascade="all, delete-orphan")
    warehouse_details = relationship("DailyReportWarehouse", back_populates="report", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<DailyReport {self.report_date}>"


class DailyReportGrain(Base):
    __tablename__ = "daily_report_grains"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    report_id = Column(String(36), ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=False, index=True)
    grain_type_id = Column(String(36), nullable=False)
    grain_type_name = Column(String(50), nullable=False)
    category = Column(String(30))
    current_stock = Column(Float, default=0)
    safety_stock = Column(Float, default=0)
    stock_in_weight = Column(Float, default=0)
    stock_out_weight = Column(Float, default=0)
    grain_pile_count = Column(Integer, default=0)
    avg_storage_days = Column(Integer, default=0)
    avg_quality_score = Column(Float)
    need_rotation_count = Column(Integer, default=0)
    loss_amount = Column(Float, default=0)
    avg_loss_rate = Column(Float, default=0)
    warning_count = Column(Integer, default=0)

    report = relationship("DailyReport", back_populates="grain_details")

    def __repr__(self):
        return f"<DailyReportGrain {self.grain_type_name}>"


class DailyReportWarehouse(Base):
    __tablename__ = "daily_report_warehouses"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    report_id = Column(String(36), ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=False, index=True)
    warehouse_id = Column(String(36), nullable=False)
    warehouse_name = Column(String(100), nullable=False)
    warehouse_code = Column(String(30))
    capacity = Column(Float, default=0)
    used_capacity = Column(Float, default=0)
    usage_rate = Column(Float, default=0)
    grain_pile_count = Column(Integer, default=0)
    stock_in_weight = Column(Float, default=0)
    stock_out_weight = Column(Float, default=0)
    sensor_count = Column(Integer, default=0)
    online_sensor_count = Column(Integer, default=0)
    warning_count = Column(Integer, default=0)
    pending_warning_count = Column(Integer, default=0)
    workorder_count = Column(Integer, default=0)
    pending_workorder_count = Column(Integer, default=0)
    avg_temperature = Column(Float)
    avg_humidity = Column(Float)
    temperature_compliance_rate = Column(Float, default=0)
    humidity_compliance_rate = Column(Float, default=0)

    report = relationship("DailyReport", back_populates="warehouse_details")

    def __repr__(self):
        return f"<DailyReportWarehouse {self.warehouse_name}>"


class OperationStats(Base):
    __tablename__ = "operation_stats"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    stat_type = Column(String(30), nullable=False)
    stat_period = Column(String(20), nullable=False)
    stat_date = Column(Date, nullable=False)
    grain_type_id = Column(String(36))
    warehouse_id = Column(String(36))

    metric_name = Column(String(100), nullable=False)
    metric_value = Column(Float, default=0)
    metric_unit = Column(String(20))
    previous_value = Column(Float)
    growth_rate = Column(Float)
    rank = Column(Integer)

    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("idx_stats_period_date", "stat_type", "stat_period", "stat_date"),
    )

    def __repr__(self):
        return f"<OperationStats {self.metric_name}:{self.metric_value}>"
