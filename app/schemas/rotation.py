from typing import List, Optional, Any
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class RotationPlanPileCreate(BaseModel):
    grain_pile_id: str = Field(..., description="粮堆ID")
    planned_out_weight: float = Field(..., gt=0, description="计划出库重量(吨)")


class RotationPlanBase(BaseModel):
    type: str = Field("routine", max_length=30, description="轮换类型")
    name: str = Field(..., max_length=200, description="计划名称")
    plan_year: int = Field(..., description="计划年度")
    plan_quarter: Optional[int] = Field(None, description="计划季度")
    grain_type_id: str = Field(..., description="粮食品种ID")
    grain_type_name: Optional[str] = Field(None, description="粮食品种名称")
    total_out_amount: float = Field(..., gt=0, description="计划出库总量(吨)")
    total_in_amount: float = Field(..., gt=0, description="计划补库总量(吨)")
    estimated_start_date: Optional[datetime] = Field(None, description="预计开始日期")
    estimated_end_date: Optional[datetime] = Field(None, description="预计结束日期")
    market_price_estimation: Optional[float] = Field(None, description="预估行情单价")
    estimated_profit: Optional[float] = Field(None, description="预估收益")
    storage_age_reason: Optional[str] = Field(None, description="存储年限因素")
    quality_reason: Optional[str] = Field(None, description="品质因素")
    market_reason: Optional[str] = Field(None, description="市场行情因素")
    reason_summary: Optional[str] = Field(None, description="综合理由")
    approval_urgency: str = Field("normal", max_length=20, description="审批紧急程度")


class RotationPlanCreate(RotationPlanBase):
    grain_piles: List[RotationPlanPileCreate] = Field(..., description="涉及粮堆列表")


class RotationPlanUpdate(BaseModel):
    name: Optional[str] = None
    total_out_amount: Optional[float] = None
    total_in_amount: Optional[float] = None
    estimated_start_date: Optional[datetime] = None
    estimated_end_date: Optional[datetime] = None
    market_price_estimation: Optional[float] = None
    estimated_profit: Optional[float] = None
    reason_summary: Optional[str] = None


class RotationPlanSubmit(BaseModel):
    note: Optional[str] = Field(None, description="提交说明")


class RotationApprovalAction(BaseModel):
    action: str = Field(..., description="操作(approve/reject)")
    approval_note: Optional[str] = Field(None, description="审批意见")
    rejection_reason: Optional[str] = Field(None, description="驳回原因")


class RotationPlanPileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    rotation_plan_id: str
    grain_pile_id: str
    grain_pile_code: Optional[str]
    warehouse_id: Optional[str]
    warehouse_name: Optional[str]
    grain_type_name: Optional[str]
    grade: Optional[str]
    production_year: Optional[int]
    current_weight: float
    planned_out_weight: float
    storage_days: Optional[int]
    quality_score: Optional[float]
    rotation_priority: Optional[float]
    rotation_reason: Optional[str]
    created_at: datetime


class RotationApprovalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    rotation_plan_id: str
    level: int
    level_name: Optional[str] = None
    role_name: str
    approver_id: Optional[str]
    status: str
    approval_note: Optional[str]
    rejection_reason: Optional[str]
    created_at: datetime
    assigned_at: Optional[datetime]
    approved_at: Optional[datetime]
    rejected_at: Optional[datetime]
    reminded_count: int
    is_timeout: Optional[bool] = None


class RotationPlanResponse(RotationPlanBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    code: str
    status: str
    current_approval_level: int
    total_approval_levels: Optional[int] = None
    auto_suggested: bool
    suggestion_score: Optional[float]
    created_by: Optional[str]
    created_at: datetime
    updated_at: datetime
    grain_piles: List[RotationPlanPileResponse] = []
    approvals: List[RotationApprovalResponse] = []
    is_approval_timeout: Optional[bool] = None


class RotationSuggestionItem(BaseModel):
    grain_pile_id: str
    grain_pile_code: str
    warehouse_id: str
    warehouse_name: str
    grain_type_id: str
    grain_type_name: str
    grade: Optional[str]
    production_year: Optional[int]
    current_weight: float
    intake_date: datetime
    storage_days: int
    storage_age_ratio: float
    quality_score: Optional[float]
    quality_drop_rate: Optional[float]
    market_factor: Optional[float]
    suggestion_score: float
    suggestion_reason: str
    recommended_action: str
    priority_level: str


class RotationSuggestionResponse(BaseModel):
    grain_type_id: str
    grain_type_name: str
    total_piles: int
    total_weight: float
    need_rotation_piles: int
    need_rotation_weight: float
    suggestions: List[RotationSuggestionItem]


class PurchaseSaleTaskBase(BaseModel):
    type: str = Field(..., max_length=20, description="任务类型(purchase/sale)")
    name: str = Field(..., max_length=200, description="任务名称")
    grain_type_id: str = Field(..., description="粮食品种ID")
    grain_type_name: Optional[str] = Field(None, description="粮食品种名称")
    grade: Optional[str] = Field(None, max_length=20, description="等级")
    quantity: float = Field(..., gt=0, description="数量(吨)")
    unit_price: Optional[float] = Field(None, description="单价")
    total_amount: Optional[float] = Field(None, description="总金额")
    price_tolerance: Optional[float] = Field(None, description="价格浮动范围")
    start_date: Optional[datetime] = Field(None, description="开始日期")
    deadline: Optional[datetime] = Field(None, description="截止日期")
    counterparty: Optional[str] = Field(None, max_length=200, description="交易方")
    contract_no: Optional[str] = Field(None, max_length=50, description="合同号")
    responsible_person: Optional[str] = Field(None, max_length=100, description="负责人")
    contact_phone: Optional[str] = Field(None, max_length=20, description="联系电话")
    remark: Optional[str] = Field(None, description="备注")


class PurchaseSaleTaskCreate(PurchaseSaleTaskBase):
    rotation_plan_id: str = Field(..., description="轮换计划ID")


class PurchaseSaleTaskUpdate(BaseModel):
    completed_quantity: Optional[float] = None
    unit_price: Optional[float] = None
    total_amount: Optional[float] = None
    counterparty: Optional[str] = None
    contract_no: Optional[str] = None
    status: Optional[str] = None
    responsible_person: Optional[str] = None
    contact_phone: Optional[str] = None
    remark: Optional[str] = None


class PurchaseSaleTaskResponse(PurchaseSaleTaskBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    code: str
    rotation_plan_id: str
    completed_quantity: float
    status: str
    progress_percent: Optional[float] = None
    is_overdue: Optional[bool] = None
    created_by: Optional[str]
    created_at: datetime
    updated_at: datetime
