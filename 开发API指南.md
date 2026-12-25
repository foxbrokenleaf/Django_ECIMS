# ECIMS 开发 API 指南（v1）

> 适用项目：ECIMS 电子元件库存管理系统
> 接口前缀：`/api/v1/`
> 认证方式：`Authorization: Bearer <token>`
> 最后更新：2026-12-25
>
> 本文档面向移动端（Android / iOS / 小程序 / 桌面客户端）开发者。
> API 与网页端共用同一套数据模型、表单校验、库存规则和权限判断，
> 覆盖品类与元件维护、库存变动、申请审批、标签清单导出、BOM 分析和 AI 助手。

---

## 目录

1. [快速开始](#1-快速开始)
2. [认证](#2-认证)
3. [通用约定](#3-通用约定)
4. [接口总览](#4-接口总览)
5. [用户与概览](#5-用户与概览)
6. [品类](#6-品类)
7. [元件与库存](#7-元件与库存)
8. [申请单](#8-申请单)
9. [标签导出](#9-标签导出)
10. [BOM](#10-bom)
11. [AI 库存助手](#11-ai-库存助手)
12. [错误码](#12-错误码)
13. [移动端接入建议](#13-移动端接入建议)
14. [扩展新接口](#14-扩展新接口)
15. [调试命令](#15-调试命令)

---

## 1. 快速开始

### 1.1 启动服务

假设服务运行在 `http://192.168.1.10:8000`。开发调试可以使用：

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py runserver 0.0.0.0:8000
```

长期运行或局域网部署建议使用 Waitress；提供证书时 `serve.py` 会自动切换到
Hypercorn 并启用 HTTPS：

```powershell
# HTTP
..\django\Scripts\python.exe serve.py --host 0.0.0.0 --port 8000

# HTTPS（证书生成方式见项目 README.md）
..\django\Scripts\python.exe serve.py --host 0.0.0.0 --port 8000 `
    --certfile certs\ecims.crt --keyfile certs\ecims.key
```

项目已配置 `django-allow-cidr`，`ALLOWED_CIDR_NETS` 默认放行
`192.168.0.0/16`。手机与服务器不在同一网段时，需要调整
`ECIMS/ECIMS/settings.py` 中的 `ALLOWED_CIDR_NETS` 或 `ALLOWED_HOSTS`，
并确保防火墙放行对应端口。

> 生产环境应使用 HTTPS（可通过 `serve.py --certfile/--keyfile` 或反向代理），
> 不要使用 `runserver` 作为正式服务。

### 1.2 第一个请求

```bash
# 1. 登录，换取 token
curl -X POST http://192.168.1.10:8000/api/v1/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "你的密码"}'

# 2. 携带 token 查询元件
curl "http://192.168.1.10:8000/api/v1/components/?q=RC0603" \
  -H "Authorization: Bearer <上一步返回的 token>"
```

接口索引无需认证，可用于快速确认服务地址和可用入口：

```http
GET /api/v1/
```

返回 `version`、`authentication` 与 `endpoints` 三部分，例如：

```json
{
  "version": "v1",
  "authentication": {
    "login": "/api/v1/auth/login/",
    "logout": "/api/v1/auth/logout/",
    "me": "/api/v1/auth/me/",
    "header": "Authorization: Bearer <token>"
  },
  "endpoints": {
    "components": "/api/v1/components/",
    "component_create": "/api/v1/components/create/"
  }
}
```

### 1.3 首次部署初始化

数据库中没有用户时，网页端任意页面都会自动跳转到 `/accounts/setup/` 创建第一个
管理员账户；在该账户创建完成前，所有 `/api/v1/` 请求返回 `503`：

```json
{
  "detail": "系统尚未初始化，请先在网页端创建管理员账户。",
  "code": "setup_required"
}
```

完成管理员创建并自动登录后，即可正常使用网页端和 API。当前仓库中的
`ECIMS/db.sqlite3` 已是仅有表结构、没有业务数据的空库。

---

## 2. 认证

### 2.1 获取 token

`POST /api/v1/auth/login/`（公开）

支持 `application/json`，也兼容普通表单。请求体：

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
  "expires_at": "2027-01-24T22:00:00",
  "user": {
    "id": 1,
    "username": "admin",
    "email": "admin@example.com",
    "role": "ops",
    "role_display": "运维管理员",
    "is_staff": true,
    "is_superuser": true,
    "is_active": true,
    "date_joined": "2026-01-01T09:00:00",
    "last_login": "2026-12-25T10:00:00"
  }
}
```

说明：

- 明文 `token` 只在登录响应中返回一次，数据库只保存其 SHA-256 摘要；
- `expires_at` 默认 30 天，由 `settings.API_TOKEN_TTL_DAYS` 控制；
  设为 `0` 或 `None` 时不过期，此时响应中的 `expires_at` 为 `null`；
- 一个账号可以同时登录多台设备，每个 token 独立管理；
- 服务器使用 `USE_TZ=False`，响应中的时间均为服务器本地时间（Asia/Shanghai），
  不带时区后缀。

常见错误：

| HTTP | `code` | 场景 |
| --- | --- | --- |
| 400 | `missing_credentials` | 未填写用户名或密码 |
| 400 | `invalid_json` | 请求体不是合法的 JSON 对象 |
| 401 | `invalid_credentials` | 用户名或密码错误，或账号已停用 |

### 2.2 携带 token

除接口索引和登录外，所有接口都需要请求头：

```http
Authorization: Bearer <token>
```

也兼容 `Authorization: Token <token>`；`Bearer` 大小写不敏感。
缺少 token、token 无效、token 过期或用户被停用，统一返回：

```json
{
  "detail": "未登录或令牌无效，请重新登录。",
  "code": "unauthorized"
}
```

HTTP 状态为 `401`，响应头带 `WWW-Authenticate: Bearer`。

### 2.3 吊销 token

- `POST /api/v1/auth/logout/`：吊销**当前请求使用**的 token；
- 退出其他设备的登录需要分别调用，或在 Django 后台删除对应令牌；
- 每次带 token 请求都会更新令牌的 `last_used_at`；
- 后台 `/admin/` 的「API 访问令牌」可以查看和删除令牌，删除即吊销。

```json
{
  "detail": "已退出登录。"
}
```

---

## 3. 通用约定

### 3.1 请求格式

- `GET` 使用查询参数；
- `POST` / `PUT` / `PATCH` 推荐 `application/json`，也兼容普通表单
  （`application/x-www-form-urlencoded`）；
- JSON 请求体必须是一个对象，传入数组、字符串等会返回 `400 invalid_json`；
- 文件上传使用 `multipart/form-data`，文件字段为 `file`、`datasheet`、`image`
  等，具体见各接口说明；
- 空请求体会被当作 `{}` 处理；
- 成功响应一般为 `200` 或 `201`，接口明确说明的除外；
- 响应头 Content-Type 为 `application/json`，内容使用 UTF-8 编码，中文不会被
  转义成 `\uXXXX`；
- 所有接口都关闭了 CSRF 校验，认证只依赖 `Authorization` 头。

### 3.2 分页

以下列表接口支持分页：用户、元件、元件库存流水、申请单、BOM。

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
| `page` | `1` | 页码；非法值按第 1 页处理，超出范围返回最后一页 |
| `page_size` | `20` | 每页条数，范围 `1`～`100`，超出范围会被截断 |

品类列表属于小数据量接口，返回 `{"count": ..., "results": [...]}`，不进行分页。

### 3.3 错误格式

普通错误：

```json
{
  "detail": "库存不足：当前 5 个，本次变动 -10。",
  "code": "insufficient_stock"
}
```

参数校验错误额外带 `errors`，键为表单字段名，`__all__` 表示跨字段错误：

```json
{
  "detail": "参数校验失败。",
  "code": "validation_error",
  "errors": {
    "quantity": [
      {
        "message": "数量不能为 0",
        "code": "invalid"
      }
    ],
    "__all__": [
      {
        "message": "两次输入的密码不一致。",
        "code": "password_mismatch"
      }
    ]
  }
}
```

其他约定：

- 权限不足统一返回 `403` + `code: "forbidden"`；
- 资源不存在统一返回 `404` + `code: "not_found"`；
- 请求方法不支持返回 `405` + `code: "method_not_allowed"`，并带 `Allow` 头；
- `401` 响应带 `WWW-Authenticate: Bearer`；
- 所有错误响应都是 JSON，不会返回 HTML 错误页。

### 3.4 数据格式

- **时间**：`YYYY-MM-DDTHH:MM:SS`，服务器本地时间（Asia/Shanghai）；
- **Decimal**：以字符串返回，如 `reference_price` 为 `"0.0100"`、
  `width_mm` 为 `"40.0"`、`unit_price` 为 `"0.0100"`；
- **UUID**：标准 36 位字符串，如 `e001a0e7-07c8-400d-863b-22ab15f605ac`；
- **布尔值**：JSON `true` / `false`；
- **可空字段**：如 `reviewer`、`reviewed_at`、`operator`、`datasheet_url`、
  `image_url` 可能为 `null`。

### 3.5 权限

账户类型保存在 `accounts.UserProfile.role`，接口返回 `role` 与 `role_display`：

- **普通用户** `normal`：查询库存，提交并查看自己的申请；
- **仓库管理员** `warehouse`：维护业务数据、审批申请、导出标签；
- **运维管理员** `ops`：用户管理、系统更新、Django 后台；业务数据只读。

| 能力 | 普通用户 | 仓库管理员 | 运维管理员 |
| --- | --- | --- | --- |
| 查询品类、元件、库存流水、BOM | ✅ | ✅ | ✅ |
| 编辑/删除品类、编辑/删除元件、批量删除元件 | ❌ | ✅ | ❌ |
| 登记出入库、盘点、退料 | ❌ | ✅ | ❌ |
| 提交/取消自己的申请 | ✅ | ✅ | ❌（只读） |
| 查看申请列表 | 仅本人 | 全部 | 全部（只读） |
| 审批申请 | ❌ | ✅ | ❌ |
| 新增/批量导入/批量新增品类 | ❌ | ✅ | ❌ |
| 新增/批量导入元件、导入单价 | ❌ | ✅ | ❌ |
| 导出元件标签清单 | ❌ | ✅ | ✅（只读） |
| 导入 BOM、查看 BOM | 仅查看 | ✅ | 仅查看 |
| 删除 BOM | ❌ | ✅ | ❌ |
| AI 配置与对话 | 仅自己 | 仅自己 | 仅自己 |
| 用户列表、创建账号、创建运维管理员 | ❌ | ❌ | ✅ |

> 业务写权限由服务端 `accounts.roles` 判断：仓库管理员才能修改业务数据，
> 运维管理员在业务接口只读。不要只在客户端隐藏按钮。旧数据迁移规则：
> 原超级用户 → 运维管理员，原 `is_staff` 用户 → 仓库管理员，其余 → 普通用户。

### 3.6 库存规则

- 元件的 `stock_quantity` 是冗余字段，真实库存以 `StockRecord` 流水为准；
- 所有库存变化都必须写入流水，并由服务端事务保证原子性；
- 入库申请审批通过记 `IN`，使用申请审批通过记 `OUT`（负数），
  报损申请审批通过记 `ADJUST`（负数）；
- 流水记录 `operator` 为执行该次库存操作的用户，`quantity_after` 为变动后库存；
- 登记库存变动、审批申请与后续 API 共用 `register_stock_movement()`，
  不要在客户端自行计算或直接修改库存。

---

## 4. 接口总览

### 认证与用户

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/` | 接口索引 | 公开 |
| POST | `/api/v1/auth/login/` | 登录换取 token | 公开 |
| POST | `/api/v1/auth/logout/` | 吊销当前 token | 登录 |
| GET | `/api/v1/auth/me/` | 当前用户信息 | 登录 |
| GET | `/api/v1/dashboard/` | 个人中心概览 | 登录 |
| GET | `/api/v1/users/` | 用户列表（分页） | 运维管理员 |
| POST | `/api/v1/users/` | 创建账号（可用 `account_type` 指定类型） | 运维管理员 |
| POST | `/api/v1/users/superuser/` | 创建运维管理员 | 运维管理员 |

### 品类

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/categories/` | 启用品类列表，可按名称搜索 | 登录 |
| POST | `/api/v1/categories/create/` | 新增品类 | 仓库管理员 |
| POST | `/api/v1/categories/bulk-create/` | 批量新增子品类 | 仓库管理员 |
| GET | `/api/v1/categories/{id}/` | 品类详情（子品类 + 元件） | 登录 |
| POST/PUT/PATCH | `/api/v1/categories/{id}/edit/` | 编辑品类 | 仓库管理员 |
| POST/DELETE | `/api/v1/categories/{id}/delete/` | 删除品类（需先清空） | 仓库管理员 |

### 元件与库存

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/components/` | 元件列表/搜索 | 登录 |
| POST | `/api/v1/components/create/` | 新增元件（可带初始入库） | 仓库管理员 |
| POST | `/api/v1/components/import/` | 批量导入元件（xlsx/csv） | 仓库管理员 |
| GET | `/api/v1/components/import/template/` | 下载元件导入模板 xlsx | 仓库管理员 |
| POST/DELETE | `/api/v1/components/bulk-delete/` | 批量删除元件 | 仓库管理员 |
| GET | `/api/v1/components/{id}/` | 元件详情 + 最近 20 条流水 | 登录 |
| POST/PUT/PATCH | `/api/v1/components/{id}/edit/` | 编辑元件 | 仓库管理员 |
| POST/DELETE | `/api/v1/components/{id}/delete/` | 删除元件 | 仓库管理员 |
| GET | `/api/v1/components/uid/{uid}/` | 按 UUID 查询（扫码） | 登录 |
| GET | `/api/v1/components/{id}/stock-records/` | 该元件的库存流水分页 | 登录 |
| POST | `/api/v1/components/{id}/stock/` | 登记出入库/盘点 | 仓库管理员 |

### 申请单

`kind` 取 `inbound`（入库申请）/ `outbound`（使用申请）/ `damage`（报损申请）。

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/requisitions/{kind}/` | 申请列表（分页） | 登录（运维管理员只读） |
| POST | `/api/v1/requisitions/{kind}/` | 提交申请 | 普通用户 / 仓库管理员 |
| GET | `/api/v1/requisitions/{kind}/{id}/` | 申请详情 | 本人、仓库管理员或运维管理员 |
| POST | `/api/v1/requisitions/{kind}/{id}/cancel/` | 取消待审批申请 | 申请人本人（运维管理员只读） |
| POST | `/api/v1/requisitions/{kind}/{id}/review/` | 审批通过/驳回 | 仓库管理员 |

### 标签导出

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/labels/export/components/` | 导出元件标签清单 xlsx | 仓库管理员 / 运维管理员 |

### BOM 与 AI

| 方法 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/v1/boms/` | BOM 列表（分页） | 登录 |
| POST | `/api/v1/boms/import/` | 导入 BOM（xlsx/csv） | 仓库管理员 |
| POST | `/api/v1/boms/import/xml/preview/` | 解析 XML 并返回建议映射 | 仓库管理员 |
| POST | `/api/v1/boms/import/xml/` | 按自定义映射导入 XML BOM | 仓库管理员 |
| GET | `/api/v1/boms/import/template/` | 下载 BOM 导入模板 xlsx | 仓库管理员 |
| GET | `/api/v1/boms/{id}/` | BOM 详情与缺口分析 | 登录 |
| POST/DELETE | `/api/v1/boms/{id}/delete/` | 删除 BOM | 仓库管理员 |
| POST | `/api/v1/ai/chat/` | AI 库存分析对话 | 登录 |
| GET/POST/PUT/PATCH | `/api/v1/ai/config/` | 查看/修改自己的 AI 配置 | 登录 |

---

## 5. 用户与概览

### 5.1 用户对象

所有返回用户信息的接口使用同一结构：

```json
{
  "id": 1,
  "username": "admin",
  "email": "admin@example.com",
  "role": "ops",
  "role_display": "运维管理员",
  "is_staff": true,
  "is_superuser": true,
  "is_active": true,
  "date_joined": "2026-01-01T09:00:00",
  "last_login": "2026-12-25T10:00:00"
}
```

### 5.2 当前用户与概览

`GET /api/v1/auth/me/`（登录）

返回当前 token 所属用户对象，即 5.1 的结构。

`GET /api/v1/dashboard/`（登录）

```json
{
  "user_count": 8,
  "managed_users": [
    {
      "id": 1,
      "username": "admin",
      "email": "admin@example.com",
      "role": "ops",
      "role_display": "运维管理员",
      "is_staff": true,
      "is_superuser": true,
      "is_active": true,
      "date_joined": "2026-01-01T09:00:00",
      "last_login": "2026-12-25T10:00:00"
    }
  ]
}
```

- `user_count`：系统用户总数；
- `managed_users`：仅运维管理员返回最近注册的 10 个用户；普通用户和仓库管理员
  返回空数组 `[]`。

### 5.3 用户列表

`GET /api/v1/users/?page=1&page_size=20`（运维管理员）

```json
{
  "count": 8,
  "page": 1,
  "pages": 1,
  "page_size": 20,
  "results": [
    {
      "id": 1,
      "username": "admin",
      "email": "admin@example.com",
      "role": "ops",
      "role_display": "运维管理员",
      "is_staff": true,
      "is_superuser": true,
      "is_active": true,
      "date_joined": "2026-01-01T09:00:00",
      "last_login": "2026-12-25T10:00:00"
    }
  ]
}
```

按注册时间倒序排列。非运维管理员返回 `403 forbidden`。

### 5.4 创建账号

`POST /api/v1/users/`（运维管理员，可按 `account_type` 创建任意账户类型）

`POST /api/v1/users/superuser/`（运维管理员，固定创建运维管理员）

请求体：

```json
{
  "username": "mobile-user",
  "email": "mobile-user@example.com",
  "account_type": "warehouse",
  "password1": "Str0ngPass!3081",
  "password2": "Str0ngPass!3081"
}
```

字段说明：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `username` | 是 | 最长 150 字符，不能与已有用户名重复（不区分大小写） |
| `email` | 否 | 合法邮箱格式 |
| `account_type` | 否 | `normal` / `warehouse` / `ops`，默认 `normal`；也兼容 `role` 字段 |
| `password` / `password1` | 是 | 密码，使用 Django 密码强度校验器 |
| `password2` / `password_confirm` | 否 | 确认密码；不传时默认等于密码 |

- `password` 是 `password1` 的别名，`password_confirm` 是 `password2` 的别名；
- 成功返回 `201` + 用户对象（含 `role`、`role_display`）；
- 密码不一致、用户名重复、密码强度不足等返回 `400 validation_error`，
  `errors` 中对应 `username`、`password1`、`password2` 等字段；
- 非运维管理员返回 `403 forbidden`。

---

## 6. 品类

### 6.1 品类对象

```json
{
  "id": 1,
  "name": "电阻",
  "code": "CAT-3D1D2A268C764F00B6C859DA46700008",
  "parent_id": null,
  "full_path": "电阻",
  "is_active": true
}
```

说明：

- `code` 由系统自动生成，形如 `CAT-<32 位十六进制>`，唯一且创建后不可修改；
- `parent_id` 为 `null` 表示顶级品类；
- `full_path` 是按 `/` 拼接的完整路径，如 `电阻/贴片电阻/0603`；
- `description` 可以在新增/编辑时写入，但当前返回对象不包含 `description`；
- 品类列表只返回启用中的品类（`is_active=True`）。

### 6.2 品类列表

`GET /api/v1/categories/?q=电阻`（登录）

- `q` 按品类名称模糊匹配（不区分大小写）；
- 返回启用中的全部匹配品类，不分页；
- 默认按名称排序。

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

### 6.3 品类详情

`GET /api/v1/categories/{id}/`（登录）

在品类对象基础上增加：

```json
{
  "id": 1,
  "name": "电阻",
  "code": "CAT-...",
  "parent_id": null,
  "full_path": "电阻",
  "is_active": true,
  "children": [
    {
      "id": 2,
      "name": "贴片电阻",
      "code": "CAT-...",
      "parent_id": 1,
      "full_path": "电阻/贴片电阻",
      "is_active": true
    }
  ],
  "components": [
    {
      "id": 12,
      "uid": "e001a0e7-07c8-400d-863b-22ab15f605ac",
      "name": "贴片电阻 10kΩ",
      "model_number": "RC0603-10K"
    }
  ]
}
```

- `children` 只包含启用中的直接子品类；
- `components` 只包含直接挂在该品类下的启用元件，最多返回 20 个，
  每个元素是完整的元件对象（见 7.1），不是仅含示例中的三个字段；
- 不存在返回 `404 not_found`。

### 6.4 新增品类

`POST /api/v1/categories/create/`（仓库管理员）

```json
{
  "name": "贴片电阻",
  "parent": 1,
  "description": "0603/0805 常用电阻"
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 品类名称，同一上级下不能重名 |
| `parent` | 否 | 上级品类 ID；`null` / `""` / `0` 表示顶级品类 |
| `description` | 否 | 描述 |

成功返回 `201` + 品类对象。`code` 不能手工指定，传入会被忽略。

错误：

- `400 validation_error`：名称为空；
- `400 invalid_parent`：上级品类不存在；
- `400 duplicate_category`：同一上级下名称已存在（不同上级可同名）；
- `403 forbidden`：非仓库管理员（运维管理员业务页面只读）。

### 6.5 批量新增子品类

`POST /api/v1/categories/bulk-create/`（仓库管理员）

```json
{
  "parent": 1,
  "names": ["0603", "0805", "1206"]
}
```

- `parent` 规则同新增品类，不传或空表示创建顶级品类；
- `names` 可以是字符串数组，也可以用 `name_list` 作为别名；
  传入字符串时按换行拆分；
- 空名称和重复名称会被忽略；
- 已存在的同名子品类会进入 `skipped`，不影响其他名称创建；
- 单次最多 200 个名称，超过返回 `400 too_many`；
- `names` 为空返回 `400 no_names`。

响应 `200`：

```json
{
  "total": 3,
  "created": [
    {"id": 5, "name": "0603", "code": "CAT-...", "parent_id": 1, "full_path": "电阻/0603", "is_active": true},
    {"id": 6, "name": "1206", "code": "CAT-...", "parent_id": 1, "full_path": "电阻/1206", "is_active": true}
  ],
  "skipped": ["0805"],
  "errors": []
}
```

`errors` 形如 `[{"name": "...", "message": "..."}]`。

### 6.6 编辑品类

`POST/PUT/PATCH /api/v1/categories/{id}/edit/`（仓库管理员）

支持部分字段，未提交的字段保持原值：

```json
{
  "name": "贴片电阻（新）",
  "parent": 1,
  "description": "更新后的描述"
}
```

- 可修改字段：`name`、`parent`、`description`；
- `code` 由系统生成，传入会被忽略；
- `parent` 不能是自身或自身的子孙，否则返回 `400 invalid_parent`；
- 同一上级下重名返回 `400 duplicate_category`；
- 成功返回 `200` + 品类对象。

> 仅仓库管理员可调用；普通用户和运维管理员返回 `403 forbidden`。

### 6.7 删除品类

`POST/DELETE /api/v1/categories/{id}/delete/`（仓库管理员）

- **硬删除**，不会保留软删除记录；
- 品类下还有子品类或元件时返回 `409 category_not_empty`，需要先删除/移动；
- 成功返回：

```json
{
  "detail": "品类已删除。",
  "id": 2
}
```

> 该接口仅仓库管理员可调用；运维管理员为只读角色，不能删除品类。

---

## 7. 元件与库存

### 7.1 元件对象

列表、详情、创建、编辑接口返回的核心字段如下：

```json
{
  "id": 12,
  "uid": "e001a0e7-07c8-400d-863b-22ab15f605ac",
  "name": "贴片电阻 10kΩ",
  "model_number": "RC0603-10K",
  "category": {
    "id": 2,
    "name": "贴片电阻",
    "code": "CAT-...",
    "parent_id": 1,
    "full_path": "电阻/贴片电阻",
    "is_active": true
  },
  "manufacturer": "Yageo",
  "description": "常用分压电阻",
  "package": "0603",
  "mount_type": "SMD",
  "mount_type_display": "贴片",
  "value": "10kΩ",
  "tolerance": "1%",
  "voltage_rating": "50V",
  "power_rating": "0.1W",
  "extra_specs": {"温度系数": "±100ppm"},
  "stock_quantity": 45,
  "safety_stock": 20,
  "unit": "个",
  "is_low_stock": false,
  "storage_location": "A柜-3层-05格",
  "batch_number": "B2026",
  "reference_price": "0.0100",
  "supplier": "立创商城",
  "is_active": true,
  "created_by": "admin",
  "created_at": "2026-12-25T09:00:00",
  "updated_at": "2026-12-25T10:00:00",
  "datasheet_url": "http://192.168.1.10:8000/media/datasheets/2026/12/a.pdf",
  "image_url": null,
  "stock_records": [
    {
      "id": 89,
      "record_type": "OUT",
      "record_type_display": "出库",
      "quantity": -5,
      "quantity_after": 45,
      "unit_price": "0.0100",
      "batch_number": "B2026",
      "storage_location": "A柜-3层-05格",
      "remark": "产线领用",
      "operator": "mobile-user",
      "created_at": "2026-12-25T10:30:00"
    }
  ]
}
```

| 字段 | 说明 |
| --- | --- |
| `id` / `uid` | 主键 / 唯一标识（标签二维码、扫码查询使用） |
| `name` / `model_number` | 名称 / 型号料号 |
| `category` | 品类对象（字段见 6.1） |
| `manufacturer` / `description` | 制造商 / 描述 |
| `package` / `mount_type` | 封装 / 安装方式（`SMD`、`THT`、`OTHER`） |
| `mount_type_display` | 安装方式中文名 |
| `value` / `tolerance` / `voltage_rating` / `power_rating` | 规格参数 |
| `extra_specs` | 扩展参数对象 |
| `stock_quantity` / `safety_stock` / `unit` | 当前库存 / 安全库存 / 单位 |
| `is_low_stock` | `stock_quantity <= safety_stock` |
| `storage_location` / `batch_number` | 存放位置 / 批次号 |
| `reference_price` / `supplier` | 参考单价（字符串）/ 供应商 |
| `is_active` | 是否启用 |
| `created_by` / `created_at` / `updated_at` | 创建人用户名 / 创建时间 / 更新时间 |
| `datasheet_url` / `image_url` | 附件绝对地址；没有附件时为 `null` |
| `stock_records` | 仅详情、创建、编辑、按 UID 查询返回，最近 20 条流水 |

### 7.2 元件列表与搜索

`GET /api/v1/components/`（登录）

| 参数 | 说明 |
| --- | --- |
| `q` | 名称、型号、参数值、制造商、封装；空格分隔多个词时按逻辑与匹配；合法 UUID 按精确匹配 |
| `category` | 品类 ID；自动包含该品类下所有子孙品类 |
| `mount_type` | `SMD` / `THT` / `OTHER` |
| `low_stock` | 传 `1` 只看库存 ≤ 安全库存 |
| `has_stock` | 传 `1` 只看库存 > 0 的元件 |
| `page` / `page_size` | 分页参数 |

说明：

- 只返回启用中的元件，默认按创建时间倒序；
- 该接口**不支持** `category_path` 参数；如需按路径筛选，可先调用
  `/api/v1/categories/?q=...` 找到品类 ID，再传 `category`；
- 响应为分页结构，`results` 中每项是 7.1 的元件对象（不含 `stock_records`）；
- 非法的 `mount_type` 会被忽略，不会返回错误。

示例：

```http
GET /api/v1/components/?q=电阻 0603&category=2&low_stock=1&page=1&page_size=20
```

### 7.3 元件详情与按 UID 查询

`GET /api/v1/components/{id}/`（登录）

返回完整元件对象，并带最近 20 条 `stock_records`。不存在的元件返回
`404 not_found`。该接口可以查到已停用的元件。

`GET /api/v1/components/uid/{uid}/`（登录）

用于手机扫描标签二维码后直接定位元件：

- 按 UUID 精确查询，返回与详情相同的完整对象；
- UUID 格式无法解析返回 `400 invalid_uid`；
- 不存在返回 `404 not_found`；
- 路径参数不要包含 `/`，建议使用标准 36 位带连字符格式。

### 7.4 新增元件

`POST /api/v1/components/create/`（仓库管理员）

支持 JSON 和 `multipart/form-data`；附件上传必须使用 multipart。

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

字段说明：

| 字段 | 必填 | 默认值 / 说明 |
| --- | --- | --- |
| `uid` | 否 | 留空自动生成 UUID；也可传标准 UUID。重复或格式非法会校验失败 |
| `name` | 是 | 元件名称 |
| `model_number` | 是 | 型号/料号；与 `manufacturer` 组合必须唯一 |
| `category` | 二选一 | 已存在品类的 ID，且必须为启用品类 |
| `category_path` | 二选一 | 完整路径，如 `无源元件/二极管/发光二极管`；不存在时自动逐级创建 |
| `manufacturer` | 否 | 制造商，默认空字符串 |
| `description` | 否 | 描述 |
| `package` | 否 | 封装 |
| `mount_type` | 否 | 默认 `SMD`；可选 `SMD` / `THT` / `OTHER` |
| `value` / `tolerance` / `voltage_rating` / `power_rating` | 否 | 规格参数 |
| `extra_specs` | 否 | 扩展参数，可传 JSON 对象或 JSON 字符串；默认 `{}` |
| `safety_stock` | 否 | 默认 `0`，不能为负数 |
| `unit` | 否 | 默认 `"个"` |
| `storage_location` / `batch_number` | 否 | 存放位置 / 批次号 |
| `reference_price` | 否 | 参考单价，默认 `"0.0000"` |
| `supplier` | 否 | 供应商 |
| `is_active` | 否 | 默认 `true`；支持布尔值或 `"on"` |
| `initial_stock` | 否 | 仅新增时有效，默认 `0`；大于 0 时生成一条入库流水 |
| `datasheet` | 否 | 数据手册文件（multipart 字段） |
| `image` | 否 | 元件图片（multipart 字段） |

说明：

- `category` 与 `category_path` 建议只传其一；都传时如果 `category_path`
  能解析，会按路径解析结果覆盖 `category`；
- `initial_stock` 大于 0 时会生成一条 `IN` 流水，并把 `operator` 记为当前用户；
- `stock_quantity` 不是可写字段，库存只能通过初始入库或库存变动接口改变；
- 成功返回 `201` + 完整元件对象（含 `stock_records`）；
- 校验失败返回 `400 validation_error`，如重复的型号+制造商、
  非法 UUID、非法 JSON 等；
- 非仓库管理员返回 `403 forbidden`（运维管理员业务页面只读）。

### 7.5 编辑元件

`POST/PUT/PATCH /api/v1/components/{id}/edit/`（仓库管理员）

支持部分字段，未提交的字段保持原值。即使使用 `PUT` 也按部分更新处理。

```json
{
  "value": "10kΩ 1%",
  "safety_stock": 30,
  "is_active": true
}
```

- 可更新字段与新增接口的业务字段一致；
- `uid` 创建后只读，传入会被忽略；
- `stock_quantity` 只读，传入会被忽略；
- `initial_stock` 只对新增生效，编辑时忽略；
- 修改 `category` / `category_path` 的规则与新增相同；
- 上传新附件仍用 `multipart/form-data`，字段名 `datasheet` / `image`；
- 成功返回 `200` + 完整元件对象（含 `stock_records`）；
- 不存在返回 `404 not_found`。

### 7.6 删除元件

`POST/DELETE /api/v1/components/{id}/delete/`（仓库管理员）

- **硬删除**，直接从数据库移除；
- 元件的库存流水会级联删除；历史标签打印记录（如有）保留快照，`component` 置空；
- 若元件已被入库/使用/报损申请引用（外键 `PROTECT`），返回
  `409 protected`；
- 成功返回：

```json
{
  "detail": "元件已从数据库删除。",
  "id": 12,
  "model_number": "RC0603-10K"
}
```

### 7.7 批量删除元件

`POST/DELETE /api/v1/components/bulk-delete/`（仓库管理员）

```json
{
  "ids": [12, 13, 14]
}
```

- `ids` 也支持别名 `component_ids`；
- 传单个数字/字符串或数组都可以；
- 非数字 ID 会被忽略；没有任何有效 ID 返回 `400 no_ids`；
- **硬删除**，与单个删除行为一致；
- 被申请单引用的元件不会被删除，会出现在 `protected` 中；
- 响应 `200`：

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

`requested` 是解析出的 ID 数量；不保证每个 ID 都存在。

### 7.8 元件库存流水

`GET /api/v1/components/{id}/stock-records/?page=1&page_size=20`（登录）

- 返回该元件最近的全部库存数量变动记录，分页；
- 按操作时间倒序；
- 不存在的元件返回 `404 not_found`；
- 当前 v1 **没有全站库存流水接口**，只能按元件查询；
  每次变动的操作人通过 `operator` 字段返回。

`results` 中每条记录：

```json
{
  "id": 89,
  "record_type": "OUT",
  "record_type_display": "出库",
  "quantity": -5,
  "quantity_after": 45,
  "unit_price": "0.0100",
  "batch_number": "B2026",
  "storage_location": "A柜-3层-05格",
  "remark": "产线领用",
  "operator": "mobile-user",
  "created_at": "2026-12-25T10:30:00"
}
```

`record_type`：`IN` 入库 / `OUT` 出库 / `ADJUST` 盘点调整 / `RETURN` 退料。
`quantity` 带符号：入库、退料为正，出库为负，盘点可正可负。
`operator` 为执行该次操作的用户名，用户已删除时为 `null`。

### 7.9 登记库存变动

`POST /api/v1/components/{id}/stock/`（仓库管理员）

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
| `record_type` | 是 | `IN` / `OUT` / `ADJUST` / `RETURN` |
| `quantity` | 是 | 入库、出库、退料填正数（出库写入流水时记为负数）；盘点可填正负；不能为 0 |
| `unit_price` | 否 | 单价，默认 0 |
| `batch_number` | 否 | 批次号，默认空 |
| `storage_location` | 否 | 存放位置，默认空 |
| `remark` | 否 | 备注，默认空 |

规则：

- 出库、报损等导致库存小于 0 的操作会失败并回滚；
- 成功返回 `201`：

```json
{
  "detail": "库存变动已登记。",
  "component": {
    "id": 12,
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
    "operator": "mobile-user",
    "created_at": "2026-12-25T10:30:00"
  }
}
```

- 响应中 `component` 是完整元件对象（不含 `stock_records`）；
- `record` 是完整流水对象；
- 库存不足返回 `400`：

```json
{
  "detail": "库存不足：当前 5 个，本次变动 -10。",
  "code": "insufficient_stock",
  "stock_quantity": 5,
  "delta": -10
}
```

- 参数错误返回 `400 validation_error`（例如数量为 0、类型非法、出库填负数）；
- 不存在的元件返回 `404 not_found`；
- 操作人取当前 token 所属用户。

### 7.10 批量导入元件

`POST /api/v1/components/import/`（仓库管理员）

`multipart/form-data`，文件字段名 `file`，支持 `.xlsx` 和 `.csv`。

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `file` | 是 | `.xlsx` / `.csv` 文件 |

文件表头（与网页导入模板一致）：

```
元件名称 | 型号/料号 | 品类 | 品类编码 | 制造商 | 封装 | 安装方式 |
参数值 | 精度/容差 | 额定电压 | 额定功率 | 单位 | 安全库存 |
初始库存 | 存放位置 | 批次号 | 参考单价 | 供应商 | 描述 | 扩展参数 | UID
```

- 必填：`元件名称`、`型号/料号`，以及 `品类`（完整路径或全局唯一名称）
  或 `品类编码` 二者之一；
- `初始库存 > 0` 时会生成入库流水，操作人为当前用户；
- 单次最多 1000 行；每行独立校验，成功行落库、失败行不影响其他行；
- 型号+制造商重复、UID 重复的行会跳过并记录错误；
- 支持常见表头别名（如 `名称`、`型号`、`库存`、`单价` 等）。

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

- `row` 是 Excel/CSV 中的行号（数据行从 2 开始）；
- 最多返回 200 条错误，`errors_truncated=true` 表示有更多错误未展示；
- 未上传文件返回 `400 missing_file`；
- 文件格式、表头或行数不合法返回 `400 invalid_file`；
- 非仓库管理员返回 `403 forbidden`。

模板下载：`GET /api/v1/components/import/template/`（仓库管理员），
返回 xlsx 二进制，文件名通过 `Content-Disposition` 提供。

---

## 8. 申请单

三种申请共用同一套路由，通过 `kind` 区分：

| `kind` | 模型 | 说明 |
| --- | --- | --- |
| `inbound` | `InboundApply` | 入库申请；可关联库内元件，也可填写自定义元件 |
| `outbound` | `OutboundApply` | 使用（出库）申请 |
| `damage` | `DamageApply` | 报损申请；必须关联一条已通过的使用申请 |

状态：

| 值 | 显示名 | 说明 |
| --- | --- | --- |
| `pending` | 待审批 | 可取消、可审批 |
| `approved` | 已通过 | 库存已按申请变更 |
| `rejected` | 已驳回 | 库存不变 |
| `canceled` | 已取消 | 库存不变 |

申请编号由服务端生成：

- 入库：`IN-YYYYMMDD-0001`
- 使用：`OUT-YYYYMMDD-0001`
- 报损：`DMG-YYYYMMDD-0001`

报损单的 `display_no` 在有 `related_outbound` 时返回关联使用申请的编号，
否则返回自身的 `apply_no`。

### 8.1 申请单对象

```json
{
  "id": 21,
  "apply_no": "IN-20261225-0001",
  "display_no": "IN-20261225-0001",
  "kind": "inbound",
  "status": "pending",
  "status_display": "待审批",
  "applicant": "mobile-user",
  "component": {
    "id": 12,
    "uid": "e001a0e7-...",
    "name": "贴片电阻 10kΩ",
    "model_number": "RC0603-10K"
  },
  "custom_name": "",
  "custom_model": "",
  "quantity": 5,
  "reason": "补货",
  "purpose": "",
  "related_outbound": null,
  "reviewer": null,
  "review_note": "",
  "created_at": "2026-12-25T10:00:00",
  "reviewed_at": null
}
```

- `component` 是简化对象，仅包含 `id`、`uid`、`name`、`model_number`；
  未关联元件时为 `null`；
- 不使用或不适用的字段返回空字符串 `""`（如入库申请的 `purpose`）；
- `related_outbound` 仅有报损申请可能非空，格式为
  `{"id": 21, "apply_no": "OUT-20261225-0001"}`；
- `applicant` / `reviewer` 是用户名，未审批时 `reviewer` 为 `null`。

### 8.2 申请列表

`GET /api/v1/requisitions/{kind}/?status=pending&page=1&page_size=20`（登录）

- 普通用户只返回自己的申请；仓库管理员和运维管理员返回全部（运维管理员只读）；
- `status` 传合法状态值时过滤，非法值会被忽略；
- 分页响应额外带 `kind`、`title`、`statuses`：

```json
{
  "count": 1,
  "page": 1,
  "pages": 1,
  "page_size": 20,
  "results": [{"id": 21, "apply_no": "IN-20261225-0001"}],
  "kind": "inbound",
  "title": "入库申请",
  "statuses": [
    {"value": "pending", "label": "待审批"},
    {"value": "approved", "label": "已通过"},
    {"value": "rejected", "label": "已驳回"},
    {"value": "canceled", "label": "已取消"}
  ]
}
```

### 8.3 提交申请

`POST /api/v1/requisitions/{kind}/`（登录）

`kind` 未知时返回 `404 not_found`。

**入库申请**

```json
{
  "component": 12,
  "quantity": 5,
  "reason": "补货"
}
```

库中没有的元件，改用自定义名称：

```json
{
  "custom_name": "STM32F103C8T6",
  "custom_model": "LQFP48",
  "quantity": 10,
  "reason": "新项目"
}
```

- `component`（库内元件 ID）与 `custom_name` 只能二选一；
- `custom_model` 可选；
- `quantity` 必须是正整数；
- 审批通过时，如果申请没有关联库内元件，会先按 `custom_name` /
  `custom_model` 自动建档，品类取第一个启用品类作为兜底；
- 若系统没有任何启用品类，审批会返回 `400 no_category`。

**使用申请**

```json
{
  "component": 12,
  "quantity": 5,
  "purpose": "研发打样"
}
```

- `component` 必填且必须为启用中的元件；
- `quantity` 必须是正整数，提交时会校验不超过当前库存；
- 审批时还会再次校验库存，库存不足返回 `400 insufficient_stock`。

**报损申请**

```json
{
  "related_outbound": 21,
  "reason": "焊接损坏"
}
```

- `related_outbound` 必填，必须是已通过的使用申请；
- `reason` 必填；
- 元件和数量会从关联的使用申请自动带出，请求中的 `component` /
  `quantity` 不生效；
- 提交时会校验当前库存是否足够扣减；
- 若关联申请不是已通过状态、元件不一致或数量超过原申请，会校验失败。

提交成功返回 `201` + 申请单对象。表单校验失败返回 `400 validation_error`；
业务规则（如 `full_clean()`）失败可能返回
`{"detail": "...", "code": "validation_error"}`，此时不带 `errors`。

### 8.4 申请详情与取消

`GET /api/v1/requisitions/{kind}/{id}/`（本人、仓库管理员或运维管理员）

- 不存在返回 `404 not_found`；
- 非本人且不是仓库管理员/运维管理员返回 `403 forbidden`。

`POST /api/v1/requisitions/{kind}/{id}/cancel/`（申请人本人）

- 仅申请人可以取消，其他人返回 `403 forbidden`；
- 运维管理员只读，不能取消申请；
- 仅 `pending` 状态可以取消，其他状态返回 `400 invalid_status`；
- 成功返回：

```json
{
  "detail": "申请已取消。",
  "apply": {"id": 21, "status": "canceled"}
}
```

`apply` 为更新后的完整申请单对象。

### 8.5 审批申请

`POST /api/v1/requisitions/{kind}/{id}/review/`（仓库管理员）

```json
{
  "action": "approve",
  "review_note": "同意"
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `action` | 是 | `approve` 通过 / `reject` 驳回 |
| `review_note` | 否 | 审批备注 |

- 只有 `pending` 状态可以审批，重复审批返回 `400 invalid_status`；
- 非仓库管理员返回 `403 forbidden`（普通用户、运维管理员均不可审批）；
- `action` 非法返回 `400 invalid_action`；
- 审批通过会同步变更库存并写入 `StockRecord`，`operator` 为审批操作人（仓库管理员）：
  - 入库：`IN`，库存增加 `quantity`；
  - 使用：`OUT`，库存减少 `quantity`（流水 `quantity` 为负）；
  - 报损：`ADJUST`，库存减少 `quantity`（流水 `quantity` 为负）；
- 报损申请审批通过时，库存不足返回 `400 insufficient_stock`，事务回滚；
- 驳回只更新状态和审批信息，不影响库存；
- 成功返回 `200`：

```json
{
  "detail": "审批完成。",
  "apply": {"id": 21, "status": "approved"}
}
```

`apply` 为更新后的完整申请单对象。

---

## 9. 标签导出

标签打印功能已移除：打印机检测、标签模板维护、标签预览、提交打印、打印历史
及相关导出接口均已下线。API 只保留元件标签清单的 Excel 导出能力；网页端的
「标签导出」页面也只提供导出功能。

### 9.1 导出元件标签清单

`GET /api/v1/labels/export/components/`（登录）

按当前筛选条件导出全部匹配的启用元件（不受分页限制）；也可以只导出指定元件。

| 参数 | 说明 |
| --- | --- |
| `ids` | 可选，元件 ID；可重复传参，也可用逗号分隔，如 `ids=1,2,3`。只导出启用元件，并尽量保持传入顺序 |
| `q` | 关键字，匹配元件名称/型号/参数值/制造商/封装，以及存放位置和批次号；空格分隔多个词按逻辑与 |
| `category` | 品类 ID，包含其所有子孙品类 |
| `category_path` | 品类完整路径，如 `无源元件/二极管/发光二极管`（只匹配已存在的启用品类，不会自动创建） |
| `mount_type` | `SMD` / `THT` / `OTHER` |
| `low_stock` | 传 `1` 只导出库存 ≤ 安全库存的元件 |
| `has_stock` | 传 `1` 只导出库存 > 0 的元件 |
| `updated_from` / `updated_to` | 按更新时间的日期范围筛选，格式 `YYYY-MM-DD` |
| `layout` | 传 `dual` 导出双联表；默认单联 |

说明：

- 提供有效 `ids` 时忽略其他筛选条件，只导出指定元件；如果没有解析到有效
  `ids`，则按其余筛选条件导出；
- `layout=dual` 时生成左右双联表，表头带 `_1` / `_2` 后缀；
- 返回 xlsx 二进制，Content-Type 为
  `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`；
- `Content-Disposition` 包含 ASCII 回退文件名和 `filename*=UTF-8''...`
  编码的中文文件名，例如 `元件标签清单-20261225-103000.xlsx`；
- 移动端下载时同样要带 `Authorization` 头，不能交给浏览器无头下载。

导出列：序号、元件名称、型号/料号、品类、末端品类名、描述、安装方式、
参数值、封装、制造商、当前库存、安全库存、单位、库存预警、存放位置、
批次号、元件UID、更新时间。

---

## 10. BOM

所有账户类型都可以列表和查看 BOM；导入和删除 BOM 仅限仓库管理员，运维管理员只读。

### 10.1 BOM 列表

`GET /api/v1/boms/?q=产品&page=1&page_size=20`（登录）

- `q` 按 BOM 名称模糊匹配；
- 按创建时间倒序；
- 返回分页结构，`results` 每项：

```json
{
  "id": 1,
  "name": "产品 A BOM",
  "description": "",
  "source_name": "product-a.xlsx",
  "source_format": "xlsx",
  "item_count": 12,
  "created_by": "admin",
  "created_at": "2026-12-25T10:00:00",
  "updated_at": "2026-12-25T10:00:00"
}
```

`source_format` 取 `xlsx` / `csv` / `xml`。

### 10.2 导入 BOM（xlsx / csv）

`POST /api/v1/boms/import/`（登录，`multipart/form-data`）

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `file` | 是 | `.xlsx` / `.csv` 文件 |
| `name` | 否 | BOM 名称；留空使用文件名（去扩展名） |
| `description` | 否 | BOM 说明 |

文件列：

```
元件名称 | 型号/料号 | 制造商 | 数量 | 位号 | 备注 | UID
```

- 表头至少需要 `型号/料号`、`数量`，也支持常见别名
  （如 `型号`、`Part`、`Quantity`、`Designator`、`Description`、`uuid` 等）；
- 单次最多 2000 行，空行忽略；
- 匹配库内启用元件的顺序：`UID` 精确匹配 → `型号/料号 + 制造商` →
  该型号在库内唯一时按型号匹配；同型号对应多个制造商时会报错并提示填写制造商；
- 匹配不到元件的行仍会保存为 `component=null` 的明细，不会阻止导入；
- 数量非法（非整数或 ≤ 0）的行会跳过并写入 `errors`；
- BOM 的 `source_format` 由文件扩展名决定（`xlsx` / `csv`）。

成功返回 `201`：

```json
{
  "result": {
    "total": 2,
    "valid": 2,
    "matched": 1,
    "unmatched": 1,
    "errors": [
      {
        "row": 2,
        "message": "库中没有匹配的元件",
        "model": "UNKNOWN-1"
      }
    ],
    "errors_truncated": false
  },
  "bom": {
    "id": 1,
    "name": "产品 A BOM",
    "source_format": "xlsx",
    "item_count": 2,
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

说明：

- `result.total` 是解析出的数据行数，`valid` 是保存的明细行数；
- `errors` 最多返回 200 条，`errors_truncated` 表示是否截断；
- 未匹配的行虽然会进入 `errors`，但对应的明细仍会保存并出现在
  `bom.unmatched` / `bom.summary.unmatched_items` 中；
- `file` 为 `.xml` 时该接口返回 `400 xml_mapping_required`，请改用
  10.3 的 XML 映射接口；
- 未上传文件返回 `400 missing_file`，文件无法解析返回 `400 invalid_file`；
- 大于 2000 行会返回 `400 invalid_file`。

模板下载：`GET /api/v1/boms/import/template/`（登录），
返回含示例数据的 xlsx 模板。

### 10.3 导入 XML BOM（自定义映射）

XML 结构不固定，API 分两步：先上传 XML 解析结构，再由客户端确认行节点和字段映射后导入。

#### 10.3.1 解析 XML，获取建议映射

`POST /api/v1/boms/import/xml/preview/`（登录，`multipart/form-data`，字段 `file`）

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
    {"key": "model_number", "label": "型号/料号"},
    {"key": "manufacturer", "label": "制造商"},
    {"key": "quantity", "label": "数量"},
    {"key": "reference", "label": "位号"},
    {"key": "remark", "label": "备注"},
    {"key": "uid", "label": "UID"}
  ]
}
```

- `row_candidates` 是识别出的行节点候选（`count` 为出现次数）；
- `field_paths` 汇总候选行节点下可用于映射的相对路径；
- 路径支持子节点（`型号`）、嵌套（`spec/model`）和属性（`@name`）；
- 用户可以根据实际 XML 修改 `suggested_row_tag` 与 `suggested_mapping`；
- 文件不存在/格式错误返回 `400 invalid_file`；
- 单文件不超过 2MB，且不允许包含 `DOCTYPE` / `ENTITY` 声明。

#### 10.3.2 按映射导入

`POST /api/v1/boms/import/xml/`（登录，`multipart/form-data`）

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `file` | 是 | `.xml` 文件 |
| `row_tag` | 是 | 行节点名，如 `元件`；也支持简单层级路径 |
| `mapping` | 是* | JSON 字符串，如 `{"model_number": "型号", "quantity": "数量"}` |
| `map_<key>` | 否 | 当不传 `mapping` 时，按 `map_name`、`map_model_number` 等字段传映射 |
| `name` / `description` | 否 | BOM 名称 / 说明 |

\* `mapping` 也可以用 `map_<key>` 形式传；但最终 `model_number` 与 `quantity`
必须配置了路径，否则导入返回 `400 invalid_file`。

映射键固定为：

`name`、`model_number`、`manufacturer`、`quantity`、`reference`、`remark`、`uid`。

响应与 10.2 相同，但：

- `bom.source_format` 为 `xml`；
- `bom.mapping` 记录本次使用的映射；
- `result` 额外包含 `row_selector` 和 `mapping`：
  `{"total": ..., "valid": ..., "matched": ..., "unmatched": ..., "errors": [...], "errors_truncated": false, "row_selector": "元件", "mapping": {...}}`；
- XML 行号从 1 开始；
- 单次最多 2000 行。

错误：未上传文件 `400 missing_file`；`row_tag` 为空 `400 missing_row_tag`；
`mapping` 不是合法 JSON 对象 `400 invalid_mapping`；
XML 解析失败或未找到行节点、没有有效行 `400 invalid_file`。

### 10.4 BOM 详情与缺口分析

`GET /api/v1/boms/{id}/`（登录）

```json
{
  "id": 1,
  "name": "产品 A BOM",
  "description": "",
  "source_name": "product-a.xlsx",
  "source_format": "xlsx",
  "item_count": 2,
  "created_by": "admin",
  "created_at": "2026-12-25T10:00:00",
  "updated_at": "2026-12-25T10:00:00",
  "mapping": {},
  "summary": {
    "item_count": 2,
    "matched_items": 1,
    "unmatched_items": 1,
    "component_count": 1,
    "shortage_components": 1,
    "total_shortage": 10,
    "suggested_purchase_total": 30
  },
  "items": [
    {
      "component_id": 12,
      "uid": "e001a0e7-...",
      "name": "贴片电阻 10kΩ",
      "model_number": "RC0603-10K",
      "manufacturer": "Yageo",
      "package": "0603",
      "required_quantity": 60,
      "stock_quantity": 50,
      "safety_stock": 20,
      "unit": "个",
      "shortage": 10,
      "suggested_purchase": 30,
      "status": "shortage",
      "references": "R1、R2",
      "remarks": "主电源分压",
      "storage_location": "A柜",
      "supplier": "立创商城"
    }
  ],
  "unmatched": [
    {
      "id": 3,
      "name": "未知电阻",
      "model_number": "UNKNOWN-1",
      "manufacturer": "未知",
      "quantity": 5,
      "reference": "R9",
      "remark": ""
    }
  ]
}
```

- `items` 按库内元件聚合，多个 BOM 行匹配到同一元件时需求数量相加；
- `shortage = max(required_quantity - stock_quantity, 0)`；
- `suggested_purchase = max(required_quantity + safety_stock - stock_quantity, 0)`；
- `status`：
  - `shortage`：库存不够满足 BOM 需求；
  - `below_safety`：库存够 BOM 需求，但低于安全库存；
  - `ok`：库存充足且不低于安全库存；
- `items` 排序：缺口元件优先，其次按缺口数量降序、名称升序；
- `unmatched` 是未匹配库内元件的原始 BOM 行；
- `summary.total_shortage` 是所有缺口的合计，`suggested_purchase_total`
  是所有建议补货量合计；
- BOM 不存在返回 `404 not_found`。

### 10.5 删除 BOM

`POST/DELETE /api/v1/boms/{id}/delete/`（仓库管理员）

- 不存在返回 `404 not_found`；
- 非仓库管理员返回 `403 forbidden`；运维管理员只读；
- 删除成功返回：

```json
{
  "detail": "BOM「产品 A BOM」已删除。",
  "id": 1
}
```

BOM 明细随删除级联移除，但元件本身不受影响。

---

## 11. AI 库存助手

每个用户独立配置自己的 OpenAI 兼容接口（`AIUserConfig`），互不影响。
当前 API 只提供库存对话和配置，**不包含**网页端的“AI 辅助添加元件”接口。

### 11.1 查看 AI 配置

`GET /api/v1/ai/config/`（登录）

未配置时：

```json
{
  "configured": false,
  "api_base_url": "",
  "model": "",
  "has_key": false,
  "is_active": true,
  "temperature": 0.3,
  "max_tokens": 800,
  "timeout": 30
}
```

已配置时：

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

- `api_key` 永远不会返回，只返回 `has_key`；
- `configured` 表示“接口地址和模型都已填写且 `is_active=true`”；
  配置被停用或缺少地址/模型时为 `false`，此时 AI 对话会返回未配置错误。

### 11.2 修改 AI 配置

`POST/PUT/PATCH /api/v1/ai/config/`（登录）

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

| 字段 | 说明 |
| --- | --- |
| `api_base_url` | OpenAI 兼容接口地址；必须以 `http://` 或 `https://` 开头；末尾 `/` 会被去掉 |
| `api_key` | 留空表示保持当前密钥；新建配置时可留空（如本地 Ollama） |
| `clear_key` | 传 `true` 时清除已保存的密钥 |
| `model` | 模型名称，默认 `deepseek-chat` |
| `temperature` | 温度，0～2，默认 0.3 |
| `max_tokens` | 最大输出 tokens，1～4000，默认 800 |
| `timeout` | 请求超时（秒），1～120，默认 30 |
| `is_active` | 是否启用，默认 `true` |

- 启用（`is_active=true`）时，`api_base_url` 和 `model` 必填；
- 只影响当前登录用户的配置；
- 成功返回更新后的配置对象（不包含 `api_key`）；
- 参数不合法返回 `400 validation_error`。

### 11.3 发起对话

`POST /api/v1/ai/chat/`（登录）

```json
{
  "message": "分析当前低库存元件，给出补货建议",
  "history": [
    {"role": "user", "content": "上次的问题"},
    {"role": "assistant", "content": "上次的回答"}
  ]
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `message` | 是 | 当前问题，最长 4000 字符；超出时当前实现返回 `502 ai_error` |
| `history` | 否 | 历史对话数组；只接受 `role` 为 `user` / `assistant` 且 `content` 非空的对象；最多保留最后 20 条，每条内容最多 4000 字符 |

服务端会自动附加当前库存上下文：启用元件总数、低库存元件（最多 50 条）、
最近 3 个 BOM 的缺口（每个最多 20 条）。对话内容与库存摘要会发送到该用户
配置的外部 AI 服务，部署前需确认数据合规。

成功响应 `200`：

```json
{
  "answer": "## 结论\n\n优先处理高价值低库存元件。\n\n## 明细\n\n| 型号 | 当前库存 |\n|---|---:|\n| XC7Z010 | 1 |",
  "segments": [
    {
      "title": "结论",
      "blocks": [
        {"type": "paragraph", "text": "优先处理高价值低库存元件。"}
      ]
    },
    {
      "title": "明细",
      "blocks": [
        {
          "type": "table",
          "headers": ["型号", "当前库存"],
          "rows": [["XC7Z010", "1"]]
        }
      ]
    }
  ],
  "model": "deepseek-chat",
  "usage": {
    "prompt_tokens": 1000,
    "completion_tokens": 300
  }
}
```

- `answer` 是 AI 返回的原始文本（通常是 Markdown），保留兼容；
- `segments` 是服务端拆分后的分段结构，便于移动端按段展示和渲染表格；
  `blocks[].type` 取 `paragraph`、`list`、`table`、`code`；
  `list` 使用 `ordered` 和 `items`，`table` 使用 `headers` 和 `rows`，
  `code` 使用 `text`；
- 网页端 AI 助手会把每个 segment 渲染成独立消息段，并把 Markdown 表格转成
  真正的 HTML 表格；系统提示词也要求模型优先使用“简短段落 + 表格”，
  不要输出整篇 Markdown 文档；
- `usage` 是 AI 服务返回的原始用量对象，可能为 `null`；
- 未提供 `message` 返回 `400 no_message`；
- 当前用户未配置 AI、配置被停用或缺少地址/模型，返回
  `503 ai_not_configured`；
- 无法连接 AI 服务、接口报错或返回内容无法解析，返回 `502 ai_error`。

---

## 12. 错误码

所有错误响应至少包含 `detail`；部分错误包含 `code`；参数校验错误包含
`errors`。下表列出当前 v1 会返回的错误码：

| HTTP | `code` | 场景 |
| --- | --- | --- |
| 400 | `missing_credentials` | 登录未填用户名/密码 |
| 400 | `invalid_json` | 请求体不是合法 JSON 对象 |
| 400 | `validation_error` | 表单/参数校验失败，见 `errors`；或业务 `full_clean()` 失败 |
| 400 | `invalid_uid` | UUID 格式不正确（扫码路径 / 元件 UID） |
| 400 | `invalid_parent` | 上级品类不存在，或品类上级会形成循环 |
| 400 | `duplicate_category` | 同一上级下品类名称冲突 |
| 400 | `no_names` | 批量新增品类未提供名称 |
| 400 | `too_many` | 批量新增品类超过 200 个 |
| 400 | `invalid_status` | 申请已处理，不能取消或重复审批 |
| 400 | `invalid_action` | 审批动作不是 `approve` / `reject` |
| 400 | `no_category` | 入库申请自动建档时系统没有可用启用品类 |
| 400 | `insufficient_stock` | 出库、报损或审批导致库存为负 |
| 400 | `missing_file` | 上传接口未提供 `file` |
| 400 | `invalid_file` | 导入文件格式、表头、行数或内容无法解析 |
| 400 | `xml_mapping_required` | 向表格导入接口上传了 `.xml` 文件 |
| 400 | `missing_row_tag` | XML 导入缺少 `row_tag` |
| 400 | `invalid_mapping` | XML `mapping` 不是合法 JSON 对象 |
| 400 | `no_ids` | 批量删除元件未提供有效 ID |
| 400 | `no_message` | AI 对话未提供 `message` |
| 401 | `invalid_credentials` | 登录用户名/密码错误，或账号已停用 |
| 401 | `unauthorized` | 缺少 token、token 无效/过期、用户被停用 |
| 403 | `forbidden` | 权限不足（非运维管理员、非仓库管理员、非本人等） |
| 404 | `not_found` | 品类、元件、申请单、BOM 或接口资源不存在 |
| 405 | `method_not_allowed` | 请求方法不支持，响应头 `Allow` 列出允许的方法 |
| 409 | `category_not_empty` | 品类下还有子品类或元件，无法删除 |
| 409 | `protected` | 元件已被申请单引用，无法删除 |
| 502 | `ai_error` | AI 接口调用失败、无法连接或返回无法解析 |
| 503 | `ai_not_configured` | 当前用户未配置可用 AI 接口 |
| 503 | `setup_required` | 数据库尚未初始化（没有用户），需先在网页端创建管理员 |

补充说明：

- 登录失败统一返回 `401 invalid_credentials`，不区分用户名不存在、密码错误
  或账号停用，避免暴露账号状态；
- 未登录调用受保护接口统一返回 `401 unauthorized`；
- `400 insufficient_stock` 的响应额外带 `stock_quantity` 与 `delta` 字段；
- `400 invalid_mapping`、`400 missing_row_tag`、`400 xml_mapping_required`
  只可能由 BOM XML 相关导入接口返回；
- 库存变动失败会回滚事务，不会出现“部分扣减”的情况。

---

## 13. 移动端接入建议

### 13.1 安全

- **必须使用 HTTPS**：token 等同于密码，禁止在公网通过 HTTP 明文传输；
  可以直接使用 `serve.py --certfile/--keyfile`，或在反向代理层终止 TLS；
- token 存放在系统安全存储（Android Keystore / iOS Keychain），不要写入日志或
  提交到代码仓库；
- 收到 `401` 时清除本地 token 并重新登录；
- 不要把运维管理员账号硬编码进 App；移动端日常使用建议使用普通用户或仓库管理员账号，
  需要管理用户时再单独登录运维管理员；
- 生产环境保持 `DEBUG=False`，配置 `ALLOWED_HOSTS` 与防火墙；
- 登录接口目前没有内置限流，公网部署应在反向代理或网关层加登录限流；
- 出入库、申请审批、元件编辑等接口权限较宽，若只希望仓管/管理员操作，
  应在服务端视图中增加角色校验，而不是只在客户端隐藏按钮；
- AI API Key 保存在数据库 `AIUserConfig.api_key` 中（明文可逆存储），
  请限制 `db.sqlite3` 文件访问权限；服务端从不在 API 中返回密钥明文。

### 13.2 网络与离线

- 列表接口支持分页，移动端滚动加载传 `page` 与 `page_size`；
- 扫码后优先调用 `/api/v1/components/uid/{uid}/`，一次获取详情与最近流水；
- 可在本地缓存品类列表和最近查询结果，弱网时先展示缓存，再刷新；
- 写操作（库存变动、提交申请）不是幂等的，**不要自动离线重试**；
  超时后应先刷新详情或流水确认是否已成功，避免重复登记。

### 13.3 混合应用 / WebView（CORS）

原生 App 的 HTTP 客户端不受浏览器同源策略限制，无需额外配置。
若使用 WebView、H5 或小程序直连本 API，需要处理 CORS：

```powershell
..\django\Scripts\python.exe -m pip install django-cors-headers
```

然后在 `settings.py` 的 `INSTALLED_APPS`、`MIDDLEWARE` 中加入并按需配置
`CORS_ALLOWED_ORIGINS`（不要长期使用 `CORS_ALLOW_ALL_ORIGINS=True`），
同时确保 `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` 包含前端来源域名。

### 13.4 并发与数据库

当前数据库是 SQLite，适合单机、小团队和低并发写入。移动端多用户高频写入时，
建议迁移到 PostgreSQL/MySQL（修改 `DATABASES` 并重新迁移），同时为 API
增加限流、审计日志和更细的角色权限。库存变动和审批已经使用事务 + 行锁，
但仍需避免客户端重复提交。

### 13.5 版本化

接口统一挂在 `/api/v1/`。未来不兼容改动应新增 `/api/v2/`，不要直接修改
`v1` 字段含义或删除字段，以免旧版 App 解析失败。新增可选字段通常向后兼容，
但也应同步更新本文档并考虑 App 的容错解析。

---

## 14. 扩展新接口

以“库存预警列表”为例，标准步骤如下。

### 14.1 增加序列化输出（可选）

如果已有结构可复用，直接使用 `api/serializers.py::component_payload`；
新增字段或新对象时，在 `api/serializers.py` 增加序列化函数，保持 snake_case
字段风格。

### 14.2 增加视图

在 `api/component_views.py` 中增加：

```python
from django.core.paginator import Paginator
from django.db.models import F
from django.views.decorators.csrf import csrf_exempt

from components.models import Component

from .auth import api_auth_required
from .serializers import component_payload
from .utils import (
    api_methods,
    json_response,
    paginated,
    requested_page_size,
)


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def low_stock_list(request):
    qs = Component.objects.filter(
        is_active=True,
        stock_quantity__lte=F("safety_stock"),
    )
    paginator = Paginator(qs, requested_page_size(request))
    page_obj = paginator.get_page(request.GET.get("page"))
    return json_response(paginated(
        paginator,
        page_obj,
        [component_payload(item, request=request) for item in page_obj],
    ))
```

> 装饰器顺序与现有视图保持一致：`csrf_exempt` → `api_methods` →
> `api_auth_required`。

### 14.3 注册路由

在 `api/urls.py` 的 `urlpatterns` 中增加：

```python
path("components/low-stock/", component_views.low_stock_list, name="low_stock_list"),
```

同时更新 `api/views.py::api_root` 中的 `endpoints`（如有必要）。

### 14.4 测试与文档

- 在 `api/tests.py` 增加未登录、权限、分页、筛选、错误码测试；
- 更新本文档对应章节与错误码表；
- 破坏性改动放到 `/api/v2/`。

### 14.5 写接口注意事项

- 复用现有表单与业务服务：`ComponentForm`、`StockAdjustForm`、
  `register_stock_movement()`、`review_apply()`、`import_components()`、
  `filter_components()` 等，不要绕过库存规则或重复实现校验；
- 权限校验使用 `forbidden_response()`、`accounts.roles.is_warehouse_admin()`、`is_ops_admin()` / `is_approver()`；
- 参数错误使用 `validation_error_response(form)`；
- 写操作保持数据库事务，错误响应带清晰 `detail` 与 `code`；
- 上传接口统一用 `request.FILES.get("file")` 并检查空文件；
- 返回新对象时同步更新 `api/serializers.py`。

---

## 15. 调试命令

### 15.1 启动与访问

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS

# 开发服务器（手机访问需要 0.0.0.0）
..\django\Scripts\python.exe manage.py runserver 0.0.0.0:8000

# 或使用 Waitress（HTTP）
..\django\Scripts\python.exe serve.py --host 0.0.0.0 --port 8000

# HTTPS（证书生成方式见 README.md）
..\django\Scripts\python.exe serve.py --host 0.0.0.0 --port 8000 `
    --certfile certs\ecims.crt --keyfile certs\ecims.key

# 如需验证自签名证书
curl -k https://192.168.1.10:8000/api/v1/
```

无认证接口索引：`GET /api/v1/`。

### 15.2 curl 示例

```bash
BASE=http://192.168.1.10:8000

# 登录
TOKEN=$(curl -s -X POST "$BASE/api/v1/auth/login/" \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"你的密码"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['token'])")

# 查询元件
curl "$BASE/api/v1/components/?q=RC0603&page_size=20" \
  -H "Authorization: Bearer $TOKEN"

# 按 UID 扫码
curl "$BASE/api/v1/components/uid/e001a0e7-07c8-400d-863b-22ab15f605ac/" \
  -H "Authorization: Bearer $TOKEN"

# 登记出库
curl -X POST "$BASE/api/v1/components/12/stock/" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"record_type":"OUT","quantity":5,"remark":"产线领用"}'

# 查看该元件流水
curl "$BASE/api/v1/components/12/stock-records/" \
  -H "Authorization: Bearer $TOKEN"
```

### 15.3 PowerShell 示例

```powershell
$BASE = "http://192.168.1.10:8000"

$body = @{ username = "admin"; password = "你的密码" } | ConvertTo-Json
$login = Invoke-RestMethod -Method Post -Uri "$BASE/api/v1/auth/login/" `
    -ContentType "application/json" -Body $body
$token = $login.token
$headers = @{ Authorization = "Bearer $token" }

# 查询元件
Invoke-RestMethod -Uri "$BASE/api/v1/components/?q=RC0603" -Headers $headers

# 扫码查询
Invoke-RestMethod -Uri "$BASE/api/v1/components/uid/$uid/" -Headers $headers

# 创建元件（仓库管理员）
$component = @{
    name = "贴片电阻 4.7kΩ"; model_number = "RC0603-4K7"; category = 2
    mount_type = "SMD"; safety_stock = 20; unit = "个"
    reference_price = "0.0100"; initial_stock = 100
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$BASE/api/v1/components/create/" `
    -Headers $headers -ContentType "application/json" -Body $component
```

---

本文档与代码实现保持同步；若接口行为发生变化，请同时更新
`ECIMS/api/` 对应视图、测试以及本文件。







