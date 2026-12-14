# 陈皮柑果园智慧管理系统

<p align="center">
  <img src="docs/images/v2/02-dashboard.jpg" alt="果园数据驾驶舱" width="920">
</p>

面向新会陈皮柑果园的本地化 Web 系统，覆盖「果园/地块建档 → 巡检批次 → 影像/视频上传 → YOLOv8 检测 → 人工复核 → 估产 → 采收 → 报表 → 批次追溯」的完整闭环。

系统面向 Windows 单机/局域网，默认 SQLite + 本地文件存储；AI 助手、天气和模型均为可选增强，模型不可用时核心业务仍可运行。

<p>
  <b>Python 3.10</b> · <b>Flask 3.1</b> · <b>SQLite</b> · <b>Ultralytics YOLOv8</b> · <b>143 条 pytest</b> · <b>Windows 本地运行</b>
</p>

## 核心功能截图

<table>
<tr>
<td width="50%">
  <img src="docs/images/v2/09-detect-pair.jpg" alt="YOLO 果实检测">
  <br><sub><b>YOLO 果实检测</b>：原图 / 结果图对照，检测框、置信度、类别、相对大小与颜色成熟度逐目标落库，可人工复核。</sub>
</td>
<td width="50%">
  <img src="docs/images/v2/15-live-video.jpg" alt="实时识别">
  <br><sub><b>实时识别</b>：图片 / 摄像头 / 视频逐帧检测；视频用轻量 IoU 跟踪给出近似唯一数；选果园后可现场估算产量与产值（不写库）。</sub>
</td>
</tr>
<tr>
<td>
  <img src="docs/images/v2/17-weather.jpg" alt="天气作业窗口">
  <br><sub><b>天气作业窗口</b>：Open-Meteo 7 天预报 → 规则风险 → 宜/慎/停作业窗口 → 受影响计划改期 → AI 解释原因。</sub>
</td>
<td>
  <img src="docs/images/v2/28-assistant-chat.jpg" alt="业务助手">
  <br><sub><b>业务助手</b>：模型先把问题变成结构化意图，后端 SQL 查库，模型只负责组织语言；回答可展开「查看数据库依据」。</sub>
</td>
</tr>
<tr>
<td>
  <img src="docs/images/v2/39-yield-detail.jpg" alt="产量估算">
  <br><sub><b>产量估算</b>：单株 / 地块 / 全园，参数、公式、泊松抽样区间与可信度留痕，并与实际采收对比。</sub>
</td>
<td>
  <img src="docs/images/v2/23-reports.jpg" alt="报表中心">
  <br><sub><b>报表中心</b>：巡检 / 分级 / 估产三类报表，预览、Excel / PDF 导出、自动归档、AI 摘要；数值与页面一致。</sub>
</td>
</tr>
<tr>
<td>
  <img src="docs/images/v2/35-plans.jpg" alt="巡检计划与批次">
  <br><sub><b>巡检批次</b>：计划进度由影像实际识别数计算；批次详情直连上传、批量识别、估产和公开追溯二维码。</sub>
</td>
<td>
  <img src="docs/images/v2/31-plan-trace.jpg" alt="批次追溯">
  <br><sub><b>批次追溯</b>：带 HMAC 签名的公开页（免登录只读）+ 二维码，展示进度、影像、识别、复核和批次链路。</sub>
</td>
</tr>
</table>

<p>
  <img src="docs/images/v2/43-mobile-dashboard.jpg" alt="手机端驾驶舱" width="250">
  &nbsp;&nbsp;
  <img src="docs/images/v2/32-public-trace.jpg" alt="扫码公开追溯" width="250">
</p>

> 以上截图由当前版本基于演示库截取，演示数据在页面和报表中均带「演示」标记。更多截图见 [`docs/images/v2/`](docs/images/v2/)（核心功能）、[`docs/images/routes/`](docs/images/routes/)（逐页截图）。

## 主要功能

- **数据驾驶舱**：果园、地块、计划、影像、识别、估产汇总；地块覆盖表、最近巡检、图表、AI 今日简报、未来 3 天天气与风险。
- **果园 / 地块**：增删改查，编号唯一、面积、品种、株数、经纬度；果园定位用于天气模块。
- **巡检计划与批次**：批次、日期、负责人、巡检方式、状态；进度 = 已识别影像 ÷ 影像总数，按实际记录计算。
- **影像管理**：JPG / JPEG / PNG 多图上传；MP4 / MOV / WEBM / MKV / AVI 视频上传并均匀抽帧归档；类型、内容、大小校验；UUID 文件名；原图与结果图分开存储；归档、异常标记、重新/批量识别。
- **实时识别**：摄像头、图片、视频逐帧检测；视频轻量 IoU 跟踪、近似唯一数；不写数据库，可按当前帧估算全园产量与产值。
- **识别结果**：按果园 / 地块 / 批次 / 时间 / 类别筛选；原图、结果图、检测框明细；相对大小与颜色成熟度分布；人工复核与原始结果分开保存；AI 复核建议。
- **产量估算**：单株 / 地块 / 全园三级；保存数据来源、参数、公式、估算数量与时间；泊松 95% 抽样区间与可信度；与实际采收偏差对比。
- **采收记录**：按果园 / 地块 / 年份登记实际产量，供估产对比。
- **报表中心**：巡检报告、果实分级统计、估产报告；Excel（OpenPyXL）+ PDF（ReportLab，中文正常）；报告归档可重复下载；AI 摘要（可选）。
- **批次追溯**：批次详情生成签名二维码；公开页免登录只读；签名错误返回 404，防止猜测 id 遍历。
- **天气**：Open-Meteo 7 天预报、风险规则、作业窗口（宜/慎/停）、受影响计划改期、AI 解释；无 key，30 分钟缓存，断网明确降级。
- **AI 助手与大模型分析**：业务助手（意图识别、数据库依据、追问建议、对话持久化）；AI 今日简报；报表摘要；复核建议；天气解释。**数字全部来自数据库**；模型不可用或回答与数据库事实明显矛盾时，回退规则版本 / 数据库事实。
- **系统管理**：管理员 / 普通用户角色、注册、启用禁用、重置密码；只读数据浏览（11 张表、搜索、翻页、CSV 导出）。

## 技术栈

| 层次 | 选型 |
|---|---|
| 后端 | Python 3.10–3.12 · Flask 3.1 · Flask-SQLAlchemy / SQLAlchemy · SQLite（WAL） |
| 前端 | Jinja2 模板 · 原生 CSS / JavaScript · Chart.js（本地文件，不依赖 CDN） |
| 视觉识别 | Ultralytics YOLOv8 · OpenCV · Pillow · NumPy |
| 报表导出 | OpenPyXL（Excel）· ReportLab（PDF）· qrcode（追溯二维码） |
| 大模型（可选） | 本机 Ollama（默认 qwen3:8b）或任意 OpenAI 兼容接口 |
| 测试 | pytest（143 条）· requests（端到端自检） |
| 运行环境 | Windows 10/11 · 单机 / 局域网 · 可选 NVIDIA GPU |

## 快速开始

### 源码运行

```powershell
python -m pip install -r requirements.txt
python scripts/bootstrap.py run
```

也可以直接双击根目录的 **启动系统.bat**：它会寻找 Python 3.10–3.12、复用或创建 `.venv`、安装依赖、校验 `.env`、自动选择端口并打开浏览器。默认地址：<http://127.0.0.1:5000>。首次启动会创建 `instance/orchard.db`、`storage/` 和初始管理员。

- 初始账号：`admin`，初始密码：`admin123`（首次登录提示修改密码）；
- 普通用户可在登录页自助注册；
- 端口被占用时启动脚本会自动改用 5001–5010，以终端地址为准。

> 源码仓库不包含数据库、上传文件、模型权重与 `.env`。首次运行时若没有 `models/*.pt`，识别会明确提示并回退到 OpenCV 演示模式（可在 `.env` 关闭）；模型权重可从完整包复制，或按文档训练。

### 完整包

1. 解压 `陈皮柑果园系统_完整版_*.zip`；
2. 双击 **启动系统.bat**（新电脑没有 Python 时脚本会使用 `runtime/` 安装包自动安装）；
3. 浏览器打开终端打印的本机地址；手机与电脑连同一 Wi-Fi，打开局域网地址；
4. 关闭终端窗口即停止服务。

完整包含代码、数据库、`storage/`、`models/`、`.env`、`runtime/`，不含 `.venv/`、`dist/`、`datasets/`、`runs/`、`素材/`。更多换电脑细节见 [跨电脑部署](docs/跨电脑部署.md)。

## 目录

```text
app/            Flask 代码（15 个蓝图、服务层、Jinja2 模板、静态资源）
scripts/        启动、打包、训练、演示数据、论文/PPT 与截图脚本
tests/          13 个测试文件 / 143 条 pytest
samples/        演示样片（UNIPA 果园实拍，CC BY-NC 3.0）
docs/           文档、最终论文 DOCX、核心功能截图
README.md       本文件
```

运行后生成或本地保留、**不随 Git 仓库分发**：

```text
instance/       SQLite 数据库与备份
storage/        原图、结果图、视频、报表
models/*.pt     模型权重（完整包 / 自行训练）
datasets/ runs/ 训练数据与日志
runtime/        新电脑用的 Python 安装包
tools/          本地辅助脚本与 DB Browser 便携版
dist/           完整包输出
.env            本机配置与密钥
```

## 文档

- [文件说明](docs/文件说明.md)：每个目录/文件干什么，11 张表与 15 个蓝图
- [运维与模型说明](docs/运维与模型说明.md)：配置、YOLO 训练与接入、AI 助手、天气、测试与排错
- [使用手册](docs/使用手册.md)：页面地图、完整业务流程、角色权限、常见问题
- [跨电脑部署](docs/跨电脑部署.md)：完整包、源码运行、数据迁移、端口与局域网
- [答辩演示流程](docs/答辩演示流程.md)：演示脚本、常见提问、兜底方案
- [最终论文](docs/论文-陈皮柑果园智慧管理系统.docx)：论文 DOCX（最终版）

## 配置

复制 `.env.example` 为 `.env`，按需修改。密钥只写本机 `.env`，不要提交 Git。

```env
PORT=5000
MODEL_PATH=models/orange_orchard_best.pt
MODEL_CONF=0.25
MODEL_NOTE=基于 UNIPA 公开橙园数据训练的果园橙类模型，不是陈皮柑专用模型

# 本机 Ollama（默认）
LLM_ENABLED=1
LLM_PROVIDER=ollama
LLM_BASE_URL=http://127.0.0.1:11434
LLM_MODEL=qwen3:8b

# 天气（Open-Meteo，免费无 key）
WEATHER_ENABLED=1
WEATHER_DEFAULT_LAT=22.4585
WEATHER_DEFAULT_LON=113.0325
```

使用云端 OpenAI 兼容接口时，把 `LLM_PROVIDER` 改为 `openai`，填写 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY`。`LLM_API_KEY` 只放在本机 `.env`。`.env.example` 的 `MODEL_PATH` 默认写的是将来替换用的 `models/chenpigan_best.pt`；使用当前公开橙园权重时改为 `models/orange_orchard_best.pt`，按实际权重文件修改即可。

## 测试

```powershell
python -m pytest -q
```

结果：**143 passed**（13 个测试文件，内存 SQLite，不碰正式数据库和正式模型）。端到端自检：`python scripts/smoke_e2e.py`。

## 模型边界

- 当前权重训练自公开数据集 **Oranges in the field（UNIPA，意大利橙园，5025 张，CC BY-NC 3.0）**，验证集 P=0.807 / R=0.736 / mAP50=0.801，不是在陈皮柑独立测试集上的复测；
- **不是新会陈皮柑专用模型**；只有 `orange` 一类，对远景、青果、严重遮挡可能漏检；
- 成熟度按检测框内颜色比例估算（青 / 转色 / 成熟），不是分类模型输出；
- 大小分级是检测框面积占整图比例，只是相对大小，不代表真实果径；
- 视频唯一数是轻量 IoU 跟踪的近似值，没有人工逐果 ground truth；
- 估产是样本估算，区间只反映抽样波动，不含遮挡与参数误差；
- 未实现病虫害图像诊断、无人机飞控、GPS 自动定位和正射影像。

以上边界同时写在页面、报表、论文和文档中，答辩时应主动说明。

## 打包

双击 **打包整个系统.bat**，或：

```powershell
python scripts/portable.py package
```

脚本会用 `sqlite3 backup` 生成一致的数据库快照，并把代码、数据库、storage、models、.env、runtime 打包到 `dist/`；不重置账号，不删除业务数据，不修改源项目。

## 常见问题

- **手机打不开**：确认手机与电脑在同一 Wi-Fi，使用启动终端打印的局域网地址；用「高级工具.bat」→ [5] 放行防火墙 5000 端口。
- **识别结果少或为 0**：远景、青果、遮挡严重时容易漏检；换近距离照片，或先用实时识别观察单帧效果。
- **模型不可用**：检查 `.env` 的 `MODEL_PATH`；没有权重时系统会回退 OpenCV 演示模式（结果带「演示」标记）。
- **AI 不可用**：检查 Ollama 或云端 `LLM_*` 配置；助手会自动回退规则问答，不影响核心业务。
- **天气不可用**：天气模块需要外网（Open-Meteo）；断网只影响天气，其余业务不受影响。
- **PDF 中文乱码**：在 Windows 下运行，或补齐系统字体（simhei / simsun）。
- **PDF / Excel 截图与论文文档**：见 `docs/`。

## 说明

这是最终整理版：保留最终论文 DOCX、五份使用/运维文档、最新核心功能截图，以及可直接运行的完整代码与 143 条测试。答辩 PPT 作为答辩用演示材料保存在本地 `docs/`，未包含在本次仓库中。
