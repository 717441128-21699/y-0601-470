from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Float, Text, Index
from sqlalchemy.orm import relationship
from datetime import datetime, timedelta
from app.core.database import Base
from app.core.config import settings
from app.utils.common import generate_uuid


class RotationPlan(Base):
    __tablename__ = "rotation_plans"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(30), unique=True, nullable=False, index=True)
    type = Column(String(30), default="routine")
    name = Column(String(200), nullable=False)
    plan_year = Column(Integer, nullable=False)
    plan_quarter = Column(Integer)
    grain_type_id = Column(String(36), ForeignKey("grain_types.id"), nullable=False)
    grain_type_name = Column(String(50))
    total_out_amount = Column(Float, nullable=False)
    total_in_amount = Column(Float, nullable=False)
    estimated_start_date = Column(DateTime)
    estimated_end_date = Column(DateTime)
    market_price_estimation = Column(Float)
    estimated_profit = Column(Float)
    storage_age_reason = Column(Text)
    quality_reason = Column(Text)
    market_reason = Column(Text)
    reason_summary = Column(Text)
    status = Column(String(20), default="draft")
    current_approval_level = Column(Integer, default=0)
    approval_urgency = Column(String(20), default="normal")
    auto_suggested = Column(Boolean, default=False)
    suggestion_score = Column(Float)
    suggestion_factors = Column(Text)
    created_by = Column(String(36), ForeignKey("users.id"))
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    approvals = relationship("RotationApproval", back_populates="rotation_plan", cascade="all, delete-orphan", order_by="RotationApproval.level")
    grain_piles = relationship("RotationPlanPile", back_populates="rotation_plan", cascade="all, delete-orphan")
    tasks = relationship("PurchaseSaleTask", back_populates="rotation_plan", cascade="all, delete-orphan")
    stock_outs = relationship("StockOut", back_populates="rotation_plan")

    __table_args__ = (
        Index("idx_rotation_status_created", "status", "created_at"),
    )

    @property
    def total_approval_levels(self):
        return 4

    @property
    def is_approval_timeout(self):
        if self.status not in ["awaiting_approval", "approving"]:
            return False
        pending_approval = None
        for approval in self.approvals:
            if approval.status == "pending":
                pending_approval = approval
                break
        if not pending_approval:
            return False
        elapsed = datetime.utcnow() - (pending_approval.created_at or self.created_at)
        return elapsed.total_seconds() > settings.APPROVAL_TIMEOUT_HOURS * 3600

    def __repr__(self):
        return f"<RotationPlan {self.code}>"


class RotationPlanPile(Base):
    __tablename__ = "rotation_plan_piles"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    rotation_plan_id = Column(String(36), ForeignKey("rotation_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    grain_pile_id = Column(String(36), ForeignKey("grain_piles.id"), nullable=False, index=True)
    grain_pile_code = Column(String(30))
    warehouse_id = Column(String(36), ForeignKey("warehouses.id"))
    warehouse_name = Column(String(100))
    grain_type_id = Column(String(36), ForeignKey("grain_types.id"))
    grain_type_name = Column(String(50))
    grade = Column(String(20))
    production_year = Column(Integer)
    current_weight = Column(Float, nullable=False)
    planned_out_weight = Column(Float, nullable=False)
    storage_days = Column(Integer)
    quality_score = Column(Float)
    rotation_priority = Column(Float)
    rotation_reason = Column(String(200))
    estimated_loss_rate = Column(Float)
    created_at = Column(DateTime, default=datetime.utcnow)

    rotation_plan = relationship("RotationPlan", back_populates="grain_piles")

    def __repr__(self):
        return f"<RotationPlanPile {self.grain_pile_code}>"


class RotationApproval(Base):
    __tablename__ = "rotation_approvals"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    rotation_plan_id = Column(String(36), ForeignKey("rotation_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    level = Column(Integer, nullable=False)
    role_name = Column(String(50), nullable=False)
    approver_id = Column(String(36), ForeignKey("users.id"), index=True)
    status = Column(String(20), default="pending")
    approval_note = Column(Text)
    rejection_reason = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    assigned_at = Column(DateTime)
    approved_at = Column(DateTime)
    rejected_at = Column(DateTime)
    reminded_count = Column(Integer, default=0)
    last_reminded_at = Column(DateTime)

    rotation_plan = relationship("RotationPlan", back_populates="approvals")
    approver = relationship("User", back_populates="approvals", foreign_keys=[approver_id])

    @property
    def level_name(self):
        level_map = {1: "保管员审核", 2: "质检员审核", 3: "粮库主任审批", 4: "储备局审批"}
        return level_map.get(self.level, f"Level {self.level}")

    @property
    def is_timeout(self):
        if self.status != "pending":
            return False
        start_time = self.assigned_at or self.created_at
        elapsed = datetime.utcnow() - start_time
        return elapsed.total_seconds() > settings.APPROVAL_TIMEOUT_HOURS * 3600

    def __repr__(self):
        return f"<RotationApproval L{self.level}:{self.status}>"


class PurchaseSaleTask(Base):
    __tablename__ = "purchase_sale_tasks"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(30), unique=True, nullable=False, index=True)
    rotation_plan_id = Column(String(36), ForeignKey("rotation_plans.id"), nullable=False, index=True)
    type = Column(String(20), nullable=False)
    name = Column(String(200), nullable=False)
    grain_type_id = Column(String(36), ForeignKey("grain_types.id"), nullable=False)
    grain_type_name = Column(String(50))
    grade = Column(String(20))
    quantity = Column(Float, nullable=False)
    completed_quantity = Column(Float, default=0)
    unit_price = Column(Float)
    total_amount = Column(Float)
    price_tolerance = Column(Float)
    start_date = Column(DateTime)
    deadline = Column(DateTime)
    counterparty = Column(String(200))
    contract_no = Column(String(50))
    status = Column(String(20), default="pending")
    responsible_person = Column(String(100))
    contact_phone = Column(String(20))
    remark = Column(Text)
    created_by = Column(String(36), ForeignKey("users.id"))
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    rotation_plan = relationship("RotationPlan", back_populates="tasks")

    @property
    def progress_percent(self):
        if self.quantity <= 0:
            return 0
        return (self.completed_quantity / self.quantity) * 100

    @property
    def is_overdue(self):
        if self.status in ["completed", "cancelled"]:
            return False
        if not self.deadline:
            return False
        return datetime.utcnow() > self.deadline

    def __repr__(self):
        return f"<PurchaseSaleTask {self.code}>"
