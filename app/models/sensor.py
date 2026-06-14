from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Float, Text, Index
from sqlalchemy.orm import relationship
from datetime import datetime
from app.core.database import Base
from app.utils.common import generate_uuid


class Sensor(Base):
    __tablename__ = "sensors"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(50), unique=True, nullable=False, index=True)
    name = Column(String(100), nullable=False)
    type = Column(String(30), nullable=False)
    model = Column(String(50))
    manufacturer = Column(String(100))
    warehouse_id = Column(String(36), ForeignKey("warehouses.id"), nullable=False, index=True)
    grain_pile_id = Column(String(36), ForeignKey("grain_piles.id"), index=True)
    install_location = Column(String(200))
    install_height = Column(Float)
    latitude = Column(Float)
    longitude = Column(Float)
    measurement_unit = Column(String(20))
    upper_threshold = Column(Float)
    lower_threshold = Column(Float)
    warning_upper = Column(Float)
    warning_lower = Column(Float)
    sampling_interval = Column(Integer, default=300)
    last_report_time = Column(DateTime)
    last_value = Column(Float)
    status = Column(String(20), default="online")
    is_calibrated = Column(Boolean, default=True)
    last_calibration_date = Column(DateTime)
    remark = Column(String(500))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    warehouse = relationship("Warehouse", back_populates="sensors")
    grain_pile = relationship("GrainPile", back_populates="sensors")
    sensor_data = relationship("SensorData", back_populates="sensor", cascade="all, delete-orphan")
    warnings = relationship("Warning", back_populates="sensor")

    def __repr__(self):
        return f"<Sensor {self.code}>"


class SensorData(Base):
    __tablename__ = "sensor_data"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    sensor_id = Column(String(36), ForeignKey("sensors.id", ondelete="CASCADE"), nullable=False, index=True)
    value = Column(Float, nullable=False)
    temperature = Column(Float)
    humidity = Column(Float)
    pest_density = Column(Float)
    pest_type = Column(String(50))
    report_time = Column(DateTime, default=datetime.utcnow, index=True)
    is_warning = Column(Boolean, default=False)
    warning_level = Column(String(20))
    warning_type = Column(String(50))
    raw_data = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    sensor = relationship("Sensor", back_populates="sensor_data")

    __table_args__ = (
        Index("idx_sensor_report_time", "sensor_id", "report_time"),
    )

    def __repr__(self):
        return f"<SensorData {self.sensor_id}:{self.value}>"


class Device(Base):
    __tablename__ = "devices"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(50), unique=True, nullable=False, index=True)
    name = Column(String(100), nullable=False)
    type = Column(String(30), nullable=False)
    model = Column(String(50))
    manufacturer = Column(String(100))
    warehouse_id = Column(String(36), ForeignKey("warehouses.id"), nullable=False, index=True)
    install_location = Column(String(200))
    power_rating = Column(Float)
    control_mode = Column(String(30), default="auto")
    status = Column(String(20), default="stopped")
    is_running = Column(Boolean, default=False)
    current_setting = Column(Text)
    last_start_time = Column(DateTime)
    last_stop_time = Column(DateTime)
    total_run_hours = Column(Float, default=0)
    last_maintenance_date = Column(DateTime)
    next_maintenance_date = Column(DateTime)
    ip_address = Column(String(50))
    port = Column(Integer)
    protocol = Column(String(20))
    remark = Column(String(500))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    warehouse = relationship("Warehouse", back_populates="devices")
    operation_logs = relationship("DeviceOperationLog", back_populates="device", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Device {self.code}>"


class DeviceOperationLog(Base):
    __tablename__ = "device_operation_logs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    device_id = Column(String(36), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True)
    operation_type = Column(String(30), nullable=False)
    trigger_type = Column(String(20), default="auto")
    operator_id = Column(String(36), ForeignKey("users.id"))
    related_warning_id = Column(String(36), ForeignKey("warnings.id"))
    operation_time = Column(DateTime, default=datetime.utcnow)
    before_status = Column(String(20))
    after_status = Column(String(20))
    duration_minutes = Column(Integer)
    settings_before = Column(Text)
    settings_after = Column(Text)
    result = Column(String(20), default="success")
    remark = Column(String(500))
    created_at = Column(DateTime, default=datetime.utcnow)

    device = relationship("Device", back_populates="operation_logs")

    def __repr__(self):
        return f"<DeviceOperationLog {self.operation_type}>"
