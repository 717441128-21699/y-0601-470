from typing import List, Optional, Any
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class WarningBase(BaseModel):
    type: str = Field(..., max_length=30, description="预警类型(temperature/humidity/pest/other)")
    subtype: Optional[str] = Field(None, max_length=50, description="预警子类型")
    level: str = Field(..., max_length=20, description="预警级别(notice/warning/urgent/critical)")
    title: str = Field(..., max_length=200, description="预警标题")
    description: Optional[str] = Field(None, description="预警描述")
    warehouse_id: str = Field(..., description="仓房ID")
    grain_pile_id: Optional[str] = Field(None, description="粮堆ID")
    sensor_id: Optional[str] = Field(None, description="传感器ID")
    sensor_value: Optional[float] = Field(None, description="传感器值")
    threshold_value: Optional[float] = Field(None, description="阈值")
    temperature: Optional[float] = Field(None, description="温度")
    humidity: Optional[float] = Field(None, description="湿度")
    pest_density: Optional[float] = Field(None, description="害虫密度")
    location: Optional[str] = Field(None, max_length=200, description="位置")


class WarningCreate(WarningBase):
    pass


class WarningAcknowledge(BaseModel):
    note: Optional[str] = Field(None, description="确认备注")


class WarningResolve(BaseModel):
    resolution_note: str = Field(..., description="处理说明")
    generate_workorder: bool = Field(False, description="是否生成工单")


class WarningResponse(WarningBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    code: str
    status: str
    auto_handled: bool
    has_workorder: bool
    workorder_id: Optional[str]
    first_warning_time: datetime
    last_warning_time: datetime
    warning_count: int
    acknowledged_at: Optional[datetime]
    resolved_at: Optional[datetime]
    duration_minutes: Optional[int] = None
    is_timeout: Optional[bool] = None
    created_at: datetime
    updated_at: datetime


class WorkorderBase(BaseModel):
    type: str = Field(..., max_length=30, description="工单类型(treatment/inspection/maintenance/loss_review/other)")
    subtype: Optional[str] = Field(None, max_length=50, description="工单子类型")
    priority: str = Field("normal", max_length=20, description="优先级(low/normal/high/urgent)")
    title: str = Field(..., max_length=200, description="工单标题")
    description: Optional[str] = Field(None, description="工单描述")
    warehouse_id: str = Field(..., description="仓房ID")
    grain_pile_id: Optional[str] = Field(None, description="粮堆ID")
    location: Optional[str] = Field(None, max_length=200, description="位置")
    latitude: Optional[float] = Field(None, description="纬度")
    longitude: Optional[float] = Field(None, description="经度")
    warning_id: Optional[str] = Field(None, description="关联预警ID")
    assigned_keeper_id: Optional[str] = Field(None, description="指派保管员ID")
    issue_category: Optional[str] = Field(None, max_length=50, description="问题分类")
    expected_finish_at: Optional[datetime] = Field(None, description="期望完成时间")


class WorkorderCreate(WorkorderBase):
    pass


class WorkorderAssign(BaseModel):
    assigned_keeper_id: str = Field(..., description="保管员ID")
    note: Optional[str] = Field(None, description="指派备注")


class WorkorderStart(BaseModel):
    description: Optional[str] = Field(None, description="处理说明")


class WorkorderProgress(BaseModel):
    description: str = Field(..., description="进展描述")
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    moisture_content: Optional[float] = None
    pest_count: Optional[int] = None
    attachments: Optional[str] = None


class WorkorderComplete(BaseModel):
    description: str = Field(..., description="完成说明")
    result: str = Field("resolved", description="处理结果(resolved/partially_resolved/escalated)")
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    moisture_content: Optional[float] = None
    pest_count: Optional[int] = None
    attachments: Optional[str] = None


class WorkorderReview(BaseModel):
    review_result: str = Field(..., description="审核结果(pass/fail/rework)")
    review_note: str = Field(..., description="审核意见")


class WorkorderResponse(WorkorderBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    code: str
    status: str
    is_stubborn: bool
    stubborn_notified: bool
    first_response_at: Optional[datetime]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    review_at: Optional[datetime]
    review_result: Optional[str]
    response_time_minutes: Optional[int] = None
    handling_time_minutes: Optional[int] = None
    is_response_timeout: Optional[bool] = None
    created_by: Optional[str]
    created_at: datetime
    updated_at: datetime


class WorkorderRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    workorder_id: str
    action: str
    record_type: str
    handled_by: str
    handled_at: datetime
    before_status: Optional[str]
    after_status: Optional[str]
    description: Optional[str]
    temperature: Optional[float]
    humidity: Optional[float]
    moisture_content: Optional[float]
    pest_count: Optional[int]
    created_at: datetime
