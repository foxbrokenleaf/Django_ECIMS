# ECIMS 移动端 API 文档（v1）

> 适用项目：ECIMS 电子元件库存管理
> 接口前缀：`/api/v1/`
> 认证方式：Bearer Token
> 最后更新：2026-12-03
>
> 这份文档面向移动端（Android / iOS / 小程序 / 桌面客户端）开发者。
> API 与网页端共用同一套模型、表单、库存规则和权限，覆盖网页端的
> 查询、维护、申请、审批、标签打印与 Excel 导出功能。

---

## 目录

1. [快速开始](#1-快速开始)
2. [认证](#2-认证)
3. [通用约定](#3-通用约定)
4. [接口一览](#4-接口一览)
5. [用户与概览](#5-用户与概览)
6. [品类](#6-品类)
7. [元件与库存](#7-元件与库存)
8. [申请单](#8-申请单)
9. [标签与打印](#9-标签与打印)
10. [BOM 与 AI](#10-bom-与-ai)
11. [错误码](#11-错误码)
12. [移动端接入建议](#12-移动端接入建议)
13. [扩展新接口](#13-扩展新接口)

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

手机访问需要让 Django 监听局域网：

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py runserver 0.0.0.0:8000
```

项目已配置 `django-allow-cidr`：`ALLOWED_CIDR_NETS` 默认放行
`192.168.0.0/16`，手机在同一局域网（192.168.x.x）可直接访问。
如果手机在其它网段，把对应网段加进去，或把 IP 加入 `ALLOWED_HOSTS`：

```python
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
ALLOWED_CIDR_NETS = ["192.168.0.0/16"]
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
    "is_active": true,
    "date_joined": "2026-01-01T09:00:00",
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
- `POST` / `PUT` / `PATCH` 推荐 `application/json`，也兼容普通表单；
- 元件附件上传使用 `multipart/form-data`（详见 7.3）；
- 响应统一为 `application/json; charset=utf-8`；
- 中文不会被转义成 `\uXXXX`。

### 3.2 分页

需要分页的列表（元件、库存流水、申请单、打印记录、用户）统一返回：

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

品类、标签模板接口数据量小，返回 `{count, results}`，不分页。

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

### 3.4 时间、价格与 UUID

- 时间：`YYYY-MM-DDTHH:MM:SS`，服务器本地时间（Asia/Shanghai）；
- 价格/尺寸等 Decimal：字符串形式（如 `"0.0100"`、`"40.0"`）；
- UUID：标准 36 位字符串（如 `e001a0e7-07c8-400d-863b-22ab15f605ac`）。

### 3.5 权限

与网页端保持一致，但用户创建收紧了权限（见 5.2）：

| 操作 | 普通登录用户 | 超级用户 |
| --- | --- | --- |
| 查询品类/元件/库存/申请/标签 | ✅ | ✅ |
| 元件编辑、删除 | ✅ | ✅ |
| 品类编辑、删除 | ✅ | ✅ |
| 登记出入库 | ✅ | ✅ |
| 提交/取消自己的申请 | ✅ | ✅ |
| 审批申请 | ❌（需 `is_staff`） | ✅ |
| 新增元件 / 新增品类 / 批量导入 / 批量新增子品类 | ❌ | ✅ |
| 标签模板维护、标签打印页的模板新增 | ❌ | ✅ |
| 用户列表 / 创建用户 | ❌ | ✅ |
| 标签打印、查看自己的打印记录 | ✅ | ✅ |
| 查看全部打印记录 | ❌ | ✅（`is_staff`） |

---

## 4. 接口一览

### 认证与用户

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/` | 接口索引 | 公开 |
| POST | `/api/v1/auth/login/` | 登录换取 token | 公开 |
| POST | `/api/v1/auth/logout/` | 吊销当前 token | 登录 |
| GET | `/api/v1/auth/me/` | 当前用户 | 登录 |
| GET | `/api/v1/dashboard/` | 用户数 / 最近用户 | 登录 |
| GET | `/api/v1/users/` | 用户列表（分页） | 超级用户 |
| POST | `/api/v1/users/` | 创建普通用户 | 超级用户 |
| POST | `/api/v1/users/superuser/` | 创建超级用户 | 超级用户 |

### 品类

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/categories/` | 启用品类列表 | 登录 |
| POST | `/api/v1/categories/create/` | 新增品类 | 超级用户 |
| POST | `/api/v1/categories/bulk-create/` | 批量新增子品类 | 超级用户 |
| GET | `/api/v1/categories/{id}/` | 品类详情（子类 + 元件） | 登录 |
| PUT/PATCH/POST | `/api/v1/categories/{id}/edit/` | 编辑品类 | 登录 |
| POST/DELETE | `/api/v1/categories/{id}/delete/` | 删除品类（需先清空） | 登录 |

### 元件与库存

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/components/` | 元件列表/搜索 | 登录 |
| POST | `/api/v1/components/create/` | 新增元件（可带初始入库） | 超级用户 |
| POST | `/api/v1/components/import/` | 批量导入元件（xlsx/csv） | 超级用户 |
| GET | `/api/v1/components/import/template/` | 下载导入模板 xlsx | 超级用户 |
| POST/DELETE | `/api/v1/components/bulk-delete/` | 批量删除元件 | 登录 |
| GET | `/api/v1/components/{id}/` | 元件详情 + 最近流水 | 登录 |
| PUT/PATCH/POST | `/api/v1/components/{id}/edit/` | 编辑元件 | 登录 |
| POST/DELETE | `/api/v1/components/{id}/delete/` | 删除元件 | 登录 |
| GET | `/api/v1/components/uid/{uid}/` | 按 UUID 查询（扫码） | 登录 |
| GET | `/api/v1/components/{id}/stock-records/` | 库存流水分页 | 登录 |
| POST | `/api/v1/components/{id}/stock/` | 登记出入库/盘点 | 登录 |

### 申请单

`kind` 取 `inbound`（入库申请）/ `outbound`（使用申请）/ `damage`（报损申请）。

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/requisitions/{kind}/` | 申请列表（普通用户仅本人） | 登录 |
| POST | `/api/v1/requisitions/{kind}/` | 提交申请 | 登录 |
| GET | `/api/v1/requisitions/{kind}/{id}/` | 申请详情 | 本人或审批人 |
| POST | `/api/v1/requisitions/{kind}/{id}/cancel/` | 取消待审批申请 | 本人 |
| POST | `/api/v1/requisitions/{kind}/{id}/review/` | 审批通过/驳回 | `is_staff` 或超级用户 |

### 标签

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/labels/printers/` | 打印机检测 | 登录 |
| GET | `/api/v1/labels/templates/` | 标签模板列表 | 登录 |
| POST | `/api/v1/labels/templates/create/` | 新增模板 | 超级用户 |
| GET | `/api/v1/labels/templates/{id}/` | 模板详情 | 登录 |
| PUT/PATCH/POST | `/api/v1/labels/templates/{id}/edit/` | 编辑模板 | 超级用户 |
| POST | `/api/v1/labels/templates/{id}/toggle/` | 启用/停用模板 | 超级用户 |
| POST | `/api/v1/labels/print/` | 提交标签打印 | 登录 |
| GET | `/api/v1/labels/history/` | 打印记录（普通用户仅本人） | 登录 |
| GET | `/api/v1/labels/history/export/` | 导出打印记录 xlsx | 登录 |
| GET | `/api/v1/labels/export/components/` | 导出元件标签清单 xlsx | 登录 |
| GET | `/api/v1/components/{id}/label-preview/` | 标签预览数据 | 登录 |

### BOM 与 AI

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/boms/` | BOM 列表（分页） | 登录 |
| POST | `/api/v1/boms/import/` | 导入 BOM（xlsx/csv） | 登录 |
| POST | `/api/v1/boms/import/xml/preview/` | 解析 XML 并返回建议映射 | 登录 |
| POST | `/api/v1/boms/import/xml/` | 按自定义映射导入 XML BOM | 登录 |
| GET | `/api/v1/boms/import/template/` | 下载 BOM 模板 | 登录 |
| GET | `/api/v1/boms/{id}/` | BOM 缺口分析 | 登录 |
| POST/DELETE | `/api/v1/boms/{id}/delete/` | 删除 BOM（创建人/超级用户） | 登录 |
| POST | `/api/v1/ai/chat/` | AI 库存分析对话 | 登录 |
| GET/POST | `/api/v1/ai/config/` | 查看/修改自己的 AI 配置 | 登录 |

---

## 5. 用户与概览

### 5.1 当前用户与概览

`GET /api/v1/auth/me/`

```json
{
  "id": 1,
  "username": "admin",
  "email": "admin@example.com",
  "is_staff": true,
  "is_superuser": true,
  "is_active": true,
  "date_joined": "2026-01-01T09:00:00",
  "last_login": "2026-12-02T22:00:00"
}
```

`GET /api/v1/dashboard/`（网页「个人中心」对应数据）

```json
{
  "user_count": 8,
  "managed_users": [
    {"id": 1, "username": "admin", "is_superuser": true}
  ]
}
```

`managed_users` 只对超级用户返回最近 10 个用户，普通用户为空数组。

### 5.2 用户列表 / 创建用户

`GET /api/v1/users/?page=1&page_size=20`（超级用户）

```json
{
  "count": 8,
  "page": 1,
  "pages": 1,
  "page_size": 20,
  "results": [{"id": 1, "username": "admin", "is_superuser": true}]
}
```

`POST /api/v1/users/`（超级用户）创建普通用户：

```json
{
  "username": "mobile-user",
  "password": "mobile-pass-123",
  "email": "user@example.com"
}
```

也接受 `password1` / `password2`（或 `password_confirm`）字段；只传
`password` 时确认密码自动取同值。成功返回 `201` + 用户对象。

`POST /api/v1/users/superuser/`（超级用户）创建超级用户，请求体同上。

> 网页端的「创建用户」页面是公开的；API 为了避免公网注册风险，
> 把创建用户限制为超级用户。需要开放注册时，可在 `api/views.py`
> 的 `user_list` / `superuser_create` 中调整权限判断。

---

## 6. 品类

### 6.1 列表 / 详情

`GET /api/v1/categories/?q=电阻`

```json
{
  "count": 2,
  "results": [
    {
      "id": 1,
      "name": "电阻",
      "code": "CAT-3D1D2A268C764F00B6C859DA46700008",
      "parent_id": null,
      "full_path": "电阻",
      "is_active": true
    }
  ]
}
```

`GET /api/v1/categories/{id}/` 额外返回子品类与元件（与网页详情页一致，
下面只列关键字段）：

```json
{
  "id": 1,
  "name": "电阻",
  "children": [{"id": 2, "name": "贴片电阻", "parent_id": 1}],
  "components": [{"id": 12, "uid": "e001a0e7-...", "name": "贴片电阻 10kΩ"}]
}
```

### 6.2 新增品类

`POST /api/v1/categories/create/`（超级用户）

```json
{
  "name": "贴片电阻",
  "parent": 1,
  "description": "0603/0805 常用电阻"
}
```

成功 `201`。品类编码由系统自动生成（形如
`CAT-3D1D2A268C764F00B6C859DA46700008`），无需也不能在请求中指定；
编辑时同样不能修改。

### 6.3 编辑品类

`PUT/PATCH/POST /api/v1/categories/{id}/edit/`

支持部分字段：`name`、`parent`、`description`。
`parent` 不能是自己或自己的子孙，否则返回 `invalid_parent`。
`code` 由系统生成，传入会被忽略。

```json
{"name": "贴片电阻（新）", "parent": 1}
```

### 6.4 删除品类

`POST/DELETE /api/v1/categories/{id}/delete/`

硬删除。品类下还有子品类或元件时返回 `409 category_not_empty`，
需要先处理子品类或移动元件。

```json
{"detail": "品类已删除。", "id": 2}
```

### 6.5 批量新增子品类

`POST /api/v1/categories/bulk-create/`（超级用户）

```json
{
  "parent": 1,
  "names": ["0603", "0805", "1206"]
}
```

- `parent` 为空/不传时创建为顶级品类；
- 每行一个名称，同名子品类会跳过；
- 品类编码自动生成；
- 单次最多 200 个。

响应 `200`：

```json
{
  "total": 3,
  "created": [
    {"id": 5, "name": "0603", "parent_id": 1, "code": "CAT-..."},
    {"id": 6, "name": "1206", "parent_id": 1, "code": "CAT-..."}
  ],
  "skipped": ["0805"],
  "errors": []
}
```

---

## 7. 元件与库存

### 7.1 列表 / 搜索

`GET /api/v1/components/`

| 参数 | 说明 |
| --- | --- |
| `q` | 名称、型号、参数值、制造商、封装；空格分隔多个词时按逻辑与匹配；合法 UUID 精确匹配 |
| `category` | 品类 ID；自动包含该品类下所有子孙品类 |
| `category_path` | 品类完整路径（与 `category` 二选一），如 `无源元件/贴片电阻` |
| `mount_type` | `SMD` / `THT` / `OTHER` |
| `low_stock` | 传 `1` 只看库存 ≤ 安全库存 |
| `has_stock` | 传 `1` 只看库存 > 0 的元件 |
| `page` / `page_size` | 分页 |

响应字段见 7.8。

### 7.2 详情 / 扫码

- `GET /api/v1/components/{id}/`：详情，额外带最近 20 条 `stock_records`；
- `GET /api/v1/components/uid/{uid}/`：扫码专用，按 UUID 精确查询。

找不到返回 `404 not_found`；扫码内容不是合法 UUID 返回 `400 invalid_uid`。

### 7.3 新增元件

`POST /api/v1/components/create/`（超级用户）

`application/json` 请求体：

```json
{
  "uid": "",
  "name": "贴片电阻 10kΩ",
  "model_number": "RC0603-10K",
  "category": 2,
  "manufacturer": "Yageo",
  "description": "常用分压电阻",
  "package": "0603",
  "mount_type": "SMD",
  "value": "10kΩ",
  "tolerance": "1%",
  "voltage_rating": "50V",
  "power_rating": "0.1W",
  "extra_specs": {"温度系数": "±100ppm"},
  "safety_stock": 20,
  "unit": "个",
  "storage_location": "A柜-3层-05格",
  "batch_number": "B2026",
  "reference_price": "0.0100",
  "supplier": "立创商城",
  "is_active": true,
  "initial_stock": 100
}
```

- `uid` 留空自动生成；也可传标准 UUID；
- `category` 与 `category_path` 二选一：`category` 传品类 ID；
  `category_path` 传完整路径（如 `无源元件/二极管/发光二极管`），路径不存在时自动创建；
- `initial_stock` > 0 时同时生成一条入库流水（与网页端一致）；
- `extra_specs` 可直接传 JSON 对象；
- 未提供的可选字段使用默认值。

带附件时使用 `multipart/form-data`，文件字段名：

| 字段 | 说明 |
| --- | --- |
| `datasheet` | 数据手册文件 |
| `image` | 元件图片 |

成功返回 `201` + 完整元件对象。

### 7.4 编辑元件

`PUT/PATCH/POST /api/v1/components/{id}/edit/`

支持部分字段（未传字段保持原值）：

```json
{"value": "10kΩ 1%", "safety_stock": 30}
```

注意：

- `uid` 创建后不可修改，传入会被忽略；
- `stock_quantity` 只读，库存只能通过出入库接口变更；
- 上传新附件同样使用 multipart，字段名 `datasheet` / `image`。

### 7.5 删除元件 / 库存

- `POST/DELETE /api/v1/components/{id}/delete/`：**直接从数据库删除**，
  库存流水一并级联删除；若元件已被申请单引用，返回 `409 protected`；
- `GET /api/v1/components/{id}/stock-records/`：流水分页；
- `POST /api/v1/components/{id}/stock/`：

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

`record_type`：`IN` / `OUT` / `ADJUST` / `RETURN`；入库、出库、退料填正数，
盘点可正可负，不能为 0。成功 `201`：

```json
{
  "detail": "库存变动已登记。",
  "component": {"id": 12, "stock_quantity": 45},
  "record": {"id": 89, "quantity": -5, "quantity_after": 45}
}
```

库存不足返回 `400 insufficient_stock`，事务回滚。

### 7.6 批量导入元件

`POST /api/v1/components/import/`（超级用户）

`multipart/form-data`，文件字段名为 `file`，支持 `.xlsx` / `.csv`，
单次最多 1000 行。表头与网页模板一致：

```
元件名称 | 型号/料号 | 品类 | 品类编码 | 制造商 | 封装 | 安装方式 |
参数值 | 精度/容差 | 额定电压 | 额定功率 | 单位 | 安全库存 |
初始库存 | 存放位置 | 批次号 | 参考单价 | 供应商 | 描述 | 扩展参数 | UID
```

必填：`元件名称`、`型号/料号`，以及 `品类`（完整路径或全局唯一名称）
或 `品类编码` 二者之一。其余列可空。

响应 `200`：

```json
{
  "total": 2,
  "created": 1,
  "failed": 1,
  "errors": [
    {
      "row": 3,
      "message": "品类「不存在的品类」不存在（若名称不唯一，请填写完整路径）",
      "name": "导入失败的元件",
      "model_number": "BAD-1"
    }
  ],
  "errors_truncated": false
}
```

- 每行独立事务，成功行落库、失败行不影响其它行；
- 型号+制造商重复、UID 重复的行会跳过并报错；
- `初始库存 > 0` 会生成入库流水。

模板下载：`GET /api/v1/components/import/template/`（xlsx，超级用户）。

### 7.7 批量删除元件

`POST /api/v1/components/bulk-delete/`（也支持 `DELETE`）

```json
{"ids": [12, 13, 14]}
```

成功 `200`：

```json
{
  "detail": "已删除 2 个元件。",
  "deleted": 2,
  "protected": [
    {"id": 14, "model_number": "RC0603-10K"}
  ],
  "requested": 3
}
```

直接从数据库删除；库存流水一并删除。单个 ID 也适用（传数组或单个数字）。
`component_ids` 也可作为 `ids` 的别名。被申请单引用的元件不会被删除，
会出现在 `protected` 中，可先处理相关申请单再删。

### 7.8 元件字段说明

| 字段 | 说明 |
| --- | --- |
| `id` / `uid` | 主键 / 唯一标识（标签二维码、扫码） |
| `name` / `model_number` | 名称 / 型号料号 |
| `category` | `{id, name, code, parent_id, full_path, is_active}` |
| `manufacturer` / `description` | 制造商 / 描述 |
| `package` / `mount_type` | 封装 / 安装方式（含 `mount_type_display`） |
| `value` / `tolerance` / `voltage_rating` / `power_rating` | 规格参数 |
| `extra_specs` | 扩展参数对象 |
| `stock_quantity` / `safety_stock` / `unit` | 库存冗余字段 / 安全库存 / 单位 |
| `is_low_stock` | 是否低库存 |
| `storage_location` / `batch_number` | 存放位置 / 批次号 |
| `reference_price` / `supplier` | 参考单价（字符串）/ 供应商 |
| `is_active` | 是否启用 |
| `created_by` / `created_at` / `updated_at` | 审计字段 |
| `datasheet_url` / `image_url` | 附件绝对地址（没有则为 `null`） |
| `stock_records` | 仅详情/扫码接口返回，最近 20 条流水 |

---

## 8. 申请单

三种申请共用同一套路由，通过 `kind` 区分：

| kind | 模型 | 说明 |
| --- | --- | --- |
| `inbound` | 入库申请 | 可关联库内元件，或填写自定义元件名称 |
| `outbound` | 使用申请 | 从库内元件出库 |
| `damage` | 报损申请 | 必须关联一条已通过的使用申请 |

状态：`pending` 待审批 / `approved` 已通过 / `rejected` 已驳回 /
`canceled` 已取消。

### 8.1 列表

`GET /api/v1/requisitions/{kind}/?status=pending&page=1`

普通用户只返回自己的申请；`is_staff` / 超级用户返回全部。响应额外带
`kind`、`title` 和 `statuses`（状态选项）：

```json
{
  "count": 1,
  "page": 1,
  "pages": 1,
  "page_size": 20,
  "results": [
    {
      "id": 21,
      "apply_no": "IN-20261203-0001",
      "display_no": "IN-20261203-0001",
      "kind": "inbound",
      "status": "pending",
      "status_display": "待审批",
      "applicant": "mobile-user",
      "component": {"id": 12, "uid": "...", "name": "贴片电阻", "model_number": "RC0603-10K"},
      "custom_name": "",
      "custom_model": "",
      "quantity": 5,
      "reason": "补货",
      "purpose": "",
      "related_outbound": null,
      "reviewer": null,
      "review_note": "",
      "created_at": "2026-12-03T10:00:00",
      "reviewed_at": null
    }
  ],
  "kind": "inbound",
  "title": "入库申请",
  "statuses": [{"value": "pending", "label": "待审批"}]
}
```

### 8.2 提交申请

`POST /api/v1/requisitions/{kind}/`

入库申请：

```json
{
  "component": 12,
  "quantity": 5,
  "reason": "补货"
}
```

库中没有的元件，可改用自定义名称：

```json
{
  "custom_name": "STM32F103C8T6",
  "custom_model": "LQFP48",
  "quantity": 10,
  "reason": "新项目"
}
```

使用申请：

```json
{
  "component": 12,
  "quantity": 5,
  "purpose": "研发打样"
}
```

报损申请（必须关联已通过的使用申请）：

```json
{
  "related_outbound": 21,
  "reason": "焊接损坏"
}
```

成功返回 `201` + 申请单对象，编号自动生成。

### 8.3 详情 / 取消

- `GET /api/v1/requisitions/{kind}/{id}/`：本人或审批人可看；
- `POST /api/v1/requisitions/{kind}/{id}/cancel/`：仅申请人、仅 `pending` 可取消。

### 8.4 审批

`POST /api/v1/requisitions/{kind}/{id}/review/`（`is_staff` 或超级用户）

```json
{
  "action": "approve",
  "review_note": "同意"
}
```

`action` 取 `approve` / `reject`。

- 审批通过会同步变更库存并写 `StockRecord`；
- 入库申请使用自定义名称时，会先自动建档（取第一个启用品类作为归类的兜底）；
- 出库/报损导致库存为负时返回 `400 insufficient_stock`，库存不变；
- 重复审批返回 `400 invalid_status`。

---

## 9. 标签与打印

### 9.1 打印机

`GET /api/v1/labels/printers/`

与网页标签页相同，返回：

```json
{
  "service_available": true,
  "printers": [
    {
      "key": "1|P2-Y6084214929",
      "name": "P2-Y6084214929",
      "type": 1,
      "type_label": "本地",
      "ip": "192.168.1.20"
    }
  ],
  "default_printer": "1|P2-Y6084214929",
  "default_printer_name": "P2-Y6084214929",
  "error": ""
}
```

`DTPWEB_DRY_RUN=True` 时返回「演示打印机」，便于无打印机联调。

### 9.2 标签模板

- `GET /api/v1/labels/templates/?active=1`：模板列表（`active=1` 只看启用）；
- `GET /api/v1/labels/templates/{id}/`：模板详情；
- `POST /api/v1/labels/templates/create/`（超级用户）；
- `PUT/PATCH/POST /api/v1/labels/templates/{id}/edit/`（超级用户，支持部分字段）；
- `POST /api/v1/labels/templates/{id}/toggle/`（超级用户）。

新增模板只传名称与尺寸即可，其余字段用默认值：

```json
{
  "name": "API 标签模板",
  "width_mm": "40.0",
  "height_mm": "30.0"
}
```

模板字段：

| 字段 | 说明 |
| --- | --- |
| `name` / `description` | 模板名称 / 说明 |
| `width_mm` / `height_mm` | 标签宽高（mm） |
| `font_name` / `font_scale` | 打印字体 / 字号缩放 |
| `margin_mm` / `line_spacing_mm` | 边距 / 行距 |
| `include_qr` / `qr_content` / `qr_size_mm` / `qr_position` | 二维码设置 |
| `gap_type` / `gap_mm` | 纸张类型 / 标签间隔 |
| `show_value` … `show_category` | 各字段是否打印 |
| `default_copies` / `is_default` / `is_active` | 默认份数 / 默认模板 / 启用 |

`is_default=true` 会自动取消其它模板的默认标记。

### 9.3 标签预览

`GET /api/v1/components/{id}/label-preview/?template={template_id}`

与真实打印共用 `build_label_layout()`，返回：

```json
{
  "component": {
    "id": 12, "uid": "e001a0e7-...", "name": "贴片电阻 10kΩ",
    "model_number": "RC0603-10K", "stock_quantity": 50
  },
  "template": {"id": 1, "name": "标准模板", "width_mm": "40.0"},
  "layout": {
    "width": 40.0,
    "height": 30.0,
    "margin": 1.8,
    "line_spacing": 0.5,
    "gap_mm": 0.0,
    "lines": [
      {"text": "贴片电阻 10kΩ", "x": 1.8, "y": 1.8, "width": 25.0,
       "height": 5.0, "font_height": 3.1}
    ],
    "qr": {"content": "e001a0e7-...", "x": 28.0, "y": 20.0, "size": 10.0}
  }
}
```

没有可用模板时 `template` / `layout` 为 `null`。

### 9.4 提交打印

`POST /api/v1/labels/print/`

```json
{
  "components": [12, 13],
  "template": 1,
  "copies": 2,
  "printer": "1|P2-Y6084214929"
}
```

- `components` 也可写成 `component_ids` 或单个 `component`；
- `printer` 留空使用默认打印机；
- 单次最多 500 张、每元件最多 100 份（与网页端一致）。

响应 `200`：

```json
{
  "ok": true,
  "message": "已提交 4 张标签到打印机「P2-Y6084214929」。",
  "printer_name": "P2-Y6084214929",
  "label_count": 4,
  "batch_id": "0b0d...",
  "records": [
    {
      "id": 88,
      "component_name": "贴片电阻 10kΩ",
      "component_model": "RC0603-10K",
      "component_uid": "e001a0e7-...",
      "template_name": "标准模板",
      "copies": 2,
      "printer_name": "P2-Y6084214929",
      "status": "success",
      "status_display": "打印成功",
      "message": "已提交 4 张标签到打印机「P2-Y6084214929」。",
      "created_at": "2026-12-03T10:30:00"
    }
  ]
}
```

打印失败时 `ok=false`，`message` 为原因；打印记录仍会以 `failed` 落库。
打印助手不可用时返回 `503 printer_unavailable`。

### 9.5 打印历史

`GET /api/v1/labels/history/?q=&status=&page=&page_size=`

- 普通用户只看自己的记录，`is_staff` / 超级用户看全部；
- `q` 匹配元件名称/型号、模板名、打印机名；
- `status` 取 `success` / `failed`。

响应同分页结构，额外带 `filters` 与 `statuses`。

### 9.6 Excel 导出

| 接口 | 内容 |
| --- | --- |
| `GET /api/v1/labels/export/components/` | 元件标签清单（支持 `ids`、时间筛选，不受分页限制） |
| `GET /api/v1/labels/history/export/` | 打印记录（当前筛选条件） |

- 支持 `?layout=dual` 导出双联表；
- `GET /api/v1/labels/export/components/?ids=1,2,3` 只导出指定元件；
- 支持与网页相同的筛选参数（`q`、`category`、`category_path`、
  `mount_type`、`low_stock`、`has_stock`、`updated_from`、`updated_to`、`status`）；
- `q` 空格分隔多个词时按逻辑与匹配；
- 元件导出列包含 `品类`（完整路径）、`末端品类名`、`描述`；
- `updated_from` / `updated_to` 按 `updated_at` 的日期过滤（`YYYY-MM-DD`）。
- 返回二进制 `xlsx`，`Content-Type` 为
  `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`；
- 移动端下载时同样要带 `Authorization` 头，并保存
  `Content-Disposition` 中的文件名。

---

## 10. BOM 与 AI

### 10.1 BOM 列表

`GET /api/v1/boms/?q=产品&page=1&page_size=20`

返回分页结构，`results` 中每项包含：

```json
{
  "id": 1,
  "name": "产品 A BOM",
  "description": "",
  "source_name": "product-a.xlsx",
  "source_format": "xlsx",
  "item_count": 12,
  "created_by": "admin",
  "created_at": "2026-12-04T10:00:00",
  "updated_at": "2026-12-04T10:00:00"
}
```

### 10.2 导入 BOM（xlsx / csv）

`POST /api/v1/boms/import/`（`multipart/form-data`）

| 字段 | 说明 |
| --- | --- |
| `file` | 必填，`.xlsx` / `.csv` |
| `name` | 可选，留空用文件名 |
| `description` | 可选 |

文件列：

```
元件名称 | 型号/料号 | 制造商 | 数量 | 位号 | 备注 | UID
```

必填 `型号/料号`、`数量`；匹配顺序：UID → 型号+制造商 → 型号唯一。
匹配不到的行也会保存；数量非法的行会跳过并出现在 `errors`。

响应 `201`：

```json
{
  "result": {
    "total": 2,
    "valid": 2,
    "matched": 1,
    "unmatched": 1,
    "errors": [
      {"row": 2, "message": "库中没有匹配的元件", "model": "UNKNOWN-1"}
    ],
    "errors_truncated": false
  },
  "bom": {
    "id": 1,
    "name": "产品 A BOM",
    "summary": {
      "item_count": 2,
      "matched_items": 1,
      "unmatched_items": 1,
      "component_count": 1,
      "shortage_components": 1,
      "total_shortage": 10,
      "suggested_purchase_total": 30
    },
    "items": [],
    "unmatched": []
  }
}
```

模板下载：`GET /api/v1/boms/import/template/`（xlsx）。

### 10.3 导入 XML BOM（自定义映射）

立创等导出的 XML 结构不固定，API 分两步：先解析结构，再按用户映射导入。

#### 1. 解析 XML，获取建议映射

`POST /api/v1/boms/import/xml/preview/`（multipart，字段 `file`）

响应：

```json
{
  "source_name": "立创BOM.xml",
  "row_candidates": [
    {
      "tag": "元件",
      "path": "元件",
      "count": 12,
      "fields": ["元件名称", "型号", "制造商", "数量", "位号", "@id"]
    }
  ],
  "field_paths": ["元件名称", "型号", "制造商", "数量", "位号", "@id"],
  "suggested_row_tag": "元件",
  "suggested_mapping": {
    "name": "元件名称",
    "model_number": "型号",
    "manufacturer": "制造商",
    "quantity": "数量",
    "reference": "位号",
    "remark": "",
    "uid": ""
  },
  "mapping_fields": [
    {"key": "name", "label": "元件名称"},
    {"key": "model_number", "label": "型号/料号"}
  ]
}
```

- `row_candidates`：可选的「行节点」；
- `field_paths`：该节点下可用路径；
- 路径支持子节点（`型号`）、嵌套（`spec/model`）、属性（`@name`）；
- 用户可完全改掉 `suggested_mapping`，例如把元件名称映射到
  `立创BOM中的元件名称`。

#### 2. 按映射导入

`POST /api/v1/boms/import/xml/`（`multipart/form-data`）

| 字段 | 说明 |
| --- | --- |
| `file` | 必填，`.xml` |
| `row_tag` | 必填，行节点名，如 `元件` |
| `mapping` | 必填，JSON 字符串，如 `{"model_number": "型号", "quantity": "数量"}` |
| `name` / `description` | 可选 |

`mapping` 的键固定为：

`name`、`model_number`、`manufacturer`、`quantity`、`reference`、
`remark`、`uid`。

`model_number` 与 `quantity` 必须配置；未匹配到库内元件的行仍会保存。
响应与 10.2 相同，`bom.source_format` 为 `xml`，`bom.mapping` 记录本次映射。

### 10.4 BOM 缺口分析

`GET /api/v1/boms/{id}/`

`items` 每个元件一行：

```json
{
  "component_id": 12,
  "uid": "e001a0e7-...",
  "name": "贴片电阻 10kΩ",
  "model_number": "RC0603-10K",
  "manufacturer": "Yageo",
  "required_quantity": 60,
  "stock_quantity": 50,
  "safety_stock": 20,
  "unit": "个",
  "shortage": 10,
  "suggested_purchase": 30,
  "status": "shortage",
  "references": "R1、R2",
  "storage_location": "A柜",
  "supplier": "立创商城"
}
```

`status`：`shortage` / `below_safety` / `ok`。
`unmatched` 是未匹配的原始 BOM 行。

### 10.5 AI 库存对话与个人配置

每个用户独立配置自己的 AI 接口，互不影响。

#### 1. 查看配置

`GET /api/v1/ai/config/`

```json
{
  "configured": true,
  "api_base_url": "https://api.deepseek.com/v1",
  "model": "deepseek-chat",
  "has_key": true,
  "is_active": true,
  "temperature": 0.3,
  "max_tokens": 800,
  "timeout": 30
}
```

`api_key` 永远不会返回，只返回 `has_key`。

#### 2. 修改配置

`POST /api/v1/ai/config/`（也支持 `PUT` / `PATCH`）

```json
{
  "api_base_url": "https://api.deepseek.com/v1",
  "api_key": "sk-当前账户自己的密钥",
  "model": "deepseek-chat",
  "temperature": 0.3,
  "max_tokens": 800,
  "timeout": 30,
  "is_active": true
}
```

- `api_key` 留空表示保持原密钥；`clear_key: true` 表示清除；
- 启用时接口地址和模型必填；
- 只影响当前登录用户。

#### 3. 发起对话

`POST /api/v1/ai/chat/`

```json
{
  "message": "分析当前低库存元件，给出补货建议",
  "history": [
    {"role": "user", "content": "上次的问题"},
    {"role": "assistant", "content": "上次的回答"}
  ]
}
```

- 使用当前用户自己的 `AIUserConfig`；未配置返回 `503 ai_not_configured`；
- 服务端附加当前库存与最近 BOM 缺口；
- 返回：

```json
{
  "answer": "建议优先补充 ...",
  "model": "deepseek-chat",
  "usage": {"prompt_tokens": 1000, "completion_tokens": 300}
}
```

> 对话内容与库存摘要会发送到该用户配置的 AI 服务，请确认数据合规。

## 11. 错误码

| HTTP | `code` | 场景 |
| --- | --- | --- |
| 400 | `missing_credentials` | 登录未填用户名/密码 |
| 400 | `invalid_json` | 请求体不是合法 JSON 对象 |
| 400 | `validation_error` | 表单参数不合法，见 `errors` |
| 400 | `invalid_uid` | 扫码路径里的 UID 不是合法 UUID |
| 400 | `insufficient_stock` | 出库/盘点/审批导致库存为负 |
| 400 | `invalid_status` | 申请已处理，不能取消/重复审批 |
| 400 | `invalid_action` | 审批动作不是 approve/reject |
| 400 | `no_category` | 入库申请自动建档时系统没有可用品类 |
| 400 | `invalid_parent` | 品类上级不存在或会形成循环 |
| 400 | `duplicate_category` | 品类名称冲突 |
| 400 | `missing_file` | 批量导入未上传文件 |
| 400 | `invalid_file` | 导入文件格式/表头/行数不合法 |
| 400 | `xml_mapping_required` | XML 使用了表格导入接口，需改用 XML 映射接口 |
| 400 | `missing_row_tag` | XML 导入未提供行节点 |
| 400 | `invalid_mapping` | XML mapping 不是合法 JSON 对象 |
| 400 | `no_ids` | 批量删除未提供 ID |
| 400 | `no_names` | 批量新增子品类未提供名称 |
| 400 | `too_many` | 批量新增品类超过 200 个 |
| 400 | `no_components` | 打印未选择元件 |
| 400 | `no_printer` | 未检测到可用打印机 |
| 400 | `too_many_labels` | 单次打印超过 500 张 |
| 400 | `no_message` | AI 对话未提供 message |
| 401 | `invalid_credentials` | 用户名或密码错误（账号停用也走这里） |
| 401 | `unauthorized` | 缺少 token、token 无效/过期、用户被停用 |
| 403 | `forbidden` | 无权执行（非超级用户/非审批人/非本人） |
| 409 | `category_not_empty` | 品类下还有子品类或元件，无法删除 |
| 409 | `protected` | 元件已被申请单引用，无法删除 |
| 404 | `not_found` | 品类/元件/申请/模板/BOM 不存在 |
| 405 | `method_not_allowed` | 请求方法不支持，响应带 `Allow` 头 |
| 502 | `ai_error` | AI 接口调用失败 |
| 503 | `ai_not_configured` | 未配置 AI API |
| 503 | `printer_unavailable` | 打印助手不可用 |

---

## 12. 移动端接入建议

### 12.1 安全

- **必须使用 HTTPS**：token 等同于密码，禁止在公网用 HTTP 明文传输；
- token 存放在系统安全存储（Android Keystore / iOS Keychain），不要写日志；
- 收到 `401` 时清除本地 token 并跳转登录页；
- 不要把管理员账号硬编码进 App；建议为移动端单独建普通账号，
  需要维护元件/模板时再使用超级用户登录；
- 生产环境关闭 `DEBUG`，配置 `ALLOWED_HOSTS` 与防火墙；
- 需要限制高频登录/暴力破解时，在反向代理或网关层加限流；
- 出入库与打印接口目前允许所有登录用户调用，如只给仓管使用，
  可在对应视图中增加 `is_staff` 判断。

### 12.2 网络与离线

- 列表接口分页，移动端滚动加载传 `page`；
- 扫码后优先调用 `/components/uid/{uid}/`，一次拿到详情与流水；
- 可在本地缓存品类列表与最近查询结果，弱网时先展示缓存；
- 写操作（出入库、申请、打印）不要离线重试，避免重复登记；
  失败后先刷新详情确认。

### 12.3 混合应用 / WebView（CORS）

原生 App 不受浏览器同源策略影响，无需额外配置。若用 WebView、H5 或
小程序直连本 API，需要处理 CORS：

```powershell
..\django\Scripts\python.exe -m pip install django-cors-headers
```

然后在 `settings.py` 的 `INSTALLED_APPS`、`MIDDLEWARE` 中加入并按需配置
`CORS_ALLOWED_ORIGINS`（不要长期使用 `CORS_ALLOW_ALL_ORIGINS=True`）。

### 12.4 并发与数据库

当前数据库是 SQLite，适合单机/小团队。移动端多用户高频写入时建议迁移到
PostgreSQL/MySQL（改 `DATABASES` 并重新迁移），同时为 API 增加限流与审计。

### 12.5 版本化

接口统一挂在 `/api/v1/`。未来不兼容改动请新增 `/api/v2/`，不要直接改
`v1` 的字段含义，以免旧版 App 崩溃。

---

## 13. 扩展新接口

以「库存预警列表」为例：

1. `api/serializers.py` 增加输出函数（或复用 `component_payload`）；
2. `api/component_views.py` 增加视图：

```python
@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def low_stock_list(request):
    qs = Component.objects.filter(
        is_active=True, stock_quantity__lte=F("safety_stock"),
    )
    paginator = Paginator(qs, requested_page_size(request))
    page_obj = paginator.get_page(request.GET.get("page"))
    return json_response(paginated(
        paginator, page_obj,
        [component_payload(item, request=request) for item in page_obj],
    ))
```

3. `api/urls.py` 增加路由；
4. `api/tests.py` 增加测试；
5. 更新本文档，必要时升 `v2`。

新增写接口的注意事项：

- 复用现有表单/服务（`ComponentForm`、`StockAdjustForm`、
  `register_stock_movement`、`review_apply`），不要绕过库存规则；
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

# 创建元件
$component = @{
    name = "贴片电阻 4.7kΩ"; model_number = "RC0603-4K7"; category = 2
    mount_type = "SMD"; safety_stock = 20; unit = "个"
    reference_price = "0.0100"; initial_stock = 100
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://192.168.1.10:8000/api/v1/components/create/" `
    -Headers @{ Authorization = "Bearer $token" } `
    -ContentType "application/json" -Body $component
```

接口索引（无需认证）：`GET /api/v1/`，返回所有入口路径，方便快速联调。
