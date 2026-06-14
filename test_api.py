import requests
import json
import sys

BASE = "http://localhost:8000"
errors = []

def test(name, method, url, **kwargs):
    try:
        r = requests.request(method, BASE + url, timeout=10, **kwargs)
        status = "OK" if r.status_code < 400 else f"FAIL({r.status_code})"
        print(f"[{status}] {method:5} {url:60} -> {r.status_code}")
        if r.status_code >= 400:
            errors.append((name, r.status_code, r.text[:200]))
            print(f"    Body: {r.text[:300]}")
        return r
    except Exception as e:
        print(f"[ERROR] {method:5} {url:60} -> {e}")
        errors.append((name, 0, str(e)))
        return None

print("=" * 80)
print("粮食仓储智能系统 - API 功能验证测试")
print("=" * 80)

r1 = test("健康检查", "GET", "/health")
if r1:
    print(f"    Result: {r1.json()}")

r2 = test("根路由", "GET", "/")
if r2:
    print(f"    Result: {r2.json()}")

print("\n--- 认证模块 ---")
login_r = test(
    "管理员登录",
    "POST",
    "/api/v1/auth/login",
    data={"username": "admin", "password": "admin123"}
)
access_token = None
if login_r and login_r.status_code == 200:
    login_data = login_r.json()
    print(f"    Data keys: {list(login_data.get('data', {}).keys())}")
    access_token = login_data.get('data', {}).get('access_token')
    print(f"    Token: {access_token[:50]}..." if access_token else "    No token!")

auth_headers = {"Authorization": f"Bearer {access_token}"} if access_token else {}

if access_token:
    test("获取当前用户", "GET", "/api/v1/auth/me", headers=auth_headers)
    test("未读通知数", "GET", "/api/v1/auth/notifications/unread-count", headers=auth_headers)
    users = test("用户列表", "GET", "/api/v1/auth/users", headers=auth_headers)
    roles = test("角色列表", "GET", "/api/v1/auth/roles", headers=auth_headers)
    perms = test("权限列表", "GET", "/api/v1/auth/permissions", headers=auth_headers)

    print("\n--- 基础数据模块 ---")
    grain_types = test("粮食品种列表", "GET", "/api/v1/base-data/grain-types", headers=auth_headers)
    wh = test("仓房列表", "GET", "/api/v1/base-data/warehouses", headers=auth_headers)
    wh_stats = test("仓房容量统计", "GET", "/api/v1/base-data/warehouses/capacity-stats", headers=auth_headers)
    safety = test("安全库存列表", "GET", "/api/v1/base-data/safety-stocks", headers=auth_headers)

    print("\n--- 库存概览模块 ---")
    overview = test("库存总览", "GET", "/api/v1/inventory/overview", headers=auth_headers)
    by_wh = test("按仓房分类库存", "GET", "/api/v1/inventory/by-warehouse", headers=auth_headers)
    by_gt = test("按品种分类库存", "GET", "/api/v1/inventory/by-grain-type", headers=auth_headers)

    print("\n--- 报表模块 ---")
    dashboard = test("仪表盘数据", "GET", "/api/v1/reports/dashboard", headers=auth_headers)

    keeper_login = test(
        "保管员登录",
        "POST",
        "/api/v1/auth/login",
        data={"username": "keeper01", "password": "123456"}
    )
    inspector_login = test(
        "质检员登录",
        "POST",
        "/api/v1/auth/login",
        data={"username": "inspector01", "password": "123456"}
    )
    director_login = test(
        "粮库主任登录",
        "POST",
        "/api/v1/auth/login",
        data={"username": "director01", "password": "123456"}
    )
    regulator_login = test(
        "监管员登录",
        "POST",
        "/api/v1/auth/login",
        data={"username": "regulator01", "password": "123456"}
    )

print("\n" + "=" * 80)
if errors:
    print(f"共 {len(errors)} 个失败:")
    for name, code, msg in errors:
        print(f"  - {name}: [{code}] {msg[:150]}")
    sys.exit(1)
else:
    print("✅ 所有 API 测试通过！")
    sys.exit(0)
