from typing import Any, List, Optional
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    get_current_user,
    get_current_active_superuser,
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_password,
    get_password_hash,
    require_roles,
)
from app.core.config import settings
from app.core.exceptions import (
    NotFoundException,
    BadRequestException,
    UnauthorizedException,
    ForbiddenException,
    ConflictException,
)
from app.utils.response import success_response, paginated_response, error_response
from app.core.dependencies import get_pagination_params
from app.models.user import User, Role, Permission
from app.models.notification import Notification
from app.schemas.auth import (
    UserCreate,
    UserUpdate,
    UserResponse,
    UserChangePassword,
    UserLogin,
    TokenResponse,
    RefreshTokenRequest,
    RoleCreate,
    RoleUpdate,
    RoleResponse,
    RoleWithPermissions,
    PermissionCreate,
    PermissionResponse,
    NotificationResponse,
)

router = APIRouter(prefix="/auth", tags=["认证与用户管理"])


@router.post("/login", response_model=Any)
async def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.password_hash):
        raise UnauthorizedException("用户名或密码错误")
    if not user.is_active:
        raise ForbiddenException("用户已被禁用，请联系管理员")

    user.last_login_at = datetime.utcnow()
    db.commit()

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        subject=str(user.id),
        expires_delta=access_token_expires,
        extra_data={"roles": [r.code for r in user.roles]},
    )
    refresh_token_expires = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    refresh_token = create_refresh_token(
        subject=str(user.id),
        expires_delta=refresh_token_expires,
    )

    user_data = UserResponse.model_validate(user)
    return success_response(
        data=TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            user=user_data,
        )
    )


@router.post("/refresh", response_model=Any)
async def refresh_token(
    req: RefreshTokenRequest,
    db: Session = Depends(get_db),
):
    payload = decode_token(req.refresh_token)
    if payload.get("type") != "refresh":
        raise UnauthorizedException("无效的刷新令牌")
    user_id = payload.get("sub")
    if not user_id:
        raise UnauthorizedException("令牌已过期或无效")

    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.is_active:
        raise UnauthorizedException("用户不存在或已禁用")

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        subject=str(user.id),
        expires_delta=access_token_expires,
        extra_data={"roles": [r.code for r in user.roles]},
    )
    user_data = UserResponse.model_validate(user)
    return success_response(
        data=TokenResponse(
            access_token=access_token,
            refresh_token=req.refresh_token,
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            user=user_data,
        )
    )


@router.get("/me", response_model=Any)
async def get_current_user_info(
    current_user: User = Depends(get_current_user),
):
    return success_response(data=UserResponse.model_validate(current_user))


@router.put("/me/password", response_model=Any)
async def change_password(
    req: UserChangePassword,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(req.old_password, current_user.password_hash):
        raise BadRequestException("原密码错误")
    if req.old_password == req.new_password:
        raise BadRequestException("新密码不能与原密码相同")
    current_user.password_hash = get_password_hash(req.new_password)
    db.commit()
    return success_response(message="密码修改成功")


@router.get("/users", response_model=Any)
async def list_users(
    keyword: Optional[str] = None,
    role_code: Optional[str] = None,
    is_active: Optional[bool] = None,
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not current_user.is_superuser and not any(r.code in ["director", "regulator"] for r in current_user.roles):
        raise ForbiddenException("权限不足")

    query = db.query(User)
    if keyword:
        query = query.filter(
            (User.username.like(f"%{keyword}%")) |
            (User.real_name.like(f"%{keyword}%")) |
            (User.phone.like(f"%{keyword}%"))
        )
    if role_code:
        query = query.join(User.roles).filter(Role.code == role_code)
    if is_active is not None:
        query = query.filter(User.is_active == is_active)

    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    users = query.order_by(User.created_at.desc()).offset(skip).limit(page_size).all()

    return paginated_response(
        items=[UserResponse.model_validate(u).model_dump() for u in users],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/users", response_model=Any)
async def create_user(
    req: UserCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not current_user.is_superuser and "director" not in [r.code for r in current_user.roles]:
        raise ForbiddenException("权限不足")

    if db.query(User).filter(User.username == req.username).first():
        raise ConflictException("用户名已存在")
    if req.employee_no and db.query(User).filter(User.employee_no == req.employee_no).first():
        raise ConflictException("工号已存在")

    user = User(
        username=req.username,
        password_hash=get_password_hash(req.password),
        real_name=req.real_name,
        phone=req.phone,
        email=req.email,
        employee_no=req.employee_no,
        department=req.department,
        position=req.position,
        latitude=req.latitude,
        longitude=req.longitude,
        is_active=True,
        is_superuser=False,
    )
    if req.role_ids:
        roles = db.query(Role).filter(Role.id.in_(req.role_ids)).all()
        user.roles = roles
    db.add(user)
    db.commit()
    db.refresh(user)
    return success_response(data=UserResponse.model_validate(user), message="用户创建成功")


@router.put("/users/{user_id}", response_model=Any)
async def update_user(
    user_id: str,
    req: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise NotFoundException("用户不存在")
    if not current_user.is_superuser and current_user.id != user_id:
        if "director" not in [r.code for r in current_user.roles]:
            raise ForbiddenException("权限不足")

    update_data = req.model_dump(exclude_unset=True)
    if "role_ids" in update_data:
        role_ids = update_data.pop("role_ids")
        if role_ids is not None:
            roles = db.query(Role).filter(Role.id.in_(role_ids)).all()
            user.roles = roles
    for key, value in update_data.items():
        setattr(user, key, value)
    db.commit()
    db.refresh(user)
    return success_response(data=UserResponse.model_validate(user), message="用户更新成功")


@router.get("/roles", response_model=Any)
async def list_roles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    roles = db.query(Role).order_by(Role.created_at.asc()).all()
    return success_response(data=[RoleResponse.model_validate(r).model_dump() for r in roles])


@router.post("/roles", response_model=Any)
async def create_role(
    req: RoleCreate,
    current_user: User = Depends(get_current_active_superuser),
    db: Session = Depends(get_db),
):
    if db.query(Role).filter((Role.name == req.name) | (Role.code == req.code)).first():
        raise ConflictException("角色名称或编码已存在")
    role = Role(name=req.name, code=req.code, description=req.description)
    if req.permission_ids:
        perms = db.query(Permission).filter(Permission.id.in_(req.permission_ids)).all()
        role.permissions = perms
    db.add(role)
    db.commit()
    db.refresh(role)
    return success_response(data=RoleResponse.model_validate(role), message="角色创建成功")


@router.put("/roles/{role_id}", response_model=Any)
async def update_role(
    role_id: str,
    req: RoleUpdate,
    current_user: User = Depends(get_current_active_superuser),
    db: Session = Depends(get_db),
):
    role = db.query(Role).filter(Role.id == role_id).first()
    if not role:
        raise NotFoundException("角色不存在")
    if role.is_system:
        raise ForbiddenException("系统内置角色不可修改")

    update_data = req.model_dump(exclude_unset=True)
    if "permission_ids" in update_data:
        perm_ids = update_data.pop("permission_ids")
        if perm_ids is not None:
            perms = db.query(Permission).filter(Permission.id.in_(perm_ids)).all()
            role.permissions = perms
    for key, value in update_data.items():
        setattr(role, key, value)
    db.commit()
    return success_response(message="角色更新成功")


@router.get("/permissions", response_model=Any)
async def list_permissions(
    module: Optional[str] = None,
    current_user: User = Depends(get_current_active_superuser),
    db: Session = Depends(get_db),
):
    query = db.query(Permission)
    if module:
        query = query.filter(Permission.module == module)
    perms = query.order_by(Permission.module.asc(), Permission.code.asc()).all()
    return success_response(data=[PermissionResponse.model_validate(p).model_dump() for p in perms])


@router.get("/notifications", response_model=Any)
async def list_notifications(
    is_read: Optional[bool] = None,
    type: Optional[str] = None,
    page: int = 1,
    page_size: int = 30,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Notification).filter(Notification.user_id == current_user.id)
    if is_read is not None:
        query = query.filter(Notification.is_read == is_read)
    if type:
        query = query.filter(Notification.type == type)
    total = query.count()
    skip, _ = get_pagination_params(page, page_size)
    items = query.order_by(Notification.created_at.desc()).offset(skip).limit(page_size).all()
    return paginated_response(
        items=[NotificationResponse.model_validate(n).model_dump() for n in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.put("/notifications/{notification_id}/read", response_model=Any)
async def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    notification = db.query(Notification).filter(
        Notification.id == notification_id,
        Notification.user_id == current_user.id,
    ).first()
    if not notification:
        raise NotFoundException("通知不存在")
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = datetime.utcnow()
        db.commit()
    return success_response(message="标记已读成功")


@router.put("/notifications/read-all", response_model=Any)
async def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(Notification).filter(
        Notification.user_id == current_user.id,
        Notification.is_read == False,
    ).update({"is_read": True, "read_at": datetime.utcnow()})
    db.commit()
    return success_response(message="全部标记已读成功")


@router.get("/notifications/unread-count", response_model=Any)
async def get_unread_notification_count(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    count = db.query(Notification).filter(
        Notification.user_id == current_user.id,
        Notification.is_read == False,
    ).count()
    return success_response(data={"unread_count": count})
