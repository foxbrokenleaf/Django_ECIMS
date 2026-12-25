# ECIMS 电子元件库存管理系统

ECIMS（Electronic Component Inventory Management System）是一个面向电子研发团队的库存管理系统，基于 Django 5 + SQLite + Jinja2 + Bootstrap 5 构建。系统覆盖元件档案、库存流水、申请审批、标签导出、BOM 缺口分析、AI 库存助手和移动端 API。

## 功能特性

- **元件管理**：品类树、元件档案、规格参数、数据手册/图片附件、关键字搜索（支持按 UUID 精确查询）。
- **库存管理**：入库、出库、盘点、退料流水；库存变动统一经过事务与行锁，并同步 `stock_quantity`；低库存提醒；独立的「库存流水」页可按类型、操作人、元件、日期筛选，查看每笔数量变动及操作人。
- **存放管理**：存放容器 CRUD，元件移入/移出容器，容器存放清单导出。
- **批量导入导出**：通过 Excel/CSV 批量导入元件、按「元件UID」批量更新参考单价，支持下载模板与导出标签清单。
- **申请单审批**：入库申请、使用申请、报损申请；支持取消、审批通过/驳回，审批通过后自动变更库存并写流水。
- **标签导出**：筛选库存元件并导出元件标签清单 Excel（单联/双联），支持导出列表；标签打印、模板维护、打印历史和打印接口已移除。
- **BOM 管理**：导入 `.xlsx` / `.csv` / `.xml` BOM，自动匹配库内元件，计算缺口与安全库存补货建议。
- **AI 库存助手**：OpenAI 兼容接口，支持多轮库存分析对话，以及 AI 辅助添加元件（确认后入库）；回答按段落展示并进行表格化渲染；每个账户独立配置自己的 API Key。
- **账户类型与权限**：普通用户、仓库管理员、运维管理员三类账户；业务维护与审批由仓库管理员负责，用户管理与系统更新由运维管理员负责。
- **移动端 API**：`/api/v1/` 提供 Bearer Token 认证的 JSON API，覆盖查询、维护、申请、审批、标签与 BOM、AI 等能力。
- **在线更新（更新固件）**：运维管理员可在网页上传 clean 部署包更新程序文件，自动备份代码与数据库，保留 `db.sqlite3`、`media/`、证书和虚拟环境，并支持自动重启服务。

## 账户类型

系统用 `accounts.UserProfile.role` 区分三类账户（升级时自动迁移旧数据：原超级用户 → 运维管理员，原 `is_staff` 用户 → 仓库管理员，其余 → 普通用户）：

| 能力 | 普通用户 | 仓库管理员 | 运维管理员 |
| --- | --- | --- | --- |
| 查询库存、品类、元件、库存流水、存放、BOM | ✅ | ✅ | ✅ |
| 提交 / 取消自己的申请 | ✅ | ✅ | ❌（只读） |
| 查看全部申请 | ❌ | ✅ | ✅（只读） |
| 审批申请 | ❌ | ✅ | ❌ |
| 维护品类 / 元件 / 库存 / 存放 / BOM、导入、AI 添加元件 | ❌ | ✅ | ❌ |
| 导出标签清单 | ❌ | ✅ | ✅（只读） |
| AI 对话与个人 AI 配置 | ✅ | ✅ | ✅ |
| 创建账号、更新固件、Django 后台 | ❌ | ❌ | ✅ |

运维管理员保留 Django 超级用户标记以访问 `/admin/`，但业务页面按 `UserProfile.role` 判定为只读，避免用 `is_superuser` 误授业务写权限。

## 技术栈

| 层次 | 选型 |
| --- | --- |
| 语言 / 框架 | Python 3.11.5、Django 5.0 |
| 数据库 | SQLite（`ECIMS/db.sqlite3`） |
| 模板 | Jinja2（业务页面）+ DjangoTemplates（admin、表单控件） |
| 前端 | Bootstrap 5.3、Bootstrap Icons（jsDelivr CDN） |
| Excel | openpyxl 3.1.5 |
| 局域网访问 | django-allow-cidr 0.8.0 |
| 图像处理 | Pillow |
| 生产服务 | Waitress 3.0（HTTP）+ Hypercorn 0.18（HTTPS/TLS） |

## 快速开始

项目根目录结构：

```
Django_ECIMS/
├── django/                       # 随项目提供的 Python 虚拟环境（未纳入 Git）
├── ECIMS/                        # Django 项目本体
│   ├── manage.py
│   ├── serve.py                  # HTTP/HTTPS 启动脚本
│   ├── db.sqlite3
│   └── <apps>/
├── start.bat                     # Windows 一键启动脚本
├── start.sh                      # Linux / macOS 一键启动脚本
├── requirements.txt              # 固定版本依赖
├── 部署-fnOS.md                  # fnOS / Linux 部署说明
├── 维护手册.md                    # 运维与维护说明
├── 开发API指南.md                 # /api/v1/ 接口指南
└── README.md
```

### 一键启动（推荐）

Windows 双击 `start.bat`，或在命令行执行：

```powershell
cd F:\Django_proj\Django_ECIMS
.\start.bat
```

Linux / macOS：

```bash
cd /path/to/Django_ECIMS
chmod +x start.sh
./start.sh
```

脚本会自动完成：

- 按 `django/` → `venv/` → `.venv/` 的顺序查找虚拟环境，找不到时自动创建 `.venv`
- 缺少依赖时执行 `pip install -r requirements.txt`
- 启动前执行 `manage.py migrate --noinput`
- 如果存在 `ECIMS/certs/ecims.crt` 与 `ECIMS/certs/ecims.key`，自动启用 HTTPS；否则使用 HTTP
- 未设置 `ECIMS_SECRET_KEY` 时，`start.sh` 会自动生成并保存到 `.ecims_secret_key`（仅当前用户可读）
- 其余参数原样传给 `serve.py`，例如 `.\start.bat --port 9000` 或 `./start.sh --port 9000`

常用环境变量：

| 环境变量 | 说明 |
| --- | --- |
| `ECIMS_PYTHON` | 指定 Python 解释器路径，跳过自动查找 |
| `ECIMS_SKIP_MIGRATE=1` | 跳过启动前的数据库迁移 |
| `ECIMS_NO_PAUSE=1` | Windows 脚本结束时不再 `pause`（默认双击会暂停以便查看报错） |

> 首次在没有虚拟环境的机器上运行时会创建 `.venv` 并安装依赖，需要联网。始终想用 HTTP（忽略已有证书）可在命令末尾加 `--http`。

### 1. 准备环境

Windows 下可以直接使用仓库旁的 `django/` 虚拟环境；也可以新建自己的虚拟环境并安装依赖：

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
python -m venv ..\venv
..\venv\Scripts\python.exe -m pip install -r ..\requirements.txt
```

> 说明：`requirements.txt` 位于项目根目录，固定了 Django、Jinja2、openpyxl、Pillow、django-allow-cidr、Waitress、Hypercorn 的版本。标签打印已移除，`dtpweb` 不再是项目依赖；`Pillow` 用于元件图片处理，`django-allow-cidr` 用于放行局域网访问。

### 2. 初始化数据库

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py migrate
```

仓库中的 `db.sqlite3` 当前已清空为仅包含表结构的空库。首次部署且数据库中没有用户时，
访问系统会自动跳转到 `/accounts/setup/` 创建第一个管理员账户；创建完成后会自动登录并进入
`/components/`。

也可以使用命令行创建管理员（二者任选其一）：

```powershell
..\django\Scripts\python.exe manage.py createsuperuser
```

### 3. 启动服务

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py runserver
```

浏览器打开 <http://127.0.0.1:8000/>：首次部署（数据库无用户）会自动跳转到
`/accounts/setup/` 创建管理员账户；已有用户时会自动跳转到 `/components/`，
使用管理员账户登录即可。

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

#### 启用 HTTPS

Waitress 本身不支持 TLS，因此需要提供证书和私钥时，`serve.py` 会自动切换到 Hypercorn（Django ASGI 应用）监听 HTTPS。

先生成自签名证书（把示例中的 IP 换成服务器实际局域网 IP；Windows 需已安装 OpenSSL）：

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
New-Item -ItemType Directory -Force certs | Out-Null
openssl req -x509 -newkey rsa:2048 -nodes -days 825 -keyout certs/ecims.key -out certs/ecims.crt -subj "/CN=ecims.local" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:192.168.1.10"
```

> 自签名证书仅适合内网测试；正式环境请使用受信任 CA 签发的证书。`certs/`、`*.key`、`*.pem` 已加入 `.gitignore`，不会提交私钥。

启动 HTTPS 服务：

```powershell
..\django\Scripts\python.exe serve.py --certfile certs\ecims.crt --keyfile certs\ecims.key
```

浏览器访问 <https://127.0.0.1:8000/>，自签名证书会提示不受信任，确认继续即可。HTTPS 模式下 `serve.py` 会自动启用 Django 的安全 Cookie 和 HTTPS 跳转等配置；也可以设置 `ECIMS_CERTFILE`、`ECIMS_KEYFILE` 环境变量代替命令行参数。

## 部署到 fnOS（Linux）

完整的 Linux 打包、Python 3.11 虚拟环境、Waitress 启动、systemd 后台服务和数据备份说明见：

**[部署-fnOS.md](部署-fnOS.md)**

核心命令（在解压后的项目根目录）：

```bash
python3.11 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
ECIMS_SECRET_KEY="随机长字符串" ./start.sh
```

重新生成部署包（在项目根目录执行）：

```powershell
.\django\Scripts\python.exe make_package.py
```

## 配置说明

主要配置位于 `ECIMS/ECIMS/settings.py`：

| 配置项 | 说明 |
| --- | --- |
| `SECRET_KEY` | Django 密钥；支持环境变量 `ECIMS_SECRET_KEY` 覆盖，生产环境请务必替换为随机值 |
| `DEBUG` | 生产环境保持 `False`；本地调试可临时改为 `True` |
| `ALLOWED_HOSTS` / `ALLOWED_CIDR_NETS` | 允许访问的主机名/局域网网段；分别支持 `ECIMS_ALLOWED_HOSTS` / `ECIMS_ALLOWED_CIDR_NETS` 覆盖 |
| `ECIMS_TRUSTED_PROXY` | Waitress 信任的反向代理地址/网段，默认 `127.0.0.1` |
| `API_TOKEN_TTL_DAYS` | 移动端登录令牌有效期（天）；`0` 或 `None` 表示不过期 |
| `MEDIA_ROOT` | 上传的数据手册、元件图片存放目录（默认 `ECIMS/media/`，已在 `.gitignore` 中忽略） |

`serve.py` 支持以下环境变量（命令行参数优先）：

| 环境变量 | 说明 |
| --- | --- |
| `ECIMS_HOST` / `ECIMS_PORT` | 监听地址与端口，默认 `0.0.0.0` / `8000` |
| `ECIMS_THREADS` | HTTP 模式下 Waitress 的线程数，默认 `8` |
| `ECIMS_CERTFILE` / `ECIMS_KEYFILE` | HTTPS 证书与私钥路径；同时设置即启用 HTTPS |
| `ECIMS_HTTPS` | 手动为其他启动方式（如反向代理终止 TLS）开启 HTTPS 安全配置 |
| `ECIMS_HSTS_SECONDS` | HSTS 有效期（秒），默认 `0` 表示不发送；启用前请确认证书受信任 |
| `ECIMS_CSRF_TRUSTED_ORIGINS` | 逗号分隔的额外可信来源，如 `https://ecims.example.com` |
| `ECIMS_UPDATE_RESTART_SERVICE` | 更新页面提示的手动重启服务名，如 `django-app-ECIMS.service` |
| `ECIMS_UPDATE_AUTO_RESTART` | 设为 `0` / `false` 时禁用更新后的自动重启（默认开启，仅 Linux + `serve.py` 生效） |

AI 库存助手的接口地址、API Key、模型等由每个用户在 `/assistant/settings/` 页面独立配置，保存在数据库中。

> 安全提示：仓库中的 `db.sqlite3` 可能包含真实业务数据、用户密码哈希和 AI API Key（明文）。对外分享代码前请清理敏感数据；生产部署时请限制数据库与 `media/` 目录的访问权限，并更换 `SECRET_KEY`。

## 使用说明

- 访问 `/components/` 查询品类与元件；仓库管理员可维护数据、批量导入元件/价格。
- 首次部署且数据库中没有用户时，访问任意页面会自动跳转到 `/accounts/setup/` 创建第一个运维管理员。
- 访问 `/components/stock-records/`（侧边栏「库存流水」）查看每笔库存数量变动的操作人与明细。
- 访问 `/requisitions/`：普通用户提交并查看自己的申请，仓库管理员审批，运维管理员只读查看全部。
- 访问 `/labels/`（侧边栏「标签导出」）筛选元件并导出标签清单 Excel；仅仓库管理员和运维管理员可用。
- 访问 `/boms/` 查看缺口分析；仓库管理员可导入和删除 BOM。
- 访问 `/assistant/` 与 AI 对话，在 `/assistant/settings/` 配置个人 AI 接口；仓库管理员可使用 AI 添加元件。
- 运维管理员在侧边栏「更新固件」或 `/accounts/update/` 上传 clean 部署包进行在线更新；更新前会自动备份到 `ECIMS/update_backups/<时间>/`，不会覆盖数据库和 `media/`。
- 管理后台：`/admin/`（仅运维管理员）。

## 测试

```powershell
cd F:\Django_proj\Django_ECIMS\ECIMS
..\django\Scripts\python.exe manage.py test
```

测试覆盖各应用的核心业务流程（账号权限、库存流水、申请审批、标签导出、BOM、AI 配置、移动端 API 等）。

## 文档

- [维护手册](维护手册.md)：部署、配置、用户权限、日常维护、备份恢复与常见问题。
- [开发 API 指南](开发API指南.md)：`/api/v1/` 接口说明、认证方式、请求/响应示例与错误码。

## 目录结构

```
ECIMS/
├── ECIMS/            # 项目配置（settings、urls、asgi、wsgi）
├── accounts/         # 登录、退出、用户创建、个人中心
├── components/       # 品类、元件、库存流水、存放容器、全局模板与 Jinja2 助手
├── requisitions/     # 入库 / 使用 / 报损申请与审批
├── labels/           # 标签导出、导出列表、扫码查询
├── boms/             # BOM 导入与缺口分析（xlsx / csv / xml）
├── assistant/        # AI 库存助手与用户 AI 配置
├── api/              # 移动端 JSON API（/api/v1/）
└── manage.py
```

## 许可证

本项目暂未指定开源许可证，如用于商业或对外分发，请先与作者确认。
