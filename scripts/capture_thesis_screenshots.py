"""用当前系统重新截取论文截图（视口截图，避免超长页面导致 Chrome 卡住）。"""
import base64
import sys
import threading
import time
from pathlib import Path

from selenium import webdriver
from werkzeug.serving import make_server

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
from app import create_app  # noqa: E402

OUT = BASE / "docs" / "images" / "thesis"
PORT = 5078
PAGES = [
    ("01-login", "/login", False, 1440),
    ("02-dashboard", "/dashboard", True, 1440),
    ("03-orchards", "/orchards/", True, 1440),
    ("04-orchard-detail", "/orchards/1", True, 1440),
    ("05-plots", "/plots/", True, 1440),
    ("06-plans", "/plans/", True, 1440),
    ("07-plan-detail", "/plans/4", True, 1440),
    ("08-upload", "/images/upload", True, 1440),
    ("09-images", "/images/", True, 1440),
    ("10-image-detail", "/images/47", True, 1440),
    ("11-live", "/live/", True, 1440),
    ("12-results", "/results/", True, 1440),
    ("13-yield-new", "/yields/new", True, 1440),
    ("14-yield-detail", "/yields/54", True, 1440),
    ("15-harvest", "/harvest/", True, 1440),
    ("16-reports", "/reports/", True, 1440),
    ("17-trace", "/plans/4/trace", True, 1440),
    ("18-weather", "/weather/", True, 1440),
    ("19-assistant", "/assistant/", True, 1440),
    ("20-admin-users", "/admin/users", True, 1440),
    ("21-database", "/database/", True, 1440),
    ("22-mobile-dashboard", "/dashboard", True, 390),
    ("23-public-trace", "/plans/t/4/{token}", False, 390),
    ("24-ai-brief", "/dashboard", True, 1440),
]


def cookie(app):
    return app.session_interface.get_signing_serializer(app).dumps(
        {"uid": 1, "_permanent": True})


def main():
    app = create_app()
    from app.routes.plans import trace_token
    with app.app_context():
        token = trace_token(4)
    server = make_server("127.0.0.1", PORT, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    OUT.mkdir(parents=True, exist_ok=True)

    opts = webdriver.ChromeOptions()
    opts.add_argument("--headless=new")
    opts.add_argument("--hide-scrollbars")
    opts.add_argument("--force-device-scale-factor=1")
    opts.add_argument("--force-prefers-reduced-motion")
    drv = webdriver.Chrome(options=opts)
    drv.set_page_load_timeout(25)
    base = f"http://127.0.0.1:{PORT}"
    cookie_name = app.config.get("SESSION_COOKIE_NAME", "session")
    try:
        drv.get(base + "/login")
        logged = False
        for name, path, need_login, width in PAGES:
            if need_login and not logged:
                drv.add_cookie({"name": cookie_name, "value": cookie(app), "path": "/"})
                logged = True
            if not need_login:
                drv.delete_all_cookies()
                logged = False
            mobile = width < 600
            drv.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
                "width": width, "height": 844 if mobile else 900,
                "deviceScaleFactor": 2 if mobile else 1, "mobile": mobile})
            try:
                drv.get(base + path.format(token=token))
            except Exception as e:
                print("SKIP", name, type(e).__name__)
                continue
            time.sleep(5 if name == "24-ai-brief" else 1.6)
            shot = drv.execute_cdp_cmd("Page.captureScreenshot", {"format": "png"})
            (OUT / f"{name}.png").write_bytes(base64.b64decode(shot["data"]))
            print("OK", name, drv.title, flush=True)
    finally:
        drv.quit()
        server.shutdown()


if __name__ == "__main__":
    main()
