import sys
sys.path.insert(0, '.')

errors = []

def check(name, func):
    try:
        func()
        print(f'OK: {name}')
        return True
    except Exception as e:
        print(f'FAIL: {name} -> {type(e).__name__}: {e}')
        errors.append((name, e))
        import traceback
        traceback.print_exc()
        return False

check('app.core.config', lambda: __import__('app.core.config', fromlist=['settings']))
from app.core.config import settings
check('app.core.database', lambda: __import__('app.core.database', fromlist=['init_db', 'SessionLocal']))
from app.core.database import init_db, SessionLocal, get_db
check('app.core.security', lambda: __import__('app.core.security', fromlist=['hash_password']))
check('app.core.exceptions', lambda: __import__('app.core.exceptions'))
check('app.utils.response', lambda: __import__('app.utils.response'))
check('app.utils.common', lambda: __import__('app.utils.common'))
check('app.utils.excel_exporter', lambda: __import__('app.utils.excel_exporter'))
check('app.models', lambda: __import__('app.models'))
check('app.schemas.auth', lambda: __import__('app.schemas.auth'))
check('app.schemas.base_data', lambda: __import__('app.schemas.base_data'))
check('app.schemas.sensor', lambda: __import__('app.schemas.sensor'))
check('app.schemas.warning_workorder', lambda: __import__('app.schemas.warning_workorder'))
check('app.schemas.stock', lambda: __import__('app.schemas.stock'))
check('app.schemas.rotation', lambda: __import__('app.schemas.rotation'))
check('app.schemas.report', lambda: __import__('app.schemas.report'))
check('app.services.stock_service', lambda: __import__('app.services.stock_service'))
check('app.services.device_service', lambda: __import__('app.services.device_service'))
check('app.services.warning_engine', lambda: __import__('app.services.warning_engine'))
check('app.services.workorder_service', lambda: __import__('app.services.workorder_service'))
check('app.services.inventory_service', lambda: __import__('app.services.inventory_service'))
check('app.services.rotation_service', lambda: __import__('app.services.rotation_service'))
check('app.services.report_service', lambda: __import__('app.services.report_service'))
check('app.services.init_data', lambda: __import__('app.services.init_data'))
check('app.api.v1.auth', lambda: __import__('app.api.v1.auth'))
check('app.api.v1.base_data', lambda: __import__('app.api.v1.base_data'))
check('app.api.v1.sensor', lambda: __import__('app.api.v1.sensor'))
check('app.api.v1.warning_workorder', lambda: __import__('app.api.v1.warning_workorder'))
check('app.api.v1.stock', lambda: __import__('app.api.v1.stock'))
check('app.api.v1.rotation', lambda: __import__('app.api.v1.rotation'))
check('app.api.v1.inventory', lambda: __import__('app.api.v1.inventory'))
check('app.api.v1.report', lambda: __import__('app.api.v1.report'))
check('app.api.v1 (router)', lambda: __import__('app.api.v1', fromlist=['router']))
check('app.core.scheduler', lambda: __import__('app.core.scheduler', fromlist=['scheduler_manager']))
check('app.core.notification', lambda: __import__('app.core.notification', fromlist=['notification_manager']))
check('app.main', lambda: __import__('app.main', fromlist=['app']))

print()
if errors:
    print(f'=====  {len(errors)} ERROR(S)  =====')
    sys.exit(1)
else:
    print('=====  ALL MODULES IMPORTED SUCCESSFULLY  =====')
