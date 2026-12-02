# ECIMS 移动端 API 文档（v1）

> 适用项目：ECIMS 电子元件库存管理
> 接口前缀：`/api/v1/`
> 认证方式：Bearer Token
> 最后更新：2026-12-02
>
> 这份文档面向移动端（Android / iOS / 小程序 / 桌面客户端）开发者。
> 项目原有的网页界面不受影响；API 与网页共用同一套模型、库存规则和权限。

---

## 目录

1. [快速开始](#1-快速开始)
2. [认证](#2-认证)
3. [通用约定](#3-通用约定)
4. [接口一览](#4-接口一览)
5. [登录 / 当前用户 / 退出](#5-登录--当前用户--退出)
6. [品类](#6-品类)
7. [元件查询](#7-元件查询)
8. [库存流水与出入库](#8-库存流水与出入库)
9. [错误码](#9-错误码)
10. [移动端接入建议](#10-移动端接入建议)
11. [扩展新接口](#11-扩展新接口)

---

## 1. 快速开始

假设服务运行在 `http://192.168.1.10:8000`：

```bash
# 1. 登录，换取 token
curl -X POST http://192.168.1.10:8000/api/v1/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "你的密码"}'

# 2. 用 token 查询元件
curl http://192.168.1.10:8000/api/v1/components/?q=RC0603 \
  -H "Authorization: Bearer <上一步返回的 token>"
```

服务默认只在开发机监听 `127.0.0.1`。手机要访问，需让 Django 监听局域网：

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py runserver 0.0.0.0:8000
```

并在 `ECIMS/ECIMS/settings.py` 中把手机访问用的 IP/域名加入 `ALLOWED_HOSTS`：

```python
# 开发联调：允许局域网访问（生产环境请改成具体域名/IP）
ALLOWED_HOSTS = ["192.168.1.10", "localhost", "127.0.0.1"]
```

> 手机与电脑需在同一局域网，Windows 防火墙需放行 8000 端口。
> 生产环境不要用 `runserver`，请使用 HTTPS + Waitress/Gunicorn 等部署方式。

---

## 2. 认证

### 2.1 获取 token

`POST /api/v1/auth/login/`

请求体（`application/json` 或表单）：

```json
{
  "username": "admin",
  "password": "你的密码"
}
```

成功响应 `200`：

```json
{
  "token": "V1a2b3c4d5e6f7g8h9i0j...",
  "token_type": "Bearer",
  "expires_at": "2027-01-01T22:00:00",
  "user": {
    "id": 1,
    "username": "admin",
    "email": "admin@example.com",
    "is_staff": true,
    "is_superuser": true,
    "last_login": "2026-12-02T22:00:00"
  }
}
```

说明：

- `token` 只在登录响应中返回一次，数据库只保存它的 SHA-256 摘要；
- `expires_at` 默认 30 天，可在 `settings.py` 的 `API_TOKEN_TTL_DAYS` 调整，
  设为 `0` 或 `None` 表示不过期；
- 服务器使用 `USE_TZ=False`，时间均为服务器本地时间（Asia/Shanghai），
  不带时区后缀。

### 2.2 携带 token

之后所有受保护接口都要带请求头：

```
Authorization: Bearer <token>
```

也兼容 `Authorization: Token <token>`；`Bearer` / `bearer` 大小写不敏感。

### 2.3 吊销

- `POST /api/v1/auth/logout/`：吊销**当前** token；
- 一个账号可以同时登录多台设备，互不影响；
- token 过期或用户被停用后，接口返回 `401`；
- 后台 `/admin/` 的「API 访问令牌」中可以查看/删除令牌（删除即吊销）。

---

## 3. 通用约定

### 3.1 请求格式

- `GET` 使用查询参数；
- `POST` 推荐 `application/json`，也兼容普通表单；
- 响应统一为 `application/json; charset=utf-8`；
- 中文不会被转义成 `\uXXXX`。

### 3.2 分页

需要分页的列表（元件、库存流水）统一返回：

```json
{
  "count": 123,
  "page": 1,
  "pages": 7,
  "page_size": 20,
  "results": []
}
```

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `page` | 1 | 页码；超出范围时返回最后一页 |
| `page_size` | 20 | 每页条数，范围 1～100 |

品类接口数据量小，返回 `{count, results}`，不分页。

### 3.3 错误格式

```json
{
  "detail": "库存不足：当前 5 个，本次变动 -10。",
  "code": "insufficient_stock"
}
```

参数校验错误会额外带字段级信息：

```json
{
  "detail": "参数校验失败。",
  "code": "validation_error",
  "errors": {
    "quantity": [
      {"message": "数量不能为 0", "code": "invalid"}
    ]
  }
}
```

`errors` 的键是表单字段名，`__all__` 表示跨字段错误。

### 3.4 时间与价格

- 时间：`YYYY-MM-DDTHH:MM:SS`，服务器本地时间（Asia/Shanghai）；
- 价格：字符串形式的十进制数（如 `"0.0100"`），避免浮点误差；
- UUID：标准 36 位字符串（如 `e001a0e7-07c8-400d-863b-22ab15f605ac`）。

### 3.5 权限与网页保持一致

- 普通登录用户：查询元件、登记出入库；
- 超级用户：网页端新增/编辑元件等；
- 目前 API 暂未提供元件新增/编辑、申请审批、标签打印等写接口，
  可按第 11 章自行扩展。

---

## 4. 接口一览

| 方法 | 路径 | 说明 | 认证 |
| --- | --- | --- | --- |
| GET | `/api/v1/` | 接口索引 | 否 |
| POST | `/api/v1/auth/login/` | 登录换取 token | 否 |
| POST | `/api/v1/auth/logout/` | 退出并吊销 token | 是 |
| GET | `/api/v1/auth/me/` | 当前用户信息 | 是 |
| GET | `/api/v1/categories/` | 启用中的品类列表 | 是 |
| GET | `/api/v1/components/` | 元件列表/搜索 | 是 |
| GET | `/api/v1/components/{id}/` | 元件详情 | 是 |
| GET | `/api/v1/components/uid/{uid}/` | 按 UUID 查询元件（扫码） | 是 |
| GET | `/api/v1/components/{id}/stock-records/` | 库存流水分页 | 是 |
| POST | `/api/v1/components/{id}/stock/` | 登记出入库/盘点 | 是 |

---

## 5. 登录 / 当前用户 / 退出

### 5.1 当前用户

`GET /api/v1/auth/me/`

```json
{
  "id": 1,
  "username": "admin",
  "email": "admin@example.com",
  "is_staff": true,
  "is_superuser": true,
  "last_login": "2026-12-02T22:00:00"
}
```

### 5.2 退出登录

`POST /api/v1/auth/logout/`（请求体可为空）

```json
{"detail": "已退出登录。"}
```

调用后当前 token 立即失效。

---

## 6. 品类

`GET /api/v1/categories/?q=电阻`

返回启用中的品类（扁平结构，移动端可按 `parent_id` 自行组树）：

```json
{
  "count": 2,
  "results": [
    {
      "id": 1,
      "name": "电阻",
      "code": "RES",
      "parent_id": null,
      "full_path": "电阻",
      "is_active": true
    },
    {
      "id": 2,
      "name": "贴片电阻",
      "code": "RES-SMD",
      "parent_id": 1,
      "full_path": "电阻/贴片电阻",
      "is_active": true
    }
  ]
}
```

| 参数 | 说明 |
| --- | --- |
| `q` | 按品类名称模糊搜索（可选） |

---

## 7. 元件查询

### 7.1 元件列表 / 搜索

`GET /api/v1/components/`

查询参数：

| 参数 | 说明 |
| --- | --- |
| `q` | 关键字：名称、型号、参数值、制造商、封装；合法 UUID 走精确匹配 |
| `category` | 品类 ID；自动包含该品类下的所有子孙品类 |
| `mount_type` | `SMD` / `THT` / `OTHER` |
| `low_stock` | 传 `1` 只看「库存 ≤ 安全库存」的元件 |
| `page` / `page_size` | 分页 |

响应：

```json
{
  "count": 1,
  "page": 1,
  "pages": 1,
  "page_size": 20,
  "results": [
    {
      "id": 12,
      "uid": "e001a0e7-07c8-400d-863b-22ab15f605ac",
      "name": "贴片电阻 10kΩ",
      "model_number": "RC0603-10K",
      "category": {
        "id": 2,
        "name": "贴片电阻",
        "code": "RES-SMD",
        "parent_id": 1,
        "full_path": "电阻/贴片电阻",
        "is_active": true
      },
      "manufacturer": "Yageo",
      "description": "",
      "package": "0603",
      "mount_type": "SMD",
      "mount_type_display": "贴片",
      "value": "10kΩ",
      "tolerance": "1%",
      "voltage_rating": "50V",
      "power_rating": "0.1W",
      "extra_specs": {"温度系数": "±100ppm"},
      "stock_quantity": 50,
      "safety_stock": 20,
      "unit": "个",
      "is_low_stock": false,
      "storage_location": "A柜-3层-05格",
      "batch_number": "B2026",
      "reference_price": "0.0100",
      "supplier": "立创商城",
      "is_active": true,
      "created_by": "admin",
      "created_at": "2026-11-01T09:30:00",
      "updated_at": "2026-12-02T21:00:00",
      "datasheet_url": null,
      "image_url": null
    }
  ]
}
```

### 7.2 元件详情

`GET /api/v1/components/{id}/`

返回与 7.1 相同的字段，并额外带最近 20 条库存流水（下面只列关键字段）：

```json
{
  "id": 12,
  "uid": "e001a0e7-07c8-400d-863b-22ab15f605ac",
  "name": "贴片电阻 10kΩ",
  "stock_quantity": 50,
  "stock_records": [
    {
      "id": 88,
      "record_type": "OUT",
      "record_type_display": "出库",
      "quantity": -5,
      "quantity_after": 50,
      "unit_price": "0.0100",
      "batch_number": "B2026",
      "storage_location": "A柜-3层-05格",
      "remark": "使用申请 OUT-20261202-0001 审批通过",
      "operator": "engineer",
      "created_at": "2026-12-02T21:00:00"
    }
  ]
}
```

> 列表只返回启用中的元件；详情按 ID 访问不判断 `is_active`（与网页端
> 一致），所以停用元件的历史详情仍可查看。

### 7.3 按 UUID 查询（扫码）

`GET /api/v1/components/uid/{uid}/`

这是手机扫码最常用的接口：二维码内容就是元件 UID 时，直接把 `uid` 拼到
路径里。

```bash
curl http://192.168.1.10:8000/api/v1/components/uid/e001a0e7-07c8-400d-863b-22ab15f605ac/ \
  -H "Authorization: Bearer <token>"
```

返回结构与 7.2 的详情一致；找不到时返回 `404`：

```json
{"detail": "元件不存在。", "code": "not_found"}
```

如果扫码内容不是合法 UUID，返回 `400`：

```json
{"detail": "UID 格式不正确，应为标准 UUID。", "code": "invalid_uid"}
```

> 扫描到的是非 UUID 内容时，App 也可以先自行判断格式；服务端会给出
> 明确的 `invalid_uid` 错误码，不会返回 HTML 404。

### 7.4 在搜索框里用 UUID

`GET /api/v1/components/?q=e001a0e7-07c8-400d-863b-22ab15f605ac`

与网页端一致：完整 UUID（带/不带横线）精确匹配，非 UUID 关键词按普通
模糊搜索处理。移动端做「搜索框」时可以直接复用这一个接口。

---

## 8. 库存流水与出入库

### 8.1 库存流水分页

`GET /api/v1/components/{id}/stock-records/?page=1&page_size=20`

```json
{
  "count": 32,
  "page": 1,
  "pages": 2,
  "page_size": 20,
  "results": [
    {
      "id": 88,
      "record_type": "OUT",
      "record_type_display": "出库",
      "quantity": -5,
      "quantity_after": 50,
      "unit_price": "0.0100",
      "batch_number": "B2026",
      "storage_location": "A柜-3层-05格",
      "remark": "使用申请审批通过",
      "operator": "engineer",
      "created_at": "2026-12-02T21:00:00"
    }
  ]
}
```

### 8.2 登记出入库

`POST /api/v1/components/{id}/stock/`

请求体：

```json
{
  "record_type": "OUT",
  "quantity": 5,
  "unit_price": "0.0100",
  "batch_number": "B2026",
  "storage_location": "A柜-3层-05格",
  "remark": "产线领用"
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `record_type` | 是 | `IN` 入库 / `OUT` 出库 / `ADJUST` 盘点调整 / `RETURN` 退料 |
| `quantity` | 是 | 入库、出库、退料填**正数**；盘点调整可正可负；不能为 0 |
| `unit_price` | 否 | 单价，默认 0 |
| `batch_number` | 否 | 批次号 |
| `storage_location` | 否 | 存放位置 |
| `remark` | 否 | 备注 |

成功响应 `201`：

```json
{
  "detail": "库存变动已登记。",
  "component": {
    "id": 12,
    "uid": "e001a0e7-07c8-400d-863b-22ab15f605ac",
    "name": "贴片电阻 10kΩ",
    "stock_quantity": 45
  },
  "record": {
    "id": 89,
    "record_type": "OUT",
    "record_type_display": "出库",
    "quantity": -5,
    "quantity_after": 45,
    "unit_price": "0.0100",
    "batch_number": "B2026",
    "storage_location": "A柜-3层-05格",
    "remark": "产线领用",
    "operator": "engineer",
    "created_at": "2026-12-02T22:15:00"
  }
}
```

> `component` 是完整的元件对象（字段同 7.1，这里只截取了关键字段）。

库存不足时返回 `400`：

```json
{
  "detail": "库存不足：当前 5 个，本次变动 -10。",
  "code": "insufficient_stock",
  "stock_quantity": 5,
  "delta": -10
}
```

说明：

- 服务端在事务中锁行、校验、写 `StockRecord` 并同步库存，失败会整体回滚；
- `OUT` 在数据库中存为负数量，`quantity_after` 是变动后的库存快照；
- 与网页端「登记出入库」共用同一套校验和库存服务
  （`components/services.py::register_stock_movement`）；
- 普通登录用户即可调用（与网页端权限一致）。

---

## 9. 错误码

| HTTP | `code` | 场景 |
| --- | --- | --- |
| 400 | `missing_credentials` | 登录未填用户名/密码 |
| 400 | `invalid_json` | JSON 请求体格式错误 |
| 400 | `validation_error` | 出入库参数不合法，见 `errors` |
| 400 | `invalid_uid` | 扫码路径里的 UID 不是合法 UUID |
| 400 | `insufficient_stock` | 出库/盘点导致库存为负 |
| 401 | `invalid_credentials` | 用户名或密码错误（账号停用也走这里） |
| 401 | `unauthorized` | 缺少 token、token 无效/过期、用户被停用 |
| 404 | `not_found` | 元件不存在 |
| 405 | `method_not_allowed` | 请求方法不支持，响应带 `Allow` 头 |

### 9.1 认证失败示例

```http
HTTP/1.1 401 Unauthorized
WWW-Authenticate: Bearer
Content-Type: application/json

{"detail": "未登录或令牌无效，请重新登录。", "code": "unauthorized"}
```

---

## 10. 移动端接入建议

### 10.1 安全

- **必须使用 HTTPS**：token 等同于密码，禁止在公网用 HTTP 明文传输；
- token 存放在系统安全存储（Android Keystore / iOS Keychain），不要写日志；
- 收到 `401` 时清除本地 token 并跳转登录页；
- 不要把管理员账号硬编码进 App，建议为移动端单独建普通账号；
- 生产环境关闭 `DEBUG`，配置 `ALLOWED_HOSTS` 与防火墙；
- 需要限制高频登录/暴力破解时，在反向代理或网关层加限流；
- 出入库接口目前允许所有登录用户调用，若移动端只给仓管使用，
  建议在 `api/views.py::component_stock` 中增加 `is_staff` 等判断。

### 10.2 网络与离线

- 列表接口分页，移动端滚动加载传 `page`；
- 扫码后优先调用 `/components/uid/{uid}/`，一次拿到详情与流水；
- 可在本地缓存品类列表与最近查询结果，弱网时先展示缓存；
- 写操作（出入库）不要离线重试，避免重复登记；失败后先刷新详情确认。

### 10.3 混合应用 / WebView（CORS）

原生 App 不受浏览器同源策略影响，无需额外配置。若用 WebView、H5 或
小程序直连本 API，需要处理 CORS：

```powershell
..\django\Scripts\python.exe -m pip install django-cors-headers
```

然后在 `settings.py` 的 `INSTALLED_APPS`、`MIDDLEWARE` 中加入并按需配置
`CORS_ALLOWED_ORIGINS`（不要长期使用 `CORS_ALLOW_ALL_ORIGINS=True`）。

### 10.4 并发与数据库

当前数据库是 SQLite，适合单机/小团队。移动端多用户高频写入时建议迁移到
PostgreSQL/MySQL（改 `DATABASES` 并重新迁移），同时为 API 增加限流与审计。

### 10.5 版本化

接口统一挂在 `/api/v1/`。未来不兼容改动请新增 `/api/v2/`，不要直接改
`v1` 的字段含义，以免旧版 App 崩溃。

---

## 11. 扩展新接口

以「申请单列表」为例，新增只读接口只需四步：

1. 在 `api/serializers.py` 增加输出函数：

```python
def apply_payload(apply_obj):
    return {
        "id": apply_obj.pk,
        "apply_no": apply_obj.apply_no,
        "kind": apply_obj.apply_kind,
        "status": apply_obj.status,
        "quantity": apply_obj.quantity,
        "component_id": apply_obj.component_id,
        "created_at": _datetime(apply_obj.created_at),
    }
```

2. 在 `api/views.py` 增加视图：

```python
@csrf_exempt
@_api_methods(["GET"])
@api_auth_required
def apply_list(request):
    qs = InboundApply.objects.select_related("component").all()
    if not request.user.is_staff:
        qs = qs.filter(applicant=request.user)

    paginator = Paginator(qs, _page_size(request))
    page_obj = paginator.get_page(request.GET.get("page"))
    return _json(_paginated(
        paginator, page_obj,
        [apply_payload(item) for item in page_obj],
    ))
```

3. 在 `api/urls.py` 增加路由：

```python
path("applies/inbound/", views.apply_list, name="apply_list"),
```

4. 在 `api/tests.py` 增加测试（登录、分页、普通用户只能看自己的）。

写接口的注意事项：

- 复用现有表单/服务做校验，不要绕过库存规则；
- 写操作保持事务、权限校验与错误码清晰；
- 新增字段时同步更新 `api/serializers.py` 和本文档；
- 破坏性改动走 `/api/v2/`。

---

## 附录：调试命令

```powershell
# 启动可被手机访问的开发服务器
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py runserver 0.0.0.0:8000

# 登录（PowerShell）
$body = @{ username = "admin"; password = "你的密码" } | ConvertTo-Json
$login = Invoke-RestMethod -Method Post -Uri "http://192.168.1.10:8000/api/v1/auth/login/" `
    -ContentType "application/json" -Body $body
$token = $login.token

# 查询元件
Invoke-RestMethod -Uri "http://192.168.1.10:8000/api/v1/components/?q=RC0603" `
    -Headers @{ Authorization = "Bearer $token" }

# 扫码查询
Invoke-RestMethod -Uri "http://192.168.1.10:8000/api/v1/components/uid/$uid/" `
    -Headers @{ Authorization = "Bearer $token" }
```

接口索引（无需认证）：`GET /api/v1/`，返回所有入口路径，方便快速联调。
