from typing import List, Optional, Any
from datetime import datetime, date
from pydantic import BaseModel, Field, ConfigDict


class DailyReportGrainResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    report_id: str
    grain_type_id: str
    grain_type_name: str
    category: Optional[str]
    current_stock: float
    safety_stock: float
    stock_in_weight: float
    stock_out_weight: float
    grain_pile_count: int
    avg_storage_days: int
    avg_quality_score: Optional[float]
    need_rotation_count: int
    loss_amount: float
    avg_loss_rate: float
    warning_count: int


class DailyReportWarehouseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    report_id: str
    warehouse_id: str
    warehouse_name: str
    warehouse_code: Optional[str]
    capacity: float
    used_capacity: float
    usage_rate: float
    grain_pile_count: int
    stock_in_weight: float
    stock_out_weight: float
    sensor_count: int
    online_sensor_count: int
    warning_count: int
    pending_warning_count: int
    workorder_count: int
    pending_workorder_count: int
    avg_temperature: Optional[float]
    avg_humidity: Optional[float]
    temperature_compliance_rate: float
    humidity_compliance_rate: float


class DailyReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    report_date: date
    report_code: str
    warehouse_count: int
    grain_pile_count: int
    total_capacity: float
    total_stock: float
    capacity_usage_rate: float
    stock_in_count: int
    stock_in_weight: float
    stock_out_count: int
    stock_out_weight: float
    total_loss_amount: float
    avg_loss_rate: float
    abnormal_loss_count: int
    sensor_count: int
    online_sensor_count: int
    sensor_report_count: int
    warning_count: int
    pending_warning_count: int
    resolved_warning_count: int
    temperature_warning_count: int
    humidity_warning_count: int
    pest_warning_count: int
    workorder_count: int
    pending_workorder_count: int
    processing_workorder_count: int
    completed_workorder_count: int
    stubborn_workorder_count: int
    avg_response_time_minutes: Optional[float]
    avg_handling_time_minutes: Optional[float]
    temperature_avg: Optional[float]
    temperature_max: Optional[float]
    temperature_min: Optional[float]
    temperature_compliance_rate: float
    humidity_avg: Optional[float]
    humidity_max: Optional[float]
    humidity_min: Optional[float]
    humidity_compliance_rate: float
    rotation_plan_count: int
    pending_rotation_count: int
    approving_rotation_count: int
    approved_rotation_count: int
    replenishment_count: int
    pending_replenishment_count: int
    status: str
    generated_at: datetime
    created_at: datetime
    grain_details: List[DailyReportGrainResponse] = []
    warehouse_details: List[DailyReportWarehouseResponse] = []


class ReportQueryRequest(BaseModel):
    start_date: date = Field(..., description="开始日期")
    end_date: date = Field(..., description="结束日期")
    grain_type_id: Optional[str] = Field(None, description="粮食品种ID")
    warehouse_id: Optional[str] = Field(None, description="仓房ID")
    report_type: str = Field("summary", max_length=30, description="报表类型")


class InventorySummaryItem(BaseModel):
    grain_type_id: str
    grain_type_name: str
    category: Optional[str]
    pile_count: int
    warehouse_count: int
    total_weight: float
    avg_moisture: Optional[float]
    avg_storage_days: int
    safety_stock: float
    shortage: float
    need_rotation_count: int
    below_safety: bool


class InventorySummaryResponse(BaseModel):
    total_piles: int
    total_weight: float
    total_capacity: float
    usage_rate: float
    warehouse_count: int
    grain_type_count: int
    items: List[InventorySummaryItem]
    by_warehouse: List[dict]


class TrendDataPoint(BaseModel):
    date: date
    value: float


class TrendResponse(BaseModel):
    metric_name: str
    metric_unit: str
    start_date: date
    end_date: date
    data: List[TrendDataPoint]
    avg_value: float
    max_value: float
    min_value: float
    total_value: float


class WarningStatsResponse(BaseModel):
    period: str
    total_count: int
    pending_count: int
    resolved_count: int
    avg_resolve_minutes: Optional[float]
    by_level: dict
    by_type: dict
    by_warehouse: dict
    trend: List[dict]


class WorkorderStatsResponse(BaseModel):
    period: str
    total_count: int
    pending_count: int
    processing_count: int
    completed_count: int
    stubborn_count: int
    avg_response_minutes: Optional[float]
    avg_handling_minutes: Optional[float]
    completion_rate: float
    by_priority: dict
    by_type: dict
    by_warehouse: dict
    by_keeper: List[dict]
