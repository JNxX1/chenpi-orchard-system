"""整套克隆打包：快照一致性、账号保留、排除项与 .env 修正（不接触真实项目）。"""
import hashlib
import sqlite3
import zipfile
from pathlib import Path

import pytest
from werkzeug.security import check_password_hash, generate_password_hash

from scripts import portable


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_project(root: Path):
    (root / "app").mkdir(parents=True)
    (root / "app" / "__init__.py").write_text("# app\n", encoding="utf-8")
    (root / "scripts").mkdir()
    (root / "scripts" / "portable.py").write_text("# portable\n", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs" / "跨电脑部署.md").write_text("# 部署\n", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_x.py").write_text("# test\n", encoding="utf-8")
    for name in ("run.py", "requirements.txt", "README.md", "STATUS.md", "TODO.md",
                 ".env.example"):
        (root / name).write_text(f"# {name}\n", encoding="utf-8")
    (root / "启动系统.bat").write_text("@echo off\n", encoding="utf-8")
    (root / "打包整个系统.bat").write_text("@echo off\n", encoding="utf-8")

    (root / "instance").mkdir()
    db = root / "instance" / "orchard.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT UNIQUE, "
                 "password_hash TEXT, role TEXT, is_active INTEGER)")
    conn.execute("CREATE TABLE images (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("CREATE TABLE orchards (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO users VALUES (1, 'admin', ?, '管理员', 1)",
                 (generate_password_hash("admin-secret", method="pbkdf2:sha256"),))
    conn.execute("INSERT INTO users VALUES (2, 'demo_user', ?, '普通用户', 1)",
                 (generate_password_hash("demo123456", method="pbkdf2:sha256"),))
    conn.execute("INSERT INTO images VALUES (1, 'a.jpg')")
    conn.execute("INSERT INTO orchards VALUES (1, '演示果园')")
    conn.commit()
    conn.close()

    (root / "storage" / "originals").mkdir(parents=True)
    (root / "storage" / "originals" / "a.jpg").write_bytes(b"fake-jpg")
    (root / "models").mkdir()
    (root / "models" / "demo.pt").write_bytes(b"fake-model")
    (root / "models" / "README.md").write_text("# models\n", encoding="utf-8")

    (root / ".env").write_text(
        "SECRET_KEY=\n"
        "DATABASE_URL=sqlite:///Z:/不存在的盘/instance/orchard.db\n"
        "STORAGE_DIR=Z:/不存在的盘/storage\n"
        "AUTH_ENABLED=0\n"
        "ADMIN_PASSWORD=keep-me\n"
        "LLM_ENABLED=1\n"
        "LLM_PROVIDER=openai\n"
        "LLM_API_KEY=sk-keep-this\n",
        encoding="utf-8")

    # 应被排除的内容
    (root / ".venv" / "Scripts").mkdir(parents=True)
    (root / ".venv" / "Scripts" / "python.exe").write_bytes(b"x")
    (root / "logs").mkdir()
    (root / "logs" / "run.log").write_text("log", encoding="utf-8")
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "x.pyc").write_bytes(b"x")
    (root / "app" / "__pycache__").mkdir()
    (root / "app" / "__pycache__" / "y.pyc").write_bytes(b"x")
    (root / "docs" / "简历-三个项目.docx").write_bytes(b"private")
    (root / "instance" / "backups").mkdir()
    (root / "instance" / "backups" / "old.db").write_bytes(b"old")
    (root / "samples").mkdir()
    (root / "samples" / "x.jpg").write_bytes(b"x")
    return db


def test_build_full_package_keeps_accounts_and_data(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    db = make_project(root)
    env = root / ".env"
    db_hash, env_hash = sha(db), sha(env)

    result = portable.build_full_package(project_root=root, output_dir=root / "dist")

    assert Path(result["zip"]).is_file()
    assert result["users"] == 2
    assert result["images"] == 1
    assert result["source_unchanged"] is True
    assert sha(db) == db_hash and sha(env) == env_hash

    with zipfile.ZipFile(result["zip"]) as zf:
        names = zf.namelist()
        assert "storage/originals/a.jpg" in names
        assert "models/demo.pt" in names
        assert "instance/orchard.db" in names
        assert ".env" in names
        assert not any(n.startswith((".venv/", "logs/", "__pycache__/")) for n in names)
        assert not any("__pycache__" in n for n in names)
        assert not any("简历" in n for n in names)
        assert not any("backups" in n for n in names)
        assert not any(n.startswith("samples/") for n in names)
        with zf.open("instance/orchard.db") as handle:
            extracted = tmp_path / "packed.db"
            extracted.write_bytes(handle.read())
        with zf.open(".env") as handle:
            packed_env = handle.read().decode("utf-8")

    conn = sqlite3.connect(extracted)
    demo = conn.execute("SELECT username, password_hash, role, is_active FROM users "
                        "WHERE username='demo_user'").fetchone()
    assert demo is not None
    assert demo[2] == "普通用户" and demo[3] == 1
    assert check_password_hash(demo[1], "demo123456")
    assert not check_password_hash(demo[1], "wrong")
    admin_hash = conn.execute("SELECT password_hash FROM users WHERE username='admin'").fetchone()[0]
    conn.close()
    source_conn = sqlite3.connect(db)
    source_admin = source_conn.execute("SELECT password_hash FROM users WHERE username='admin'").fetchone()[0]
    source_conn.close()
    assert admin_hash == source_admin
    assert "不存在的盘" not in packed_env
    assert "DATABASE_URL" not in packed_env
    assert "STORAGE_DIR" not in packed_env
    assert "LLM_API_KEY=sk-keep-this" in packed_env
    assert "ADMIN_PASSWORD=keep-me" in packed_env
    assert "SECRET_KEY=" in packed_env
    assert "AUTH_ENABLED=1" in packed_env
    secret = [line for line in packed_env.splitlines() if line.startswith("SECRET_KEY=")][0]
    assert len(secret.split("=", 1)[1]) >= 32


def test_sanitize_env_removes_absolute_paths(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "instance").mkdir()
    (root / "instance" / "orchard.db").write_bytes(b"")
    env = root / ".env"
    env.write_text(
        "DATABASE_URL=sqlite:///D:\\毕业设计\\instance\\orchard.db\n"
        "STORAGE_DIR=D:\\毕业设计\\storage\n"
        "MODEL_PATH=D:\\毕业设计\\models\\missing.pt\n"
        "SECRET_KEY=请改成随机长字符串\n"
        "AUTH_ENABLED=0\n"
        "LLM_PROVIDER=openai\n"
        "LLM_API_KEY=sk-abc\n"
        "WEATHER_DEFAULT_NAME=广东省江门市新会区\n",
        encoding="utf-8")
    out = root / "out.env"
    result = portable.sanitize_env(env, out_path=out, project_root=root, runtime_checks=False)
    text = out.read_text(encoding="utf-8")
    assert "DATABASE_URL" not in text
    assert "STORAGE_DIR" not in text
    assert "MODEL_PATH=models/chenpigan_best.pt" in text
    assert "AUTH_ENABLED=1" in text
    assert "LLM_API_KEY=sk-abc" in text
    assert "WEATHER_DEFAULT_NAME=广东省江门市新会区" in text
    secret = [line for line in text.splitlines() if line.startswith("SECRET_KEY=")][0]
    assert secret.split("=", 1)[1] not in ("", "请改成随机长字符串")
    assert any("DATABASE_URL" in c for c in result["changes"])


def test_sanitize_env_replaces_dev_secret(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    env = root / ".env"
    env.write_text("SECRET_KEY=orchard-local-dev-2026-change-me\n", encoding="utf-8")
    out = root / "out.env"
    portable.sanitize_env(env, out_path=out, project_root=root, runtime_checks=False)
    text = out.read_text(encoding="utf-8")
    assert "orchard-local-dev-2026-change-me" not in text
    secret = [line for line in text.splitlines() if line.startswith("SECRET_KEY=")][0]
    assert len(secret.split("=", 1)[1]) >= 32


def test_sanitize_env_creates_and_backs_up(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    out = root / ".env"
    portable.sanitize_env(out, project_root=root, runtime_checks=False)
    text = out.read_text(encoding="utf-8")
    assert "ADMIN_PASSWORD=admin123" in text
    assert "WEATHER_ENABLED=1" in text
    assert "AUTH_ENABLED=1" in text
    out.write_text(text + "SECRET_KEY=\n", encoding="utf-8")
    result = portable.sanitize_env(out, project_root=root, runtime_checks=False)
    assert result["backup"] and Path(result["backup"]).is_file()
    assert "请改成随机" not in out.read_text(encoding="utf-8")


def test_verify_package(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    make_project(root)
    result = portable.build_full_package(project_root=root, output_dir=root / "dist")
    check = portable.verify_package(result["zip"])
    assert check["ok"] is True
    assert check["missing"] == [] and check["forbidden"] == []
    assert check["users"] == 2


def test_sqlite_backup_is_consistent(tmp_path):
    src = tmp_path / "src.db"
    conn = sqlite3.connect(src)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    conn.executemany("INSERT INTO t (v) VALUES (?)", [(f"v{i}",) for i in range(100)])
    conn.commit()
    dst = tmp_path / "out" / "copy.db"
    portable.sqlite_backup(src, dst)
    check = sqlite3.connect(dst)
    assert check.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 100
    check.close()
    conn.close()
