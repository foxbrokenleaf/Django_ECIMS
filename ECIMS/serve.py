"""使用 Waitress 启动 ECIMS。

开发调试仍可用 ``manage.py runserver``；局域网/生产环境建议使用本脚本，
由 Waitress 提供多线程 WSGI 服务。

用法::

    python serve.py                       # 0.0.0.0:8000，8 个线程
    python serve.py --host 127.0.0.1 --port 9000 --threads 4

也可通过环境变量 ``ECIMS_HOST``、``ECIMS_PORT``、``ECIMS_THREADS`` 配置，
命令行参数优先级高于环境变量。
"""

import argparse
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "ECIMS.settings")


def parse_args():
    parser = argparse.ArgumentParser(description="使用 Waitress 启动 ECIMS")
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
        help="工作线程数，默认 8（环境变量 ECIMS_THREADS）",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    from waitress import serve

    from ECIMS.wsgi import application

    print(f"ECIMS 正在启动：http://{args.host}:{args.port}/（线程数 {args.threads}）", flush=True)
    serve(application, host=args.host, port=args.port, threads=args.threads)


if __name__ == "__main__":
    main()
