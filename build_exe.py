#!/usr/bin/env python3
"""构建带网页工作台的 Windows 便携版。"""

import importlib.util
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener


ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"


def smoke_test(executable, directory):
    directory.mkdir()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    # 使用独立的运行目录和空配置，模拟解压后的首次启动。
    environment = {
        **os.environ,
        "HOST": "127.0.0.1", "PORT": str(port), "DEBUG": "false",
        "OCS_ENV_FILE": str(directory / ".env"),
        "OCS_MODELS_FILE": str(directory / "models.json"),
        "SECRET_KEY_FILE": str(directory / "credentials.json"),
        "OCS_ADMIN_TOKEN": "", "DEEPSEEK_API_KEY": "", "DOUBAO_API_KEY": "",
        "PYTHONIOENCODING": "utf-8",
    }
    launch_options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    base_url = f"http://127.0.0.1:{port}"
    http = build_opener(ProxyHandler({}))

    with (directory / "startup.log").open("w+b") as log:
        with subprocess.Popen([str(executable)], cwd=directory, env=environment, stdout=log,
                              stderr=subprocess.STDOUT, **launch_options) as process:
            try:
                deadline = time.monotonic() + 40
                while process.poll() is None and time.monotonic() < deadline:
                    try:
                        with http.open(base_url + "/api/health", timeout=1) as response:
                            if not json.load(response).get("version"):
                                raise RuntimeError("健康检查未返回服务版本。")
                        break
                    except OSError:
                        time.sleep(0.2)
                else:
                    log.seek(0)
                    raise RuntimeError("便携版启动失败。\n" + log.read().decode("utf-8", errors="replace"))

                with http.open(base_url + "/", timeout=4) as response:
                    html = response.read().decode("utf-8")
                asset = re.search(r'<script\b[^>]*\bsrc="(/assets/[^"]+\.js)"', html)
                if not asset:
                    raise RuntimeError("工作台首页未引用打包后的脚本。")
                with http.open(base_url + asset[1], timeout=4) as response:
                    if not response.read(1):
                        raise RuntimeError("工作台脚本内容为空。")
            finally:
                if process.poll() is None:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                       capture_output=True, timeout=10)
                    else:
                        os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=10)


def main():
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("未找到 npm，请先安装 Node.js。")
    if importlib.util.find_spec("PyInstaller") is None:
        raise SystemExit("请先运行 python -m pip install PyInstaller。")
    dependencies = "import dotenv, flask, flask_cors, httpx, requests; from openai import Omit, OpenAI"
    if subprocess.run([sys.executable, "-c", dependencies], cwd=ROOT).returncode:
        raise SystemExit("打包所用的 Python 缺少运行依赖，请用同一解释器执行 python -m pip install -r requirements.txt。")

    if not (FRONTEND / "node_modules").is_dir():
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=FRONTEND, check=True)

    # 单独构建网页，避免把上次打包的 EXE 或本地数据打包进新版本。
    destination = ROOT / "dist"
    destination.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="ocs-package-", dir=destination) as temporary:
        workspace = Path(temporary)
        web = workspace / "web"
        subprocess.run([npm, "run", "build", "--", "--outDir", str(web)], cwd=FRONTEND, check=True)
        if not (web / "index.html").is_file():
            raise SystemExit("网页构建未生成 index.html，打包终止。")

        subprocess.run([
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile",
            "--name", "OCS-AI-Answerer",
            "--distpath", str(workspace / "portable"),
            "--workpath", str(workspace / "build"),
            "--specpath", str(workspace),
            "--add-data", f"{web}:dist",
            str(ROOT / "ocs_ai_answerer_advanced.py"),
        ], cwd=ROOT, check=True)

        name = "OCS-AI-Answerer.exe" if os.name == "nt" else "OCS-AI-Answerer"
        executable = workspace / "portable" / name
        smoke_test(executable, workspace / "smoke-test")
        executable.replace(destination / name)

    print("打包完成。程序位于 dist 目录，启动后访问 http://localhost:5000。")


if __name__ == "__main__":
    main()
