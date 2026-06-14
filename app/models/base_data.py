from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Float, Text
from sqlalchemy.orm import relationship
from datetime import datetime
from app.core.database import Base
from app.utils.common import generate_uuid


class GrainType(Base):
    __tablename__ = "grain_types"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(50), nullable=False)
    code = Column(String(20), unique=True, nullable=False, index=True)
    category = Column(String(30), nullable=False)
    standard_moisture = Column(Float, nullable=False)
    standard_impurity = Column(Float, default=1.0)
    rotation_years = Column(Integer, nullable=False)
    quality_grades = Column(Text)
    description = Column(String(500))
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    grain_piles = relationship("GrainPile", back_populates="grain_type")
    safety_stocks = relationship("SafetyStock", back_populates="grain_type")

    def __repr__(self):
        return f"<GrainType {self.name}>"


class Warehouse(Base):
    __tablename__ = "warehouses"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(30), unique=True, nullable=False, index=True)
    name = Column(String(100), nullable=False)
    type = Column(String(30), nullable=False)
    capacity = Column(Float, nullable=False)
    used_capacity = Column(Float, default=0)
    address = Column(String(255))
    latitude = Column(Float)
    longitude = Column(Float)
    floor_type = Column(String(50))
    wall_type = Column(String(50))
    roof_type = Column(String(50))
    ventilation_type = Column(String(50))
    has_fumigation = Column(Boolean, default=True)
    has_temperature_control = Column(Boolean, default=False)
    manager_id = Column(String(36), ForeignKey("users.id"))
    status = Column(String(20), default="normal")
    description = Column(String(500))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    manager = relationship("User", back_populates="managed_warehouses", foreign_keys=[manager_id])
    grain_piles = relationship("GrainPile", back_populates="warehouse")
    sensors = relationship("Sensor", back_populates="warehouse")
    devices = relationship("Device", back_populates="warehouse")
    safety_stocks = relationship("SafetyStock", back_populates="warehouse")

    @property
    def available_capacity(self):
        return self.capacity - self.used_capacity

    @property
    def usage_rate(self):
        if self.capacity <= 0:
            return 0
        return (self.used_capacity / self.capacity) * 100

    def __repr__(self):
        return f"<Warehouse {self.name}>"


class GrainPile(Base):
    __tablename__ = "grain_piles"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(30), unique=True, nullable=False, index=True)
    warehouse_id = Column(String(36), ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True)
    grain_type_id = Column(String(36), ForeignKey("grain_types.id"), nullable=False, index=True)
    grade = Column(String(20))
    production_year = Column(Integer)
    origin = Column(String(100))
    moisture_content = Column(Float, nullable=False)
    impurity_content = Column(Float, default=0)
    weight = Column(Float, nullable=False)
    initial_weight = Column(Float, nullable=False)
    volume = Column(Float)
    pile_height = Column(Float)
    stacking_method = Column(String(50))
    position = Column(String(100))
    status = Column(String(20), default="stored")
    intake_date = Column(DateTime, default=datetime.utcnow)
    estimated_outtake_date = Column(DateTime)
    last_check_date = Column(DateTime)
    quality_score = Column(Float)
    is_fifo_marked = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    warehouse = relationship("Warehouse", back_populates="grain_piles")
    grain_type = relationship("GrainType", back_populates="grain_piles")
    grain_records = relationship("GrainRecord", back_populates="grain_pile", cascade="all, delete-orphan")
    sensors = relationship("Sensor", back_populates="grain_pile")
    stock_in_items = relationship("StockInItem", back_populates="grain_pile")
    stock_out_items = relationship("StockOutItem", back_populates="grain_pile")
    warnings = relationship("Warning", back_populates="grain_pile")

    @property
    def storage_days(self):
        if not self.intake_date:
            return 0
        return (datetime.utcnow() - self.intake_date).days

    @property
    def loss_rate(self):
        if self.initial_weight <= 0:
            return 0
        return (self.initial_weight - self.weight) / self.initial_weight

    def __repr__(self):
        return f"<GrainPile {self.code}>"


class GrainRecord(Base):
    __tablename__ = "grain_records"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    grain_pile_id = Column(String(36), ForeignKey("grain_piles.id", ondelete="CASCADE"), nullable=False, index=True)
    record_type = Column(String(30), nullable=False)
    record_date = Column(DateTime, default=datetime.utcnow)
    temperature = Column(Float)
    humidity = Column(Float)
    moisture_content = Column(Float)
    impurity_content = Column(Float)
    pest_count = Column(Integer, default=0)
    pest_type = Column(String(100))
    quality_score = Column(Float)
    fat_acid_value = Column(Float)
    viscosity = Column(Float)
    germination_rate = Column(Float)
    color = Column(String(50))
    smell = Column(String(50))
    operator_id = Column(String(36), ForeignKey("users.id"))
    remark = Column(Text)
    attachments = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    grain_pile = relationship("GrainPile", back_populates="grain_records")

    def __repr__(self):
        return f"<GrainRecord {self.record_type}>"


class SafetyStock(Base):
    __tablename__ = "safety_stocks"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    warehouse_id = Column(String(36), ForeignKey("warehouses.id"), nullable=False, index=True)
    grain_type_id = Column(String(36), ForeignKey("grain_types.id"), nullable=False, index=True)
    min_quantity = Column(Float, nullable=False)
    warning_quantity = Column(Float, nullable=False)
    max_quantity = Column(Float)
    current_quantity = Column(Float, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    warehouse = relationship("Warehouse", back_populates="safety_stocks")
    grain_type = relationship("GrainType", back_populates="safety_stocks")

    def __repr__(self):
        return f"<SafetyStock {self.warehouse_id}-{self.grain_type_id}>"
