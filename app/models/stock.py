from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Float, Text, Index
from sqlalchemy.orm import relationship
from datetime import datetime
from app.core.database import Base
from app.core.config import settings
from app.utils.common import generate_uuid


class StockIn(Base):
    __tablename__ = "stock_ins"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(30), unique=True, nullable=False, index=True)
    type = Column(String(30), default="purchase")
    source_type = Column(String(30))
    source_name = Column(String(200))
    contract_no = Column(String(50))
    vehicle_no = Column(String(100))
    driver_name = Column(String(50))
    driver_phone = Column(String(20))
    total_weight = Column(Float, nullable=False)
    net_weight = Column(Float, nullable=False)
    tare_weight = Column(Float)
    total_items = Column(Integer, default=0)
    status = Column(String(20), default="draft")
    is_auto_allocated = Column(Boolean, default=True)
    allocation_note = Column(Text)
    quality_inspection_id = Column(String(36))
    operator_id = Column(String(36), ForeignKey("users.id"))
    inspected_by = Column(String(36), ForeignKey("users.id"))
    inspected_at = Column(DateTime)
    approved_by = Column(String(36), ForeignKey("users.id"))
    approved_at = Column(DateTime)
    completed_at = Column(DateTime)
    remark = Column(Text)
    attachments = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    operator = relationship("User", back_populates="stock_ins", foreign_keys=[operator_id])
    items = relationship("StockInItem", back_populates="stock_in", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<StockIn {self.code}>"


class StockInItem(Base):
    __tablename__ = "stock_in_items"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    stock_in_id = Column(String(36), ForeignKey("stock_ins.id", ondelete="CASCADE"), nullable=False, index=True)
    grain_type_id = Column(String(36), ForeignKey("grain_types.id"), nullable=False)
    grain_type_name = Column(String(50))
    grade = Column(String(20))
    production_year = Column(Integer)
    origin = Column(String(100))
    moisture_content = Column(Float, nullable=False)
    impurity_content = Column(Float, default=0)
    gross_weight = Column(Float, nullable=False)
    net_weight = Column(Float, nullable=False)
    tare_weight = Column(Float)
    unit_price = Column(Float)
    total_price = Column(Float)
    warehouse_id = Column(String(36), ForeignKey("warehouses.id"), nullable=False)
    warehouse_name = Column(String(100))
    grain_pile_id = Column(String(36), ForeignKey("grain_piles.id"))
    grain_pile_code = Column(String(30))
    position = Column(String(100))
    quality_score = Column(Float)
    inspection_note = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    stock_in = relationship("StockIn", back_populates="items")
    grain_pile = relationship("GrainPile", back_populates="stock_in_items")

    def __repr__(self):
        return f"<StockInItem {self.grain_type_name}>"


class StockOut(Base):
    __tablename__ = "stock_outs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(30), unique=True, nullable=False, index=True)
    type = Column(String(30), default="sale")
    purpose = Column(String(100))
    destination = Column(String(200))
    receiver = Column(String(100))
    receiver_phone = Column(String(20))
    contract_no = Column(String(50))
    rotation_plan_id = Column(String(36), ForeignKey("rotation_plans.id"))
    total_weight = Column(Float, nullable=False)
    net_weight = Column(Float, nullable=False)
    tare_weight = Column(Float)
    total_items = Column(Integer, default=0)
    status = Column(String(20), default="draft")
    use_fifo = Column(Boolean, default=True)
    standard_loss_rate = Column(Float, default=settings.STANDARD_LOSS_RATE)
    actual_loss_rate = Column(Float)
    loss_amount = Column(Float)
    is_loss_abnormal = Column(Boolean, default=False)
    loss_review_id = Column(String(36))
    operator_id = Column(String(36), ForeignKey("users.id"))
    inspected_by = Column(String(36), ForeignKey("users.id"))
    inspected_at = Column(DateTime)
    approved_by = Column(String(36), ForeignKey("users.id"))
    approved_at = Column(DateTime)
    completed_at = Column(DateTime)
    remark = Column(Text)
    attachments = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    operator = relationship("User", back_populates="stock_outs", foreign_keys=[operator_id])
    items = relationship("StockOutItem", back_populates="stock_out", cascade="all, delete-orphan")
    loss_reviews = relationship("LossReview", back_populates="stock_out", cascade="all, delete-orphan")
    rotation_plan = relationship("RotationPlan", back_populates="stock_outs")

    def __repr__(self):
        return f"<StockOut {self.code}>"


class StockOutItem(Base):
    __tablename__ = "stock_out_items"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    stock_out_id = Column(String(36), ForeignKey("stock_outs.id", ondelete="CASCADE"), nullable=False, index=True)
    grain_type_id = Column(String(36), ForeignKey("grain_types.id"), nullable=False)
    grain_type_name = Column(String(50))
    grade = Column(String(20))
    production_year = Column(Integer)
    origin = Column(String(100))
    moisture_content = Column(Float)
    planned_weight = Column(Float, nullable=False)
    actual_weight = Column(Float, nullable=False)
    initial_weight = Column(Float)
    unit_price = Column(Float)
    total_price = Column(Float)
    warehouse_id = Column(String(36), ForeignKey("warehouses.id"), nullable=False)
    warehouse_name = Column(String(100))
    grain_pile_id = Column(String(36), ForeignKey("grain_piles.id"), nullable=False)
    grain_pile_code = Column(String(30))
    position = Column(String(100))
    intake_date = Column(DateTime)
    storage_days = Column(Integer)
    quality_score = Column(Float)
    loss_rate = Column(Float)
    loss_amount = Column(Float)
    is_loss_abnormal = Column(Boolean, default=False)
    inspection_note = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    stock_out = relationship("StockOut", back_populates="items")
    grain_pile = relationship("GrainPile", back_populates="stock_out_items")

    def __repr__(self):
        return f"<StockOutItem {self.grain_type_name}>"


class LossReview(Base):
    __tablename__ = "loss_reviews"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    stock_out_id = Column(String(36), ForeignKey("stock_outs.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(30), unique=True, nullable=False, index=True)
    standard_loss_rate = Column(Float, nullable=False)
    actual_loss_rate = Column(Float, nullable=False)
    excess_rate = Column(Float, nullable=False)
    total_loss_amount = Column(Float, nullable=False)
    excess_loss_amount = Column(Float, nullable=False)
    reason = Column(Text, nullable=False)
    cause_category = Column(String(50))
    measures = Column(Text)
    responsible_person = Column(String(100))
    status = Column(String(20), default="pending")
    filed_by = Column(String(36), ForeignKey("users.id"))
    filed_at = Column(DateTime, default=datetime.utcnow)
    reviewed_by = Column(String(36), ForeignKey("users.id"))
    reviewed_at = Column(DateTime)
    review_result = Column(String(20))
    review_note = Column(Text)
    approved_by = Column(String(36), ForeignKey("users.id"))
    approved_at = Column(DateTime)
    approval_note = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    stock_out = relationship("StockOut", back_populates="loss_reviews")

    def __repr__(self):
        return f"<LossReview {self.code}>"


class ReplenishmentRequest(Base):
    __tablename__ = "replenishment_requests"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(30), unique=True, nullable=False, index=True)
    grain_type_id = Column(String(36), ForeignKey("grain_types.id"), nullable=False)
    grain_type_name = Column(String(50))
    warehouse_id = Column(String(36), ForeignKey("warehouses.id"), nullable=False)
    warehouse_name = Column(String(100))
    current_stock = Column(Float, nullable=False)
    safety_stock = Column(Float, nullable=False)
    shortage_amount = Column(Float, nullable=False)
    recommended_amount = Column(Float, nullable=False)
    requested_amount = Column(Float, nullable=False)
    urgency = Column(String(20), default="normal")
    expected_date = Column(DateTime)
    reason = Column(Text)
    status = Column(String(20), default="pending")
    trigger_type = Column(String(20), default="auto")
    created_by = Column(String(36), ForeignKey("users.id"))
    reviewed_by = Column(String(36), ForeignKey("users.id"))
    reviewed_at = Column(DateTime)
    review_result = Column(String(20))
    review_note = Column(Text)
    approved_by = Column(String(36), ForeignKey("users.id"))
    approved_at = Column(DateTime)
    approval_note = Column(Text)
    related_purchase_order = Column(String(50))
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    creator = relationship("User", back_populates="replenishments", foreign_keys=[created_by])

    def __repr__(self):
        return f"<ReplenishmentRequest {self.code}>"
