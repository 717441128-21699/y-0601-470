from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Float, Text, Index
from sqlalchemy.orm import relationship
from datetime import datetime
from app.core.database import Base
from app.utils.common import generate_uuid


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    type = Column(String(30), nullable=False)
    priority = Column(String(20), default="normal")
    title = Column(String(200), nullable=False)
    content = Column(Text, nullable=False)
    related_id = Column(String(36))
    related_type = Column(String(50))
    related_url = Column(String(500))
    is_read = Column(Boolean, default=False)
    read_at = Column(DateTime)
    is_pushed = Column(Boolean, default=False)
    pushed_at = Column(DateTime)
    push_channel = Column(String(30))
    push_result = Column(String(20))
    push_error = Column(String(500))
    expires_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    user = relationship("User", back_populates="notifications", foreign_keys=[user_id])

    __table_args__ = (
        Index("idx_user_read_created", "user_id", "is_read", "created_at"),
    )

    def __repr__(self):
        return f"<Notification {self.title}>"


class MessageTemplate(Base):
    __tablename__ = "message_templates"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    code = Column(String(50), unique=True, nullable=False, index=True)
    name = Column(String(100), nullable=False)
    type = Column(String(30), nullable=False)
    channel = Column(String(20), default="system")
    title_template = Column(String(200), nullable=False)
    content_template = Column(Text, nullable=False)
    variables = Column(Text)
    description = Column(String(500))
    is_enabled = Column(Boolean, default=True)
    priority = Column(String(20), default="normal")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def render_title(self, **kwargs) -> str:
        try:
            return self.title_template.format(**kwargs)
        except Exception:
            return self.title_template

    def render_content(self, **kwargs) -> str:
        try:
            return self.content_template.format(**kwargs)
        except Exception:
            return self.content_template

    def __repr__(self):
        return f"<MessageTemplate {self.code}>"


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), index=True)
    username = Column(String(50))
    real_name = Column(String(50))
    role = Column(String(50))
    action = Column(String(50), nullable=False)
    module = Column(String(50), nullable=False)
    resource_type = Column(String(50))
    resource_id = Column(String(36))
    description = Column(String(500))
    request_method = Column(String(10))
    request_url = Column(String(500))
    request_params = Column(Text)
    request_body = Column(Text)
    response_status = Column(Integer)
    ip_address = Column(String(50))
    user_agent = Column(String(500))
    status = Column(String(20), default="success")
    error_message = Column(String(500))
    execution_time_ms = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    __table_args__ = (
        Index("idx_user_module_created", "user_id", "module", "created_at"),
    )

    def __repr__(self):
        return f"<AuditLog {self.action}>"
