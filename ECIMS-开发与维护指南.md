# ECIMS 开发与维护指南

> 项目：电子元件库存管理系统（Django + SQLite + Jinja2 + Bootstrap 5）
> 环境：Python 3.11.5 / Django 5.0 / openpyxl 3.1.5 / dtpweb 2.5
> 最后更新：2026-12-03
>
> 本文档面向后续维护者，说明项目结构、请求链路、数据模型与权限，
> 并给出「新增功能模块」「修改已有模块」的可复制步骤。
> 阅读顺序建议：第 1～4 章了解全貌，第 7 章看本次 UUID 改动，
> 第 8～9 章直接照着做。

---

## 目录

1. [一分钟上手](#1-一分钟上手)
2. [技术栈与目录结构](#2-技术栈与目录结构)
3. [模板与前端机制](#3-模板与前端机制)
4. [路由与权限矩阵](#4-路由与权限矩阵)
5. [数据模型](#5-数据模型)
6. [核心业务规则](#6-核心业务规则)
7. [功能说明：元件 UUID 可手动设置](#7-功能说明元件-uuid-可手动设置)
8. [新增一个功能模块（完整示例）](#8-新增一个功能模块完整示例)
9. [修改已有模块的常见任务](#9-修改已有模块的常见任务)
10. [测试与调试](#10-测试与调试)
11. [常见坑与约定](#11-常见坑与约定)
12. [变更检查清单](#12-变更检查清单)
13. [移动端 API 与二次开发](#13-移动端-api-与二次开发)
14. [附录：常用命令](#14-附录常用命令)

---

## 1. 一分钟上手

项目根目录：`F:\Django_proj\Django_ECIMS`。Django 项目本体在 `ECIMS\` 子目录。

```powershell
cd F:\Django_proj\Django_ECIMS

# 说明：项目自带的虚拟环境叫 django（不是 venv），所有命令都用它执行
.\django\Scripts\python.exe ECIMS\manage.py migrate
.\django\Scripts\python.exe ECIMS\manage.py runserver
# 浏览器打开 http://127.0.0.1:8000/ ，会自动跳到 /components/

# 首次使用请创建管理员（网页端「用户中心」也需要先有超级用户）
.\django\Scripts\python.exe ECIMS\manage.py createsuperuser

# 跑全部测试（349 个用例）
.\django\Scripts\python.exe ECIMS\manage.py test

# 长期/局域网运行：改用 Waitress（默认 0.0.0.0:8000，8 线程）
.\django\Scripts\python.exe ECIMS\serve.py
```

也可以在 `ECIMS\` 目录下执行，命令更短：

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py runserver
```

> ⚠️ 不要直接双击或用系统 Python 运行 `manage.py`：系统 Python 里没有装
> Django 5.0 和 dtpweb，会报 `ModuleNotFoundError`。

---

## 2. 技术栈与目录结构

### 2.1 技术栈

| 层次 | 选型 | 说明 |
| --- | --- | --- |
| Web 框架 | Django 5.0 | 函数视图（FBV）为主，没有用 DRF |
| 数据库 | SQLite | `ECIMS/db.sqlite3`，单文件、无服务 |
| 业务模板 | Jinja2 | 通过 `components.jinja2_env.environment` 配置 |
| 后台模板 | DjangoTemplates | 仅用于 `/admin/` 与表单控件渲染，作为 Jinja2 的回退 |
| 前端 | Bootstrap 5.3 + Bootstrap Icons | 走 jsDelivr CDN，无本地静态文件 |
| Excel 导出 | openpyxl | 导出元件标签清单、打印记录 |
| 标签打印 | dtpweb | 调用本机/局域网标签打印机 |
| 生产服务 | Waitress 3.0 | 多线程 WSGI 服务器；开发调试仍用 `runserver` |

### 2.2 目录结构

```
Django_ECIMS/
├── .git/
├── .gitignore
├── django/                       # 虚拟环境（历史命名，实际是 venv）
│   ├── Scripts/python.exe        # ← 所有 manage.py 命令都用它
│   ├── Lib/site-packages/        # Django、dtpweb、openpyxl、Pillow
│   └── pyvenv.cfg
├── requirements.txt              # 固定版本依赖（含 waitress）
├── ECIMS/                        # Django 项目
│   ├── manage.py
│   ├── serve.py                  # Waitress 启动脚本
│   ├── db.sqlite3                # SQLite 数据库（已纳入版本库）
│   ├── ECIMS/                    # 项目配置
│   │   ├── settings.py           # 应用注册、模板、数据库、打印配置
│   │   ├── urls.py               # 总路由
│   │   ├── asgi.py / wsgi.py
│   │   └── __init__.py
│   ├── accounts/                 # 登录、退出、用户创建、个人中心
│   ├── components/               # 品类、元件、库存流水 + 全局模板与助手
│   │   ├── models.py
│   │   ├── forms.py
│   │   ├── views.py
│   │   ├── urls.py
│   │   ├── admin.py
│   │   ├── jinja2_env.py         # Jinja2 全局函数与过滤器
│   │   ├── services.py           # 新增元件、库存变动服务（网页与 API 共用）
│   │   ├── storage_views.py      # 存放容器 CRUD 与元件分配
│   │   ├── importers.py          # 批量导入解析/模板生成
│   │   ├── jinja2/
│   │   │   ├── base.html         # ★ 全站基模板
│   │   │   ├── components/*.html # 品类/元件页面
│   │   │   └── storage/*.html    # 存放管理页面
│   │   ├── migrations/
│   │   └── tests.py
│   ├── requisitions/             # 入库申请 / 使用申请 / 报损申请
│   │   ├── models.py  forms.py  views.py  urls.py  admin.py  tests.py
│   │   ├── services.py           # 申请提交/审批服务（网页与 API 共用）
│   │   └── jinja2/requisitions/*.html
│   ├── labels/                   # 标签模板、打印、扫码、Excel 导出
│   │   ├── models.py  forms.py  views.py  urls.py  admin.py
│   │   ├── services.py           # 版面计算 + dtpweb 打印封装
│   │   ├── queries.py            # 元件/打印记录筛选（网页与 API 共用）
│   │   ├── exports.py            # openpyxl 导出
│   │   ├── tests.py
│   │   └── jinja2/labels/*.html
│   ├── boms/                     # BOM 导入与缺口分析
│   │   ├── models.py             # Bom / BomItem
│   │   ├── importers.py          # xlsx/csv 解析、匹配、模板
│   │   ├── xml_importers.py      # XML 结构识别与字段映射
│   │   ├── services.py           # 缺口分析
│   │   ├── views.py  urls.py  admin.py  tests.py
│   │   └── jinja2/boms/*.html
│   ├── assistant/                # AI 库存助手
│   │   ├── models.py  forms.py   # 每个用户的 AI 接口配置
│   │   ├── services.py           # 库存上下文 + OpenAI 兼容接口调用
│   │   ├── views.py  urls.py  tests.py
│   │   └── jinja2/assistant/*.html
│   └── api/                      # 移动端 JSON API（/api/v1/）
│       ├── models.py             # ApiToken 访问令牌
│       ├── auth.py               # Bearer Token 校验
│       ├── utils.py              # JSON/分页/错误响应工具
│       ├── component_views.py    # 品类、元件、库存接口
│       ├── requisition_views.py  # 申请单接口
│       ├── label_views.py        # 标签模板/打印/导出接口
│       ├── bom_views.py          # BOM 导入/分析接口
│       ├── ai_views.py           # AI 对话接口
│       ├── serializers.py        # JSON 输出结构
│       ├── views.py  urls.py
│       ├── migrations/
│       └── tests.py
└── ECIMS-开发与维护指南.md        # 本文档
```

> 移动端接口的完整说明见 [ECIMS-移动端API文档.md](ECIMS-移动端API文档.md)。

### 2.3 应用职责

| 应用 | 职责 | 关键入口 |
| --- | --- | --- |
| `accounts` | 登录 / 退出 / 创建用户 / 个人中心 | `/accounts/login/`、`/accounts/dashboard/` |
| `components` | 品类树、元件档案、库存流水、存放容器；**全站基模板与 Jinja2 助手也放在这里** | `/components/`、`/components/storage/` |
| `requisitions` | 入库申请、使用申请、报损申请的提交与审批 | `/requisitions/inbound/` 等 |
| `labels` | 标签模板维护、预览、批量打印、扫码查询、Excel 导出 | `/labels/` |
| `boms` | BOM 导入、保存、与当前库存对比、缺口/补货建议 | `/boms/` |
| `assistant` | AI 库存分析对话、AI 辅助添加元件；每个账户独立配置自己的 AI 接口 | `/assistant/`、`/assistant/settings/`、`/assistant/add-component/` |
| `api` | 移动端 JSON API：登录、用户、品类/元件 CRUD、申请审批、标签打印/导出、BOM、AI | `/api/v1/` |

> 新增应用时不要忘记在 `ECIMS/settings.py` 的 `INSTALLED_APPS` 中注册，
> 模板放进 `<app>/jinja2/<app>/` 目录（详见第 8 章）。

---

## 3. 模板与前端机制

### 3.1 双模板后端

`ECIMS/settings.py` 中 `TEMPLATES` 配置了两个后端，**Jinja2 在前**：

```python
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.jinja2.Jinja2",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "environment": "components.jinja2_env.environment",
            "context_processors": [...],
        },
    },
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": [...]},
    },
]
```

- 业务页面调用 `render(request, "components/xxx.html")` 时优先由 Jinja2 渲染；
- Jinja2 找不到模板时自动回退到 DjangoTemplates（admin、表单 widget 用）；
- `APP_DIRS=True` 表示每个应用的 `jinja2/` 目录都会被搜索，因此
  `components/jinja2/base.html` 可以被所有应用继承。

### 3.2 基模板与导航

- 全站基模板：`ECIMS/components/jinja2/base.html`
- 顶部栏、左侧导航、消息提示（`messages`）都在这里；
- 新增功能入口时，在 `base.html` 的 `<aside class="sidebar">` 中加 `<li>`；
- 页面通过 `{% extends "base.html" %}` 继承，并覆盖：

| 块 | 用途 |
| --- | --- |
| `title` | 浏览器标题 |
| `content` | 页面主体 |
| `extra_head` | 额外 CSS（可选） |
| `extra_js` | 额外 JS（可选） |

导航高亮使用 `nav_active()`，支持视图名前缀匹配：

```html
<a class="nav-link {{ nav_active('components:component') }}"
   href="{{ url('components:component_list') }}">元件管理</a>
<!-- 同时命中 component_list / component_detail / component_create / ... -->
```

### 3.3 模板助手（`components/jinja2_env.py`）

| 函数 | 用法 | 说明 |
| --- | --- | --- |
| `url(name, *args)` | `{{ url('components:component_detail', c.pk) }}` | Jinja2 没有 `{% url %}`，统一用它 |
| `static(path)` | `{{ static('img/logo.png') }}` | 静态文件 URL |
| `stock_badge(c)` | `{{ stock_badge(component) }}` | 库存徽章，低于安全库存显示红色 |
| `record_type_badge(r)` | `{{ record_type_badge(record) }}` | 入库/出库/盘点/退料徽章 |
| `querystring(**kwargs)` | `{{ querystring(page=page_obj.next_page_number()) }}` | 保留当前 GET 参数，只改指定项 |
| `nav_active(*names)` | `{{ nav_active('labels:home') }}` | 导航高亮 |
| `date` / `floatformat` / `linebreaksbr` | `{{ dt\|date("Y-m-d H:i") }}` | 沿用 Django 过滤器 |

### 3.4 表单渲染约定

- 表单字段统一由 `components/jinja2/components/_form_field.html` 的
  `form_field` 宏渲染（label、必填星号、帮助文本、错误信息）；
- 其他应用也可以直接导入：

```html
{% from "components/_form_field.html" import form_field %}
...
{{ form_field(form.name) }}
```

- CSRF：Jinja2 模板必须写 `{{ csrf_input }}`，**不是** `{% csrf_token %}`；
- 表单样式：各应用 `forms.py` 中的 Bootstrap 样式 Mixin（`BootstrapFormMixin`
  / `BootstrapMixin`）会自动给字段加 `form-control` / `form-select` /
  `form-check-input`；
- 每个应用的模板目录都包含应用名子目录，避免同名冲突：
  `components/jinja2/components/`、`labels/jinja2/labels/`。

### 3.5 静态文件

当前页面所有 CSS/JS 都走 CDN（`base.html`），项目里**没有** `static/` 目录，
也没有配置 `STATICFILES_DIRS`。如果需要放本地图片/JS：

1. 在 `ECIMS/` 下新建 `static/`；
2. `settings.py` 加 `STATICFILES_DIRS = [BASE_DIR / "static"]`；
3. 模板用 `{{ static('...') }}` 引用；
4. 生产环境需先配置 `STATIC_ROOT`，再执行 `collectstatic`（开发阶段
   `runserver` 会自动处理）。

---

## 4. 路由与权限矩阵

总路由在 `ECIMS/ECIMS/urls.py`：根路径 `/` 重定向到元件列表。
各应用有自己的 `app_name`，模板里必须带命名空间，如 `components:component_list`。

### 4.1 accounts

| 方法 | 路径 | 视图名 | 访问要求 |
| --- | --- | --- | --- |
| GET/POST | `/accounts/login/` | `accounts:login` | 公开 |
| POST | `/accounts/logout/` | `accounts:logout` | 公开（仅 POST） |
| GET | `/accounts/dashboard/` | `accounts:dashboard` | 登录 |
| GET/POST | `/accounts/users/create/` | `accounts:user_create` | 公开（当前实现未加 `login_required`） |
| GET/POST | `/accounts/users/create-superuser/` | `accounts:superuser_create` | 登录 + 超级用户 |

### 4.2 components

| 方法 | 路径 | 视图名 | 访问要求 |
| --- | --- | --- | --- |
| GET | `/components/` | `components:component_list` | 登录；`?view=grid` 使用网格视图 |
| GET | `/components/dashboard/` | `components:dashboard` | 登录；库存图表 |
| GET/POST | `/components/create/` | `components:component_create` | 登录 + **超级用户** |
| GET/POST | `/components/import/` | `components:component_import` | 登录 + **超级用户** |
| GET/POST | `/components/import/prices/` | `components:component_price_import` | 登录 + **超级用户**；按 UID 更新单价 |
| GET | `/components/import/prices/template/` | `components:component_price_import_template` | 登录 + **超级用户** |
| GET | `/components/import/template/` | `components:component_import_template` | 登录 + **超级用户** |
| POST | `/components/bulk-delete/` | `components:component_bulk_delete` | 登录（批量硬删除） |
| GET | `/components/<int:pk>/` | `components:component_detail` | 登录 |
| GET/POST | `/components/<int:pk>/edit/` | `components:component_edit` | 登录 |
| GET/POST | `/components/<int:pk>/delete/` | `components:component_delete` | 登录（硬删除，流水级联删除） |
| POST | `/components/<int:pk>/stock/` | `components:component_stock` | 登录 |
| POST | `/components/<int:pk>/price/` | `components:component_price` | 登录；列表内联修改参考单价 |
| GET | `/components/categories/` | `components:category_list` | 登录 |
| GET | `/components/categories/tree/` | `components:category_tree` | 登录；树状展示与增删改入口 |
| GET | `/components/categories/search/` | `components:category_search` | 登录；品类自动补全 JSON |
| GET/POST | `/components/categories/create/` | `components:category_create` | 登录 + **超级用户**（编码自动生成） |
| GET/POST | `/components/categories/bulk-create/` | `components:category_bulk_create` | 登录 + **超级用户**（批量新增子品类） |
| GET | `/components/categories/<int:pk>/` | `components:category_detail` | 登录 |
| GET/POST | `/components/categories/<int:pk>/edit/` | `components:category_edit` | 登录 |
| GET/POST | `/components/categories/<int:pk>/delete/` | `components:category_delete` | 登录（硬删除；子品类/元件非空时阻止） |
| GET | `/components/storage/` | `components:storage_workspace` | 登录；存放管理 |
| GET | `/components/storage/search/` | `components:storage_container_search` | 登录；容器自动补全 JSON |
| POST | `/components/storage/assign/` | `components:storage_assign` | 登录；移入/移出元件 |
| GET | `/components/storage/<int:pk>/export/` | `components:storage_export` | 登录；导出容器存放清单 xlsx |
| GET | `/components/storage/export/` | `components:storage_export_all` | 登录；导出全部容器汇总与元件 |
| GET | `/components/storage/containers/` | `components:storage_container_list` | 登录；容器 CRUD |
| GET/POST | `/components/storage/containers/create/` | `components:storage_container_create` | 登录 |
| GET/POST | `/components/storage/containers/<int:pk>/edit/` | `components:storage_container_edit` | 登录 |
| GET/POST | `/components/storage/containers/<int:pk>/delete/` | `components:storage_container_delete` | 登录 |

### 4.3 requisitions

| 方法 | 路径 | 视图名 | 访问要求 |
| --- | --- | --- | --- |
| GET/POST | `/requisitions/inbound/` | `requisitions:inbound` | 登录 |
| GET/POST | `/requisitions/outbound/` | `requisitions:outbound` | 登录 |
| GET/POST | `/requisitions/damage/` | `requisitions:damage` | 登录 |
| POST | `/requisitions/cancel/<kind>/<int:pk>/` | `requisitions:cancel` | 登录 + 仅本人 |
| POST | `/requisitions/review/<kind>/<int:pk>/` | `requisitions:review` | 登录 + `is_staff` 或 `is_superuser` |

`kind` 取 `inbound` / `outbound` / `damage`。非审批人只能看到自己的申请。

### 4.4 labels

| 方法 | 路径 | 视图名 | 访问要求 |
| --- | --- | --- | --- |
| GET | `/labels/` | `labels:home` | 登录 |
| GET | `/labels/list/` | `labels:list` | 登录；导出/打印列表 |
| POST | `/labels/list/add/` | `labels:list_add` | 登录；加入列表 |
| POST | `/labels/list/remove/` | `labels:list_remove` | 登录；移出列表 |
| POST | `/labels/list/clear/` | `labels:list_clear` | 登录；清空列表 |
| GET/POST | `/labels/export/components/` | `labels:export_components` | 登录；`layout=dual` 双联，POST 可导出勾选元件 |
| POST | `/labels/print/` | `labels:print` | 登录 |
| GET | `/labels/printers/` | `labels:printers` | 登录（返回 JSON） |
| GET | `/labels/history/` | `labels:history` | 登录（普通用户仅本人记录） |
| GET | `/labels/history/export/` | `labels:export_history` | 登录 |
| GET | `/labels/templates/` | `labels:template_list` | 登录 |
| GET/POST | `/labels/templates/new/` | `labels:template_create` | 登录 + **超级用户** |
| GET/POST | `/labels/templates/<int:pk>/edit/` | `labels:template_edit` | 登录 + **超级用户** |
| POST | `/labels/templates/<int:pk>/toggle/` | `labels:template_toggle` | 登录 + **超级用户** |
| GET | `/labels/preview/<int:pk>/` | `labels:preview` | 登录 |
| GET | `/labels/scan/<uuid:uid>/` | `labels:scan` | 登录（手机扫码后按 UID 定位元件） |

### 4.5 admin

| 路径 | 说明 |
| --- | --- |
| `/admin/` | Django 后台，可维护全部模型；标签打印记录只读、不可手工新增 |

### 4.6 权限写法约定

```python
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

@login_required                       # 先保证登录
def some_view(request):
    if not request.user.is_superuser: # 再判角色
        raise PermissionDenied("只有超级用户可以……")
```

判断审批人用 `user.is_staff or user.is_superuser`（见 `requisitions/views.py::_is_approver`）。

### 4.7 移动端 API

`/api/v1/` 是给移动端、第三方客户端使用的 JSON API（与网页共用模型和库存
规则）。除接口索引和登录外，都需要请求头：

```
Authorization: Bearer <token>
```

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/` | 接口索引 |
| POST | `/api/v1/auth/login/` | 登录换取 token |
| POST | `/api/v1/auth/logout/` | 吊销当前 token |
| GET | `/api/v1/auth/me/` | 当前用户 |
| GET | `/api/v1/dashboard/` | 个人中心概览 |
| GET/POST | `/api/v1/users/` | 用户列表 / 创建普通用户（超级用户） |
| POST | `/api/v1/users/superuser/` | 创建超级用户（超级用户） |
| GET | `/api/v1/categories/` | 品类列表 |
| POST | `/api/v1/categories/create/` | 新增品类 |
| POST | `/api/v1/categories/bulk-create/` | 批量新增子品类 |
| GET | `/api/v1/categories/<id>/` | 品类详情（子类 + 元件） |
| PUT/PATCH/POST | `/api/v1/categories/<id>/edit/` | 编辑品类 |
| POST/DELETE | `/api/v1/categories/<id>/delete/` | 删除品类（需先清空子品类/元件） |
| GET | `/api/v1/components/` | 元件列表/搜索（支持 UUID） |
| POST | `/api/v1/components/create/` | 新增元件（含初始入库/附件） |
| POST | `/api/v1/components/import/` | 批量导入元件（xlsx/csv） |
| GET | `/api/v1/components/import/template/` | 下载导入模板 |
| POST/DELETE | `/api/v1/components/bulk-delete/` | 批量删除元件 |
| GET | `/api/v1/components/<id>/` | 元件详情 + 最近流水 |
| PUT/PATCH/POST | `/api/v1/components/<id>/edit/` | 编辑元件 |
| POST/DELETE | `/api/v1/components/<id>/delete/` | 删除元件 |
| GET | `/api/v1/components/uid/<uuid>/` | 按 UUID 查询（扫码） |
| GET | `/api/v1/components/<id>/stock-records/` | 库存流水分页 |
| POST | `/api/v1/components/<id>/stock/` | 登记出入库/盘点 |
| GET/POST | `/api/v1/requisitions/<kind>/` | 申请列表 / 提交申请 |
| GET | `/api/v1/requisitions/<kind>/<id>/` | 申请详情 |
| POST | `/api/v1/requisitions/<kind>/<id>/cancel/` | 取消自己的待审批申请 |
| POST | `/api/v1/requisitions/<kind>/<id>/review/` | 审批通过/驳回 |
| GET | `/api/v1/labels/printers/` | 打印机检测 |
| GET | `/api/v1/labels/templates/` | 模板列表 |
| POST | `/api/v1/labels/templates/create/` | 新增模板 |
| GET | `/api/v1/labels/templates/<id>/` | 模板详情 |
| PUT/PATCH/POST | `/api/v1/labels/templates/<id>/edit/` | 编辑模板 |
| POST | `/api/v1/labels/templates/<id>/toggle/` | 启用/停用模板 |
| POST | `/api/v1/labels/print/` | 提交标签打印 |
| GET | `/api/v1/labels/history/` | 打印记录 |
| GET | `/api/v1/labels/export/components/` | 导出元件清单 xlsx |
| GET | `/api/v1/labels/history/export/` | 导出打印记录 xlsx |
| GET | `/api/v1/components/<id>/label-preview/` | 标签预览数据 |
| GET | `/api/v1/boms/` | BOM 列表 |
| POST | `/api/v1/boms/import/` | 导入 BOM（xlsx/csv） |
| POST | `/api/v1/boms/import/xml/preview/` | 解析 XML、返回建议映射 |
| POST | `/api/v1/boms/import/xml/` | 按自定义映射导入 XML BOM |
| GET | `/api/v1/boms/import/template/` | 下载 BOM 模板 |
| GET | `/api/v1/boms/<id>/` | BOM 缺口分析 |
| POST/DELETE | `/api/v1/boms/<id>/delete/` | 删除 BOM |
| POST | `/api/v1/ai/chat/` | AI 库存分析对话 |
| GET/POST | `/api/v1/ai/config/` | 查看/修改自己的 AI 配置 |

完整的请求/响应示例、错误码和移动端接入建议见
[ECIMS-移动端API文档.md](ECIMS-移动端API文档.md)，实现思路见第 13 章。

### 4.8 BOM 与 AI

| 方法 | 路径 | 视图名 | 访问要求 |
| --- | --- | --- | --- |
| GET | `/boms/` | `boms:bom_list` | 登录 |
| GET/POST | `/boms/import/` | `boms:bom_import` | 登录 |
| POST | `/boms/import/xml/` | `boms:bom_import_xml` | 登录 |
| GET | `/boms/import/template/` | `boms:bom_import_template` | 登录 |
| GET | `/boms/<int:pk>/` | `boms:bom_detail` | 登录 |
| POST | `/boms/<int:pk>/delete/` | `boms:bom_delete` | 登录 + 创建人/超级用户 |
| GET/POST | `/assistant/` | `assistant:chat` | 登录 |
| GET/POST | `/assistant/settings/` | `assistant:settings` | 登录（仅自己的配置） |
| GET/POST | `/assistant/add-component/` | `assistant:add_component` | 登录 + 超级用户；AI 草稿确认后添加 |

---

## 5. 数据模型

所有模型都定义了 `verbose_name`、`Meta.ordering` 和中文注释。修改字段后务必
执行 `makemigrations` + `migrate`（步骤见第 9 章）。

### 5.1 Category（品类）

`ECIMS/components/models.py`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `name` | CharField(100) | 品类名称 |
| `code` | CharField(50, unique, editable=False) | 系统自动生成的唯一 ID（`CAT-` + UUID），创建后不可修改 |
| `parent` | FK(self, null) | 上级品类，支持多级树 |
| `description` | TextField | 描述 |
| `is_active` | Boolean | 启用；历史兼容字段，删除为硬删除 |
| `created_at` / `updated_at` | DateTime | 审计 |

- 约束：同一父级下名称唯一（`unique_category_name_per_parent`）；
- 属性 `full_path`：返回 `电阻/贴片电阻/0603`；
- 列表按 `code, name` 排序。

### 5.2 Component（元件）

| 分组 | 字段 |
| --- | --- |
| 唯一标识 | `uid`（UUID，唯一；新增可填，留空自动生成，编辑只读） |
| 基本信息 | `name`、`model_number`、`category`(FK, PROTECT)、`manufacturer`、`description` |
| 规格 | `package`、`mount_type`(SMD/THT/OTHER)、`value`、`tolerance`、`voltage_rating`、`power_rating`、`extra_specs`(JSON) |
| 库存冗余 | `stock_quantity`、`safety_stock`、`unit`（**以 StockRecord 为准**） |
| 位置/批次 | `storage_location`、`batch_number` |
| 采购 | `reference_price`、`supplier` |
| 附件/状态 | `datasheet`、`image`、`is_active` |
| 审计 | `created_by`、`created_at`、`updated_at` |

- 约束：`(model_number, manufacturer)` 唯一（`unique_component_model_manufacturer`）；
- 索引：`(category, is_active)`、`model_number`、`package`；
- 属性 `is_low_stock`：`stock_quantity <= safety_stock`；
- `stock_quantity` 是冗余字段，只能通过库存流水相关代码更新（见 6.1）。

### 5.3 StockRecord（出入库流水）

库存变动的唯一真实来源。

| 字段 | 说明 |
| --- | --- |
| `component` | 关联元件，级联删除 |
| `record_type` | `IN` 入库 / `OUT` 出库 / `ADJUST` 盘点调整 / `RETURN` 退料 |
| `quantity` | **带符号**：入库/退料为正，出库为负；盘点可正可负 |
| `quantity_after` | 变动后库存快照 |
| `unit_price`、`batch_number`、`storage_location` | 本次变动快照 |
| `source_type` / `source_id` | 来源单类型与 ID，如 `outbound_apply` + 申请 ID |
| `remark`、`operator`、`created_at` | 备注、操作人、时间 |

### 5.4 申请单（requisitions）

`BaseApply` 是抽象基类，三个子类共用申请编号、申请人、状态、审批人等字段。

| 模型 | 额外字段 | 说明 |
| --- | --- | --- |
| `InboundApply` | `reason`、`custom_name`、`custom_model` | 入库申请；可不选库内元件，改为自定义名称 |
| `OutboundApply` | `purpose` | 使用（出库）申请 |
| `DamageApply` | `reason`、`related_outbound` | 报损申请；关联一条已通过的使用申请，元件和数量自动带出 |

关键字段：

- `apply_no`：业务编号，如 `IN-20261202-0001`，`unique`、`editable=False`；
  `BaseApply.save()` 自动生成，带 5 次重试兜底；
- `status`：`pending` 待审批 / `approved` 已通过 / `rejected` 已驳回 / `canceled` 已取消；
- `reviewer`、`review_note`、`reviewed_at`：审批信息；
- `_display_no()`：报损单优先展示关联使用申请的编号。

### 5.5 标签（labels）

`LabelTemplate`：一张标签的完整版面配置。

- 尺寸：`width_mm`、`height_mm`、`margin_mm`、`line_spacing_mm`、`font_scale`；
- 二维码：`include_qr`、`qr_content`（`uid` / `model` / `name_model`）、
  `qr_size_mm`、`qr_position`；
- 纸张：`gap_type`、`gap_mm`；
- 打印字段开关：`show_value`、`show_package`、`show_stock`、`show_location`、
  `show_batch`、`show_manufacturer`、`show_category`（名称与型号始终打印）；
- 默认：`default_copies`、`is_default`（条件唯一约束，`save()` 会先取消其它默认）、
  `is_active`。

`LabelPrintRecord`：每次打印按元件落一条记录，保存元件名称/型号/UID 快照，
即使元件后来被删除仍可追溯。`batch_id` 标识同一次提交。

### 5.6 ApiToken（API 访问令牌）

`ECIMS/api/models.py`

| 字段 | 说明 |
| --- | --- |
| `user` | 令牌所属用户，级联删除 |
| `key_hash` | 令牌的 SHA-256 摘要（明文只在登录响应返回一次，唯一） |
| `created_at` / `last_used_at` | 创建时间、最近调用时间 |
| `expires_at` | 过期时间；`settings.API_TOKEN_TTL_DAYS` 控制，0 表示不过期 |

- 登录 `POST /api/v1/auth/login/` 时颁发；
- 退出登录删除当前记录，即吊销；
- 后台「API 访问令牌」只读展示，可手工删除吊销；
- 判断逻辑在 `api/auth.py::get_request_token()`。

### 5.7 迁移文件

| 应用 | 当前迁移 |
| --- | --- |
| components | `0001_initial` → `0002_component_uid` → `0003_alter_component_uid` → `0004_alter_category_options_alter_category_code` → `0005_storagecontainer_component_storage_container` |
| requisitions | `0001_initial` → `0002_…` → `0003_…` → `0004_damageapply_related_outbound` |
| labels | `0001_initial` → `0002_…gap…` |
| boms | `0001_initial`（Bom / BomItem）→ `0002_bom_mapping_bom_source_format` |
| assistant | `0001_initial`（AIUserConfig） |
| api | `0001_initial`（ApiToken） |

`0003_alter_component_uid` 只是把 `uid` 的表单属性（可编辑、可留空、帮助文本）
同步到迁移状态，**不改变数据库列**；仍建议执行一次 `migrate` 记录状态。

`0004_alter_category_options_alter_category_code` 把品类编码改为系统生成
唯一 ID，并通过数据迁移把历史品类的旧编码全部替换为 `CAT-...`。

### 5.8 BOM（boms）

`ECIMS/boms/models.py`

| 模型 | 字段/说明 |
| --- | --- |
| `Bom` | `name`、`description`、`source_name`、`source_format`、`mapping`、`created_by`、`created_at`、`updated_at` |
| `BomItem` | `bom`、`component`（可空）、`raw_name`、`raw_model`、`manufacturer`、`quantity`、`reference`、`remark` |

- 导入 BOM 后按型号/制造商/UID 匹配库内元件；
- 支持 `.xlsx`、`.csv`、`.xml`；XML 由用户配置行节点与字段路径；
- 匹配不到的行保留 `component=None`，详情页单独列出；
- `component` 为 `SET_NULL`，元件硬删除后 BOM 仍保留原始型号与数量；
- 缺口分析在 `boms/services.py::analyze_bom()`：需求、库存、缺口、
  建议补货量（需求 + 安全库存 - 库存）。

### 5.9 AIUserConfig（AI 接口配置）

`ECIMS/assistant/models.py`

| 字段 | 说明 |
| --- | --- |
| `user` | 一对一关联用户，每个账户一份配置 |
| `api_base_url` | OpenAI 兼容接口地址，如 `https://api.deepseek.com/v1` |
| `api_key` | 该用户自己的密钥；需要可逆保存才能调用接口 |
| `model` / `temperature` / `max_tokens` / `timeout` | 模型与调用参数 |
| `is_active` | 是否启用 |

- 页面 `/assistant/settings/` 只能修改自己的配置；
- API Key 不回显，也不通过 API 返回；留空保存表示保持原值；
- 密钥以明文存储在 `db.sqlite3`，请限制数据库文件访问权限。

### 5.10 StorageContainer（存放容器）

`ECIMS/components/models.py`

| 字段 | 说明 |
| --- | --- |
| `uid` | 唯一 UUID；留空自动生成，可手动填写 |
| `name` | 容器名称，唯一 |
| `storage_grid` | 存储格，如 `A柜-3层-05格` |
| `description` | 描述 |
| `created_by` / `created_at` / `updated_at` | 审计字段 |

- `Component.storage_container` 外键（`SET_NULL`）记录元件所在容器；
- 分配/移出时同步维护 `Component.storage_location`；
- 删除容器不会删除元件，只把元件移出容器；
- 容器 CRUD 页面：`/components/storage/containers/`。

---

## 6. 核心业务规则

### 6.1 库存只走流水

`Component.stock_quantity` 是为查询方便保留的冗余字段，真实数据以
`StockRecord` 为准。目前有三类入口会修改它：

1. **新增元件**（`components/views.py::component_create`）：
   表单里的「初始入库数量」> 0 时创建一条 `IN` 流水，并同步库存；
2. **登记出入库**（网页 `components/views.py::component_stock` 与移动端
   `api/views.py::component_stock`）：两者共用
   `components/services.py::register_stock_movement()`，由它统一做
   `transaction.atomic()` + `select_for_update()` 锁行、校验扣减后不为负、
   写 `StockRecord` 并更新 `stock_quantity`；
3. **审批通过**（`requisitions/views.py::review_apply`）：
   入库申请 `+quantity`（IN）、使用申请 `-quantity`（OUT）、
   报损申请 `-quantity`（ADJUST），同样加锁校验。

> 新增任何库存变动功能时，必须沿用「事务 + 锁行 + 写流水 + 同步冗余字段」的
> 模式，优先复用 `register_stock_movement()`，不要直接改 `stock_quantity`，
> 否则库存与流水会对不上。

### 6.2 申请单流转

```
申请人提交 ──> pending ──审批通过──> approved（同时变更库存、写 StockRecord）
                    │
                    ├──审批驳回──> rejected
                    └──本人取消──> canceled（仅 pending 可取消）
```

- 非审批人只能看到自己的申请；
- 只有 `pending` 状态可以取消/审批，重复操作会给出提示；
- 入库申请若没选库内元件：审批通过时先按 `custom_name` / `custom_model`
  自动建档，品类取第一个启用品类（品类编码已改为自动生成，不再依赖
  `code="TEMP"`）；
- 报损申请在提交时就会校验：关联的使用申请必须已通过、元件一致、
  报损数量不能超过原申请数量，且当前库存足够扣减。

### 6.3 标签打印流程

```
/labels/ 筛选元件 → 勾选 → 选择模板/份数/打印机 → POST /labels/print/
   → services.list_printers() 检测 dtpweb + 打印机
   → services.print_labels() 逐个元件 build_label_layout() 并绘制
   → 每个元件写一条 LabelPrintRecord（同一 batch_id）
```

- 预览 `/labels/preview/<pk>/` 与真实打印共用 `build_label_layout()`，
  所以「预览看到什么，打印就是什么」；
- 单次最多 `MAX_LABELS = 500` 张，每元件最多 `MAX_COPIES = 100` 份；
- 二维码内容选 `uid` 时，扫码打开 `/labels/scan/<uuid>/` 定位元件；
- 纸张间隔 `gap_mm > 0` 时会走 dtpweb 的 JSON 模式（`gapLength`）；
- 打印助手未启动、打印机离线等异常都会转成页面提示，不会 500；
- dtpweb SDK 内部的调试 `print` 已在 `labels/services.py` 中屏蔽，
  避免刷屏服务端日志。

`settings.py` 中的打印相关配置：

| 配置 | 说明 |
| --- | --- |
| `DTPWEB_IP` | 打印助手所在电脑的 IP；留空表示本机 `127.0.0.1` |
| `DTPWEB_DEFAULT_PRINTER` | 默认打印机名称（与 Windows 设备名一致）；留空取第一台 |
| `DTPWEB_DRY_RUN` | 演示模式：`True` 时不调用真实打印助手，只记录结果，适合无打印机开发 |

### 6.4 删除策略

`Category` 的「删除」是**直接从数据库移除**（硬删除）；`Component` 的「删除」也是
**直接从数据库移除**：

- 品类下存在子品类或元件时，删除会被阻止，页面/API 会提示先处理；
- 品类删除后编码释放，重新创建会得到新的 `CAT-...` 编码；
- 元件删除后，其 `StockRecord` 流水会级联删除，标签打印记录保留快照
  （`component` 置空）；
- 若元件已被入库/使用/报损申请引用（`BaseApply.component` 为 `PROTECT`），
  删除会被阻止，页面/API 会提示先处理申请单。

### 6.5 审计与统计

- 元件详情页展示创建人、创建/更新时间、最近 20 条流水；
- 列表页顶部显示总数与低库存数量；
- 标签打印记录保留操作人、模板、打印机、结果信息。

### 6.6 BOM 缺口分析

- 导入 BOM 后按以下顺序匹配库内元件：
  1. `UID` 精确匹配；
  2. `型号/料号 + 制造商`；
  3. 无制造商时，型号在库内唯一才匹配。
- 未匹配行保留在 BOM 中，不会阻止导入；
- 支持 XML：用户选择行节点并把系统字段映射到 XML 路径
  （子节点、嵌套路径或 `@属性`），映射保存在 `Bom.mapping`；
- 同一元件的多行 BOM 会聚合需求数量；
- 缺口 = max(BOM 需求 - 当前库存, 0)；
- 建议补货量 = max(BOM 需求 + 安全库存 - 当前库存, 0)；
- 状态：`shortage` 缺货 / `below_safety` 库存够 BOM 但低于安全库存 /
  `ok` 充足。

### 6.7 AI 库存助手

- 使用 OpenAI 兼容的 Chat Completions 接口；
- **每个账户独立配置**：`assistant.models.AIUserConfig`（一对一），
  在 `/assistant/settings/` 修改自己的接口地址、API Key、模型、
  温度、最大输出和超时；
- API Key 只保存在服务端数据库，页面不回显，也不会通过 API 返回；
- 页面 `/assistant/` 支持多轮对话，历史保存在 session（最多 20 条）；
- 每次请求附加：启用元件总数、低库存元件（最多 50 条）、最近 3 个
  BOM 的缺口；
- API `POST /api/v1/ai/chat/`，body 为 `{"message": "...", "history": [...]}`；
  配置接口 `GET/POST /api/v1/ai/config/`；
- 库存数据会发送到该用户配置的外部 AI 服务，部署前需确认数据合规；
- 未配置时页面与 API 都会给出明确提示，不影响其它功能。

---

## 7. 功能说明：元件 UUID 可手动设置

### 7.1 需求与行为

新增元件时，`uid`（唯一标识符ID）可以手动填写；留空则自动分配一个
UUID4。创建后该值只读，避免已经打印到标签上的二维码/扫码链接失效。

| 场景 | 行为 |
| --- | --- |
| 新增页面，UUID 留空 | 保存时自动生成 UUID4 |
| 新增页面，手动填写合法且未被占用的 UUID | 按填写值保存 |
| 手动填写已存在的 UUID | 表单报错「具有 唯一标识符ID 的 元件 已存在」，不落库 |
| 手动填写非法字符串 | 表单报错「输入一个有效的 UUID」 |
| 编辑已有元件 | 输入框禁用、只读展示，POST 的值被忽略，UID 不变 |
| admin 新增 | 同样可手动填 / 留空自动生成 |
| admin 编辑 | 只读 |
| 脚本 / shell / 数据导入 | `Component.objects.create(...)` 不传 uid 自动生成；显式传值需合法且唯一 |

### 7.2 改动点

| 文件 | 改动 |
| --- | --- |
| `components/models.py` | `uid` 改为 `editable=True, blank=True`，保留 `default=uuid.uuid4, unique=True`；新增 `Component.save()` 兜底：`uid` 为空时补 `uuid4()` |
| `components/forms.py` | `Meta.fields` 加入 `"uid"`；设置占位符；编辑时 `disabled=True`；区分新增/编辑的帮助文本 |
| `components/jinja2/components/component_form.html` | 「基本信息」卡片顶部渲染 `form_field(form.uid)` |
| `components/admin.py` | 新增 `ComponentAdminForm`（新增页 UID 初始为空）和 `get_readonly_fields()`：新增页可填，编辑页只读；`uid` 从固定只读列表中移除 |
| `components/migrations/0003_alter_component_uid.py` | 同步字段属性 |
| `components/tests.py` | 新增 8 个用例：表单暴露字段、留空自动生成、手填保存、重复/非法拒绝、编辑不可改、页面渲染、视图保存（含 2 个视图级用例） |

模型兜底逻辑（任何入口都生效）：

```python
def save(self, *args, **kwargs):
    """兜底：任何入口（表单、admin、脚本导入）留空 UID 都自动分配。"""
    if not self.uid:
        self.uid = uuid.uuid4()
    super().save(*args, **kwargs)
```

表单编辑态只读：

```python
if self.instance.pk:
    # UID 已用于标签二维码、打印记录与扫码链接，创建后只读展示
    self.fields["uid"].disabled = True
    self.fields["uid"].help_text = "创建后不可修改；用于标签二维码与扫码查询"
```

### 7.3 为什么编辑时不允许改

`uid` 已经出现在：

- 标签二维码内容（`LabelTemplate.qr_content="uid"`）；
- 标签打印记录快照（`LabelPrintRecord.component_uid`）；
- 扫码链接 `/labels/scan/<uuid>/`；
- Excel 导出（「元件UID」列）。

如果允许随意修改，已经贴在物料盒上的标签会扫不到对应元件。
如确需修改（例如录错），有两种做法：

1. **临时放开**：删除 `ComponentForm.__init__` 里的 `disabled=True`，
   并把 `ComponentAdmin.get_readonly_fields()` 中编辑态追加 `uid` 的逻辑去掉，
   改完再恢复；
2. **更正单个**：在 `manage.py shell` 中直接改（不经过表单）：

```python
from components.models import Component
c = Component.objects.get(model_number="RC0603-10K")
c.uid = "12345678-1234-5678-1234-567812345678"
c.save(update_fields=["uid"])
```

> 改完记得重新打印该元件的标签，否则旧标签仍指向旧 UID。

### 7.4 如果外部系统用的不是 UUID 格式

`uid` 是 `UUIDField`，数据库/表单只接受标准 UUID（8-4-4-4-12 十六进制）。
如果外部标签上的编码是 `A-001` 这类自定义字符串，**不要**直接改
`UUIDField` 的格式，建议新增一个独立字段保存外部编码：

```python
external_code = models.CharField("外部编码", max_length=64, blank=True, db_index=True)
```

然后：

1. `makemigrations components` + `migrate`；
2. `ComponentForm.Meta.fields` 加入 `"external_code"`；
3. 表单、详情页、导出列、admin 中补充展示；
4. 若扫码要识别外部编码，在 `labels/views.py::scan_component` 里同时按
   `external_code` 查询（注意两条记录重复时的处理）。

这样既保留 UID 的全局唯一性，也能兼容外部编码。

### 7.5 通过 UUID 查询元件

「元件管理」和「标签打印」两个页面的关键字搜索都支持 UUID：

- 直接粘贴标准格式（`e001a0e7-07c8-400d-863b-22ab15f605ac`）即可精确命中；
- 也接受 32 位无横线格式（`e001a0e707c8400d863b22ab15f605ac`）；
- 大小写不敏感（`uuid.UUID` 会统一规范化）；
- 输入的不是合法 UUID 时按普通关键词处理，不会报错；
- 输入的 UUID 不存在时，列表显示「没有符合条件的元件」；
- 手机扫标签二维码仍走 `/labels/scan/<uuid>/`，直接打开该元件的扫码页；
- 移动端 App 可调用 `GET /api/v1/components/uid/<uid>/` 获取同一元件
  的 JSON 数据（见第 13 章）。

实现位置：`components/models.py::component_keyword_q()`。它把
「名称 / 型号 / 参数值 / 制造商 / 封装」的模糊匹配与「合法 UUID 精确匹配」
组合成一个 `Q` 对象；标签打印页通过 `extra_fields` 额外传入
`storage_location`、`batch_number`。

新增搜索字段时应改这里（或调用时通过 `extra_fields` 追加），不要在两个
视图里各写一套 `Q(...)`：

```python
from components.models import component_keyword_q

qs = qs.filter(component_keyword_q(keyword))
qs = qs.filter(component_keyword_q(
    keyword, extra_fields=("storage_location", "batch_number"),
))
```

对应的测试：

- `components/tests.py::ComponentViewTests.test_list_search_by_uid`
- `components/tests.py::ComponentViewTests.test_list_search_by_uid_without_hyphens`
- `components/tests.py::ComponentViewTests.test_list_search_by_unknown_uid_returns_empty`
- `labels/tests.py::LabelViewTests.test_home_search_by_uid`

---

## 8. 新增一个功能模块（完整示例）

下面以「供应商管理」为例，从零添加一个 `suppliers` 应用。示例会覆盖
模型、迁移、admin、表单、视图、URL、模板、导航、测试的完整链路，
照着替换名称即可复用到其它模块。

> 建议先提交当前代码（或至少备份 `db.sqlite3`），再开始改。

### 8.1 创建应用并注册

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py startapp suppliers
```

`ECIMS/ECIMS/settings.py`：

```python
INSTALLED_APPS = [
    "accounts.apps.AccountsConfig",
    "components.apps.ComponentsConfig",
    "requisitions.apps.RequisitionsConfig",
    "labels.apps.LabelsConfig",
    "suppliers.apps.SuppliersConfig",   # ← 新增
    "django.contrib.admin",
    # ...
]
```

### 8.2 模型

`ECIMS/suppliers/models.py`：

```python
from django.db import models


class Supplier(models.Model):
    """供应商档案。"""

    name = models.CharField("供应商名称", max_length=100, unique=True)
    contact = models.CharField("联系人", max_length=50, blank=True)
    phone = models.CharField("联系电话", max_length=50, blank=True)
    address = models.CharField("地址", max_length=200, blank=True)
    remark = models.TextField("备注", blank=True)
    is_active = models.BooleanField("启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "供应商"
        verbose_name_plural = "供应商"
        ordering = ["name"]

    def __str__(self):
        return self.name
```

生成并应用迁移：

```powershell
..\django\Scripts\python.exe manage.py makemigrations suppliers
..\django\Scripts\python.exe manage.py migrate
```

### 8.3 后台

`ECIMS/suppliers/admin.py`：

```python
from django.contrib import admin

from .models import Supplier


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "contact", "phone", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name", "contact", "phone")
```

### 8.4 表单

`ECIMS/suppliers/forms.py`：

```python
from django import forms

from .models import Supplier


class BootstrapFormMixin:
    """给所有字段加 Bootstrap 样式（与 components/forms.py 的写法一致）。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()


class SupplierForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ("name", "contact", "phone", "address", "remark", "is_active")
        widgets = {"remark": forms.Textarea(attrs={"rows": 3})}

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if Supplier.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("同名供应商已存在。")
        return name
```

### 8.5 视图

`ECIMS/suppliers/views.py`：

```python
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from .forms import SupplierForm
from .models import Supplier

PAGE_SIZE = 20


@login_required
def supplier_list(request):
    qs = Supplier.objects.all()
    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(name__icontains=keyword)
    page_obj = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "suppliers/supplier_list.html", {
        "suppliers": page_obj,
        "page_obj": page_obj,
        "is_paginated": page_obj.has_other_pages(),
        "total_count": page_obj.paginator.count,
        "filters": {"q": keyword},
    })


@login_required
def supplier_create(request):
    if not request.user.is_superuser:
        raise PermissionDenied("只有超级用户可以新增供应商。")

    if request.method == "POST":
        form = SupplierForm(request.POST)
        if form.is_valid():
            supplier = form.save()
            messages.success(request, f"供应商「{supplier.name}」创建成功。")
            return redirect("suppliers:supplier_list")
    else:
        form = SupplierForm()
    return render(request, "suppliers/supplier_form.html", {
        "form": form,
        "action": "create",
    })


@login_required
def supplier_edit(request, pk):
    if not request.user.is_superuser:
        raise PermissionDenied("只有超级用户可以修改供应商。")

    supplier = get_object_or_404(Supplier, pk=pk)
    if request.method == "POST":
        form = SupplierForm(request.POST, instance=supplier)
        if form.is_valid():
            form.save()
            messages.success(request, f"供应商「{supplier.name}」已更新。")
            return redirect("suppliers:supplier_list")
    else:
        form = SupplierForm(instance=supplier)
    return render(request, "suppliers/supplier_form.html", {
        "form": form,
        "supplier": supplier,
        "action": "edit",
    })
```

### 8.6 URL

`ECIMS/suppliers/urls.py`：

```python
from django.urls import path

from . import views

app_name = "suppliers"

urlpatterns = [
    path("", views.supplier_list, name="supplier_list"),
    path("create/", views.supplier_create, name="supplier_create"),
    path("<int:pk>/edit/", views.supplier_edit, name="supplier_edit"),
]
```

`ECIMS/ECIMS/urls.py` 中挂载：

```python
urlpatterns = [
    # ...
    path("suppliers/", include("suppliers.urls")),
    path("admin/", admin.site.urls),
]
```

### 8.7 模板

`ECIMS/suppliers/jinja2/suppliers/supplier_list.html`：

```html
{% extends "base.html" %}
{% block title %}供应商管理 · ECIMS{% endblock %}

{% block content %}
<div class="page-header d-flex justify-content-between align-items-center mb-4">
    <div>
        <h1 class="h4 mb-1 fw-semibold">
            <i class="bi bi-truck text-primary me-2"></i>供应商管理
        </h1>
        <p class="text-muted small mb-0">维护供应商档案</p>
    </div>
    {% if user.is_superuser %}
    <a href="{{ url('suppliers:supplier_create') }}" class="btn btn-primary shadow-sm">
        <i class="bi bi-plus-lg me-1"></i> 新增供应商
    </a>
    {% endif %}
</div>

<div class="card border-0 shadow-sm">
    <div class="card-header bg-white border-bottom py-3">
        <form method="get" class="row g-2 align-items-end">
            <div class="col-md-5">
                <label class="form-label small text-muted mb-1">关键字</label>
                <input type="text" name="q" value="{{ filters.q }}"
                       class="form-control" placeholder="供应商名称">
            </div>
            <div class="col-md-3">
                <button type="submit" class="btn btn-primary">
                    <i class="bi bi-funnel"></i> 筛选
                </button>
                <a href="{{ url('suppliers:supplier_list') }}" class="btn btn-light border">重置</a>
            </div>
        </form>
    </div>
    <div class="card-body py-2 small text-muted border-bottom">
        共 <strong class="text-dark">{{ total_count }}</strong> 个供应商
    </div>
    <div class="table-responsive">
        <table class="table table-hover align-middle mb-0">
            <thead>
                <tr class="table-light">
                    <th class="ps-4">名称</th>
                    <th>联系人</th>
                    <th>电话</th>
                    <th>状态</th>
                    <th class="text-end pe-4">操作</th>
                </tr>
            </thead>
            <tbody>
                {% for s in suppliers %}
                <tr>
                    <td class="ps-4 fw-medium">{{ s.name }}</td>
                    <td class="small">{{ s.contact|default("—", true) }}</td>
                    <td class="small">{{ s.phone|default("—", true) }}</td>
                    <td>
                        {% if s.is_active %}
                            <span class="badge bg-success-subtle text-success">启用</span>
                        {% else %}
                            <span class="badge bg-secondary-subtle text-secondary">停用</span>
                        {% endif %}
                    </td>
                    <td class="text-end pe-4">
                        <a href="{{ url('suppliers:supplier_edit', s.pk) }}"
                           class="btn btn-sm btn-light border" title="编辑">
                            <i class="bi bi-pencil"></i>
                        </a>
                    </td>
                </tr>
                {% else %}
                <tr>
                    <td colspan="5" class="text-center text-muted py-4 small">暂无供应商</td>
                </tr>
                {% endfor %}
            </tbody>
        </table>
    </div>
</div>
{% endblock %}
```

> 为节省篇幅，上面的示例省略了分页控件；实际项目可参考
> `components/jinja2/components/component_list.html` 中的 `page_obj` /
> `querystring()` 写法补上上一页/下一页。

表单页 `supplier_form.html`（复用 `form_field` 宏）：

```html
{% extends "base.html" %}
{% from "components/_form_field.html" import form_field %}
{% block title %}{% if action == 'create' %}新增供应商{% else %}编辑供应商{% endif %} · ECIMS{% endblock %}

{% block content %}
<h1 class="h4 mb-4 fw-semibold">
    {% if action == 'create' %}新增供应商{% else %}编辑供应商{% endif %}
</h1>

<form method="post" novalidate>
    {{ csrf_input }}
    {% if form.non_field_errors() %}
    <div class="alert alert-danger">
        {% for error in form.non_field_errors() %}<div>{{ error }}</div>{% endfor %}
    </div>
    {% endif %}

    <div class="card border-0 shadow-sm mb-3">
        <div class="card-body">
            <div class="row">
                <div class="col-md-6 mb-3">{{ form_field(form.name) }}</div>
                <div class="col-md-6 mb-3">{{ form_field(form.contact) }}</div>
                <div class="col-md-6 mb-3">{{ form_field(form.phone) }}</div>
                <div class="col-md-6 mb-3">{{ form_field(form.address) }}</div>
                <div class="col-12 mb-3">{{ form_field(form.remark) }}</div>
                <div class="col-12 mb-0">
                    <div class="form-check">
                        {{ form.is_active }}
                        <label class="form-check-label" for="{{ form.is_active.id_for_label }}">
                            {{ form.is_active.label }}
                        </label>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <div class="d-flex gap-2 mb-5">
        <button type="submit" class="btn btn-primary shadow-sm">
            <i class="bi bi-check-lg me-1"></i>保存
        </button>
        <a href="{{ url('suppliers:supplier_list') }}" class="btn btn-light border">取消</a>
    </div>
</form>
{% endblock %}
```

> 模板路径必须是 `<app>/jinja2/<app>/文件名.html`。`APP_DIRS=True` 时
> Django 会自动搜索每个应用的 `jinja2/` 目录。

### 8.8 导航入口

`ECIMS/components/jinja2/base.html` 的侧边栏中加一项：

```html
<li class="nav-item">
    <a class="nav-link {{ nav_active('suppliers:supplier') }}"
       href="{{ url('suppliers:supplier_list') }}">
        <i class="bi bi-truck"></i> 供应商管理
    </a>
</li>
```

### 8.9 测试

`ECIMS/suppliers/tests.py`：

```python
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Supplier


class SupplierViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="supplier-user", password="test-pass-123",
        )
        cls.superuser = get_user_model().objects.create_superuser(
            username="supplier-root", email="root@example.com",
            password="test-pass-123",
        )
        cls.supplier = Supplier.objects.create(name="立创商城")

    def setUp(self):
        self.client.force_login(self.user)

    def test_list_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("suppliers:supplier_list"))
        self.assertEqual(response.status_code, 302)

    def test_list_shows_supplier(self):
        response = self.client.get(reverse("suppliers:supplier_list"))
        self.assertContains(response, "立创商城")

    def test_normal_user_cannot_create(self):
        response = self.client.get(reverse("suppliers:supplier_create"))
        self.assertEqual(response.status_code, 403)

    def test_superuser_can_create(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            reverse("suppliers:supplier_create"),
            {"name": "村田", "contact": "张三", "phone": "13800000000",
             "address": "", "remark": "", "is_active": "on"},
        )
        self.assertRedirects(response, reverse("suppliers:supplier_list"))
        self.assertTrue(Supplier.objects.filter(name="村田").exists())
```

运行：

```powershell
..\django\Scripts\python.exe manage.py test suppliers -v 2
```

### 8.10 收尾检查

```powershell
..\django\Scripts\python.exe manage.py check
..\django\Scripts\python.exe manage.py makemigrations --check --dry-run   # 应输出 No changes detected
..\django\Scripts\python.exe manage.py test
```

---

## 9. 修改已有模块的常见任务

### 9.1 给元件增加一个字段（最典型）

以增加「制造商料号 `mpn`」为例。元件字段会牵动多个页面/导出/标签，
按下面顺序改，避免漏项：

| 序号 | 文件 | 改什么 |
| --- | --- | --- |
| 1 | `components/models.py` | 加字段，如 `mpn = models.CharField("制造商料号", max_length=100, blank=True, db_index=True)` |
| 2 | 迁移 | `makemigrations components` + `migrate` |
| 3 | `components/forms.py` | `Meta.fields` 加入 `"mpn"`（需要时加 widget） |
| 4 | `components/jinja2/components/component_form.html` | 在「基本/规格参数」卡片加 `{{ form_field(form.mpn) }}` |
| 5 | `components/jinja2/components/component_detail.html` | 规格表格加一行 `<th>制造商料号</th><td>{{ component.mpn|default("—", true) }}</td>` |
| 6 | `components/admin.py` | 对应 `fieldsets` 中加入 `"mpn"` |
| 7 | `labels/exports.py` | **两处同时改**：`COMPONENT_EXPORT_COLUMNS` 加列，`_component_row()` 按相同顺序加值 |
| 8 | `labels/services.py` | 若标签上要打印，在 `build_label_layout()` 中 `add_line(...)`；同时给 `LabelTemplate` 加开关字段（见 9.5） |
| 9 | `components/jinja2/components/component_list.html` | 如果列表要展示 |
| 10 | `components/tests.py` | 表单测试数据、详情页断言等 |
| 11 | `api/serializers.py` | 如果移动端也要这个字段，在 `component_payload()` 中补上 |
| 12 | `api/tests.py` | API 输出字段/筛选的断言（按需） |
| 13 | `components/importers.py` | 批量导入模板/行映射中同步新字段（如需要批量导入） |

注意事项：

- 给**已有数据**加非空字段时，必须给默认值或允许 `blank=True/null=True`，
  否则 `migrate` 会要求交互输入；
- 导出列与数据行顺序必须严格一致，否则 Excel 会错列；
- 标签版面行数有限，新增行会挤压现有内容，预览确认后再批量打印。

### 9.2 给列表加筛选条件

以元件列表按「供应商」筛选为例：

1. `components/views.py::component_list`：

```python
supplier = (request.GET.get("supplier") or "").strip()
if supplier:
    qs = qs.filter(supplier__icontains=supplier)

# 传给模板
"filters": {..., "supplier": supplier},
```

2. `components/jinja2/components/component_list.html` 的筛选表单中加输入框：

```html
<div class="col-md-3">
    <label class="form-label small text-muted mb-1">供应商</label>
    <input type="text" name="supplier" value="{{ filters.supplier }}" class="form-control">
</div>
```

3. 分页链接已经用 `{{ querystring(page=...) }}` 自动保留筛选条件，无需额外改。

> 元件关键词搜索共用 `components/models.py::component_keyword_q()`，它已经
> 支持 UUID 精确匹配；如果要让新字段也参与模糊搜索，优先改这个函数，或
> 在调用时用 `extra_fields` 追加字段名。

4. 对应测试：

```python
response = self.client.get(reverse("components:component_list"), {"supplier": "Yageo"})
self.assertContains(response, "贴片电阻 10kΩ")
self.assertNotContains(response, "贴片电容 100nF")
```

### 9.3 修改表单校验 / 字段联动

- 单字段：`def clean_<字段名>(self)`；
- 多字段：`def clean(self)`（先 `cleaned = super().clean()`）；
- 把错误挂到具体字段：`self.add_error("uid", "...")`；
- 非字段错误会显示在表单顶部（模板已渲染 `form.non_field_errors()`）；
- 只在前端隐藏不够，服务端必须再校验。

示例（元件型号不能包含空格）：

```python
def clean_model_number(self):
    model_number = (self.cleaned_data["model_number"] or "").strip()
    if " " in model_number:
        raise ValidationError("型号/料号不能包含空格")
    return model_number
```

**编辑页只读、新增可填**的字段写法参考 `ComponentForm.__init__`：

```python
if self.instance.pk:
    self.fields["uid"].disabled = True
```

### 9.4 修改库存逻辑

务必遵守 6.1 的模式。优先复用 `components/services.py`，不要自己再写一遍
事务和锁行：

```python
from components.services import InsufficientStock, register_stock_movement

try:
    record, locked = register_stock_movement(
        component,
        record_type=StockRecord.RecordType.OUT,
        signed_quantity=-quantity,       # 出库为负
        unit_price=locked_price,
        source_type="custom_source",     # 便于追溯来源
        source_id=obj.pk,
        operator=request.user,
    )
except InsufficientStock as exc:
    messages.error(request, str(exc))
    return redirect(...)
```

如果确实需要自定义逻辑（例如特殊来源单），也必须保留
`transaction.atomic()` + `select_for_update()` + 写流水 + 同步库存这四步。

不要做的事：

- 不要只改 `stock_quantity` 不写流水；
- 不要在循环外锁行、循环内多次扣减；
- 不要用 `F()` 表达式绕过 `quantity_after` 快照（流水需要准确快照）。

### 9.5 修改标签版面 / 新增打印字段

链路：`LabelTemplate` 模型 → 迁移 → 表单/模板 → 打印服务。

1. `labels/models.py`：加字段（如 `show_mpn`）；
2. `labels/forms.py::LabelTemplateForm.Meta.fields` 加入；
3. 模板 `labels/jinja2/labels/template_form.html` 中各字段是逐个渲染的，
   「打印字段」区域还是显式列表 `[form.show_value, ...]`，记得把
   `form.show_mpn` 也加进去；
4. `labels/services.py::build_label_layout()` 加：

```python
if template.show_mpn and component.mpn:
    add_line(f"料号：{component.mpn}", body_font)
```

5. `labels/admin.py` 的 `fieldsets` 加入；
6. `labels/tests.py` 增加版面断言（`LabelLayoutTests` 里已有现成模式）；
7. 预览页共用版面数据，无需单独改预览模板。

### 9.6 修改权限

- 页面级：`@login_required` + `PermissionDenied`；
- 导航显示：模板里用 `{% if user.is_superuser %}` 控制按钮；
- 数据级：查询集过滤（参考 `labels/views.py::_filter_print_records`
  普通用户只看自己的记录）；
- 新增审批人判断请复用 `requisitions/views.py::_is_approver()` 的语义
  （`is_staff or is_superuser`），不要另起一套。

### 9.7 修改 admin 后台

- `list_display` / `list_filter` / `search_fields` 控制列表；
- `fieldsets` 控制编辑页分组，新增字段必须出现在某个 fieldset 中，
  否则不会显示；
- `readonly_fields` 或 `get_readonly_fields()` 控制只读；
- `autocomplete_fields` 需要被引用模型有 `search_fields`（`Category` 已有）；
- 计算字段（如 `is_low_stock`）要加 `@admin.display(description="低库存")`。

### 9.8 新增页面但不建新应用

如果只是给现有模块加一个统计页：

1. 在对应 `views.py` 写视图；
2. 在 `urls.py` 加 `path(...)`；
3. 在 `<app>/jinja2/<app>/` 新建模板；
4. 在 `base.html` 或模块页面加入口；
5. 写测试。

### 9.9 修改申请单流程

- 字段/校验：改 `requisitions/models.py`（`clean()`）和
  `requisitions/forms.py`（表单字段与 `clean()`），两处都要改；
- 审批动作：`requisitions/views.py::review_apply()`，注意
  `transaction.atomic()`、库存校验、`StockRecord` 写入；
- 状态：`ApplyStatus` 增加状态时，检查 `cancel_apply` / `review_apply`
  以及模板中的状态筛选下拉；
- 报损单的 `related_outbound` 逻辑同时存在于 `models.py`、`forms.py`、
  `views.py` 三处，改动时一起看。

### 9.10 批量导入 / 批量删除元件

**批量导入**：

- 网页入口：`/components/import/`（超级用户），可下载模板；
- API 入口：`POST /api/v1/components/import/`（multipart，字段 `file`）；
- 核心代码在 `components/importers.py`：
  - `IMPORT_HEADERS`：允许的表头；
  - `_row_form_data()`：表头 → `ComponentForm` 字段的映射；
  - `import_components()`：逐行校验、逐行事务、汇总错误；
  - `build_import_template()`：模板与填写说明。
- 品类列支持完整路径、全局唯一名称，或品类编码；
- 型号+制造商重复、UID 重复的行会跳过并记录行号；
- 每行独立事务，失败行不影响其它行；单次最多 1000 行。

增加导入列时，需要同时改：`IMPORT_HEADERS`、`_row_form_data()`、
`build_import_template()` 的示例/列宽/说明、`ComponentForm.Meta.fields`
以及导入测试。

**批量删除**：

- 网页：元件列表勾选后「批量删除所选」，POST 到
  `/components/bulk-delete/`；
- API：`POST /api/v1/components/bulk-delete/`，body 为
  `{"ids": [1, 2]}`；
- **直接从数据库删除**，`StockRecord` 流水级联删除；
- 被申请单引用的元件会被跳过（`ProtectedError`），页面会列出未删除的型号；
- 单个删除同样走硬删除，若被申请单引用会提示先处理申请。

### 9.11 品类编码规则

品类编码已改为系统生成的唯一 ID：

```python
# components/models.py
def generate_category_code():
    return f"CAT-{uuid.uuid4().hex.upper()}"
```

- 字段：`code = CharField(..., unique=True, editable=False, default=generate_category_code)`；
- 新增/编辑品类时不再填写编码，网页、API、admin 都不显示编码输入；
- 迁移 `0004_...` 已把历史品类编码全部替换为新的 `CAT-...`；
- `Category.save()` 兜底：编码为空时自动生成；
- 入库申请自动建档不再依赖 `code="TEMP"`，改为取第一个启用品类。

如需修改编码格式（例如换成纯 UUID 或更短的前缀），改
`generate_category_code()` 后新增迁移；历史数据可用
`RunPython` 批量重写，参考
`components/migrations/0004_alter_category_options_alter_category_code.py`。

### 9.12 批量新增子品类

- 网页：`/components/categories/bulk-create/`（超级用户），
  可从品类列表或品类详情页的「批量新增子品类」进入；
- 页面选择上级品类（可不选，创建顶级品类），textarea 每行一个名称；
- 品类详情页进入时自动带上 `?parent=<id>`；
- 同名子品类会跳过，单次最多 200 个；
- 业务逻辑：`components/services.py::bulk_create_categories()`；
- API：`POST /api/v1/categories/bulk-create/`，body
  `{"parent": 1, "names": ["0603", "0805"]}`。

### 9.13 BOM 导入与扩展

- 网页：`/boms/import/`；支持 `.xlsx`、`.csv` 和 `.xml`；
- 表格模板：`boms/import/template/`；XML 上传后进入字段映射页面
  （`/boms/import/xml/`），行节点与字段路径由用户自行配置；
- API：
  - `POST /api/v1/boms/import/`（xlsx/csv，multipart）
  - `POST /api/v1/boms/import/xml/preview/`（返回建议映射）
  - `POST /api/v1/boms/import/xml/`（file + row_tag + mapping）
- 解析与匹配在 `boms/importers.py` 和 `boms/xml_importers.py`：
  - `BOM_HEADERS`：表格允许的表头；
  - `_match_component()`：UID → 型号+制造商 → 型号唯一；
  - `inspect_xml()`：自动识别行节点/字段路径并建议映射；
  - `import_xml_bom()`：按用户映射生成 BOM 明细；
  - `import_bom()`：表格导入。
- 缺口分析在 `boms/services.py::analyze_bom()`；
- 增加 BOM 列时同步改 `BOM_HEADERS`、`_match_component()`、
  `build_bom_template()` 和测试；XML 映射字段列表在
  `xml_importers.MAPPING_FIELDS`。

### 9.14 AI 库存助手配置与替换

- 页面：`/assistant/`；配置页：`/assistant/settings/`；
  API：`POST /api/v1/ai/chat/`，配置接口 `GET/POST /api/v1/ai/config/`；
- 服务封装在 `assistant/services.py`：
  - `build_inventory_context()`：库存摘要；
  - `_post_chat(messages, config)`：调用 OpenAI 兼容的 `/chat/completions`；
  - `chat(message, history, user)`：读取当前用户自己的 `AIUserConfig`；
- 更换 AI 服务商只需用户在配置页改接口地址和模型（保持
  OpenAI Chat Completions 兼容即可）；
- 测试通过 mock `_post_chat`，不会真实联网；
- 上下文会包含 BOM 缺口；如需增加字段，改 `build_inventory_context()`。

### 9.15 品类管理列表与品类树

- **品类管理** `/components/categories/`：可展开/收起的列表视图，支持按品类名称过滤；
  - 过滤时保留匹配节点的上级路径；
  - 每个节点可直接新增子品类、编辑、删除；
  - 按根节点分页，翻页时可输入页码直接跳转；
  - 模板：`components/_category_tree_list.html`；
- **品类树** `/components/categories/tree/`：自上而下的图形化树，根在上、子品类在下并用连线连接；
  - 公共渲染：`components/_category_tree_visual.html`（Jinja 宏递归）；
  - 有子品类的节点带折叠按钮，支持单节点收起/展开和「全部展开/全部收起」；
- 编辑品类时会校验上级不能是自身或子品类，避免形成环。

### 9.16 Excel 导出：末端品类、时间筛选、多选

- 导出列定义在 `labels/exports.py::COMPONENT_EXPORT_COLUMNS`：
  - `品类`：完整路径，如 `无源元件/二极管/插件二极管/发光二极管`；
  - `末端品类名`：最后的 `发光二极管`；
  - `描述`：`Component.description`；
- 元件标签页筛选新增 `updated_from` / `updated_to`（按 `updated_at` 日期）；
- 「导出 Excel」导出当前筛选全部；「导出所选」通过 POST 的
  `component` 多选导出当前页勾选的元件；
- 选中的元件导出不受时间/关键词筛选限制，按勾选顺序输出；
- 双联导出仍支持 `layout=dual`；
- 修改导出列时必须同步 `_component_row()`、测试和本文档。

### 9.17 元件品类搜索与自动建树

- 新增/编辑元件页的品类输入框绑定
  `/components/categories/search/?q=...`，输入时动态返回匹配的完整路径；
- 选中已有项时隐藏字段 `category` 保存品类 ID；
- 没有匹配时直接输入路径（如 `无源元件/二极管/发光二极管`），提交后
  `components/services.py::resolve_category_path()` 会逐级查找/创建；
- 表单字段：`category`（隐藏 ID）+ `category_path`（可见文本）；
- API 新增/编辑元件也支持 `category_path`，与 `category` 二选一；
- 历史软删除的同名品类会被复用并重新启用。

### 9.18 筛选逻辑与与品类搜索

- 元件管理、标签打印的关键词支持空格分隔多个词，例如
  `电阻 0603`：每个词在名称/型号/参数/制造商/封装等字段内 OR 匹配，
  多个词之间用 **AND**；
- 其他筛选条件（品类、安装方式、库存、时间等）依次 `filter()`，同样是 AND；
- 两个页面的品类筛选使用
  `components/jinja2/components/_category_filter.html`：
  - 输入时请求 `category_search` 动态匹配完整路径；
  - 隐藏字段 `category` 保存 ID，可见字段 `category_path` 保存路径；
  - 也可以直接提交完整路径，服务端通过 `find_category_by_path()` 精确解析；
- 相关筛选逻辑：
  - 元件管理：`components/views.py::component_list()`；
  - 标签打印/导出：`labels/queries.py::filter_components()`；
  - 关键词：`components/models.py::component_keyword_q()`。

### 9.19 标签导出/打印列表

- 页面：`/labels/list/`，入口在标签打印页顶部和每行「加入列表」；
- 列表保存在 session（`labels/selection.py`，key
  `label_component_list`），最多 500 个元件；
- 加入方式：
  - 单行按钮：`label_list_add` + `add_component`；
  - 批量：勾选后点「加入所选到列表」；
- 列表页可：
  - 用现有模板/打印机批量打印（复用 `labels:print`）；
  - 导出 Excel（复用 `labels:export_components`，POST 选中列表）；
  - 逐条移除、清空；
- 列表只保存元件 ID，已删除/停用元件在打开列表时自动清理。

### 9.20 库存数据图表

- 页面：`/components/dashboard/`，侧边栏「数据图表」；
- 视图：`components/views.py::component_dashboard()`；
- 指标：元件总数、库存总量、低库存数、品类数、参考库存价值、流水数；
- 图表（Chart.js CDN）：
  - 品类元件数 Top 10；
  - 低库存/正常库存占比；
  - 安装方式分布；
  - 库存量 Top 10 元件；
- 图表数据由服务端生成 JSON，并对 `<`/`>`/`&` 做转义后放入
  `<script type="application/json">`；
- 模板：`components/jinja2/components/dashboard.html`。

### 9.21 品类编辑页与上级搜索

- 页面：`/components/categories/create/`、`/components/categories/<id>/edit/`；
- 模板：`components/jinja2/components/category_form.html`（Bootstrap 卡片式布局）；
- 上级品类使用 `components/_category_parent_picker.html`：
  - 输入关键词动态请求 `category_search`；
  - 隐藏字段 `parent` 保存 ID，可见字段 `parent_path` 保存路径；
  - 「无上级」按钮清空；
- 编辑时搜索接口传 `exclude=<自身ID>`，会排除自身及全部子孙，避免形成环；
- 服务端用 `_resolve_category_parent()` 统一解析 ID/路径，并再次做环校验；
- 页面同时展示编码、完整路径、创建/更新时间等只读信息。

### 9.22 元件网格视图

- 元件管理页右上角提供列表/网格切换；
- 网格地址：`/components/?view=grid`，其他筛选参数（`q`、`category`、
  `mount_type`、`low_stock`）保持不变；
- 每张卡片展示：元件图片（无图显示占位图标）、元件名称、封装，
  并附带型号、库存徽章、编辑/详情入口；
- 分页链接通过 `querystring()` 自动保留 `view=grid`；
- 图片来自 `Component.image`，经 `/media/` 路由提供；
- 模板：`components/jinja2/components/component_list.html`。

### 9.23 存放管理

- 页面：`/components/storage/`（工作台）、
  `/components/storage/containers/`（容器 CRUD）；
- 模型：`components/models.py::StorageContainer`；
- 容器字段：名称（唯一）、存储格、描述、UUID（留空自动生成）；
- 工作台：
  - 顶部容器搜索下拉（`storage_container_search`）；
  - 左侧「库存元件」按名称/型号、封装、品类筛选；
  - 右侧「已存放元件」同样可筛选；
  - 中间按钮：所选/全部移入，所选/全部移出；
  - 双击左侧元件可快速放入当前容器（`move_single`）；
- 顶部容器下拉使用 `overflow-visible` 卡片，避免下拉被卡片裁剪；
- 转移逻辑：`storage_views.py::storage_assign()`，同时同步
  `Component.storage_location`；
- 删除容器只解除元件关联，不删除元件；
- 容器工作台和容器列表都支持导出 Excel；
  - 页面顶部「导出全部容器」：生成两个工作表
    「容器汇总」（含空容器）和「全部存放元件」；
  - 工作台「导出 Excel」按当前右侧筛选导出单个容器；
  - 列包含存放容器、存储格、元件、型号、品类、末端品类名、描述、
    封装、库存、安全库存、单位、存放位置、更新时间、UID；
  - 实现：`components/storage_exports.py`；
- 模板：`components/jinja2/storage/workspace.html`、`container_*.html`；
- 测试：`components/test_storage.py`。

### 9.24 分页页码跳转

- 所有带「上一页/下一页」的列表都支持输入页码直接跳转：
  - 元件管理；
  - 品类管理；
  - 存放容器列表、存放管理左右列表；
  - 标签打印、打印历史；
  - 入库/使用/报损申请列表；
- 公共模板：`components/_page_jump.html`；
- 不嵌套额外 form（存放管理整页本身是一个表单），通过 JS 读取当前 URL
  查询参数后设置 `page` / `lpage` / `rpage` 并跳转；
- 仍需保留上一页/下一页链接，并保留现有筛选参数。

### 9.25 元件列表内联修改参考单价

- 元件管理列表的「参考单价」单元格默认显示文本；
- 点击后变成数字输入框；
- `Enter` 保存当前行；`Tab` 保存当前行并自动进入下一行；
- `Esc` 取消；
- 保存通过 `POST /components/<id>/price/`，只更新 `reference_price`；
- 前端逻辑在 `component_list.html` 的 `extra_js`，CSRF 从隐藏的
  `#priceCsrf` 表单读取；
- 后端：`components/views.py::component_price()`。

### 9.26 AI 辅助添加元件

- 页面：`/assistant/add-component/`（超级用户）；
- 入口：AI 库存助手页右上角「AI 添加元件」；
- 流程：
  1. 用户输入名称、封装、参数等任意描述；
  2. `assistant.services.suggest_component()` 查询当前启用品类列表
     （完整路径，最多 300 条）并放入提示词；
  3. AI 优先匹配已有品类；没有合适品类时给出建议的新路径；
  4. 服务端用 `find_category_by_path()` 判断 AI 建议的品类是否已存在，
     并传给确认页；
  5. 确认页显示「已存在」或「将自动创建」提示，并提供现有品类 datalist；
  6. 用户核对并勾选「确认信息无误」后，才调用
     `components.services.create_component_from_form()` 写入库存；
- AI 只生成草稿，不会直接落库；
- 元件名称会按易读规格名二次标准化：
  - 电容：`C0402 1μF`
  - 电阻：`R0603 10kΩ`
  - 电感：`L0603 10μH`
  - 名称格式为“类型字母 + 封装 + 参数值”；
- 微单位统一：`uF` / `uf` / `µF` → `μF`，`uH` → `μH`，
  `uΩ` / `uohm` → `μΩ`；`M`（兆）和 `m`（毫）保持不变；
- 相关函数：`normalize_units()`、`standardize_component_name()`；
- AI 返回空品类时回退为建议路径 `待归类`，由用户修改；
- 品类路径不存在时按现有逻辑自动创建；
- 相关模板：`assistant/add_component.html`。

### 9.27 按 UID 导入参考单价

- 页面：`/components/import/prices/`（超级用户）；
- 入口：批量导入页、元件管理页「导入单价」；
- 模板：`/components/import/prices/template/`；
- Excel/CSV 必填列：`元件UID`、`参考单价`；
- 只按 UID 精确匹配已有元件，不新增、不删除元件；
- 只更新 `reference_price`，不影响库存数量和流水；
- 逐行校验：UID 无效/不存在、UID 重复、价格非法、价格超范围都会
  写入错误明细并跳过该行；
- 实现：`components/price_importers.py`；
- 测试：`components/test_price_import.py`。

---

## 10. 测试与调试

### 10.1 运行测试

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS

# 全部
..\django\Scripts\python.exe manage.py test

# 单个应用
..\django\Scripts\python.exe manage.py test components

# 单个测试类 / 方法（-v 2 显示用例名）
..\django\Scripts\python.exe manage.py test components.tests.ComponentUidTests -v 2

# 只跑名称匹配的用例
..\django\Scripts\python.exe manage.py test -k uid
```

当前基线：**349 个用例全部通过**。测试使用临时测试库，不会动 `db.sqlite3`。

### 10.2 测试文件分布

| 文件 | 覆盖 |
| --- | --- |
| `components/tests.py` | Jinja2 助手、品类/品类树/编辑页、筛选（逻辑与/品类路径）、网格视图、内联单价、库存图表、增改删、库存登记、UID 行为 |
| `components/test_storage.py` | 存放容器 CRUD、搜索、元件移入/移出、导出 |
| `components/test_price_import.py` | 按 UID 导入参考单价、错误明细、权限 |
| `requisitions/tests.py` | 申请提交、审批、编号生成、库存联动 |
| `labels/tests.py` | 版面计算、打印服务（mock/DRY_RUN）、视图、筛选（逻辑与/品类路径）、导出/打印列表、导出（时间/多选）、扫码 |
| `boms/tests.py` | BOM 表格/XML 导入、映射、缺口分析与删除权限 |
| `assistant/tests.py` | 库存上下文、个人 AI 配置、对话服务（mock）、AI 添加元件 |
| `api/tests.py` | Token 认证、用户、品类/元件 CRUD、申请审批、标签、BOM、AI、出入库接口 |
| `accounts/tests.py` | 登录/退出/权限 |

### 10.3 写测试的常用套路

```python
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

class XxxTests(TestCase):
    @classmethod
    def setUpTestData(cls):          # 每个测试类只执行一次，速度快
        cls.user = get_user_model().objects.create_superuser(...)

    def setUp(self):
        self.client.force_login(self.user)

    def test_something(self):
        response = self.client.post(reverse("app:view"), {...})
        self.assertRedirects(response, reverse("app:list"))
        self.assertTrue(Model.objects.filter(...).exists())
```

### 10.4 打印相关测试

不要依赖真实打印机：

```python
from django.test import override_settings

@override_settings(DTPWEB_DRY_RUN=True)
class PrintViewTests(TestCase):
    ...
```

需要模拟 dtpweb 时参考 `labels/tests.py::DTPWebServiceTests`
（`patch.dict(sys.modules, {"dtpweb": fake_module})`）。

### 10.5 调试方法

```powershell
# 打开交互式 shell（已加载 Django 配置）
..\django\Scripts\python.exe manage.py shell

# 查看模型生成的 SQL
..\django\Scripts\python.exe manage.py sqlmigrate components 0003

# 查看迁移状态
..\django\Scripts\python.exe manage.py showmigrations

# 备份数据库（改结构前建议执行）
Copy-Item .\db.sqlite3 .\db.backup-$(Get-Date -Format yyyyMMdd-HHmmss).sqlite3
```

常用排查顺序：

1. 400/500 → 看 `runserver` 控制台完整报错；
2. 模板空白/显示占位符 → 检查模板路径与变量名；DEBUG 下 Jinja2 用
   `DebugUndefined`，拼错的变量不会抛错，容易“静默”出错；
3. 页面 404 → 检查 `app_name` 命名空间与 `url()` 参数；
4. 数据不更新 → 检查是否在 `transaction.atomic()` 内被异常回滚；
5. 迁移报错 → 先 `showmigrations`，必要时回滚到上一个迁移再重生成。

---

## 11. 常见坑与约定

1. **虚拟环境叫 `django`**：不是 `venv`，也不要用系统 Python。
2. **Jinja2 不是 Django 模板**：
   - 没有 `{% url %}`，用 `{{ url('app:name', pk) }}`；
   - 没有 `{% load %}`；
   - 过滤器带参数要加括号：`{{ dt|date("Y-m-d") }}`、`{{ price|floatformat(4) }}`；
   - CSRF 用 `{{ csrf_input }}`；
   - 字典遍历：`{% for k, v in component.extra_specs.items() %}`。
3. **模板查找顺序**：Jinja2 后端优先，找不到才回退 Django 模板。
   业务模板不要放在 DjangoTemplates 能命中但 Jinja2 不能的位置。
4. **基模板位置特殊**：`base.html` 在 `components/jinja2/` 下，
   依赖 `APP_DIRS=True` 被全站找到；不要在其他应用重复创建 `base.html`。
5. **模板路径带应用名**：`<app>/jinja2/<app>/xxx.html`，`render()` 里写
   `"<app>/xxx.html"`。
6. **`USE_TZ=False`**：时间按本地时区存储；取日期用 `date.today()`，
   不要用 `timezone.localdate()`（项目里已有注释提醒）。
7. **数据库文件纳入版本库**：`ECIMS/db.sqlite3` 被 Git 跟踪，`migrate`
   会修改它。改结构前先备份；提交前确认没有把测试数据带进库。
8. **`__pycache__` 也被跟踪**：仓库历史上把 `.pyc` 放进了版本库，
   `git status` 经常出现 `.pyc` 变更。提交业务代码时不要误提交它们；
   彻底清理可执行（可选）：
   `git rm -r --cached -- '*.pyc'` 并把它加入 `.gitignore`。
9. **迁移别手改**：改模型后重新 `makemigrations`，不要手工编辑已应用的迁移。
10. **唯一约束的双保险**：表单层 `validate_unique` 有提示，数据库层还有
    `unique` 约束；并发写入仍可能抛 `IntegrityError`，需要时在视图捕获。
11. **外键用字符串**：跨应用引用写成 `"components.Component"`，避免循环导入；
    `components` 不要反向 import `labels` / `requisitions`。
12. **删除策略**：`Category` 和 `Component` 都是物理删除；品类有子品类或
    元件时阻止删除，元件被申请单引用时阻止删除。
13. **Excel 列顺序**：`exports.py` 中列定义与行数据必须一一对应。
14. **打印依赖**：没有 dtpweb / 打印机时，标签页面会给出提示而不是崩溃；
    本地调试可设 `DTPWEB_DRY_RUN = True`。
15. **DEBUG 下的模板变量**：Jinja2 使用 `DebugUndefined`，拼错的变量不会抛错，
    而是显示占位符或空值；改模板后务必打开页面确认。
16. **`STATIC_URL` 必须以 `/` 开头**：当前为 `"/static/"`。另外项目
    `DEBUG = False`，`runserver` 不再自动服务静态文件；`ECIMS/urls.py`
    在非 DEBUG 时补了 `/static/` 与 `/media/` 路由，后台才能正常加载
    CSS/JS。公网部署建议改用 Nginx/WhiteNoise 并移除该路由。

---

## 12. 变更检查清单

提交前逐项确认：

- [ ] 模型改动已 `makemigrations` + `migrate`，`makemigrations --check --dry-run` 输出 `No changes detected`
- [ ] 表单、详情页、列表页、admin、导出、标签等所有触点已同步（参考 9.1 表格）
- [ ] 如果移动端需要新字段，`api/serializers.py` 与 API 文档已同步
- [ ] 批量导入相关改动（表头、模板、行映射）已同步并测试
- [ ] 品类编码保持自动生成，历史数据迁移已执行
- [ ] 权限：新页面有 `@login_required`，敏感操作有角色判断，导航按钮按角色显示
- [ ] 库存改动走事务 + 锁行 + `StockRecord`，并更新 `stock_quantity`
- [ ] UID / 业务编号等唯一字段：留空自动生成、手填校验、重复有友好提示
- [ ] `manage.py check` 无告警
- [ ] `manage.py test` 全部通过（新增功能有对应用例）
- [ ] 浏览器实际点一遍：新增、编辑、列表筛选、分页、返回、错误提示
- [ ] 提交前 `git status` 检查，不误带 `db.sqlite3` 测试数据、`.pyc`、临时日志
- [ ] 数据库结构变更前已备份 `db.sqlite3`

---

## 13. 移动端 API 与二次开发

### 13.1 已有能力

项目内置 `/api/v1/` JSON API，**不依赖 DRF / JWT 等额外包**，用 Django
原生 `JsonResponse` + Token 实现，能力与网页端对齐：

- Token 登录 / 退出 / 当前用户 / 个人中心概览；
- 用户列表、创建普通用户/超级用户（超级用户）；
- 品类 CRUD（可展开列表 + 图形化品类树，名称过滤、编码自动生成）；
- 批量在指定品类下新增子品类；
- 元件 CRUD（列表/网格、内联参考单价、搜索、详情、扫码、新增、编辑、删除、初始入库）；
- 品类新增/编辑页支持上级品类动态搜索，编辑页为卡片式布局；
- 存放管理：容器 CRUD、UUID、容器搜索、左右分栏元件移入/移出、导出单个/全部容器 Excel；
- 品类管理/品类树：列表可展开收起、树形图、名称过滤；
- 元件管理/标签打印筛选：关键词多词逻辑与、品类动态搜索；
- 批量导入元件（xlsx/csv、逐行报错）与批量删除；
- 按 UID 导入参考单价（xlsx/csv，只更新已有元件）；
- 库存流水与出入库/盘点登记；
- 入库、使用、报损申请：列表、提交、详情、取消、审批；
- 标签模板 CRUD/启停、打印机检测、打印、预览、打印历史；
- 标签导出/打印列表：把库存元件加入 session 列表，统一导出或打印；
- 库存数据图表：总量、低库存、品类/安装方式/TOP 库存；
- 元件清单与打印记录的 Excel 导出（xlsx，支持时间筛选、勾选元件、双联）；
- 品类树视图（树内新增子品类、编辑、删除、收起/展开）；
- BOM 导入（xlsx/csv/XML 自定义映射）、列表、详情、缺口分析与删除；
- AI 库存分析对话（每个账户独立配置 OpenAI 兼容接口）、AI 辅助添加元件；

30 秒试一下：

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py runserver 0.0.0.0:8000

$body = @{ username = "admin"; password = "你的密码" } | ConvertTo-Json
$login = Invoke-RestMethod -Method Post `
    -Uri "http://127.0.0.1:8000/api/v1/auth/login/" `
    -ContentType "application/json" -Body $body
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/components/" `
    -Headers @{ Authorization = "Bearer $($login.token)" }
```

### 13.2 代码位置

| 文件 | 作用 |
| --- | --- |
| `api/models.py` | `ApiToken`：只存 SHA-256 摘要，支持过期时间 |
| `api/auth.py` | 解析 `Authorization: Bearer`，校验用户/过期，注入 `request.user` |
| `api/utils.py` | JSON 响应、请求解析、分页、405/403 等通用工具 |
| `api/views.py` | 认证、用户、个人中心、接口索引 |
| `api/component_views.py` | 品类、元件 CRUD、扫码、库存流水/出入库 |
| `api/requisition_views.py` | 入库/使用/报损申请的列表、提交、取消、审批 |
| `api/label_views.py` | 标签模板、打印机、打印、预览、历史、Excel 导出 |
| `api/bom_views.py` | BOM 表格/XML 导入、列表、详情、删除 |
| `api/ai_views.py` | AI 对话与个人接口配置 |
| `api/serializers.py` | 元件/品类/流水/申请/标签/BOM/用户的 JSON 结构 |
| `api/urls.py` | `/api/v1/` 路由 |
| `api/admin.py` | 令牌后台（只读，删除即吊销） |
| `api/tests.py` | 103 个接口测试 |
| `components/services.py` | 新增元件、库存变动服务（网页与 API 共用） |
| `components/importers.py` | 批量导入解析、逐行校验、导入模板生成 |
| `components/price_importers.py` | 按 UID 导入参考单价 |
| `components/test_price_import.py` | 单价导入测试 |
| `components/storage_views.py` | 存放容器 CRUD、搜索、元件移入/移出 |
| `components/storage_exports.py` | 容器/全部存放清单 Excel 导出 |
| `components/test_storage.py` | 存放管理测试 |
| `boms/importers.py` | BOM 解析、元件匹配、模板生成 |
| `boms/xml_importers.py` | XML 结构识别、字段映射、XML 导入 |
| `boms/services.py` | BOM 缺口分析 |
| `assistant/models.py` | 每个用户的 AI 接口配置 |
| `assistant/forms.py` | AI 配置表单 |
| `assistant/services.py` | 库存上下文 + 按用户配置调用 AI |
| `requisitions/services.py` | 申请提交与审批服务（网页与 API 共用） |
| `labels/queries.py` | 标签页元件/打印记录筛选（网页与 API 共用） |
| `labels/selection.py` | 标签导出/打印列表（session） |
| `settings.py` | `INSTALLED_APPS`、`API_TOKEN_TTL_DAYS` |
| `ECIMS/urls.py` | 挂载 `path("api/v1/", include("api.urls"))` |

### 13.3 设计约定

- **认证**：登录返回一次性明文 token，数据库只存摘要；请求头
  `Authorization: Bearer <token>`；
- **CSRF**：API 全部 `@csrf_exempt`，不使用 Cookie/Session 认证；
- **响应**：分页列表统一 `{count, page, pages, page_size, results}`；
  错误统一 `{detail, code}`，校验错误多带 `errors`；
- **时间/价格**：时间用服务器本地时间（`USE_TZ=False`），价格用字符串；
- **权限**：查询与出入库要求登录；新增元件/品类、用户管理、模板维护要求
  超级用户；审批要求 `is_staff` 或超级用户，与网页端一致；令牌过期/用户停用返回 401；
- **版本**：所有接口挂在 `/api/v1/`，不兼容改动另开 `/api/v2/`。

### 13.4 部署与联调注意事项

- 手机访问时 `runserver 0.0.0.0:8000`；项目已用 `django-allow-cidr`
  放行 `192.168.0.0/16`，其它网段改 `ALLOWED_CIDR_NETS` 或 `ALLOWED_HOSTS`；
- 生产环境必须 HTTPS、`DEBUG=False`、使用 Waitress/Gunicorn 等服务器；
- 原生 App 不需要 CORS；WebView/H5/小程序直连需要 `django-cors-headers`；
- SQLite 适合小团队，多端高并发写入建议迁移到 PostgreSQL/MySQL；
- 建议给移动端单独建普通账号，不要把超级用户写进 App。

### 13.5 扩展接口

新增接口的标准流程（以库存预警列表为例）见
[ECIMS-移动端API文档.md](ECIMS-移动端API文档.md) 第 13 章，核心是：

1. `api/serializers.py` 加输出函数；
2. 对应的 `api/component_views.py` / `requisition_views.py` /
   `label_views.py` 加视图，套 `@csrf_exempt` + `@api_methods` +
   `@api_auth_required`；
3. `api/urls.py` 加路由；
4. `api/tests.py` 加测试；
5. 更新 API 文档，必要时升 `v2`。

### 13.6 完整 API 文档

请求/响应示例、字段说明、错误码、curl 与 PowerShell 示例、移动端接入建议，
见 [ECIMS-移动端API文档.md](ECIMS-移动端API文档.md)。

---

## 14. 附录：常用命令

| 目的 | 命令（在 `ECIMS\` 目录下） |
| --- | --- |
| 启动开发服务器 | `..\django\Scripts\python.exe manage.py runserver` |
| 数据库迁移 | `..\django\Scripts\python.exe manage.py migrate` |
| 生成迁移 | `..\django\Scripts\python.exe manage.py makemigrations` |
| 查看迁移状态 | `..\django\Scripts\python.exe manage.py showmigrations` |
| 系统检查 | `..\django\Scripts\python.exe manage.py check` |
| 跑全部测试 | `..\django\Scripts\python.exe manage.py test` |
| 只跑某应用 | `..\django\Scripts\python.exe manage.py test components` |
| 创建管理员 | `..\django\Scripts\python.exe manage.py createsuperuser` |
| 交互式 shell | `..\django\Scripts\python.exe manage.py shell` |
| 新建应用 | `..\django\Scripts\python.exe manage.py startapp <name>` |
| 收集静态文件（生产） | `..\django\Scripts\python.exe manage.py collectstatic` |

常用文件速查：

| 想改什么 | 去哪里 |
| --- | --- |
| 应用注册 / 数据库 / 模板 / 打印配置 | `ECIMS/ECIMS/settings.py` |
| 总路由 | `ECIMS/ECIMS/urls.py` |
| 全站导航 / 布局 | `ECIMS/components/jinja2/base.html` |
| 模板助手 / 全局函数 | `ECIMS/components/jinja2_env.py` |
| 元件/品类/库存模型 | `ECIMS/components/models.py` |
| 元件表单与库存登记 | `ECIMS/components/forms.py`、`views.py` |
| 标签版面与打印 | `ECIMS/labels/services.py` |
| Excel 导出 | `ECIMS/labels/exports.py` |
| 申请与审批 | `ECIMS/requisitions/models.py`、`views.py` |

---

> 维护建议：每次完成一个功能，顺手补一条测试，并在本文档对应章节
> 补一句「为什么这么做」。文档与代码同步，后续改动成本最低。
