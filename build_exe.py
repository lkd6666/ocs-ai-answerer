#!/usr/bin/env python3
"""构建带网页工作台的便携版可执行文件与发行压缩包。"""

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener


ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
PORTABLE_EXTRA_FILES = (
    "README.md",
    "CHANGELOG.md",
    "LICENSE",
    "env.template",
)


def read_service_version() -> str:
    source = (ROOT / "ocs_ai_answerer_advanced.py").read_text(encoding="utf-8")
    match = re.search(r"^SERVICE_VERSION\s*=\s*['\"]([^'\"]+)['\"]", source, re.MULTILINE)
    if not match:
        raise RuntimeError("未能在 ocs_ai_answerer_advanced.py 中找到 SERVICE_VERSION 定义。")
    return match.group(1).strip()


def normalize_tag(raw_tag: str) -> tuple[str, str]:
    cleaned = raw_tag.strip()
    if cleaned.startswith("refs/tags/"):
        cleaned = cleaned.removeprefix("refs/tags/")
    version = cleaned.removeprefix("v").removeprefix("V")
    if not version:
        raise ValueError(f"无效的版本标签: {raw_tag!r}")
    tag_name = cleaned if cleaned.startswith(("v", "V")) else f"v{version}"
    return tag_name, version


def detect_platform_label() -> str:
    system = {"win32": "windows", "darwin": "macos"}.get(sys.platform, sys.platform)
    machine = platform.machine().lower()
    arch = {
        "amd64": "x64",
        "x86_64": "x64",
        "arm64": "arm64",
        "aarch64": "arm64",
    }.get(machine, machine or "x64")
    return f"{system}-{arch}"


def extract_changelog_section(version: str, changelog_text: str | None = None) -> tuple[str, str]:
    """从 CHANGELOG.md 提取指定版本的更新说明与可选副标题。"""
    text = changelog_text if changelog_text is not None else (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    heading_pattern = re.compile(
        r"^##\s+\[?[vV]?" + re.escape(version) + r"\]?(?:(?:\s*[·\-—]\s*|\s+)(.*))?$"
    )
    lines = text.splitlines()
    start_index = None
    subtitle = ""

    for idx, line in enumerate(lines):
        match = heading_pattern.match(line.strip())
        if match:
            start_index = idx + 1
            tail = (match.group(1) or "").strip()
            if tail:
                parts = [p.strip() for p in re.split(r"\s*[·|]\s*", tail) if p.strip()]
                non_date_parts = [p for p in parts if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", p)]
                subtitle = " · ".join(non_date_parts)
            break

    if start_index is None:
        return "", ""

    collected: list[str] = []
    for line in lines[start_index:]:
        stripped = line.strip()
        if stripped.startswith("## ") or stripped == "---":
            break
        collected.append(line)

    return "\n".join(collected).strip(), subtitle


def read_git_tag_subject(tag_name: str) -> str:
    git = shutil.which("git")
    if not git:
        return ""
    result = subprocess.run(
        [git, "for-each-ref", f"refs/tags/{tag_name}", "--format=%(contents:subject)"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def resolve_release_title(
    tag_name: str,
    version: str,
    changelog_subtitle: str = "",
    tag_message: str = "",
    explicit_title: str = "",
) -> str:
    if explicit_title and explicit_title.strip():
        return explicit_title.strip()

    summary = tag_message.strip().splitlines()[0].strip() if tag_message and tag_message.strip() else ""
    if summary:
        normalized_candidates = {
            tag_name.lower(),
            version.lower(),
            f"release {tag_name}".lower(),
            f"release {version}".lower(),
            f"发布 {tag_name}".lower(),
            f"发布 {version}".lower(),
        }
        if summary.lower() not in normalized_candidates:
            if summary.lower().startswith(tag_name.lower()):
                return summary
            return f"{tag_name} · {summary}"

    if changelog_subtitle:
        return f"{tag_name} · {changelog_subtitle}"

    return tag_name


def build_release_notes(
    tag_name: str,
    version: str,
    zip_name: str,
    executable_name: str,
    sha256: str,
    platform_label: str,
    changelog_section: str,
) -> str:
    blocks: list[str] = []
    if changelog_section:
        blocks.append(changelog_section)

    blocks.append(
        "## 使用方式\n\n"
        f"下载 `{zip_name}`，解压后运行 `{executable_name}`，然后打开 http://localhost:5000。"
    )
    blocks.append(
        "## 校验\n\n"
        f"`{zip_name}`（{platform_label}）的 SHA-256：\n\n"
        f"`{sha256}`"
    )
    return "\n\n".join(blocks).strip() + "\n"


def compute_sha256(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def package_portable_zip(executable: Path, release_dir: Path, tag_name: str, platform_label: str) -> tuple[Path, str]:
    release_dir.mkdir(parents=True, exist_ok=True)
    zip_name = f"OCS-AI-Answerer-{tag_name}-{platform_label}.zip"
    zip_path = release_dir / zip_name

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.write(executable, arcname=executable.name)
        for rel_name in PORTABLE_EXTRA_FILES:
            source = ROOT / rel_name
            if source.is_file():
                archive.write(source, arcname=rel_name)

        screenshots_dir = ROOT / "docs" / "screenshots"
        if screenshots_dir.is_dir():
            for asset in sorted(screenshots_dir.rglob("*")):
                if asset.is_file():
                    arcname = asset.relative_to(ROOT).as_posix()
                    archive.write(asset, arcname=arcname)

    return zip_path, compute_sha256(zip_path)


def write_github_outputs(output_file: Path, values: dict[str, str]) -> None:
    with output_file.open("a", encoding="utf-8") as handle:
        for key, value in values.items():
            text = str(value)
            if "\n" in text:
                delimiter = f"EOF_{key.upper()}"
                handle.write(f"{key}<<{delimiter}\n{text}\n{delimiter}\n")
            else:
                handle.write(f"{key}={text}\n")


def smoke_test(executable: Path, directory: Path, expected_version: str | None = None) -> None:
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
                deadline = time.monotonic() + 60
                while process.poll() is None and time.monotonic() < deadline:
                    try:
                        with http.open(base_url + "/api/health", timeout=1) as response:
                            payload = json.load(response)
                            actual_version = payload.get("version")
                            if not actual_version:
                                raise RuntimeError("健康检查未返回服务版本。")
                            if expected_version and actual_version != expected_version:
                                raise RuntimeError(
                                    f"健康检查返回版本 ({actual_version}) 与期望版本 ({expected_version}) 不一致。"
                                )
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="构建 OCS AI Answerer 便携版可执行文件与发行压缩包。")
    parser.add_argument("--tag", default="", help="发行版标签（如 v3.2.4），用于版本校验和压缩包命名。")
    parser.add_argument("--tag-message", default="", help="Git 标签附注信息，用于优先生成 Release 标题。")
    parser.add_argument("--release-title", default="", help="显式指定 GitHub Release 标题。")
    parser.add_argument("--skip-version-check", action="store_true", help="跳过标签版本与 SERVICE_VERSION 的一致性校验。")
    parser.add_argument("--zip", action="store_true", help="在构建完成后打包便携版 ZIP 并计算 SHA-256。")
    parser.add_argument("--release-dir", default="", help="发行版 ZIP 与说明文件的输出目录（默认 dist/releases）。")
    parser.add_argument("--notes-out", default="", help="输出 GitHub Release Markdown 说明文件的路径。")
    parser.add_argument("--github-output", default="", help="写入 GitHub Actions GITHUB_OUTPUT 的文件路径。")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    service_version = read_service_version()

    if args.tag:
        tag_name, target_version = normalize_tag(args.tag)
        if not args.skip_version_check and service_version != target_version:
            raise SystemExit(
                f"版本不一致：标签为 {tag_name}（期望 SERVICE_VERSION='{target_version}'），"
                f"但 ocs_ai_answerer_advanced.py 中 SERVICE_VERSION='{service_version}'。"
            )
    else:
        tag_name, target_version = normalize_tag(service_version)

    expected_runtime_version = service_version if args.skip_version_check else target_version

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
    executable_name = "OCS-AI-Answerer.exe" if os.name == "nt" else "OCS-AI-Answerer"
    final_executable = destination / executable_name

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
            "--add-data", f"{web}{os.pathsep}dist",
            str(ROOT / "ocs_ai_answerer_advanced.py"),
        ], cwd=ROOT, check=True)

        executable = workspace / "portable" / executable_name
        smoke_test(executable, workspace / "smoke-test", expected_version=expected_runtime_version)
        executable.replace(final_executable)

    print(f"打包完成：{final_executable}（版本 v{service_version}），启动后访问 http://localhost:5000。")

    outputs: dict[str, str] = {
        "version": target_version,
        "service_version": service_version,
        "tag_name": tag_name,
        "exe_path": final_executable.as_posix(),
    }

    should_zip = args.zip or bool(args.release_dir) or bool(args.notes_out)
    if should_zip:
        release_dir = Path(args.release_dir).resolve() if args.release_dir else (destination / "releases")
        platform_label = detect_platform_label()
        zip_path, sha256 = package_portable_zip(final_executable, release_dir, tag_name, platform_label)
        print(f"发行压缩包：{zip_path}")
        print(f"SHA-256：{sha256}")

        changelog_section, subtitle = extract_changelog_section(target_version)
        tag_message = args.tag_message or read_git_tag_subject(tag_name)
        release_title = resolve_release_title(
            tag_name=tag_name,
            version=target_version,
            changelog_subtitle=subtitle,
            tag_message=tag_message,
            explicit_title=args.release_title,
        )
        notes = build_release_notes(
            tag_name=tag_name,
            version=target_version,
            zip_name=zip_path.name,
            executable_name=executable_name,
            sha256=sha256,
            platform_label=platform_label,
            changelog_section=changelog_section,
        )

        outputs.update({
            "zip_path": zip_path.as_posix(),
            "zip_name": zip_path.name,
            "sha256": sha256,
            "release_title": release_title,
            "has_changelog": "true" if changelog_section else "false",
        })

        if args.notes_out:
            notes_path = Path(args.notes_out).resolve()
            notes_path.parent.mkdir(parents=True, exist_ok=True)
            notes_path.write_text(notes, encoding="utf-8")
            outputs["notes_path"] = notes_path.as_posix()

    if args.github_output:
        write_github_outputs(Path(args.github_output), outputs)


if __name__ == "__main__":
    main()
