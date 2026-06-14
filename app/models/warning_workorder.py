from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Float, Text, Index
from sqlalchemy.orm import relationship
from datetime import datetime, timedelta
from app.core.database import Base
from app.core.config import settings
from app.utils.common import generate_uuid


class Warning(Base):
    __tablename__ = "warnings"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(30), unique=True, nullable=False, index=True)
    type = Column(String(30), nullable=False)
    subtype = Column(String(50))
    level = Column(String(20), nullable=False)
    title = Column(String(200), nullable=False)
    description = Column(Text)
    warehouse_id = Column(String(36), ForeignKey("warehouses.id"), nullable=False, index=True)
    grain_pile_id = Column(String(36), ForeignKey("grain_piles.id"), index=True)
    sensor_id = Column(String(36), ForeignKey("sensors.id"), index=True)
    sensor_value = Column(Float)
    threshold_value = Column(Float)
    temperature = Column(Float)
    humidity = Column(Float)
    pest_density = Column(Float)
    location = Column(String(200))
    status = Column(String(20), default="pending")
    auto_handled = Column(Boolean, default=False)
    has_workorder = Column(Boolean, default=False)
    workorder_id = Column(String(36), ForeignKey("workorders.id"))
    first_warning_time = Column(DateTime, default=datetime.utcnow)
    last_warning_time = Column(DateTime, default=datetime.utcnow)
    warning_count = Column(Integer, default=1)
    acknowledged_at = Column(DateTime)
    acknowledged_by = Column(String(36), ForeignKey("users.id"))
    resolved_at = Column(DateTime)
    resolved_by = Column(String(36), ForeignKey("users.id"))
    resolution_note = Column(Text)
    created_by = Column(String(36), ForeignKey("users.id"))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    warehouse = relationship("Warehouse")
    grain_pile = relationship("GrainPile", back_populates="warnings")
    sensor = relationship("Sensor", back_populates="warnings")
    workorder = relationship("Workorder", back_populates="warnings", foreign_keys=[workorder_id])
    creator = relationship("User", back_populates="created_warnings", foreign_keys=[created_by])

    __table_args__ = (
        Index("idx_warning_status_created", "status", "created_at"),
    )

    @property
    def duration_minutes(self):
        end_time = self.resolved_at or datetime.utcnow()
        return int((end_time - self.first_warning_time).total_seconds() / 60)

    @property
    def is_timeout(self):
        if self.status == "resolved":
            return False
        elapsed = datetime.utcnow() - self.first_warning_time
        return elapsed.total_seconds() > settings.WORKORDER_RESPONSE_HOURS * 3600

    def __repr__(self):
        return f"<Warning {self.code}>"


class Workorder(Base):
    __tablename__ = "workorders"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(30), unique=True, nullable=False, index=True)
    type = Column(String(30), nullable=False)
    subtype = Column(String(50))
    priority = Column(String(20), default="normal")
    title = Column(String(200), nullable=False)
    description = Column(Text)
    warehouse_id = Column(String(36), ForeignKey("warehouses.id"), nullable=False, index=True)
    grain_pile_id = Column(String(36), ForeignKey("grain_piles.id"), index=True)
    location = Column(String(200))
    latitude = Column(Float)
    longitude = Column(Float)
    warning_id = Column(String(36), ForeignKey("warnings.id"))
    assigned_keeper_id = Column(String(36), ForeignKey("users.id"), index=True)
    status = Column(String(20), default="pending")
    is_stubborn = Column(Boolean, default=False)
    stubborn_notified = Column(Boolean, default=False)
    issue_category = Column(String(50))
    expected_finish_at = Column(DateTime)
    first_response_at = Column(DateTime)
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    review_at = Column(DateTime)
    review_by = Column(String(36), ForeignKey("users.id"))
    review_result = Column(String(20))
    review_note = Column(Text)
    created_by = Column(String(36), ForeignKey("users.id"))
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    warehouse = relationship("Warehouse")
    grain_pile = relationship("GrainPile")
    assigned_keeper = relationship("User", back_populates="assigned_workorders", foreign_keys=[assigned_keeper_id])
    creator = relationship("User", back_populates="created_workorders", foreign_keys=[created_by])
    warnings = relationship("Warning", back_populates="workorder", foreign_keys="Warning.workorder_id")
    records = relationship("WorkorderRecord", back_populates="workorder", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_workorder_keeper_status", "assigned_keeper_id", "status"),
        Index("idx_workorder_created_at", "created_at"),
    )

    @property
    def response_time_minutes(self):
        if not self.first_response_at:
            return None
        return int((self.first_response_at - self.created_at).total_seconds() / 60)

    @property
    def handling_time_minutes(self):
        if not self.completed_at or not self.started_at:
            return None
        return int((self.completed_at - self.started_at).total_seconds() / 60)

    @property
    def is_response_timeout(self):
        if self.first_response_at:
            return False
        elapsed = datetime.utcnow() - self.created_at
        return elapsed.total_seconds() > settings.WORKORDER_RESPONSE_HOURS * 3600

    def __repr__(self):
        return f"<Workorder {self.code}>"


class WorkorderRecord(Base):
    __tablename__ = "workorder_records"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    workorder_id = Column(String(36), ForeignKey("workorders.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String(30), nullable=False)
    record_type = Column(String(30), default="progress")
    handled_by = Column(String(36), ForeignKey("users.id"), nullable=False)
    handled_at = Column(DateTime, default=datetime.utcnow)
    before_status = Column(String(20))
    after_status = Column(String(20))
    description = Column(Text)
    temperature = Column(Float)
    humidity = Column(Float)
    moisture_content = Column(Float)
    pest_count = Column(Integer)
    attachments = Column(Text)
    location = Column(String(200))
    created_at = Column(DateTime, default=datetime.utcnow)

    workorder = relationship("Workorder", back_populates="records")
    handler = relationship("User", back_populates="handled_workorder_records", foreign_keys=[handled_by])

    def __repr__(self):
        return f"<WorkorderRecord {self.action}>"
