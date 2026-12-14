"""零选项启动引导：复用已有 Python 环境、修正 .env、选端口、启动并打开浏览器。

命令行：
    python scripts/bootstrap.py run          # 启动系统（默认）
    python scripts/bootstrap.py diagnose     # 只诊断，不安装、不启动
    python scripts/bootstrap.py gpu          # 可选：安装 CUDA 12.1 版 PyTorch

启动环境选择顺序（复用优先）：
1. 项目 .venv 可用（Python 3.10–3.12、结构完整、必需模块齐全、requirements SHA256 标记一致）；
2. 全局 Python 3.10–3.12 且必需模块齐全 → 直接复用，不创建 .venv、不 pip install、不改全局包；
3. 以上都不行 → 重建/创建 .venv 并安装依赖。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent.parent
LOGS = BASE / "logs"
SETUP_LOG = LOGS / "setup.log"
RUN_LOG = LOGS / "run.log"
REQUIREMENTS = BASE / "requirements.txt"
VENV = BASE / ".venv"
VENV_PY = VENV / "Scripts" / "python.exe"
MARKER = VENV / ".requirements.sha256"
REQUIRED_MODULES = ["flask", "flask_sqlalchemy", "sqlalchemy", "werkzeug", "dotenv", "numpy",
                    "cv2", "PIL", "openpyxl", "reportlab", "ultralytics", "requests", "torch"]
MIN_VERSION, MAX_VERSION = (3, 10), (3, 12)
PYPI_MIRRORS = [
    ("阿里云 PyPI", "https://mirrors.aliyun.com/pypi/simple"),
    ("清华 PyPI", "https://pypi.tuna.tsinghua.edu.cn/simple"),
    ("官方 PyPI", None),
]
TORCH_MIRROR = "https://mirrors.aliyun.com/pytorch-wheels/cpu/"
PIP_NET_ARGS = ["--timeout", "45", "--retries", "2", "--no-input"]

CHECK_CODE = r'''
import importlib.metadata as md
import importlib.util
import json
import sys

mods = %s
missing = [m for m in mods if importlib.util.find_spec(m) is None]
versions = {}
for dist in ("flask", "flask-sqlalchemy", "sqlalchemy", "torch"):
    try:
        versions[dist] = md.version(dist)
    except Exception:
        versions[dist] = None
print(json.dumps({
    "version": ".".join(str(p) for p in sys.version_info[:3]),
    "version_info": list(sys.version_info[:3]),
    "prefix": sys.prefix,
    "executable": sys.executable,
    "missing": missing,
    "versions": versions,
}))
''' % json.dumps(REQUIRED_MODULES)


def log(message):
    stamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] {message}", flush=True)


def log_setup(message):
    LOGS.mkdir(parents=True, exist_ok=True)
    with SETUP_LOG.open("a", encoding="utf-8") as handle:
        handle.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {message}\n")


def sha256_file(path):
    path = Path(path)
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def version_ok(info):
    if not info.get("version_info"):
        return False
    return MIN_VERSION <= tuple(info["version_info"][:2]) <= MAX_VERSION


def _subprocess_env():
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def check_python(executable):
    """快速检查：版本 + 必需模块 find_spec（不 import torch）。"""
    try:
        proc = subprocess.run([str(executable), "-c", CHECK_CODE], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=90,
                              env=_subprocess_env())
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": f"无法执行：{exc}", "version": "?", "missing": REQUIRED_MODULES}
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or "").strip()[-300:],
                "version": "?", "missing": REQUIRED_MODULES}
    try:
        info = json.loads([line for line in proc.stdout.splitlines() if line.strip()][-1])
    except (ValueError, IndexError):
        return {"ok": False, "error": "检查脚本输出无法解析", "version": "?",
                "missing": REQUIRED_MODULES}
    info["ok"] = version_ok(info) and not info.get("missing")
    info["python"] = str(executable)
    return info


def _venv_structure():
    """.venv 结构检查：解释器、sys.prefix、pyvenv.cfg 的 base-executable。"""
    status = {"path": str(VENV_PY), "structural": False, "reason": ""}
    if not VENV_PY.is_file():
        status["reason"] = "缺少 .venv\\Scripts\\python.exe"
        return status
    cfg = VENV / "pyvenv.cfg"
    if not cfg.is_file():
        status["reason"] = "缺少 pyvenv.cfg"
        return status
    values = {}
    for line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
        key, _, value = line.partition("=")
        if key.strip():
            values[key.strip().lower()] = value.strip()
    # CPython 的 venv 通常只写 home，不写 base-executable；
    # 兼容手写/旧版 pyvenv.cfg，任何一个能指向真实解释器即可。
    candidates = [values.get("base-executable", ""), values.get("executable", "")]
    home = values.get("home", "")
    if home:
        candidates.append(str(Path(home) / "python.exe"))
    base = next((item for item in candidates if item and Path(item).is_file()), "")
    if not base:
        status["reason"] = ("pyvenv.cfg 中 base-executable / executable / home "
                            "都找不到可用的 python.exe")
        return status
    status["base"] = base
    try:
        proc = subprocess.run([str(VENV_PY), "-c",
                               "import sys;sys.stdout.reconfigure(encoding='utf-8');"
                               "print(sys.prefix)"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=30, env=_subprocess_env())
        prefix = (proc.stdout or "").strip()
    except (OSError, subprocess.SubprocessError) as exc:
        status["reason"] = f"无法运行 .venv Python：{exc}"
        return status
    if proc.returncode != 0 or not prefix:
        status["reason"] = ".venv Python 无法启动"
        return status
    try:
        Path(prefix).resolve().relative_to(BASE.resolve())
    except ValueError:
        status["reason"] = f"sys.prefix 不在项目内（{prefix}）"
        return status
    status["structural"] = True
    status["python"] = str(VENV_PY)
    status["prefix"] = prefix
    return status


def _marker_matches():
    marker = MARKER.read_text(encoding="utf-8").strip() if MARKER.is_file() else ""
    return marker == (sha256_file(REQUIREMENTS) or "")


def _rename_broken_venv(reason):
    if not VENV.exists():
        return None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = BASE / f".venv_broken_{stamp}"
    index = 1
    while target.exists():
        target = BASE / f".venv_broken_{stamp}_{index}"
        index += 1
    VENV.rename(target)
    log(f"旧 .venv 不可用（{reason}），已重命名为 {target.name}（未删除）")
    log_setup(f"renamed broken .venv -> {target}")
    return target


def _run_logged(args, timeout=1800, echo=False):
    """执行命令；日志写文件，echo=True 时同时把 pip 进度打印到 BAT 窗口。"""
    LOGS.mkdir(parents=True, exist_ok=True)
    command = [str(a) for a in args]
    log_setup("RUN " + " ".join(command))
    env = os.environ.copy()
    env["PIP_NO_INPUT"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    with SETUP_LOG.open("a", encoding="utf-8") as handle:
        handle.write(f"\n$ {' '.join(command)}\n")
        handle.flush()
        try:
            proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1, env=env)
        except OSError as exc:
            handle.write(f"\n[无法启动] {exc}\n")
            return 127
        lines = queue.Queue()

        def reader():
            try:
                for line in proc.stdout:
                    lines.put(line)
            finally:
                lines.put(None)

        threading.Thread(target=reader, daemon=True).start()
        deadline = time.monotonic() + timeout
        while True:
            try:
                line = lines.get(timeout=1)
            except queue.Empty:
                if proc.poll() is not None and lines.empty():
                    break
                if time.monotonic() > deadline:
                    proc.kill()
                    proc.wait()
                    handle.write("\n[超时]\n")
                    log(f"命令超时（{timeout // 60} 分钟），已终止；详见 logs/setup.log")
                    return 124
                continue
            if line is None:
                break
            handle.write(line)
            handle.flush()
            if echo:
                print(line.rstrip(), flush=True)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            return 124
    return proc.returncode


def _pip_install(python, args, timeout=900):
    """按阿里云 → 清华 → 官方 PyPI 依次尝试；每步都有短超时和重试。"""
    base = [python, "-m", "pip", "install", *args, *PIP_NET_ARGS]
    for label, index_url in PYPI_MIRRORS:
        command = base + (["-i", index_url] if index_url else [])
        log(f"pip install（{label}）：{' '.join(str(a) for a in args)}")
        if _run_logged(command, timeout=timeout, echo=True) == 0:
            return True
        log(f"{label}安装失败或超时，换下一个源")
    return False


def ensure_venv_and_install():
    structure = _venv_structure()
    if structure["structural"]:
        probe = check_python(VENV_PY)
        if not version_ok(probe):
            _rename_broken_venv(
                f"现有 .venv 是 Python {probe.get('version', '?')}，不是 3.10–3.12")
            structure = {"structural": False,
                         "reason": f"Python {probe.get('version', '?')} 版本不兼容"}
    if structure["structural"]:
        python = Path(structure["python"])
        log("使用现有 .venv 安装依赖（结构完整，仅缺少模块或依赖有更新）")
    else:
        _rename_broken_venv(structure["reason"])
        log(f"创建新的虚拟环境 .venv（基于 {sys.executable}）")
        rc = _run_logged([sys.executable, "-m", "venv", str(VENV)], timeout=600)
        if rc != 0:
            raise SystemExit("创建 .venv 失败，详见 logs/setup.log")
        python = VENV_PY
        if not python.is_file():
            raise SystemExit("创建 .venv 后找不到 Scripts\\python.exe")

    log("检查 pip ...")
    if _run_logged([python, "-m", "pip", "--version"], timeout=120) != 0:
        log_setup("pip missing, running ensurepip")
        _run_logged([python, "-m", "ensurepip", "--upgrade"], timeout=600)

    _pip_install(python, ["--upgrade", "pip", "setuptools", "wheel"], timeout=900)
    log("首次安装约 10–30 分钟，请勿关闭窗口；网络卡住会自动超时重试，不会无限等待")
    log("详细日志：logs/setup.log")

    # 直接指向阿里云的具体 CPU wheel，避免 index 页面无法解析、官方源不可达。
    probe = check_python(python)
    version = probe.get("version_info") or [3, 10]
    if version[0] == 3 and version[1] in (10, 11, 12):
        cp = f"cp{version[0]}{version[1]}"
        torch_url = f"{TORCH_MIRROR}torch-2.5.1%2Bcpu-{cp}-{cp}-win_amd64.whl"
        vision_url = f"{TORCH_MIRROR}torchvision-0.20.1%2Bcpu-{cp}-{cp}-win_amd64.whl"
        log("安装 CPU 版 PyTorch（阿里云 torch 镜像，205MB 左右）...")
        if _pip_install(python, [torch_url, vision_url], timeout=900):
            log("CPU 版 PyTorch 安装完成")
        else:
            log("CPU 版 PyTorch 安装失败，继续安装 requirements（由 ultralytics 解析 torch）")
    else:
        log(f"当前 .venv Python {probe.get('version', '?')} 不在 3.10–3.12，跳过预装 PyTorch")

    if not _pip_install(python, ["-r", str(REQUIREMENTS)], timeout=1800):
        raise SystemExit("依赖安装失败，请查看 logs/setup.log")
    if _run_logged([python, "-m", "pip", "check"], timeout=300) != 0:
        raise SystemExit("pip check 未通过，已停止启动；请查看 logs/setup.log")
    MARKER.write_text(sha256_file(REQUIREMENTS) or "", encoding="utf-8")
    info = check_python(python)
    if not info.get("ok"):
        raise SystemExit("安装完成后必需模块仍不齐全：" + ", ".join(info.get("missing") or []))
    return {"python": str(python), "kind": "venv", "version": info["version"],
            "cuda": False, "installed": True}


def select_environment(dry_run=False):
    """按“复用优先”顺序选择解释器；返回 {python, kind, version, installed}。"""
    structure = _venv_structure()
    if structure["structural"]:
        info = check_python(VENV_PY)
        if info.get("ok") and _marker_matches():
            log(f"使用项目 .venv（Python {info['version']}，依赖版本标记一致）")
            return {"python": str(VENV_PY), "kind": "venv", "version": info["version"],
                    "installed": False, "cuda": None}
        if info.get("ok") and not _marker_matches():
            log(".venv 的 requirements SHA256 标记不一致，优先检查全局环境")
    else:
        log(f".venv 不可用：{structure['reason']}")

    info = check_python(sys.executable)
    if info.get("ok"):
        log(f"使用系统 Python {info['version']}（已装依赖，保留 CUDA）")
        log("不创建 .venv、不执行 pip install、不修改全局包")
        return {"python": sys.executable, "kind": "global", "version": info["version"],
                "installed": False, "cuda": None}

    missing = ", ".join(info.get("missing") or [])
    reason = info.get("error") or f"缺少模块：{missing}"
    log(f"全局环境不可直接使用：{reason}")
    if dry_run:
        log("（诊断模式）需要创建/修复 .venv 并安装依赖，实际启动时才会执行")
        return {"python": str(VENV_PY), "kind": "venv", "version": "待安装",
                "installed": True, "cuda": False}
    return ensure_venv_and_install()


def cuda_status(python):
    try:
        proc = subprocess.run([str(python), "-c",
                               "import torch;print('1' if torch.cuda.is_available() else '0')"],
                              capture_output=True, text=True, timeout=180,
                              env=_subprocess_env())
        return (proc.stdout or "").strip() == "1"
    except (OSError, subprocess.SubprocessError):
        return False


def fix_env(selected):
    sys.path.insert(0, str(BASE / "scripts"))
    import portable
    log("检查并修正 .env ...")
    result = portable.sanitize_env(BASE / ".env", project_root=BASE, runtime_checks=True,
                                   cuda_check=lambda: cuda_status(selected["python"]))
    if result["backup"]:
        log(f"已备份原 .env：{result['backup']}")
    for item in result["changes"]:
        log(f".env：{item}")
    if not result["changes"]:
        log(".env 无需修改")
    return result


def is_our_system(port):
    try:
        request = urllib.request.urlopen(f"http://127.0.0.1:{port}/login", timeout=1.5)
        body = request.read(8192).decode("utf-8", "ignore")
        return request.status == 200 and "陈皮柑" in body
    except Exception:
        return False


def port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", int(port))) == 0


def choose_port():
    sys.path.insert(0, str(BASE / "scripts"))
    import portable
    values = portable.read_env(BASE / ".env")
    try:
        preferred = int(os.environ.get("PORT") or values.get("PORT") or 5000)
    except ValueError:
        preferred = 5000
    if is_our_system(preferred):
        return preferred, "already_running"
    if not port_in_use(preferred):
        return preferred, "free"
    log(f"端口 {preferred} 已被其他程序占用，自动尝试 5001–5010 ...")
    for candidate in range(5001, 5011):
        if is_our_system(candidate):
            return candidate, "already_running"
        if not port_in_use(candidate):
            return candidate, "fallback"
    raise SystemExit("5000–5010 端口都被占用，请关闭占用程序后重试")


def wait_ready(port, timeout=30, process=None):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process is not None and process.poll() is not None:
            return False
        try:
            request = urllib.request.urlopen(f"http://127.0.0.1:{port}/login", timeout=1.5)
            if request.status == 200:
                return True
        except Exception:
            time.sleep(0.5)
    return False


def _lan_ip():
    """当前主网卡的局域网 IPv4；用于启动时直接打印手机访问地址。"""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
            return "" if ip.startswith("127.") else ip
        finally:
            sock.close()
    except OSError:
        return ""


def print_urls(port):
    log(f"本机访问：http://127.0.0.1:{port}")
    ip = _lan_ip()
    if ip:
        log(f"局域网访问：http://{ip}:{port}（手机需与电脑在同一 Wi-Fi/热点）")
        log("手机打不开时：高级工具.bat → [5] 允许手机访问（仅本地子网）")
    else:
        log("未检测到局域网 IP；请确认电脑已连接 Wi-Fi/网线")


def open_browser(port):
    url = f"http://127.0.0.1:{port}"
    log(f"浏览器地址：{url}")
    try:
        webbrowser.open(url)
    except Exception:
        log("无法自动打开浏览器，请手动访问上面的地址")


def run_server(open_browser_enabled=True):
    if not REQUIREMENTS.is_file():
        raise SystemExit("找不到 requirements.txt，请在项目根目录运行")
    if not version_ok({"version_info": list(sys.version_info[:3])}):
        raise SystemExit(f"当前 Python {sys.version_info[0]}.{sys.version_info[1]} 不受支持；"
                         "请使用 Python 3.10–3.12（双击 启动系统.bat 会自动查找/安装）")
    log("陈皮柑果园智慧管理系统 · 零选项启动")
    selected = select_environment()
    fix_env(selected)
    port, state = choose_port()
    if state == "already_running":
        log(f"检测到本系统已在端口 {port} 运行，直接打开浏览器（不重复启动）")
        print_urls(port)
        if open_browser_enabled:
            open_browser(port)
        return 0

    env = os.environ.copy()
    env["PORT"] = str(port)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("FLASK_DEBUG", None)
    LOGS.mkdir(parents=True, exist_ok=True)
    log(f"启动命令：{selected['python']} run.py（端口 {port}）")
    with RUN_LOG.open("ab") as handle:
        handle.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} PORT={port} "
                     f"PYTHON={selected['python']} =====\n".encode("utf-8"))
        handle.flush()
        process = subprocess.Popen([selected["python"], "run.py"], cwd=str(BASE), env=env,
                                   stdout=handle, stderr=subprocess.STDOUT)
        log("等待服务就绪（最多 30 秒）...")
        if not wait_ready(port, timeout=30, process=process):
            log("启动超时或进程已退出，请查看 logs/run.log")
            if process.poll() is None:
                process.terminate()
            return 1
        log("服务已就绪")
        print_urls(port)
        if open_browser_enabled:
            open_browser(port)
        log("服务运行中，关闭本窗口会停止服务")
        try:
            code = process.wait()
        except KeyboardInterrupt:
            log("收到 Ctrl+C，正在停止服务 ...")
            process.terminate()
            try:
                code = process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                code = 1
    log(f"服务已退出，退出码 {code}；运行日志：logs/run.log")
    return code


def diagnose():
    print("=" * 62)
    print("陈皮柑果园智慧管理系统 · 环境诊断")
    print("=" * 62)
    print(f"项目目录：{BASE}")
    print(f"当前解释器：{sys.executable}")
    print(f"Python 版本：{sys.version.split()[0]}")
    print(f"sys.prefix：{sys.prefix}")
    structure = _venv_structure()
    print(f".venv 结构：{'完整' if structure['structural'] else '不可用'}（{structure['reason'] or 'OK'}）")
    if structure["structural"]:
        info = check_python(VENV_PY)
        print(f".venv 模块：{'齐全' if info.get('ok') else '缺少 ' + ', '.join(info.get('missing') or [])}")
        print(f".venv 依赖标记：{'一致' if _marker_matches() else '不一致'}")
    info = check_python(sys.executable)
    print(f"全局模块：{'齐全' if info.get('ok') else '缺少 ' + ', '.join(info.get('missing') or [])}")
    print(f"关键版本：Flask {info.get('versions', {}).get('flask')} · "
          f"SQLAlchemy {info.get('versions', {}).get('sqlalchemy')} · "
          f"torch {info.get('versions', {}).get('torch')}")
    selected = select_environment(dry_run=True)
    print(f"启动将使用：{selected['kind']} → {selected['python']}")
    sys.path.insert(0, str(BASE / "scripts"))
    import portable
    values = portable.read_env(BASE / ".env")
    masked = {k: ("***" if "KEY" in k or "PASSWORD" in k or k == "SECRET_KEY" else v)
              for k, v in values.items()}
    print(f".env：{'存在' if (BASE / '.env').is_file() else '不存在'}")
    for key in ("AUTH_ENABLED", "MODEL_PATH", "MODEL_DEVICE", "LLM_ENABLED", "WEATHER_ENABLED"):
        print(f"  {key}={masked.get(key, '（未配置，用默认值）')}")
    db = BASE / "instance" / "orchard.db"
    print(f"数据库：{db}（{'存在 %.2f MB' % (db.stat().st_size / 1024 / 1024) if db.is_file() else '不存在'}）")
    storage = BASE / "storage"
    files = sum(1 for p in storage.rglob("*") if p.is_file()) if storage.is_dir() else 0
    print(f"storage：{'存在，' + str(files) + ' 个文件' if storage.is_dir() else '不存在'}")
    models = sorted(p.name for p in (BASE / "models").glob("*.pt")) if (BASE / "models").is_dir() else []
    print(f"模型：{', '.join(models) if models else '无 .pt 文件（演示模式）'}")
    print(f"CUDA（{selected['kind']} 解释器）：{cuda_status(selected['python'])}")
    port, state = choose_port()
    print(f"端口：{port}（{ {'free': '可用', 'fallback': '5000 被占用，自动改用', 'already_running': '本系统已在运行'}[state] }）")
    print("=" * 62)
    return 0


def install_gpu():
    log("可选：安装 CUDA 12.1 版 PyTorch（不影响一键启动）")
    selected = select_environment()
    python = selected["python"]
    if cuda_status(python):
        log("当前环境 torch.cuda.is_available() 已为 True，无需重复安装")
        return 0
    log("卸载 CPU 版 torch / torchvision ...")
    _run_logged([python, "-m", "pip", "uninstall", "-y", "torch", "torchvision"], timeout=600)
    probe = check_python(Path(python))
    version = probe.get("version_info") or [3, 10]
    cp = f"cp{version[0]}{version[1]}"
    log("安装 cu121 版 PyTorch（阿里云镜像，体积较大）...")
    gpu_urls = [
        f"https://mirrors.aliyun.com/pytorch-wheels/cu121/torch-2.5.1%2Bcu121-{cp}-{cp}-win_amd64.whl",
        f"https://mirrors.aliyun.com/pytorch-wheels/cu121/torchvision-0.20.1%2Bcu121-{cp}-{cp}-win_amd64.whl",
    ]
    rc = 0 if _pip_install(python, gpu_urls, timeout=1800) else 1
    if rc == 0 and cuda_status(python):
        log("GPU 加速安装成功，torch.cuda.is_available() = True")
        return 0
    log("GPU 版本安装或验证失败，回退安装 CPU 版 ...")
    cpu_urls = [
        f"{TORCH_MIRROR}torch-2.5.1%2Bcpu-{cp}-{cp}-win_amd64.whl",
        f"{TORCH_MIRROR}torchvision-0.20.1%2Bcpu-{cp}-{cp}-win_amd64.whl",
    ]
    _pip_install(python, cpu_urls, timeout=900)
    log("已回退 CPU 版；识别仍可运行，只是速度较慢")
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="零选项启动引导")
    parser.add_argument("command", nargs="?", default="run",
                        choices=["run", "diagnose", "gpu"])
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器（自动测试用）")
    args = parser.parse_args(argv)
    LOGS.mkdir(parents=True, exist_ok=True)
    if args.command == "diagnose":
        return diagnose()
    if args.command == "gpu":
        return install_gpu()
    enabled = (not args.no_browser) and os.environ.get("NO_BROWSER") != "1"
    return run_server(open_browser_enabled=enabled)


if __name__ == "__main__":
    sys.exit(main())
