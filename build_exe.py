#!/usr/bin/env python3
"""构建带网页工作台的 Windows 便携版。"""

from pathlib import Path
import importlib.util
import os
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"


def main():
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("未找到 npm，请先安装 Node.js。")
    if importlib.util.find_spec("PyInstaller") is None:
        raise SystemExit("请先运行 python -m pip install PyInstaller。")

    if not (FRONTEND / "node_modules").is_dir():
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=FRONTEND, check=True)

    # 单独构建网页，避免把上次打包的 EXE 或本地数据打包进新版本。
    with TemporaryDirectory(prefix="ocs-package-") as temporary:
        workspace = Path(temporary)
        web = workspace / "web"
        subprocess.run([npm, "run", "build", "--", "--outDir", str(web)], cwd=FRONTEND, check=True)
        if not (web / "index.html").is_file():
            raise SystemExit("网页构建未生成 index.html，打包终止。")

        subprocess.run([
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile",
            "--name", "OCS-AI-Answerer",
            "--distpath", str(ROOT / "dist"),
            "--workpath", str(workspace / "build"),
            "--specpath", str(workspace),
            "--add-data", f"{web}:dist",
            str(ROOT / "ocs_ai_answerer_advanced.py"),
        ], cwd=ROOT, check=True)

    print("打包完成。程序位于 dist 目录，启动后访问 http://localhost:5000。")


if __name__ == "__main__":
    main()
