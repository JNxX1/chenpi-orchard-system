# =============================================================================
# run.py —— 开发服务器启动入口（双击 启动系统.bat 最终落到这里）
#
# 做三件事：
#   1. 调 create_app() 建好 Flask 应用（这时会连库、建表、注册路由）
#   2. 打印本机和局域网访问地址（答辩时手机扫码/同网访问用）
#   3. 用 host/port 启动内置服务器（开发用；正式部署应换 waitress/gunicorn）
# host 默认 0.0.0.0（局域网可访问），只想本机访问就设环境变量 HOST=127.0.0.1。
# =============================================================================
import os
import socket

from app import create_app

app = create_app()


def _lan_ips():
    """列出本机局域网 IP，供手机访问。
    第一招：UDP connect 外网地址（不发数据包），看系统选了哪张网卡；
    第二招：解析主机名拿所有地址，过滤回环。都失败就返回空列表。"""
    ips = []
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            ips.append(sock.getsockname()[0])
        finally:
            sock.close()
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith("127.") and ip not in ips:   # 排除回环地址
                ips.append(ip)
    except OSError:
        pass
    return ips


if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")      # 0.0.0.0 = 局域网可访问
    port = int(os.environ.get("PORT", "5000"))
    print("=" * 58)
    print(f"本机访问：http://127.0.0.1:{port}")
    if host == "0.0.0.0":
        for ip in _lan_ips():
            print(f"局域网访问：http://{ip}:{port}（手机需在同一 Wi-Fi）")
        print("提示：首次监听时 Windows 防火墙若弹窗，请允许“专用网络”。")
    else:
        print(f"仅监听 {host}:{port}，局域网设备无法访问。")
    print("=" * 58)
    # debug 只在显式设置 FLASK_DEBUG=1 时打开（开启后改代码自动重启，但别在生产用）
    app.run(host=host, port=port, debug=os.environ.get("FLASK_DEBUG") == "1")
