from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Table, Float
from sqlalchemy.orm import relationship
from datetime import datetime
from app.core.database import Base
from app.utils.common import generate_uuid


user_roles = Table(
    "user_roles",
    Base.metadata,
    Column("user_id", String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", String(36), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
)


role_permissions = Table(
    "role_permissions",
    Base.metadata,
    Column("role_id", String(36), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", String(36), ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    real_name = Column(String(50), nullable=False)
    phone = Column(String(20))
    email = Column(String(100))
    avatar = Column(String(500))
    employee_no = Column(String(50), unique=True)
    department = Column(String(100))
    position = Column(String(100))
    latitude = Column(Float)
    longitude = Column(Float)
    is_active = Column(Boolean, default=True)
    is_superuser = Column(Boolean, default=False)
    last_login_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    roles = relationship("Role", secondary=user_roles, back_populates="users", lazy="selectin")
    managed_warehouses = relationship("Warehouse", back_populates="manager", foreign_keys="Warehouse.manager_id")
    assigned_workorders = relationship("Workorder", back_populates="assigned_keeper", foreign_keys="Workorder.assigned_keeper_id")
    created_workorders = relationship("Workorder", back_populates="creator", foreign_keys="Workorder.created_by")
    created_warnings = relationship("Warning", back_populates="creator", foreign_keys="Warning.created_by")
    handled_workorder_records = relationship("WorkorderRecord", back_populates="handler", foreign_keys="WorkorderRecord.handled_by")
    approvals = relationship("RotationApproval", back_populates="approver", foreign_keys="RotationApproval.approver_id")
    stock_ins = relationship("StockIn", back_populates="operator", foreign_keys="StockIn.operator_id")
    stock_outs = relationship("StockOut", back_populates="operator", foreign_keys="StockOut.operator_id")
    notifications = relationship("Notification", back_populates="user", foreign_keys="Notification.user_id")
    replenishments = relationship("ReplenishmentRequest", back_populates="creator", foreign_keys="ReplenishmentRequest.created_by")

    def __repr__(self):
        return f"<User {self.username}>"


class Role(Base):
    __tablename__ = "roles"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(50), unique=True, nullable=False, index=True)
    code = Column(String(50), unique=True, nullable=False)
    description = Column(String(255))
    is_system = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    users = relationship("User", secondary=user_roles, back_populates="roles")
    permissions = relationship("Permission", secondary=role_permissions, back_populates="roles", lazy="selectin")

    def __repr__(self):
        return f"<Role {self.name}>"


class Permission(Base):
    __tablename__ = "permissions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(100), nullable=False)
    code = Column(String(100), unique=True, nullable=False, index=True)
    type = Column(String(20), default="api")
    module = Column(String(50))
    description = Column(String(255))
    created_at = Column(DateTime, default=datetime.utcnow)

    roles = relationship("Role", secondary=role_permissions, back_populates="permissions")

    def __repr__(self):
        return f"<Permission {self.code}>"
