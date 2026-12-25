# ECIMS 部署到 fnOS（Linux / Python 3.11）

本文说明如何把 ECIMS 部署到 fnOS 服务器。项目使用 Django 5 + SQLite + Waitress，
不依赖 Nginx、Redis、MySQL；默认监听 `0.0.0.0:8000`。

## 1. 两种安装包

- **full**：包含打包时项目目录中的 `ECIMS/db.sqlite3` 和 `ECIMS/media/`；
- **clean**：不包含数据库和上传文件，适合全新安装，需要重新创建管理员和配置 AI。

> 当前仓库构建的 full 包是在本地数据库清空后生成的，里面的 `db.sqlite3` 是**空库**，
> 只适合全新测试部署。替换飞牛上正在运行、需要保留数据的 ECIMS 时，请使用 clean 包并
> 迁移旧数据库和 media，见第 13 节。
>
> full 包的数据库包含用户密码哈希、AI API Key（如果有）等敏感信息，请勿公开传输或随意分享。
> 正式使用前建议更换 `SECRET_KEY`，并限制数据库文件访问权限。

需要重新生成部署包时，在项目根目录执行：

```bash
python make_package.py
```

脚本会在 `dist/` 生成当前日期的 full / clean 的 tar.gz 与 zip，并更新
`dist/SHA256SUMS.txt`。

## 2. 准备 Python 3.11

fnOS 已安装 Python 3.11.0。先在终端确认：

```bash
python3 --version
# 或
/usr/bin/python3.11 --version
```

如果 `python3` 不是 3.11，请把下文的 `python3.11` 换成实际路径，或设置 `ECIMS_PYTHON`。

## 3. 解压到 fnOS

选择一个有写入权限的目录，例如 `/vol1/1000/`：

```bash
cd /vol1/1000
tar -xzf ECIMS-fnOS-full-20261225.tar.gz
cd Django_ECIMS
chmod +x start.sh
```

目录中应包含：

```text
Django_ECIMS/
├── ECIMS/                 # Django 项目、db.sqlite3、media/
├── requirements.txt
├── start.sh
├── README.md
├── 维护手册.md
├── 开发API指南.md
└── 部署-fnOS.md
```

## 4. 安装依赖

推荐在项目目录创建虚拟环境：

```bash
cd /vol1/1000/Django_ECIMS
python3.11 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/python -m pip install -r requirements.txt
```

标签打印已移除，`dtpweb` 不再是项目依赖，不需要再安装本地 wheel。
如果服务器访问 PyPI 较慢，可临时使用镜像：

```bash
./.venv/bin/python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
```

## 5. 初始化 / 更新数据库

full 包通常已经带数据库，仍建议执行一次迁移：

```bash
cd /vol1/1000/Django_ECIMS/ECIMS
../.venv/bin/python manage.py migrate --noinput
```

当前仓库的 `db.sqlite3` 已清空为只有表结构的空库。首次部署没有用户时，
启动后访问网站会自动跳转到 `/accounts/setup/` 创建第一个管理员账户，
创建完成后会自动登录；也可以使用命令行创建：

```bash
../.venv/bin/python manage.py createsuperuser
```

## 6. 启动服务

最简单的方式：

```bash
cd /vol1/1000/Django_ECIMS
ECIMS_PYTHON=/usr/bin/python3.11 ./start.sh
```

如果 `python3` 本身就是 3.11，可以直接 `./start.sh`。脚本会：

1. 使用/创建 `.venv`；
2. 缺少依赖时安装 `requirements.txt`；
3. 执行 `manage.py migrate`；
4. 启动 `serve.py`（Waitress，默认 `0.0.0.0:8000`）。

访问：

```text
http://<fnOS 服务器IP>:8000/
```

启动脚本默认会寻找已有虚拟环境或以 `python3` 创建 `.venv`；如果系统 Python 路径特殊，使用
`ECIMS_PYTHON` 指定 3.11 解释器即可。

## 7. 建议配置的环境变量

在生产环境建议至少设置：

```bash
export ECIMS_SECRET_KEY="请替换为随机长字符串"
export ECIMS_ALLOWED_HOSTS="192.168.1.10,localhost,127.0.0.1"
export ECIMS_ALLOWED_CIDR_NETS="192.168.0.0/16"
```

- `ECIMS_SECRET_KEY`：Django 密钥；`start.sh` 未检测到时会自动生成并保存到
  项目根目录的 `.ecims_secret_key`（仅当前用户可读）。生产环境建议显式设置；
  使用 systemd 直接运行 `serve.py` 时必须自行设置；
- 首次部署时，数据库无用户，网页访问会自动进入 `/accounts/setup/` 创建管理员；
  在创建管理员前 API 请求返回 `503 setup_required`；
- `ECIMS_ALLOWED_HOSTS`：允许访问的主机名/IP，逗号分隔；
- `ECIMS_ALLOWED_CIDR_NETS`：允许的局域网网段，逗号分隔；
- 如果使用反向代理终止 HTTPS，设置 `ECIMS_HTTPS=1`，并配置可信来源。

示例：

```bash
export ECIMS_SECRET_KEY="$(openssl rand -base64 48)"
export ECIMS_ALLOWED_HOSTS="192.168.1.10,localhost,127.0.0.1"
export ECIMS_ALLOWED_CIDR_NETS="192.168.0.0/16"
./start.sh
```

## 8. 注册为后台服务（可选）

如果希望 fnOS 重启后自动启动，可以使用 systemd（路径按实际安装目录调整）：

```ini
[Unit]
Description=ECIMS Inventory Management
After=network.target

[Service]
Type=simple
WorkingDirectory=/vol1/1000/Django_ECIMS
Environment=ECIMS_SECRET_KEY=替换为随机密钥
Environment=ECIMS_ALLOWED_HOSTS=192.168.1.10,localhost,127.0.0.1
Environment=ECIMS_ALLOWED_CIDR_NETS=192.168.0.0/16
ExecStart=/vol1/1000/Django_ECIMS/.venv/bin/python /vol1/1000/Django_ECIMS/ECIMS/serve.py --host 0.0.0.0 --port 8000
Restart=always
User=替换为运行用户

[Install]
WantedBy=multi-user.target
```

保存为 `/etc/systemd/system/ecims.service` 后：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now ecims
sudo systemctl status ecims
```

服务日志：

```bash
journalctl -u ecims -f
```

> 如果 fnOS 未启用 systemd 或路径结构不同，可直接使用 `start.sh` 并通过任务计划/进程管理器保持运行。

## 9. 备份与迁移数据

停止服务后备份：

```bash
cp ECIMS/db.sqlite3 ECIMS/db.sqlite3.bak-$(date +%Y%m%d%H%M%S)
tar -czf media-backup-$(date +%Y%m%d%H%M%S).tar.gz ECIMS/media
```

恢复时先停止服务，再放回 `db.sqlite3` 和 `media/`，重新启动。

## 10. 标签导出说明

- 标签打印功能已移除，Linux/fnOS 不再需要 `dtpweb` 或打印机驱动；
- 需要标签时访问侧边栏“标签导出”（`/labels/`），筛选元件后导出 Excel；
- 支持导出所选、按当前筛选全部导出、单联/双联表格，以及导出列表；
- 打印、模板维护、打印历史及相关配置均已下线。

## 11. AI 库存助手

AI 接口配置不放在 `.env` 或 `settings.py`，而是**每个用户在网页的
`/assistant/settings/` 中单独配置**，保存在数据库内。

每个用户配置的内容包括：

- API Base URL（如 `https://api.deepseek.com/v1`）；
- API Key；
- 模型名称；
- 温度、最大输出、超时。

因此 full 包迁移后，原有用户的 AI 配置会随数据库保留；clean 包需要每个用户自行配置。

## 12. 广域网访问方案

不建议把 `8000` 端口直接映射到公网。ECIMS 没有内置二次验证和登录限流，
直接暴露会同时暴露登录页、`/admin/` 和移动端 API。优先使用下面两种方式之一：

### 方案 A：Tailscale 私人组网（推荐，最简单、不开放公网端口）

在 fnOS 和需要访问的手机/电脑上安装 Tailscale，并登录同一个账号：

```bash
# fnOS 上
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
tailscale ip -4
```

假设 fnOS 的 Tailscale IP 是 `100.101.102.103`，ECIMS 按以下方式启动：

```bash
cd /vol1/1000/Django_ECIMS
export ECIMS_HOST=0.0.0.0
export ECIMS_ALLOWED_CIDR_NETS="100.64.0.0/10,192.168.0.0/16"
./start.sh
```

在手机/电脑连接 Tailscale 后访问：

```text
http://100.101.102.103:8000/
```

如果使用 MagicDNS 主机名访问（如 `fnos.tailnet.ts.net`），还需要把该主机名加入
`ECIMS_ALLOWED_HOSTS`，例如：

```bash
export ECIMS_ALLOWED_HOSTS="fnos.tailnet.ts.net,localhost,127.0.0.1"
```

Tailscale 的流量本身经过 WireGuard 加密；如果希望浏览器显示 HTTPS，可再按
Tailscale 版本文档使用 `tailscale serve` 终止 TLS。无论是否 HTTPS，都不要把
8000 端口映射到路由器公网。

### 方案 B：域名 + Caddy/Nginx 反向代理（有公网 IP 或可用隧道）

先让 ECIMS 只监听本机：

```bash
export ECIMS_HOST=127.0.0.1
export ECIMS_PORT=8000
export ECIMS_SECRET_KEY="$(openssl rand -base64 48)"
export ECIMS_ALLOWED_HOSTS="ecims.example.com,localhost,127.0.0.1"
export ECIMS_HTTPS=1
export ECIMS_CSRF_TRUSTED_ORIGINS="https://ecims.example.com"
./start.sh
```

Caddy 示例：

```caddyfile
ecims.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

只把路由器的 `443`（以及申请证书需要的 `80`）转发给 fnOS，**不要转发 8000**。
fnOS 防火墙也只放行反代需要的端口。

如果宽带是 CGNAT、没有公网 IP，可以使用 Cloudflare Tunnel：

```bash
# fnOS 上
cloudflared tunnel login
cloudflared tunnel create ecims
cloudflared tunnel route dns ecims ecims.example.com
cloudflared tunnel run ecims
```

然后同样设置：

```bash
export ECIMS_ALLOWED_HOSTS="ecims.example.com,localhost,127.0.0.1"
export ECIMS_HTTPS=1
export ECIMS_CSRF_TRUSTED_ORIGINS="https://ecims.example.com"
```

Cloudflare Tunnel 会把外网请求转发到本机 `127.0.0.1:8000`，ECIMS 不需要开放入站端口。

`serve.py` 默认只信任本机反向代理的 `X-Forwarded-Proto` / `X-Forwarded-For` /
`X-Forwarded-Host`（`ECIMS_TRUSTED_PROXY=127.0.0.1`）。如果 Caddy、Nginx 或
Cloudflare Tunnel 不在同一网络命名空间，请把该变量设置为实际代理地址或网段，
例如：

```bash
export ECIMS_TRUSTED_PROXY="172.18.0.2"
```

只有受信任的代理才应能连接 ECIMS 的监听端口；不要把 `8000` 直接映射到公网。

### 广域网安全清单

- 生产环境必须设置随机的 `ECIMS_SECRET_KEY`；
- 仅允许 HTTPS 或 VPN 访问，不要在公网明文使用 HTTP 登录；
- 不要将 `/admin/` 暴露给所有人，可在反代/Cloudflare Access/Tailscale ACL 中限制；
- 使用强密码，定期备份 `ECIMS/db.sqlite3` 和 `ECIMS/media/`；
- 数据库内有 AI API Key，禁止公开 `db.sqlite3`；
- 映射公网时只开放 443（和证书需要的 80），不要在公网开放 8000；
- 如使用 Cloudflare，建议开启 Cloudflare Access 或至少设置 WAF/登录限流。

## 13. 替换现有 fnOS 实例（保留数据）

假设当前安装在 `/vol1/1000/Django_ECIMS`，后台服务名为 `ecims`；
如果路径或服务名不同，请替换对应命令。

> **不要用 full 包直接覆盖正在运行的生产实例。** 本仓库当前 full 包里的数据库是空的，
> 覆盖后原有用户、元件、AI 配置都会丢失。替换时使用 clean 包，再把旧数据库和 media
> 迁移到新目录。下面的操作会保留完整旧目录作为回滚备份。

### 13.1 先确认运行方式

```bash
# 查看 systemd 服务（如果你是用 systemd 管理的）
sudo systemctl status ecims

# 如果不是 systemd，查看服务进程
ps -ef | grep '[s]erve.py'
```

### 13.2 停止服务并备份旧目录

```bash
sudo systemctl stop ecims
# 如果不是 systemd，则在 fnOS 任务/进程管理器中停止 start.sh 对应的进程

cd /vol1/1000
STAMP=$(date +%Y%m%d-%H%M%S)
mv Django_ECIMS "Django_ECIMS-old-$STAMP"
```

`Django_ECIMS-old-$STAMP` 就是完整回滚备份。确认新版本正常前不要删除它。

### 13.3 解压 clean 包

把 clean 包上传到 fnOS（例如 `/vol1/1000/`）后执行：

```bash
cd /vol1/1000
tar -xzf ECIMS-fnOS-clean-20261225.tar.gz
chmod +x Django_ECIMS/start.sh
```

解压后会得到新的 `/vol1/1000/Django_ECIMS`。

### 13.4 迁移旧数据库、media、密钥与证书

```bash
cd /vol1/1000
OLD="Django_ECIMS-old-$STAMP"
NEW="Django_ECIMS"

# 数据库：最重要，必须保留
cp -a "$OLD/ECIMS/db.sqlite3" "$NEW/ECIMS/db.sqlite3"

# 上传的附件、数据手册等
cp -a "$OLD/ECIMS/media/." "$NEW/ECIMS/media/"

# start.sh 自动生成的 SECRET_KEY（如果存在）
if [ -f "$OLD/.ecims_secret_key" ]; then
    cp -a "$OLD/.ecims_secret_key" "$NEW/.ecims_secret_key"
fi

# HTTPS 证书目录（如果存在；clean 包默认不包含证书）
if [ -d "$OLD/ECIMS/certs" ]; then
    cp -a "$OLD/ECIMS/certs" "$NEW/ECIMS/certs"
fi
```

如果旧版本使用 systemd，环境变量（`Environment=...`）保持不变即可，因为路径仍是
`/vol1/1000/Django_ECIMS`。如果环境变量写在启动脚本外层的 shell/systemd 配置中，
确认它们仍然生效。

`.venv` 不在安装包中，可以重新创建：

```bash
cd /vol1/1000/Django_ECIMS
python3.11 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
```

也可以把旧目录的 `.venv` 复制回来（旧路径与新路径相同，通常可继续使用），再执行一次
`pip install -r requirements.txt` 补齐依赖。

### 13.5 检查并迁移数据库

```bash
cd /vol1/1000/Django_ECIMS/ECIMS
../.venv/bin/python manage.py check
../.venv/bin/python manage.py migrate --noinput
```

### 13.6 启动并验证

```bash
sudo systemctl start ecims
sudo systemctl status ecims --no-pager
journalctl -u ecims -n 100 --no-pager
```

如果你不是用 systemd，而是用 `start.sh`：

```bash
cd /vol1/1000/Django_ECIMS
ECIMS_PYTHON=/usr/bin/python3.11 ./start.sh
```

验证：

1. 访问 `http://<fnOS IP>:8000/`，应该显示登录页，而不是 `/accounts/setup/`；
2. 登录后检查元件、库存流水、申请单、AI 配置和 `/labels/` 标签导出；
3. 旧版本用户和 AI 配置应保留（它们都在 `db.sqlite3` 中）；
4. 新版本不再有标签打印入口，只保留标签导出。

> 如果访问后跳到 `/accounts/setup/`，说明数据库没有正确迁移（或数据库中没有用户）。
> 请立即停止服务，按 13.7 回滚，不要在新库上创建管理员。

### 13.7 回滚到旧版本

```bash
sudo systemctl stop ecims
cd /vol1/1000

# 保留失败的新版本，便于排查
mv Django_ECIMS "Django_ECIMS-failed-$STAMP"

# 恢复旧版本（包含旧数据库、media、.venv 和配置）
mv "Django_ECIMS-old-$STAMP" Django_ECIMS

sudo systemctl start ecims
```

回滚后确认旧版本可以正常登录和访问。排查完问题后，再从 clean 包重新部署。

### 13.8 后续更新：使用网页“更新固件”

完成首次替换、系统运行的是包含“更新固件”功能的版本后，后续更新不再需要 SSH 手工替换：

1. 运维管理员登录 ECIMS；
2. 打开侧边栏「更新固件」或访问 `/accounts/update/`；
3. 上传 `dist/` 中新的 clean 部署包（`.zip` / `.tar.gz` / `.tgz`）；
4. 确认后系统会自动备份程序与数据库、替换代码、安装依赖、迁移数据库并检查新代码；
5. 在 Linux + `serve.py` 环境下默认自动重启；如果未自动重启，页面会提示手动执行：

```bash
sudo systemctl restart django-app-ECIMS.service
```

更新不会覆盖 `ECIMS/db.sqlite3`、`ECIMS/media/`、`ECIMS/certs/` 和 `.ecims_secret_key`。
备份保存在 `ECIMS/update_backups/<时间>/`。

首次升级到包含账户类型的版本后必须执行 `manage.py migrate`（网页更新默认会执行）：
旧的 Django 超级用户会变为“运维管理员”，旧的 `is_staff` 用户会变为“仓库管理员”，
其余用户变为“普通用户”。以后由运维管理员在用户中心创建普通用户、仓库管理员或运维管理员；
仓库管理员负责库存、申请审批、标签和 BOM，运维管理员在业务页面只读。

### 13.9 只更新代码、暂时保留旧目录结构

如果不想更换整个目录，也可以在停服并备份后，把 clean 包解压到临时目录，只复制
`ECIMS/` 中新增/修改的代码、`start.sh`、`requirements.txt` 和文档到现有目录，
**千万不要覆盖**现有的 `ECIMS/db.sqlite3` 和 `ECIMS/media/`。由于旧目录中会残留已经删除的
标签打印相关文件（如旧 `labels/forms.py`、`labels/services.py`），完整目录替换并迁移
数据的方式更干净、更容易验证和回滚，推荐优先使用 13.1～13.7。
