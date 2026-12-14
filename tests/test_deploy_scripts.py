"""部署脚本与文档的静态检查：零提问、无开发机硬编码、关键步骤齐全。"""
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def read(name):
    return (BASE / name).read_text(encoding="utf-8-sig")


def test_startup_bat_has_no_dev_machine_paths():
    text = read("启动系统.bat")
    assert "D:\\Anaconda" not in text
    assert "D:\\毕业设计" not in text
    assert "%~dp0" in text


def test_bat_files_are_zero_prompt():
    for name in ("启动系统.bat", "打包整个系统.bat"):
        text = read(name)
        lowered = text.lower()
        assert "set /p" not in lowered, name
        assert not re.search(r"(^|\s)choice(\.exe)?(\s|$)", lowered), name
        assert "请选择" not in text
    for name in ("启动系统.bat", "打包整个系统.bat", "高级工具.bat", "打开数据库.bat"):
        first, second = read(name).splitlines()[:2]
        assert first.strip().lower() == "@echo off", name
        assert "chcp 65001" in second, name


def test_startup_bat_contains_key_steps():
    text = read("启动系统.bat")
    for keyword in ("venv", "pip install", ".env", "端口", "浏览器", "bootstrap.py"):
        assert keyword in text, keyword
    assert "python-3.10.11-amd64.exe" in text
    assert "/quiet InstallAllUsers=0 PrependPath=0" in text
    assert "winget install" in text
    assert "3.13" in text and "3.14" in text
    assert "logs\\setup.log" in text


def test_find_python_ranges():
    text = read("scripts/find_python.bat")
    for version in ("3.10", "3.11", "3.12"):
        assert version in text
    assert "sys.version_info" in text
    assert "PYCMD" in text


def test_packaging_bat_is_complete_and_zero_prompt():
    text = read("打包整个系统.bat")
    for keyword in ("portable.py", "数据库", "storage", "models", ".env", "dist"):
        assert keyword in text, keyword
    assert "sqlite3 backup" in text
    assert "D:\\Anaconda" not in text


def test_advanced_tools_menu_and_scripts():
    names = {p.name for p in BASE.glob("*.bat")}
    assert names == {"启动系统.bat", "打包整个系统.bat", "打开数据库.bat", "高级工具.bat"}
    for old in ("诊断环境.bat", "重置管理员密码.bat", "安装GPU加速.bat", "生成演示数据.bat"):
        assert not (BASE / old).exists(), old
    text = read("高级工具.bat")
    for keyword in ("诊断环境", "重置管理员密码", "GPU", "生成演示数据", "YES", "set /p"):
        assert keyword in text, keyword
    for name in ("scripts/portable.py", "scripts/bootstrap.py", "scripts/find_python.bat",
                 "scripts/reset_admin.py", "scripts/seed_industry.py"):
        assert (BASE / name).is_file(), name
    assert "数据库路径" in read("打开数据库.bat")


def test_bootstrap_has_portable_venv_and_torch_mirror():
    text = read("scripts/bootstrap.py")
    assert 'values.get("home"' in text
    assert 'values.get("base-executable"' in text
    assert "pytorch-wheels/cpu/" in text
    assert "torch-2.5.1%2Bcpu-" in text
    assert "PIP_NET_ARGS" in text and '"--timeout", "45"' in text


def test_bootstrap_prints_lan_urls():
    text = read("scripts/bootstrap.py")
    assert "def print_urls" in text
    assert "局域网访问" in text and "127.0.0.1" in text
    assert "手机需与电脑在同一 Wi-Fi/热点" in text


def test_deployment_doc_exists():
    doc = BASE / "docs" / "跨电脑部署.md"
    assert doc.is_file()
    text = doc.read_text(encoding="utf-8")
    for keyword in ("打包整个系统.bat", "启动系统.bat", "密码是哈希", "SQLite", "端口"):
        assert keyword in text, keyword


def test_bat_files_utf8_no_bom():
    for name in ("启动系统.bat", "打包整个系统.bat", "高级工具.bat", "打开数据库.bat"):
        data = (BASE / name).read_bytes()
        assert not data.startswith(b"\xef\xbb\xbf"), name
