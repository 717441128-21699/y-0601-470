from typing import List, Optional, Any
from datetime import datetime
from pydantic import BaseModel, Field, EmailStr, ConfigDict


class RoleBase(BaseModel):
    name: str = Field(..., max_length=50, description="角色名称")
    code: str = Field(..., max_length=50, description="角色编码")
    description: Optional[str] = Field(None, max_length=255, description="角色描述")


class RoleCreate(RoleBase):
    permission_ids: Optional[List[str]] = None


class RoleUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    permission_ids: Optional[List[str]] = None


class RoleResponse(RoleBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    is_system: bool
    created_at: datetime
    updated_at: datetime


class RoleWithPermissions(RoleResponse):
    permissions: List["PermissionResponse"] = []


class PermissionBase(BaseModel):
    name: str = Field(..., max_length=100, description="权限名称")
    code: str = Field(..., max_length=100, description="权限编码")
    type: str = Field("api", max_length=20, description="权限类型")
    module: Optional[str] = Field(None, max_length=50, description="所属模块")
    description: Optional[str] = Field(None, max_length=255, description="权限描述")


class PermissionCreate(PermissionBase):
    pass


class PermissionUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


class PermissionResponse(PermissionBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    created_at: datetime


class UserBase(BaseModel):
    username: str = Field(..., max_length=50, description="用户名")
    real_name: str = Field(..., max_length=50, description="真实姓名")
    phone: Optional[str] = Field(None, max_length=20, description="手机号")
    email: Optional[EmailStr] = Field(None, description="邮箱")
    employee_no: Optional[str] = Field(None, max_length=50, description="工号")
    department: Optional[str] = Field(None, max_length=100, description="部门")
    position: Optional[str] = Field(None, max_length=100, description="职位")
    latitude: Optional[float] = Field(None, description="纬度")
    longitude: Optional[float] = Field(None, description="经度")


class UserCreate(UserBase):
    password: str = Field(..., min_length=6, max_length=50, description="密码")
    role_ids: Optional[List[str]] = Field(None, description="角色ID列表")


class UserUpdate(BaseModel):
    real_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    employee_no: Optional[str] = None
    department: Optional[str] = None
    position: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    is_active: Optional[bool] = None
    role_ids: Optional[List[str]] = None
    avatar: Optional[str] = None


class UserChangePassword(BaseModel):
    old_password: str = Field(..., min_length=6, description="旧密码")
    new_password: str = Field(..., min_length=6, description="新密码")


class UserResponse(UserBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    avatar: Optional[str] = None
    is_active: bool
    is_superuser: bool
    last_login_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    roles: List[RoleResponse] = []


class UserLogin(BaseModel):
    username: str = Field(..., description="用户名")
    password: str = Field(..., description="密码")


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(..., description="刷新令牌")


class LoginLogResponse(BaseModel):
    id: str
    user_id: str
    username: str
    ip_address: Optional[str]
    user_agent: Optional[str]
    login_at: datetime
    status: str
    error_message: Optional[str]


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    type: str
    priority: str
    title: str
    content: str
    related_id: Optional[str]
    related_type: Optional[str]
    is_read: bool
    read_at: Optional[datetime]
    created_at: datetime
