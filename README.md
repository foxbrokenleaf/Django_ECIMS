# ECIMS 电子元件库存管理系统

ECIMS（Electronic Component Inventory Management System）是一个面向电子研发团队的库存管理系统，基于 Django 5 + SQLite + Jinja2 + Bootstrap 5 构建。系统覆盖元件档案、库存流水、申请审批、标签打印、BOM 缺口分析、AI 库存助手和移动端 API。

## 功能特性

- **元件管理**：品类树、元件档案、规格参数、数据手册/图片附件、关键字搜索（支持按 UUID 精确查询）。
- **库存管理**：入库、出库、盘点、退料流水；库存变动统一经过事务与行锁，并同步 `stock_quantity`；低库存提醒。
- **存放管理**：存放容器 CRUD，元件移入/移出容器，容器存放清单导出。
- **批量导入导出**：通过 Excel/CSV 批量导入元件、按「元件UID」批量更新参考单价，支持下载模板与导出标签清单。
- **申请单审批**：入库申请、使用申请、报损申请；支持取消、审批通过/驳回，审批通过后自动变更库存并写流水。
- **标签打印**：自定义标签模板、可视化预览、批量打印（dtpweb）、打印记录追溯、扫码按 UID 定位元件。
- **BOM 管理**：导入 `.xlsx` / `.csv` / `.xml` BOM，自动匹配库内元件，计算缺口与安全库存补货建议。
- **AI 库存助手**：OpenAI 兼容接口，支持多轮库存分析对话，以及 AI 辅助添加元件（确认后入库）；每个账户独立配置自己的 API Key。
- **用户与权限**：登录、用户创建、个人中心；普通用户、审批人（staff）、超级用户分权；关键写操作仅超级用户可执行。
- **移动端 API**：`/api/v1/` 提供 Bearer Token 认证的 JSON API，覆盖查询、维护、申请、审批、标签与 BOM、AI 等能力。

## 技术栈

| 层次 | 选型 |
| --- | --- |
| 语言 / 框架 | Python 3.11.5、Django 5.0 |
| 数据库 | SQLite（`ECIMS/db.sqlite3`） |
| 模板 | Jinja2（业务页面）+ DjangoTemplates（admin、表单控件） |
| 前端 | Bootstrap 5.3、Bootstrap Icons（jsDelivr CDN） |
| Excel | openpyxl 3.1.5 |
| 标签打印 | dtpweb 2.5 |
| 局域网访问 | django-allow-cidr 0.8.0 |
| 图像处理 | Pillow |
| 生产服务 | Waitress 3.0（多线程 WSGI 服务器） |

## 快速开始

项目根目录结构：

```
Django_ECIMS/
├── django/                       # 随项目提供的 Python 虚拟环境（未纳入 Git）
├── ECIMS/                        # Django 项目本体
│   ├── manage.py
│   ├── serve.py                  # Waitress 启动脚本
│   ├── db.sqlite3
│   └── <apps>/
├── requirements.txt              # 固定版本依赖
├── ECIMS-开发与维护指南.md
├── ECIMS-移动端API文档.md
└── README.md
```

### 1. 准备环境

Windows 下可以直接使用仓库旁的 `django/` 虚拟环境；也可以新建自己的虚拟环境并安装依赖：

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
python -m venv ..\venv
..\venv\Scripts\python.exe -m pip install -r ..\requirements.txt
```

> 说明：`requirements.txt` 位于项目根目录，固定了 Django、openpyxl、dtpweb、Pillow、django-allow-cidr、Waitress 的版本。`dtpweb` 仅用于标签打印，`Pillow` 用于元件图片与标签渲染，`django-allow-cidr` 用于放行局域网访问。若仅在本机开发、不接打印机，可先跳过 `dtpweb`，并把 `DTPWEB_DRY_RUN` 设为 `True`。

### 2. 初始化数据库

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py migrate
..\django\Scripts\python.exe manage.py createsuperuser
```

仓库中已包含 `db.sqlite3`，如直接使用则通常无需再执行 `migrate`，但拉取更新后建议执行一次以同步迁移状态。

### 3. 启动服务

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py runserver
```

浏览器打开 <http://127.0.0.1:8000/>，会自动跳转到元件列表 `/components/`。使用上一步创建的超级用户登录即可。

需要让局域网内的手机或其它设备访问时：

```powershell
..\django\Scripts\python.exe manage.py runserver 0.0.0.0:8000
```

项目默认通过 `ALLOWED_CIDR_NETS` 放行 `192.168.0.0/16`，如客户端在其它网段，请调整 `ECIMS/ECIMS/settings.py` 中的 `ALLOWED_CIDR_NETS` 或 `ALLOWED_HOSTS`。

#### 使用 Waitress 长期运行

`manage.py runserver` 仅适合开发调试。需要长期提供服务时，使用项目自带的 Waitress 启动脚本：

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe serve.py
# 默认监听 0.0.0.0:8000，8 个工作线程
```

可自定义地址、端口和线程数，也可以通过环境变量 `ECIMS_HOST`、`ECIMS_PORT`、`ECIMS_THREADS` 配置：

```powershell
..\django\Scripts\python.exe serve.py --host 127.0.0.1 --port 9000 --threads 4
```

Waitress 是跨平台纯 Python 服务器，同样适用于 Linux/PyInstaller 打包后的环境。

## 配置说明

主要配置位于 `ECIMS/ECIMS/settings.py`：

| 配置项 | 说明 |
| --- | --- |
| `SECRET_KEY` | Django 密钥；生产环境请务必替换为随机值并通过环境变量/密钥管理注入 |
| `DEBUG` | 生产环境保持 `False`；本地调试可临时改为 `True` |
| `ALLOWED_HOSTS` / `ALLOWED_CIDR_NETS` | 允许访问的主机名与局域网网段 |
| `DTPWEB_IP` | 标签打印助手所在电脑的 IP；留空表示本机 `127.0.0.1` |
| `DTPWEB_DEFAULT_PRINTER` | 默认打印机名称（与 Windows 设备名一致）；留空取检测到的第一台 |
| `DTPWEB_DRY_RUN` | 演示模式：`True` 时不调用真实打印助手，仅记录结果，适合无打印机开发 |
| `API_TOKEN_TTL_DAYS` | 移动端登录令牌有效期（天）；`0` 或 `None` 表示不过期 |
| `MEDIA_ROOT` | 上传的数据手册、元件图片存放目录（默认 `ECIMS/media/`，已在 `.gitignore` 中忽略） |

AI 库存助手的接口地址、API Key、模型等由每个用户在 `/assistant/settings/` 页面独立配置，保存在数据库中。

> 安全提示：仓库中的 `db.sqlite3` 可能包含真实业务数据、用户密码哈希和 AI API Key（明文）。对外分享代码前请清理敏感数据；生产部署时请限制数据库与 `media/` 目录的访问权限，并更换 `SECRET_KEY`。

## 使用说明

- 访问 `/components/` 管理品类与元件；超级用户可批量导入元件/价格、维护标签模板、创建用户。
- 访问 `/requisitions/` 提交、审批入库/使用/报损申请。
- 访问 `/labels/` 选择元件并打印标签，打印记录在 `/labels/history/` 查看。
- 访问 `/boms/` 导入 BOM 并查看缺口分析。
- 访问 `/assistant/` 与 AI 对话，在 `/assistant/settings/` 配置 AI 接口，在 `/assistant/add-component/` 使用 AI 辅助添加元件。
- 管理后台：`/admin/`。

## 测试

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py test
```

测试覆盖各应用的核心业务流程（账号权限、库存流水、申请审批、标签、BOM、AI 配置、移动端 API 等）。

## 文档

- [ECIMS 开发与维护指南](ECIMS-开发与维护指南.md)：项目结构、请求链路、数据模型、权限矩阵、功能扩展步骤与常见坑。
- [ECIMS 移动端 API 文档](ECIMS-移动端API文档.md)：`/api/v1/` 接口说明、认证方式、请求/响应示例与错误码。

## 目录结构

```
ECIMS/
├── ECIMS/            # 项目配置（settings、urls、asgi、wsgi）
├── accounts/         # 登录、退出、用户创建、个人中心
├── components/       # 品类、元件、库存流水、存放容器、全局模板与 Jinja2 助手
├── requisitions/     # 入库 / 使用 / 报损申请与审批
├── labels/           # 标签模板、预览、打印、扫码、导出
├── boms/             # BOM 导入与缺口分析（xlsx / csv / xml）
├── assistant/        # AI 库存助手与用户 AI 配置
├── api/              # 移动端 JSON API（/api/v1/）
└── manage.py
```

## 许可证

本项目暂未指定开源许可证，如用于商业或对外分发，请先与作者确认。
