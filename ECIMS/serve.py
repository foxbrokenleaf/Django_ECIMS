"""使用 Waitress（HTTP）或 Hypercorn（HTTPS）启动 ECIMS。

开发调试仍可用 ``manage.py runserver``；局域网/生产环境建议使用本脚本。

用法::

    python serve.py                       # HTTP，0.0.0.0:8000，8 个线程
    python serve.py --host 127.0.0.1 --port 9000 --threads 4
    python serve.py --certfile certs/ecims.crt --keyfile certs/ecims.key

HTTPS 说明：Waitress 本身不支持 TLS，因此提供 ``--certfile``/``--keyfile``
时会切换到 Hypercorn（Django ASGI 应用）并自动设置 ``ECIMS_HTTPS=1``，
启用 Django 的安全 Cookie、HTTPS 跳转等配置。不提供证书时仍使用 Waitress。

也可通过环境变量 ``ECIMS_HOST``、``ECIMS_PORT``、``ECIMS_THREADS``、
``ECIMS_CERTFILE``、``ECIMS_KEYFILE`` 配置，命令行参数优先级更高。
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "ECIMS.settings")


def parse_args():
    parser = argparse.ArgumentParser(description="使用 Waitress（HTTP）或 Hypercorn（HTTPS）启动 ECIMS")
    parser.add_argument(
        "--host",
        default=os.environ.get("ECIMS_HOST", "0.0.0.0"),
        help="监听地址，默认 0.0.0.0（环境变量 ECIMS_HOST）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("ECIMS_PORT", "8000")),
        help="监听端口，默认 8000（环境变量 ECIMS_PORT）",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=int(os.environ.get("ECIMS_THREADS", "8")),
        help="HTTP 模式的 Waitress 工作线程数，默认 8（环境变量 ECIMS_THREADS）",
    )
    parser.add_argument(
        "--certfile",
        default=os.environ.get("ECIMS_CERTFILE") or None,
        help="HTTPS 证书（PEM）路径；与 --keyfile 同时提供（环境变量 ECIMS_CERTFILE）",
    )
    parser.add_argument(
        "--keyfile",
        default=os.environ.get("ECIMS_KEYFILE") or None,
        help="HTTPS 私钥（PEM）路径；与 --certfile 同时提供（环境变量 ECIMS_KEYFILE）",
    )
    parser.add_argument(
        "--http",
        action="store_true",
        help="强制使用 HTTP，忽略证书参数和环境变量",
    )
    args = parser.parse_args()

    if args.http:
        args.certfile = None
        args.keyfile = None

    if bool(args.certfile) != bool(args.keyfile):
        parser.error("--certfile 和 --keyfile 必须同时提供")

    for name in ("certfile", "keyfile"):
        value = getattr(args, name)
        if value:
            resolved = Path(value).expanduser().resolve()
            if not resolved.is_file():
                parser.error(f"--{name} 指定的文件不存在：{resolved}")
            setattr(args, name, str(resolved))

    return args


def bind_address(host, port):
    """生成 Hypercorn 需要的 host:port 绑定字符串（兼容 IPv6）。"""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"{host}:{port}"


def run_http(args):
    from waitress import serve

    from ECIMS.wsgi import application

    print(
        f"ECIMS 正在启动（HTTP）：http://{args.host}:{args.port}/（线程数 {args.threads}）",
        flush=True,
    )
    options = {
        "host": args.host,
        "port": args.port,
        "threads": args.threads,
    }
    # 反向代理（Caddy/Nginx/Cloudflare Tunnel）默认在本机，需要信任其
    # X-Forwarded-Proto，否则 ECIMS_HTTPS=1 时会循环跳转。
    trusted_proxy = os.environ.get("ECIMS_TRUSTED_PROXY", "127.0.0.1").strip()
    if trusted_proxy and trusted_proxy.lower() not in {"0", "off", "false", "no"}:
        options["trusted_proxy"] = trusted_proxy
        options["trusted_proxy_headers"] = {
            "x-forwarded-proto",
            "x-forwarded-for",
            "x-forwarded-host",
        }
    serve(application, **options)


def run_https(args):
    # 必须在导入 Django 之前设置，settings.py 会据此开启 HTTPS 安全配置
    os.environ["ECIMS_HTTPS"] = "1"

    from hypercorn.asyncio import serve
    from hypercorn.config import Config

    from ECIMS.asgi import application

    config = Config()
    config.bind = [bind_address(args.host, args.port)]
    config.certfile = args.certfile
    config.keyfile = args.keyfile

    print(
        f"ECIMS 正在启动（HTTPS）：https://{args.host}:{args.port}/",
        flush=True,
    )
    try:
        asyncio.run(serve(application, config))
    except KeyboardInterrupt:
        pass


def main():
    args = parse_args()
    if args.certfile:
        run_https(args)
    else:
        run_http(args)


if __name__ == "__main__":
    main()
