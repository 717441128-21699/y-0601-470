from typing import List, Optional, Any
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class SensorBase(BaseModel):
    code: str = Field(..., max_length=50, description="传感器编号")
    name: str = Field(..., max_length=100, description="传感器名称")
    type: str = Field(..., max_length=30, description="传感器类型(temperature/humidity/pest)")
    model: Optional[str] = Field(None, max_length=50, description="型号")
    manufacturer: Optional[str] = Field(None, max_length=100, description="厂家")
    warehouse_id: str = Field(..., description="仓房ID")
    grain_pile_id: Optional[str] = Field(None, description="粮堆ID")
    install_location: Optional[str] = Field(None, max_length=200, description="安装位置")
    install_height: Optional[float] = Field(None, description="安装高度(米)")
    latitude: Optional[float] = Field(None, description="纬度")
    longitude: Optional[float] = Field(None, description="经度")
    measurement_unit: Optional[str] = Field(None, max_length=20, description="计量单位")
    upper_threshold: Optional[float] = Field(None, description="上限阈值")
    lower_threshold: Optional[float] = Field(None, description="下限阈值")
    warning_upper: Optional[float] = Field(None, description="预警上限")
    warning_lower: Optional[float] = Field(None, description="预警下限")
    sampling_interval: int = Field(300, gt=0, description="采样间隔(秒)")
    remark: Optional[str] = Field(None, max_length=500, description="备注")


class SensorCreate(SensorBase):
    pass


class SensorUpdate(BaseModel):
    name: Optional[str] = None
    grain_pile_id: Optional[str] = None
    install_location: Optional[str] = None
    upper_threshold: Optional[float] = None
    lower_threshold: Optional[float] = None
    warning_upper: Optional[float] = None
    warning_lower: Optional[float] = None
    sampling_interval: Optional[int] = None
    status: Optional[str] = None
    remark: Optional[str] = None


class SensorResponse(SensorBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    last_report_time: Optional[datetime]
    last_value: Optional[float]
    status: str
    is_calibrated: bool
    created_at: datetime
    updated_at: datetime


class SensorDataCreate(BaseModel):
    sensor_code: str = Field(..., description="传感器编号")
    value: float = Field(..., description="传感器值")
    temperature: Optional[float] = Field(None, description="温度")
    humidity: Optional[float] = Field(None, description="湿度")
    pest_density: Optional[float] = Field(None, description="害虫密度")
    pest_type: Optional[str] = Field(None, description="害虫类型")
    report_time: Optional[datetime] = Field(None, description="上报时间")
    raw_data: Optional[str] = Field(None, description="原始数据")


class SensorDataBatchCreate(BaseModel):
    items: List[SensorDataCreate] = Field(..., description="批量数据")


class SensorDataResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    sensor_id: str
    value: float
    temperature: Optional[float]
    humidity: Optional[float]
    pest_density: Optional[float]
    report_time: datetime
    is_warning: bool
    warning_level: Optional[str]
    created_at: datetime


class DeviceBase(BaseModel):
    code: str = Field(..., max_length=50, description="设备编号")
    name: str = Field(..., max_length=100, description="设备名称")
    type: str = Field(..., max_length=30, description="设备类型(ventilation/fumigation/temperature_control)")
    model: Optional[str] = Field(None, max_length=50, description="型号")
    manufacturer: Optional[str] = Field(None, max_length=100, description="厂家")
    warehouse_id: str = Field(..., description="仓房ID")
    install_location: Optional[str] = Field(None, max_length=200, description="安装位置")
    power_rating: Optional[float] = Field(None, description="额定功率(kW)")
    control_mode: str = Field("auto", max_length=30, description="控制模式(auto/manual)")
    ip_address: Optional[str] = Field(None, max_length=50, description="IP地址")
    port: Optional[int] = Field(None, description="端口")
    protocol: Optional[str] = Field(None, max_length=20, description="通讯协议")
    remark: Optional[str] = Field(None, max_length=500, description="备注")


class DeviceCreate(DeviceBase):
    pass


class DeviceUpdate(BaseModel):
    name: Optional[str] = None
    control_mode: Optional[str] = None
    status: Optional[str] = None
    remark: Optional[str] = None


class DeviceControlRequest(BaseModel):
    action: str = Field(..., description="操作(start/stop)")
    duration_minutes: Optional[int] = Field(None, description="运行时长(分钟)")
    settings: Optional[dict] = Field(None, description="运行参数")


class DeviceResponse(DeviceBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    status: str
    is_running: bool
    last_start_time: Optional[datetime]
    last_stop_time: Optional[datetime]
    total_run_hours: float
    created_at: datetime
    updated_at: datetime


class DeviceOperationLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    device_id: str
    operation_type: str
    trigger_type: str
    operation_time: datetime
    before_status: Optional[str]
    after_status: Optional[str]
    duration_minutes: Optional[int]
    result: str
    remark: Optional[str]
