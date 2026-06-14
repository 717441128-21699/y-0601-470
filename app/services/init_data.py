from sqlalchemy.orm import Session
from datetime import datetime
from app.core.database import SessionLocal
from app.core.security import get_password_hash
from app.models.user import User, Role, Permission
from app.models.base_data import GrainType, Warehouse
from app.models.notification import MessageTemplate


DEFAULT_ROLES = [
    {"name": "超级管理员", "code": "superadmin", "description": "系统超级管理员，拥有所有权限", "is_system": True},
    {"name": "保管员", "code": "keeper", "description": "负责仓房日常管理、粮情检查、工单处理", "is_system": True},
    {"name": "质检员", "code": "quality_inspector", "description": "负责粮食质量检验、轮换审核、损耗复核", "is_system": True},
    {"name": "粮库主任", "code": "director", "description": "负责粮库全面管理、审批轮换计划、审核异常", "is_system": True},
    {"name": "储备局监管员", "code": "regulator", "description": "负责上级监管、最终审批轮换计划", "is_system": True},
    {"name": "采购员", "code": "purchaser", "description": "负责补库采购、购销任务执行", "is_system": True},
]

DEFAULT_PERMISSIONS = [
    {"name": "用户管理", "code": "user:manage", "module": "system", "type": "api"},
    {"name": "角色管理", "code": "role:manage", "module": "system", "type": "api"},
    {"name": "权限管理", "code": "permission:manage", "module": "system", "type": "api"},
    {"name": "粮食品种管理", "code": "grain_type:manage", "module": "base", "type": "api"},
    {"name": "仓房管理", "code": "warehouse:manage", "module": "base", "type": "api"},
    {"name": "粮堆管理", "code": "grain_pile:manage", "module": "base", "type": "api"},
    {"name": "传感器管理", "code": "sensor:manage", "module": "base", "type": "api"},
    {"name": "设备管理", "code": "device:manage", "module": "base", "type": "api"},
    {"name": "入库操作", "code": "stock_in:operate", "module": "stock", "type": "api"},
    {"name": "出库操作", "code": "stock_out:operate", "module": "stock", "type": "api"},
    {"name": "损耗复核", "code": "loss:review", "module": "stock", "type": "api"},
    {"name": "预警查看", "code": "warning:view", "module": "warning", "type": "api"},
    {"name": "预警处理", "code": "warning:handle", "module": "warning", "type": "api"},
    {"name": "工单处理", "code": "workorder:handle", "module": "workorder", "type": "api"},
    {"name": "工单审核", "code": "workorder:review", "module": "workorder", "type": "api"},
    {"name": "轮换计划创建", "code": "rotation:create", "module": "rotation", "type": "api"},
    {"name": "轮换计划审批", "code": "rotation:approve", "module": "rotation", "type": "api"},
    {"name": "库存查看", "code": "inventory:view", "module": "inventory", "type": "api"},
    {"name": "补库申请", "code": "replenishment:create", "module": "inventory", "type": "api"},
    {"name": "补库审批", "code": "replenishment:approve", "module": "inventory", "type": "api"},
    {"name": "报表查看", "code": "report:view", "module": "report", "type": "api"},
    {"name": "报表导出", "code": "report:export", "module": "report", "type": "api"},
    {"name": "设备控制", "code": "device:control", "module": "device", "type": "api"},
    {"name": "传感器数据上报", "code": "sensor:report", "module": "sensor", "type": "api"},
]

DEFAULT_GRAIN_TYPES = [
    {"name": "小麦", "code": "WHEAT", "category": "cereal", "standard_moisture": 12.5, "standard_impurity": 1.0, "rotation_years": 3, "description": "常规小麦"},
    {"name": "稻谷", "code": "RICE", "category": "cereal", "standard_moisture": 13.5, "standard_impurity": 1.0, "rotation_years": 2, "description": "常规稻谷"},
    {"name": "玉米", "code": "CORN", "category": "cereal", "standard_moisture": 14.0, "standard_impurity": 1.0, "rotation_years": 2, "description": "常规玉米"},
    {"name": "大豆", "code": "SOYBEAN", "category": "oil", "standard_moisture": 12.0, "standard_impurity": 1.0, "rotation_years": 2, "description": "食用大豆"},
    {"name": "花生", "code": "PEANUT", "category": "oil", "standard_moisture": 9.0, "standard_impurity": 1.0, "rotation_years": 2, "description": "花生果/仁"},
    {"name": "菜籽油", "code": "RAPESEED_OIL", "category": "oil", "standard_moisture": 0.1, "standard_impurity": 0.1, "rotation_years": 2, "description": "成品菜籽油"},
]

DEFAULT_WAREHOUSES = [
    {"code": "WH-A01", "name": "A区1号平房仓", "type": "horizontal", "capacity": 5000.0, "address": "粮库A区", "ventilation_type": "mechanical_updraft", "has_fumigation": True, "has_temperature_control": False, "floor_type": "asphalt", "wall_type": "brick_concrete", "roof_type": "color_steel"},
    {"code": "WH-A02", "name": "A区2号平房仓", "type": "horizontal", "capacity": 5000.0, "address": "粮库A区", "ventilation_type": "mechanical_updraft", "has_fumigation": True, "has_temperature_control": False, "floor_type": "asphalt", "wall_type": "brick_concrete", "roof_type": "color_steel"},
    {"code": "WH-B01", "name": "B区1号浅圆仓", "type": "silo", "capacity": 8000.0, "address": "粮库B区", "ventilation_type": "mechanical_downdraft", "has_fumigation": True, "has_temperature_control": True, "floor_type": "reinforced_concrete", "wall_type": "reinforced_concrete", "roof_type": "dome"},
    {"code": "WH-B02", "name": "B区2号浅圆仓", "type": "silo", "capacity": 8000.0, "address": "粮库B区", "ventilation_type": "mechanical_downdraft", "has_fumigation": True, "has_temperature_control": True, "floor_type": "reinforced_concrete", "wall_type": "reinforced_concrete", "roof_type": "dome"},
    {"code": "WH-C01", "name": "C区1号立筒仓", "type": "vertical", "capacity": 3000.0, "address": "粮库C区", "ventilation_type": "natural_ventilation", "has_fumigation": False, "has_temperature_control": False, "floor_type": "steel", "wall_type": "steel", "roof_type": "steel"},
]

DEFAULT_MESSAGE_TEMPLATES = [
    {"code": "WARNING_NEW", "name": "新预警通知", "type": "warning", "title_template": "【预警】{level}级预警：{title}", "content_template": "位置：{location}\n预警值：{value}\n阈值：{threshold}\n请及时处理。"},
    {"code": "WORKORDER_NEW", "name": "新工单通知", "type": "workorder", "title_template": "【工单】新工单派发：{title}", "content_template": "优先级：{priority}\n位置：{location}\n请在{response_hours}小时内响应。"},
    {"code": "WORKORDER_TIMEOUT", "name": "工单超时提醒", "type": "workorder", "title_template": "【超时】工单响应超时：{title}", "content_template": "工单编号：{code}\n已超过规定响应时间，请立即处理！"},
    {"code": "ROTATION_SUBMITTED", "name": "轮换计划待审批", "type": "rotation", "title_template": "【审批】轮换计划待审核：{name}", "content_template": "计划编号：{code}\n当前审批级别：{level}\n请在{approval_hours}小时内完成审批。"},
    {"code": "ROTATION_APPROVED", "name": "轮换计划审批通过", "type": "rotation", "title_template": "【通过】轮换计划审批通过：{name}", "content_template": "计划编号：{code}\n审批级别：{level}\n请按计划执行购销任务。"},
    {"code": "ROTATION_TIMEOUT", "name": "审批超时催办", "type": "rotation", "title_template": "【催办】轮换计划审批超时", "content_template": "计划编号：{code}\n当前审批人：{approver}\n已超时{hours}小时，请尽快审批！"},
    {"code": "STOCK_SAFETY", "name": "库存安全预警", "type": "inventory", "title_template": "【补库】库存低于安全线：{grain_type}", "content_template": "当前库存：{current_stock}吨\n安全库存：{safety_stock}吨\n缺口：{shortage}吨\n请及时安排补库。"},
    {"code": "LOSS_ABNORMAL", "name": "异常损耗通知", "type": "stock", "title_template": "【损耗】出库损耗异常需复核", "content_template": "出库单：{code}\n标准损耗率：{standard_rate}%\n实际损耗率：{actual_rate}%\n请质检员及时复核。"},
    {"code": "STUBBORN_ISSUE", "name": "顽固隐患通知", "type": "workorder", "title_template": "【顽固】同一问题30天内重复出现", "content_template": "问题分类：{category}\n粮堆/位置：{location}\n出现次数：{count}次\n请粮库主任关注并安排专项整治。"},
]


def init_default_data():
    db: Session = SessionLocal()
    try:
        for perm_data in DEFAULT_PERMISSIONS:
            if not db.query(Permission).filter(Permission.code == perm_data["code"]).first():
                perm = Permission(**perm_data)
                db.add(perm)
        db.commit()

        for role_data in DEFAULT_ROLES:
            if not db.query(Role).filter(Role.code == role_data["code"]).first():
                role = Role(**role_data)
                db.add(role)
        db.commit()

        superadmin_role = db.query(Role).filter(Role.code == "superadmin").first()
        if superadmin_role:
            all_perms = db.query(Permission).all()
            superadmin_role.permissions = all_perms
            db.commit()

        role_perm_map = {
            "keeper": ["grain_pile:manage", "stock_in:operate", "stock_out:operate", "warning:view", "warning:handle", "workorder:handle", "inventory:view", "sensor:report", "device:control"],
            "quality_inspector": ["grain_pile:manage", "loss:review", "warning:view", "workorder:review", "rotation:approve", "inventory:view", "report:view"],
            "director": ["warehouse:manage", "grain_pile:manage", "stock_in:operate", "stock_out:operate", "loss:review", "warning:view", "warning:handle", "workorder:handle", "workorder:review", "rotation:create", "rotation:approve", "replenishment:approve", "inventory:view", "report:view", "report:export", "device:manage", "device:control", "sensor:manage"],
            "regulator": ["warehouse:manage", "grain_pile:manage", "inventory:view", "warning:view", "workorder:handle", "rotation:approve", "replenishment:approve", "report:view", "report:export"],
            "purchaser": ["replenishment:create", "inventory:view", "report:view"],
        }

        for role_code, perm_codes in role_perm_map.items():
            role = db.query(Role).filter(Role.code == role_code).first()
            if role:
                perms = db.query(Permission).filter(Permission.code.in_(perm_codes)).all()
                role.permissions = perms
        db.commit()

        if not db.query(User).filter(User.username == "admin").first():
            admin_user = User(
                username="admin",
                password_hash=get_password_hash("admin123"),
                real_name="系统管理员",
                phone="13800000000",
                email="admin@grain.com",
                employee_no="ADMIN001",
                department="信息中心",
                position="系统管理员",
                is_active=True,
                is_superuser=True,
            )
            roles = db.query(Role).filter(Role.code.in_(["superadmin", "director"])).all()
            admin_user.roles = roles
            db.add(admin_user)

        keeper_count = db.query(User).join(User.roles).filter(Role.code == "keeper").count()
        if keeper_count == 0:
            for i in range(1, 4):
                keeper = User(
                    username=f"keeper{i:02d}",
                    password_hash=get_password_hash("123456"),
                    real_name=f"保管员{i:02d}",
                    phone=f"1380000000{i}",
                    employee_no=f"KP{i:04d}",
                    department="仓储科",
                    position="保管员",
                    is_active=True,
                    is_superuser=False,
                )
                keeper.roles = [db.query(Role).filter(Role.code == "keeper").first()]
                db.add(keeper)

        if not db.query(User).filter(User.username == "inspector01").first():
            inspector = User(
                username="inspector01",
                password_hash=get_password_hash("123456"),
                real_name="质检员01",
                phone="13800000020",
                employee_no="QC0001",
                department="质检科",
                position="质检员",
                is_active=True,
            )
            inspector.roles = [db.query(Role).filter(Role.code == "quality_inspector").first()]
            db.add(inspector)

        if not db.query(User).filter(User.username == "director01").first():
            director = User(
                username="director01",
                password_hash=get_password_hash("123456"),
                real_name="粮库主任",
                phone="13800000030",
                employee_no="DR0001",
                department="粮库办公室",
                position="粮库主任",
                is_active=True,
            )
            director.roles = [db.query(Role).filter(Role.code == "director").first()]
            db.add(director)

        if not db.query(User).filter(User.username == "regulator01").first():
            regulator = User(
                username="regulator01",
                password_hash=get_password_hash("123456"),
                real_name="监管员01",
                phone="13800000040",
                employee_no="RG0001",
                department="储备局",
                position="监管员",
                is_active=True,
            )
            regulator.roles = [db.query(Role).filter(Role.code == "regulator").first()]
            db.add(regulator)
        db.commit()

        for gt_data in DEFAULT_GRAIN_TYPES:
            if not db.query(GrainType).filter(GrainType.code == gt_data["code"]).first():
                gt = GrainType(**gt_data)
                db.add(gt)
        db.commit()

        keepers = db.query(User).join(User.roles).filter(Role.code == "keeper").all()
        for idx, wh_data in enumerate(DEFAULT_WAREHOUSES):
            if not db.query(Warehouse).filter(Warehouse.code == wh_data["code"]).first():
                wh = Warehouse(**wh_data)
                if keepers and idx < len(keepers):
                    wh.manager_id = keepers[idx].id
                db.add(wh)
        db.commit()

        for tpl_data in DEFAULT_MESSAGE_TEMPLATES:
            if not db.query(MessageTemplate).filter(MessageTemplate.code == tpl_data["code"]).first():
                tpl = MessageTemplate(**tpl_data)
                db.add(tpl)
        db.commit()

    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()
