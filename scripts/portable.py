"""整套克隆：.env 修正、SQLite 一致性备份、完整打包与校验。

命令行：
    python scripts/portable.py package [--out dist]     # 生成完整 zip（零提问）
    python scripts/portable.py verify <zip>             # 校验包内容

设计原则：
- 打包只读源数据库（sqlite3 backup API，服务运行中也能拿到一致快照）；
- 不修改源项目：不改 users 表、不重置密码、不改源 .env；
- 默认全带：数据库、storage、models/*.pt、.env、代码、文档；
- 排除 .venv、logs、__pycache__、个人简历/任务书等。
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import socket
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

CODE_DIRS = ("app", "scripts", "docs", "tests")
CODE_FILES = ("requirements.txt", "run.py", "README.md", "STATUS.md", "TODO.md", ".env.example")
EXCLUDED_DIRS = {
    ".venv", ".git", ".idea", ".vscode", "__pycache__", ".pytest_cache", "logs", "runs",
    "datasets", "tmp", "tmp9", "dist", "素材", "samples", ".claude", "backups",
}
PRIVATE_RE = re.compile(r"(简历|任务书|提交书|实训|\.docx?$|\.pdf$)", re.IGNORECASE)
RUNTIME_INSTALLER = "python-3.10.11-amd64.exe"
PLACEHOLDER_SECRETS = {"", "请改成随机长字符串", "dev-only-change-me", "change-me",
                       "changeme", "your-secret-key"}
PLACEHOLDER_HINTS = ("change-me", "changeme", "change_me", "placeholder", "your-secret",
                     "请改", "修改我")
DEFAULT_MODEL = "models/chenpigan_best.pt"
NEW_ENV_KEYS = [
    ("AUTH_ENABLED", "1"), ("ADMIN_USERNAME", "admin"), ("ADMIN_PASSWORD", "admin123"),
    ("SESSION_HOURS", "8"),
    ("MODEL_PATH", DEFAULT_MODEL), ("MODEL_CONF", "0.25"), ("MODEL_IOU", "0.45"),
    ("MODEL_DEVICE", ""), ("ALLOW_DEMO_DETECTOR", "1"),
    ("LLM_ENABLED", "0"), ("LLM_PROVIDER", "ollama"),
    ("LLM_BASE_URL", "http://127.0.0.1:11434"), ("LLM_MODEL", "qwen3:8b"),
    ("WEATHER_ENABLED", "1"), ("WEATHER_PROVIDER", "open-meteo"),
    ("WEATHER_BASE_URL", "https://api.open-meteo.com/v1/forecast"),
    ("WEATHER_DEFAULT_LAT", "22.4585"), ("WEATHER_DEFAULT_LON", "113.0325"),
    ("WEATHER_DEFAULT_NAME", "广东省江门市新会区"),
    ("WEATHER_TIMEOUT", "8"), ("WEATHER_CACHE_MINUTES", "30"),
    ("WEATHER_FORECAST_DAYS", "7"),
]
ENSURE_KEYS = ["AUTH_ENABLED", "ADMIN_USERNAME", "SESSION_HOURS", "MODEL_PATH", "MODEL_CONF",
               "MODEL_IOU", "MODEL_DEVICE", "ALLOW_DEMO_DETECTOR", "LLM_ENABLED",
               "WEATHER_ENABLED", "WEATHER_PROVIDER", "WEATHER_BASE_URL",
               "WEATHER_DEFAULT_LAT", "WEATHER_DEFAULT_LON", "WEATHER_DEFAULT_NAME",
               "WEATHER_TIMEOUT", "WEATHER_CACHE_MINUTES", "WEATHER_FORECAST_DAYS"]


# ---------------------------------------------------------------- 基础工具
def sha256_file(path):
    path = Path(path)
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _truthy(value):
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def is_placeholder_secret(value):
    """空值、示例值或包含 change-me / placeholder 等提示的密钥都视为占位符。"""
    value = str(value or "").strip().strip('"').strip("'")
    if value in PLACEHOLDER_SECRETS:
        return True
    lowered = value.lower()
    return any(hint in lowered for hint in PLACEHOLDER_HINTS)


def read_env(path):
    """读取 .env 为 dict（不处理引号、不展开变量，够用即可）。"""
    path = Path(path)
    data = {}
    if not path.is_file():
        return data
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        data[key.strip()] = value.strip()
    return data


def _backup_name(path):
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = path.with_name(f"{path.name}.bak_{stamp}")
    index = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak_{stamp}_{index}")
        index += 1
    return candidate


def _is_inside(path, root):
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (ValueError, OSError):
        return False


def _port_open(host, port, timeout=1.0):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _cuda_available():
    try:
        import torch  # 只在 MODEL_DEVICE 非空时才导入
        return bool(torch.cuda.is_available())
    except Exception:
        return False


# ---------------------------------------------------------------- SQLite 备份
def sqlite_backup(src, dst):
    """用 sqlite3 backup API 生成一致快照，源库保持只读。"""
    src, dst = Path(src), Path(dst)
    if not src.is_file():
        raise FileNotFoundError(f"数据库不存在：{src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    uri = src.resolve().as_uri() + "?mode=ro"
    source = sqlite3.connect(uri, uri=True, timeout=15)
    try:
        target = sqlite3.connect(str(dst))
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()
    return dst


def db_counts(db_path):
    """统计包内快照的用户数、影像数（只读，不改数据）。"""
    counts = {"users": 0, "images": 0, "orchards": 0}
    try:
        conn = sqlite3.connect(str(db_path))
        try:
            for table in counts:
                try:
                    counts[table] = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                except sqlite3.DatabaseError:
                    counts[table] = 0
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        pass
    return counts


# ---------------------------------------------------------------- .env 修正
def sanitize_env(env_path, out_path=None, project_root=None, runtime_checks=True,
                 overrides=None, cuda_check=None):
    """修正 .env 中的绝对路径 / 失效配置，返回改动清单。

    - 源文件不会被修改，除非 out_path 为空（就地修改，会先备份）；
    - runtime_checks=False 用于打包（不在开发机判断目标机的 CUDA / Ollama）。
    """
    env_path = Path(env_path)
    project_root = Path(project_root or env_path.parent)
    out_path = Path(out_path) if out_path else env_path
    overrides = dict(overrides or {})
    changes = []
    backup_path = None

    if env_path.is_file():
        lines = env_path.read_text(encoding="utf-8-sig").splitlines()
    else:
        lines = [f"# 由脚本生成 {datetime.now():%Y-%m-%d %H:%M:%S}",
                 f"SECRET_KEY={_random_secret()}"]
        for key, value in NEW_ENV_KEYS:
            lines.append(f"{key}={value}")
        changes.append("未找到 .env，已生成默认配置")

    parsed = []
    present = set()
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            parsed.append({"raw": raw, "key": None})
            continue
        key, _, value = stripped.partition("=")
        key, value = key.strip(), value.strip()
        present.add(key)
        parsed.append({"raw": raw, "key": key, "value": value})

    def set_value(entry, value, reason):
        if value is None:
            entry["drop"] = True
            changes.append(reason + "（已删除该行）")
        elif entry.get("value") != value:
            entry["value"] = value
            entry["raw"] = f"{entry['key']}={value}"
            changes.append(reason)

    for entry in parsed:
        key = entry.get("key")
        if not key:
            continue
        value = entry.get("value", "")
        if key in overrides:
            set_value(entry, overrides[key], f"{key} 按打包需要修正为 {overrides[key]}")
            continue
        if key == "DATABASE_URL":
            raw = value[len("sqlite:///"):] if value.startswith("sqlite:///") else value
            candidate = Path(raw)
            if candidate.is_absolute() or not (project_root / candidate).exists():
                set_value(entry, None, f"DATABASE_URL 指向绝对路径或不存在的位置（{value}），改用默认 instance/orchard.db")
        elif key == "STORAGE_DIR":
            candidate = Path(value)
            if candidate.is_absolute() or not (project_root / candidate).exists():
                set_value(entry, None, f"STORAGE_DIR 指向绝对路径或不存在的位置（{value}），改用默认 storage/")
        elif key == "MODEL_PATH":
            candidate = Path(value)
            if candidate.is_absolute():
                if candidate.is_file() and _is_inside(candidate, project_root):
                    rel = candidate.resolve().relative_to(Path(project_root).resolve()).as_posix()
                    set_value(entry, rel, f"MODEL_PATH 改为项目内相对路径 {rel}")
                elif candidate.is_file():
                    changes.append(f"MODEL_PATH 指向项目外文件 {candidate}（打包时会复制进 models/）")
                else:
                    set_value(entry, DEFAULT_MODEL, f"MODEL_PATH 指向不存在的文件（{value}），改为 {DEFAULT_MODEL}")
        elif key == "SECRET_KEY":
            if is_placeholder_secret(value):
                new_secret = _random_secret()
                set_value(entry, new_secret, "SECRET_KEY 为空或仍是占位符，已生成随机值")
        elif key == "AUTH_ENABLED":
            if not _truthy(value):
                set_value(entry, "1", "AUTH_ENABLED=0 已改为 1（系统有账号角色，必须开启登录）")
        elif key == "MODEL_DEVICE" and runtime_checks:
            if value.strip().lower() not in ("", "cpu"):
                available = cuda_check() if callable(cuda_check) else _cuda_available()
                if not available:
                    set_value(entry, "", f"MODEL_DEVICE={value} 但当前环境 torch.cuda.is_available()=False，已改为空（自动选 CPU）")
        elif key == "LLM_ENABLED" and runtime_checks:
            provider = next((e.get("value") for e in parsed if e.get("key") == "LLM_PROVIDER"), "ollama")
            if _truthy(value) and (provider or "").lower() == "ollama" and not _port_open("127.0.0.1", 11434):
                set_value(entry, "0", "LLM_ENABLED=1 但本机 11434 端口不可达，助手将使用规则问答")

    existing_keys = {entry.get("key") for entry in parsed if entry.get("key")}
    for key in ENSURE_KEYS:
        if key not in existing_keys:
            default = dict(NEW_ENV_KEYS)[key]
            parsed.append({"raw": f"{key}={default}", "key": key, "value": default})
            changes.append(f"补充缺失配置 {key}={default}")

    output = []
    for entry in parsed:
        if entry.get("drop"):
            continue
        output.append(entry.get("raw", ""))
    text = "\n".join(output).strip() + "\n"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path == env_path and not changes and env_path.is_file():
        # 无需修改时不重写、不产生多余备份
        return {"path": str(out_path), "backup": None, "changes": [],
                "created": False, "values": read_env(out_path)}
    if out_path.exists() and out_path == env_path:
        backup_path = _backup_name(out_path)
        shutil.copy2(out_path, backup_path)
    out_path.write_text(text, encoding="utf-8", newline="\n")
    return {"path": str(out_path), "backup": str(backup_path) if backup_path else None,
            "changes": changes, "created": not env_path.is_file(),
            "values": read_env(out_path)}


def _random_secret():
    import secrets
    return secrets.token_hex(32)


# ---------------------------------------------------------------- 打包
def _skip_path(rel, root):
    parts = rel.parts
    if any(part in EXCLUDED_DIRS for part in parts):
        return True
    if len(parts) >= 2 and parts[0] == "instance" and parts[1] == "backups":
        return True
    # 论文是答辩交付物，允许进包；其他简历/任务书/Word/PDF 仍排除。
    if rel.as_posix() in ("docs/论文初稿-陈皮柑果园智慧管理系统.docx",
                          "docs/论文-陈皮柑果园智慧管理系统.docx"):
        return False
    if PRIVATE_RE.search(rel.name):
        return True
    if rel.name.endswith((".pyc", ".pyo", ".tmp")):
        return True
    return False


def _include_code(rel):
    if len(rel.parts) == 1:
        return rel.name in CODE_FILES or rel.suffix.lower() == ".bat"
    return rel.parts[0] in CODE_DIRS


def _iter_code_files(root):
    for path in sorted(Path(root).rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if _skip_path(rel, root) or not _include_code(rel):
            continue
        yield rel


def _copy_tree(src, dst):
    count = 0
    src, dst = Path(src), Path(dst)
    if not src.is_dir():
        return count
    for path in src.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(src)
        if any(part in EXCLUDED_DIRS or part == "__pycache__" for part in rel.parts):
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        count += 1
    return count


def _zip_dir(staging, zip_path):
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as zf:
        for base in ("instance", "storage", "models", "runtime"):
            directory = staging / base
            if directory.is_dir():
                zf.write(directory, f"{base}/")
        for path in sorted(staging.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(staging).as_posix())


def build_full_package(project_root=None, output_dir=None, runtime_checks=False):
    """生成完整 zip。返回包路径、体积、用户/影像/文件数与源文件哈希校验结果。"""
    root = Path(project_root or BASE_DIR).resolve()
    out_dir = Path(output_dir or (root / "dist")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    staging = out_dir / f"_staging_{stamp}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    zip_path = out_dir / f"陈皮柑果园系统_完整版_{stamp}.zip"
    index = 1
    while zip_path.exists():
        zip_path = out_dir / f"陈皮柑果园系统_完整版_{stamp}_{index}.zip"
        index += 1

    source_db = root / "instance" / "orchard.db"
    source_env = root / ".env"
    db_hash_before = sha256_file(source_db)
    env_hash_before = sha256_file(source_env)
    changes = []

    # 1) 代码与文档
    for rel in _iter_code_files(root):
        target = staging / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, target)

    # 2) 数据库一致性快照
    (staging / "instance").mkdir(parents=True, exist_ok=True)
    if source_db.is_file():
        sqlite_backup(source_db, staging / "instance" / "orchard.db")
    else:
        changes.append("源项目没有 instance/orchard.db，包内将为首次启动新建空库")

    # 3) storage（若 .env 指向项目外，复制进来并改回默认）
    source_env_values = read_env(source_env)
    overrides = {}
    external_storage = None
    raw_storage = (source_env_values.get("STORAGE_DIR") or "").strip()
    if raw_storage:
        candidate = Path(raw_storage)
        if candidate.is_absolute() and candidate.is_dir() and not _is_inside(candidate, root):
            external_storage = candidate
    storage_src = external_storage or (root / "storage")
    storage_files = _copy_tree(storage_src, staging / "storage")
    if external_storage:
        overrides["STORAGE_DIR"] = None
        changes.append(f"STORAGE_DIR 指向项目外 {external_storage}，已复制到包内 storage/")
    for sub in ("originals", "results", "reports"):
        (staging / "storage" / sub).mkdir(parents=True, exist_ok=True)

    # 4) 模型：项目内全部 .pt；.env 指向项目外时复制并改写
    model_files = 0
    models_dst = staging / "models"
    models_dst.mkdir(parents=True, exist_ok=True)
    raw_model = (source_env_values.get("MODEL_PATH") or "").strip()
    external_model = None
    if raw_model:
        candidate = Path(raw_model)
        if candidate.is_absolute() and candidate.is_file() and not _is_inside(candidate, root):
            external_model = candidate
    if (root / "models").is_dir():
        for path in sorted((root / "models").glob("*.pt")):
            shutil.copy2(path, models_dst / path.name)
            model_files += 1
    if external_model:
        shutil.copy2(external_model, models_dst / external_model.name)
        overrides["MODEL_PATH"] = f"models/{external_model.name}"
        model_files += 1
        changes.append(f"MODEL_PATH 指向项目外 {external_model}，已复制到 models/ 并改写")
    readme = root / "models" / "README.md"
    if readme.is_file():
        shutil.copy2(readme, models_dst / "README.md")

    # 5) .env 可移植版本（不修改源 .env）
    env_result = sanitize_env(source_env, out_path=staging / ".env", project_root=root,
                              runtime_checks=runtime_checks, overrides=overrides)
    changes.extend(env_result["changes"])

    # 6) runtime Python 安装包（存在就带）
    runtime_src = root / "runtime"
    if runtime_src.is_dir():
        for name in (RUNTIME_INSTALLER, "PYTHON_LICENSE.txt", RUNTIME_INSTALLER + ".sha256"):
            if (runtime_src / name).is_file():
                (staging / "runtime").mkdir(exist_ok=True)
                shutil.copy2(runtime_src / name, staging / "runtime" / name)

    # 7) 打 zip 并清理暂存目录
    _zip_dir(staging, zip_path)
    shutil.rmtree(staging, ignore_errors=True)

    db_hash_after = sha256_file(source_db)
    env_hash_after = sha256_file(source_env)
    counts = None
    snapshot = zip_path  # 从 zip 里的快照统计
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(snapshot) as zf:
            if "instance/orchard.db" in zf.namelist():
                zf.extract("instance/orchard.db", tmp)
                counts = db_counts(Path(tmp) / "instance" / "orchard.db")
    counts = counts or {"users": 0, "images": 0, "orchards": 0}

    return {
        "zip": str(zip_path),
        "size": zip_path.stat().st_size if zip_path.exists() else 0,
        "users": counts["users"], "images": counts["images"], "orchards": counts["orchards"],
        "storage_files": storage_files,
        "model_files": model_files,
        "source_unchanged": db_hash_before == db_hash_after and env_hash_before == env_hash_after,
        "db_sha256": db_hash_after, "env_sha256": env_hash_after,
        "changes": changes,
    }


# ---------------------------------------------------------------- 校验
REQUIRED_ENTRIES = ("app/__init__.py", "run.py", "启动系统.bat", "打包整个系统.bat",
                    "requirements.txt", ".env", "instance/orchard.db")


def verify_package(zip_path):
    zip_path = Path(zip_path)
    result = {"ok": False, "missing": [], "forbidden": [], "users": 0, "images": 0,
              "size": zip_path.stat().st_size if zip_path.is_file() else 0}
    if not zip_path.is_file():
        result["missing"] = list(REQUIRED_ENTRIES)
        return result
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        result["missing"] = [name for name in REQUIRED_ENTRIES if name not in names]
        result["forbidden"] = sorted({name for name in names
                                      if name.startswith((".venv/", "logs/", "__pycache__/"))
                                      or "/__pycache__/" in name})
        if "instance/orchard.db" in names:
            with tempfile.TemporaryDirectory() as tmp:
                zf.extract("instance/orchard.db", tmp)
                counts = db_counts(Path(tmp) / "instance" / "orchard.db")
                result["users"], result["images"] = counts["users"], counts["images"]
    result["ok"] = not result["missing"] and not result["forbidden"]
    return result


# ---------------------------------------------------------------- CLI
def _print_changes(title, changes):
    print(title)
    if not changes:
        print("  （无需修改）")
    for item in changes:
        print(f"  - {item}")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[0] if argv else "package"
    if command == "package":
        out = None
        if "--out" in argv:
            out = argv[argv.index("--out") + 1]
        print("正在生成完整分发包（包含数据库、storage、模型与 .env）...")
        result = build_full_package(output_dir=out)
        _print_changes("配置修正：", result["changes"])
        print(f"包路径：{result['zip']}")
        print(f"大小：{result['size'] / 1024 / 1024:.2f} MB")
        print(f"用户数：{result['users']} · 果园数：{result['orchards']} · 影像数：{result['images']}")
        print(f"storage 文件：{result['storage_files']} · 模型文件：{result['model_files']}")
        if not result["source_unchanged"]:
            print("错误：检测到源数据库或源 .env 发生变化，请检查！")
            return 2
        print("源项目数据库与 .env 的 SHA256 打包前后一致，未被修改。")
        return 0
    if command == "verify":
        if len(argv) < 2:
            print("用法：python scripts/portable.py verify <zip>")
            return 2
        result = verify_package(argv[1])
        print(f"校验：{'通过' if result['ok'] else '失败'}")
        if result["missing"]:
            print("缺少：" + "、".join(result["missing"]))
        if result["forbidden"]:
            print("包含应排除内容：" + "、".join(result["forbidden"]))
        print(f"用户数：{result['users']} · 影像数：{result['images']}")
        return 0 if result["ok"] else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
