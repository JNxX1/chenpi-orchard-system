$ErrorActionPreference = "Stop"
$name = "陈皮柑果园系统 5000（仅本地子网）"
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "需要管理员权限，正在请求 Windows 授权..." -ForegroundColor Yellow
    Start-Process powershell -Verb RunAs -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $PSCommandPath)
    exit
}
$existing = Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "防火墙规则已存在：$name"
} else {
    New-NetFirewallRule -DisplayName $name -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow -Profile Any -RemoteAddress LocalSubnet | Out-Null
    Write-Host "已创建防火墙规则：$name" -ForegroundColor Green
}
Write-Host "只允许同一局域网访问 5000 端口，不对公网开放。"
Write-Host "手机请用启动窗口打印的当前局域网 IP，不要用旧 IP。"
Read-Host "按回车关闭"
