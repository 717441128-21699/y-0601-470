from typing import List, Optional, Any
from datetime import datetime, date
from pydantic import BaseModel, Field, ConfigDict


class GrainTypeBase(BaseModel):
    name: str = Field(..., max_length=50, description="粮食名称")
    code: str = Field(..., max_length=20, description="粮食编码")
    category: str = Field(..., max_length=30, description="分类")
    standard_moisture: float = Field(..., gt=0, description="标准水分%")
    standard_impurity: float = Field(1.0, ge=0, description="标准杂质%")
    rotation_years: int = Field(..., gt=0, description="常规存储年限(年)")
    description: Optional[str] = Field(None, max_length=500, description="描述")


class GrainTypeCreate(GrainTypeBase):
    pass


class GrainTypeUpdate(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    standard_moisture: Optional[float] = None
    standard_impurity: Optional[float] = None
    rotation_years: Optional[int] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None


class GrainTypeResponse(GrainTypeBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class WarehouseBase(BaseModel):
    code: str = Field(..., max_length=30, description="仓房编号")
    name: str = Field(..., max_length=100, description="仓房名称")
    type: str = Field(..., max_length=30, description="仓房类型")
    capacity: float = Field(..., gt=0, description="设计容量(吨)")
    address: Optional[str] = Field(None, max_length=255, description="地址")
    latitude: Optional[float] = Field(None, description="纬度")
    longitude: Optional[float] = Field(None, description="经度")
    floor_type: Optional[str] = Field(None, max_length=50, description="地面类型")
    wall_type: Optional[str] = Field(None, max_length=50, description="墙体类型")
    roof_type: Optional[str] = Field(None, max_length=50, description="屋顶类型")
    ventilation_type: Optional[str] = Field(None, max_length=50, description="通风方式")
    has_fumigation: bool = Field(True, description="是否具备熏蒸能力")
    has_temperature_control: bool = Field(False, description="是否具备控温能力")
    manager_id: Optional[str] = Field(None, description="保管员ID")
    description: Optional[str] = Field(None, max_length=500, description="描述")


class WarehouseCreate(WarehouseBase):
    pass


class WarehouseUpdate(BaseModel):
    name: Optional[str] = None
    type: Optional[str] = None
    capacity: Optional[float] = None
    address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    floor_type: Optional[str] = None
    wall_type: Optional[str] = None
    roof_type: Optional[str] = None
    ventilation_type: Optional[str] = None
    has_fumigation: Optional[bool] = None
    has_temperature_control: Optional[bool] = None
    manager_id: Optional[str] = None
    status: Optional[str] = None
    description: Optional[str] = None


class WarehouseResponse(WarehouseBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    used_capacity: float
    available_capacity: Optional[float] = None
    usage_rate: Optional[float] = None
    status: str
    created_at: datetime
    updated_at: datetime
    manager: Optional[Any] = None


class GrainPileBase(BaseModel):
    warehouse_id: str = Field(..., description="仓房ID")
    grain_type_id: str = Field(..., description="粮食品种ID")
    grade: Optional[str] = Field(None, max_length=20, description="等级")
    production_year: Optional[int] = Field(None, description="生产年份")
    origin: Optional[str] = Field(None, max_length=100, description="产地")
    moisture_content: float = Field(..., gt=0, description="水分含量%")
    impurity_content: float = Field(0, ge=0, description="杂质含量%")
    weight: float = Field(..., gt=0, description="当前重量(吨)")
    volume: Optional[float] = Field(None, description="体积")
    pile_height: Optional[float] = Field(None, description="堆高(米)")
    stacking_method: Optional[str] = Field(None, max_length=50, description="堆存方式")
    position: Optional[str] = Field(None, max_length=100, description="位置")


class GrainPileCreate(GrainPileBase):
    pass


class GrainPileUpdate(BaseModel):
    grade: Optional[str] = None
    weight: Optional[float] = None
    moisture_content: Optional[float] = None
    impurity_content: Optional[float] = None
    status: Optional[str] = None
    quality_score: Optional[float] = None
    position: Optional[str] = None


class GrainPileResponse(GrainPileBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    code: str
    initial_weight: float
    status: str
    intake_date: datetime
    storage_days: Optional[int] = None
    loss_rate: Optional[float] = None
    quality_score: Optional[float] = None
    is_fifo_marked: bool
    created_at: datetime
    updated_at: datetime
    warehouse: Optional[WarehouseResponse] = None
    grain_type: Optional[GrainTypeResponse] = None


class GrainRecordBase(BaseModel):
    grain_pile_id: str = Field(..., description="粮堆ID")
    record_type: str = Field(..., max_length=30, description="记录类型")
    temperature: Optional[float] = Field(None, description="温度")
    humidity: Optional[float] = Field(None, description="湿度%")
    moisture_content: Optional[float] = Field(None, description="水分%")
    impurity_content: Optional[float] = Field(None, description="杂质%")
    pest_count: int = Field(0, description="害虫数量")
    pest_type: Optional[str] = Field(None, max_length=100, description="害虫种类")
    quality_score: Optional[float] = Field(None, description="品质评分")
    fat_acid_value: Optional[float] = Field(None, description="脂肪酸值")
    viscosity: Optional[float] = Field(None, description="粘度")
    germination_rate: Optional[float] = Field(None, description="发芽率%")
    color: Optional[str] = Field(None, max_length=50, description="色泽")
    smell: Optional[str] = Field(None, max_length=50, description="气味")
    remark: Optional[str] = Field(None, description="备注")


class GrainRecordCreate(GrainRecordBase):
    pass


class GrainRecordResponse(GrainRecordBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    record_date: datetime
    operator_id: Optional[str]
    created_at: datetime


class SafetyStockBase(BaseModel):
    warehouse_id: str = Field(..., description="仓房ID")
    grain_type_id: str = Field(..., description="粮食品种ID")
    min_quantity: float = Field(..., ge=0, description="最小库存(吨)")
    warning_quantity: float = Field(..., ge=0, description="预警库存(吨)")
    max_quantity: Optional[float] = Field(None, description="最大库存(吨)")


class SafetyStockCreate(SafetyStockBase):
    pass


class SafetyStockUpdate(BaseModel):
    min_quantity: Optional[float] = None
    warning_quantity: Optional[float] = None
    max_quantity: Optional[float] = None


class SafetyStockResponse(SafetyStockBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    current_quantity: float
    created_at: datetime
    updated_at: datetime
