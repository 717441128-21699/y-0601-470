from typing import List, Optional, Any
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class StockInItemCreate(BaseModel):
    grain_type_id: str = Field(..., description="粮食品种ID")
    grain_type_name: Optional[str] = Field(None, description="粮食品种名称")
    grade: Optional[str] = Field(None, max_length=20, description="等级")
    production_year: Optional[int] = Field(None, description="生产年份")
    origin: Optional[str] = Field(None, max_length=100, description="产地")
    moisture_content: float = Field(..., gt=0, description="水分含量%")
    impurity_content: float = Field(0, ge=0, description="杂质含量%")
    gross_weight: float = Field(..., gt=0, description="毛重(吨)")
    net_weight: float = Field(..., gt=0, description="净重(吨)")
    tare_weight: Optional[float] = Field(None, description="皮重(吨)")
    unit_price: Optional[float] = Field(None, description="单价")
    quality_score: Optional[float] = Field(None, description="品质评分")
    inspection_note: Optional[str] = Field(None, description="质检备注")
    warehouse_id: Optional[str] = Field(None, description="指定仓房ID")


class StockInBase(BaseModel):
    type: str = Field("purchase", max_length=30, description="入库类型")
    source_type: Optional[str] = Field(None, max_length=30, description="来源类型")
    source_name: Optional[str] = Field(None, max_length=200, description="来源名称")
    contract_no: Optional[str] = Field(None, max_length=50, description="合同号")
    vehicle_no: Optional[str] = Field(None, max_length=100, description="车牌号")
    driver_name: Optional[str] = Field(None, max_length=50, description="司机姓名")
    driver_phone: Optional[str] = Field(None, max_length=20, description="司机电话")
    total_weight: float = Field(..., gt=0, description="总重量(吨)")
    net_weight: float = Field(..., gt=0, description="总净重(吨)")
    tare_weight: Optional[float] = Field(None, description="总皮重(吨)")
    is_auto_allocated: bool = Field(True, description="是否自动分配仓房")
    allocation_note: Optional[str] = Field(None, description="分配说明")
    remark: Optional[str] = Field(None, description="备注")


class StockInCreate(StockInBase):
    items: List[StockInItemCreate] = Field(..., description="入库明细")


class StockInUpdateStatus(BaseModel):
    status: str = Field(..., description="状态")
    note: Optional[str] = Field(None, description="备注")


class StockInItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    stock_in_id: str
    grain_type_id: str
    grain_type_name: Optional[str]
    grade: Optional[str]
    production_year: Optional[int]
    origin: Optional[str]
    moisture_content: float
    impurity_content: float
    gross_weight: float
    net_weight: float
    warehouse_id: str
    warehouse_name: Optional[str]
    grain_pile_id: Optional[str]
    grain_pile_code: Optional[str]
    quality_score: Optional[float]
    created_at: datetime


class StockInResponse(StockInBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    code: str
    total_items: int
    status: str
    operator_id: Optional[str]
    inspected_by: Optional[str]
    inspected_at: Optional[datetime]
    approved_by: Optional[str]
    approved_at: Optional[datetime]
    completed_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    items: List[StockInItemResponse] = []


class WarehouseAllocationSuggestion(BaseModel):
    grain_type_id: str
    grain_type_name: str
    net_weight: float
    suggested_warehouse_id: str
    suggested_warehouse_name: str
    suggested_warehouse_code: str
    available_capacity: float
    allocation_score: float
    reason: str


class StockInAllocationResponse(BaseModel):
    suggestions: List[WarehouseAllocationSuggestion]
    can_allocate: bool
    total_available_capacity: float


class StockOutItemCreate(BaseModel):
    grain_pile_id: str = Field(..., description="粮堆ID")
    planned_weight: float = Field(..., gt=0, description="计划出库重量(吨)")
    actual_weight: Optional[float] = Field(None, description="实际出库重量(吨)")
    unit_price: Optional[float] = Field(None, description="单价")


class StockOutBase(BaseModel):
    type: str = Field("sale", max_length=30, description="出库类型")
    purpose: Optional[str] = Field(None, max_length=100, description="用途")
    destination: Optional[str] = Field(None, max_length=200, description="目的地")
    receiver: Optional[str] = Field(None, max_length=100, description="接收人")
    receiver_phone: Optional[str] = Field(None, max_length=20, description="接收人电话")
    contract_no: Optional[str] = Field(None, max_length=50, description="合同号")
    rotation_plan_id: Optional[str] = Field(None, description="轮换计划ID")
    total_weight: float = Field(..., gt=0, description="计划总重量(吨)")
    net_weight: float = Field(..., gt=0, description="实际总净重(吨)")
    tare_weight: Optional[float] = Field(None, description="总皮重(吨)")
    use_fifo: bool = Field(True, description="是否先进先出")
    remark: Optional[str] = Field(None, description="备注")


class StockOutCreate(StockOutBase):
    items: List[StockOutItemCreate] = Field(..., description="出库明细")


class StockOutFIFOSuggestionRequest(BaseModel):
    grain_type_id: str = Field(..., description="粮食品种ID")
    required_weight: float = Field(..., gt=0, description="需求重量(吨)")
    warehouse_id: Optional[str] = Field(None, description="指定仓房ID")


class StockOutFIFOSuggestionItem(BaseModel):
    grain_pile_id: str
    grain_pile_code: str
    warehouse_id: str
    warehouse_name: str
    grain_type_name: str
    grade: Optional[str]
    production_year: Optional[int]
    intake_date: datetime
    storage_days: int
    current_weight: float
    suggested_out_weight: float
    quality_score: Optional[float]
    weight_loss_rate: float


class StockOutFIFOSuggestionResponse(BaseModel):
    can_fulfill: bool
    total_available_weight: float
    total_suggested_weight: float
    suggestions: List[StockOutFIFOSuggestionItem]
    total_initial_weight: float
    estimated_loss_amount: float
    estimated_loss_rate: float


class StockOutItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    stock_out_id: str
    grain_type_id: str
    grain_type_name: Optional[str]
    grade: Optional[str]
    planned_weight: float
    actual_weight: float
    initial_weight: Optional[float]
    warehouse_id: str
    warehouse_name: Optional[str]
    grain_pile_id: str
    grain_pile_code: Optional[str]
    intake_date: Optional[datetime]
    storage_days: Optional[int]
    quality_score: Optional[float]
    loss_rate: Optional[float]
    loss_amount: Optional[float]
    is_loss_abnormal: bool
    created_at: datetime


class StockOutResponse(StockOutBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    code: str
    total_items: int
    standard_loss_rate: float
    actual_loss_rate: Optional[float]
    loss_amount: Optional[float]
    is_loss_abnormal: bool
    status: str
    operator_id: Optional[str]
    inspected_by: Optional[str]
    inspected_at: Optional[datetime]
    approved_by: Optional[str]
    approved_at: Optional[datetime]
    completed_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    items: List[StockOutItemResponse] = []


class LossReviewBase(BaseModel):
    stock_out_id: str = Field(..., description="出库单ID")
    reason: str = Field(..., description="损耗原因")
    cause_category: Optional[str] = Field(None, max_length=50, description="原因分类")
    measures: Optional[str] = Field(None, description="整改措施")
    responsible_person: Optional[str] = Field(None, max_length=100, description="责任人")


class LossReviewCreate(LossReviewBase):
    pass


class LossReviewReview(BaseModel):
    review_result: str = Field(..., description="审核结果")
    review_note: str = Field(..., description="审核意见")


class LossReviewApprove(BaseModel):
    approval_note: str = Field(..., description="审批意见")


class LossReviewResponse(LossReviewBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    code: str
    standard_loss_rate: float
    actual_loss_rate: float
    excess_rate: float
    total_loss_amount: float
    excess_loss_amount: float
    status: str
    filed_by: Optional[str]
    reviewed_by: Optional[str]
    reviewed_at: Optional[datetime]
    review_result: Optional[str]
    approved_by: Optional[str]
    approved_at: Optional[datetime]
    created_at: datetime


class ReplenishmentBase(BaseModel):
    grain_type_id: str = Field(..., description="粮食品种ID")
    warehouse_id: str = Field(..., description="仓房ID")
    requested_amount: float = Field(..., gt=0, description="申请补库数量(吨)")
    urgency: str = Field("normal", max_length=20, description="紧急程度")
    expected_date: Optional[datetime] = Field(None, description="期望到货日期")
    reason: Optional[str] = Field(None, description="申请原因")


class ReplenishmentCreate(ReplenishmentBase):
    pass


class ReplenishmentReview(BaseModel):
    review_result: str = Field(..., description="审核结果")
    review_note: str = Field(..., description="审核意见")
    adjusted_amount: Optional[float] = Field(None, description="调整后数量")


class ReplenishmentApprove(BaseModel):
    approval_note: str = Field(..., description="审批意见")
    related_purchase_order: Optional[str] = Field(None, description="关联采购订单号")


class ReplenishmentResponse(ReplenishmentBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    code: str
    grain_type_name: Optional[str]
    warehouse_name: Optional[str]
    current_stock: float
    safety_stock: float
    shortage_amount: float
    recommended_amount: float
    status: str
    trigger_type: str
    created_by: Optional[str]
    reviewed_by: Optional[str]
    reviewed_at: Optional[datetime]
    review_result: Optional[str]
    approved_by: Optional[str]
    approved_at: Optional[datetime]
    related_purchase_order: Optional[str]
    created_at: datetime
    updated_at: datetime
