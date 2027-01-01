# OCS AI Answerer

[![GitHub Stars](https://img.shields.io/github/stars/lkd6666/ocs-ai-answerer?label=Star&color=2563eb)](https://github.com/lkd6666/ocs-ai-answerer/stargazers)
[![GitHub Forks](https://img.shields.io/github/forks/lkd6666/ocs-ai-answerer?label=Fork)](https://github.com/lkd6666/ocs-ai-answerer/forks)
[![CI](https://github.com/lkd6666/ocs-ai-answerer/actions/workflows/ci.yml/badge.svg)](https://github.com/lkd6666/ocs-ai-answerer/actions/workflows/ci.yml)
[![MIT 许可证](https://img.shields.io/github/license/lkd6666/ocs-ai-answerer?label=License)](LICENSE)

为 OCS 网课助手提供题库接口。支持导入本地用户题库（CSV、JSON、Excel 等）按相似度阈值直接返回，未命中时自动注入相似参考题（RAG）并回退至 AI 模型。通过网页管理模型供应商、用户题库和答题令牌，再将生成的题库配置导入 OCS。支持文字和图片题。

> OCS（Online Course Script）是一款网课助手脚本，支持超星学习通、智慧树、职教云等平台。本项目为 OCS 提供独立的 AI 题库服务。 [OCS 官网](https://docs.ocsjs.com/) · [脚本安装指南](https://docs.ocsjs.com/docs/work)

[下载发行版](https://github.com/lkd6666/ocs-ai-answerer/releases) · [更新日志](CHANGELOG.md) · [OCS 安装与更新](https://github.com/ocsjs/ocsjs/releases) · [问题反馈](https://github.com/lkd6666/ocs-ai-answerer/issues)

## 功能概览

| 功能 | 说明 |
| --- | --- |
| 题型与路由 | 支持单选、多选、判断和填空。每种题型可安排多个模型，前一个无法返回答案时按顺序尝试备用模型。图片题优先走图片路由，再尝试原题型下的视觉模型。 |
| 用户题库与 RAG | 零额外依赖导入 CSV、TSV、JSON、JSONL、Excel（`.xlsx`/`.xlsm`），可配置题目/选项相似度阈值与硬约束守卫；命中直接返回，未达阈值时自动把相似参考题注入 AI 提示词。 |
| 图文混排 | 支持题干和选项中的图片，保留文字与图片的出现顺序，自动过滤 OCS 拆行的独立选项标签（`A.`/`B.` 等），并将透明底 PNG 自动垫白底后送入模型。可接入 DeepSeek、豆包等视觉模型，也支持 Claude 和 Gemini 原生协议。 |
| 思考策略 | 可以按题型启用思考，也可以在服务设置中为多选题和图片题设定自动思考策略。模型页用于配置单个模型支持的思考参数。 |
| 网页工作台 | 使用 Vue 3 和 Element Plus。支持查看就绪状态、测试模型、复制 OCS 配置和查询答题记录。 |
| 鉴权与用量 | 管理密码用于登录工作台。不同设备可使用各自的答题令牌，分别查看调用、成功与失败次数及模型 Token 用量。 |

## 项目截图

![服务概览，显示模型、题型和 OCS 接入进度](docs/screenshots/overview.png)

<details>
<summary>查看暗色模型管理</summary>

![暗色模型管理，显示供应商、模型能力和可用状态](docs/screenshots/models-dark.png)

</details>

## 启动

**Windows 便携版**　从发行页下载 Windows x64 压缩包。解压后运行 `OCS-AI-Answerer.exe`，打开 [http://localhost:5000](http://localhost:5000)。

**从源码运行**　需要 Python 3.10+ 和 Node.js 18+，建议使用 Node.js 的 LTS 版本。

```bash
git clone https://github.com/lkd6666/ocs-ai-answerer.git
cd ocs-ai-answerer
```

| 环境 | 启动命令 |
| --- | --- |
| Windows | `.\start.bat` |
| Linux / macOS | `bash start.sh` |
| Docker | `docker compose up --build -d` |

源码启动脚本会安装依赖并构建工作台。Docker 将配置和日志保存到宿主机的 `logs/` 目录。远程部署时，可在启动前用 `OCS_ADMIN_TOKEN` 初始化管理密码。

## 配置与接入

1. **登录工作台。** 首次从本机打开时，设置自己的管理密码，至少 8 个字符。新实例登录后会进入配置引导。
2. **添加供应商。** 选择厂商模板，或自定义协议、API 基础地址和密钥。每个供应商保存一套连接设置。无需认证的本地网关可取消「使用 API 密钥」。
3. **批量添加并测试模型。** 从供应商目录搜索、多选，或每行输入一个模型 ID。模型页可单独配置图片输入、思考和输出上限。测试成功后，在「题型路由」按顺序设置主用和备用模型。
4. **复制 OCS 配置。** 在「OCS 接入」新建答题令牌，点击对应行的「配置」，复制 JSON 并粘贴到 OCS 的题库配置。不同设备可以使用各自的令牌，方便单独查看用量和停用。

使用 OCS 5.8.1 答图片题时，开启「图片题优化」，并在图片题路由中加入支持图片输入的模型。服务端按题干和选项中的原始位置发送文字与图片。也可接收旧脚本传来的可访问图片 URL。 [OCS 题库配置文档](https://docs.ocsjs.com/docs/other/api)

### 供应商模板

国内预设使用 OpenAI Chat Completions 兼容协议。自定义供应商也支持 OpenAI Responses（含非流式 `400` 时自动切换 SSE 流式及 `reasoning.effort: "max"` 原样透传）、Claude Messages 和 Gemini generateContent。

| 供应商 | 默认 API 基础地址 | 官方文档 |
| --- | --- | --- |
| DeepSeek | `https://api.deepseek.com` | [DeepSeek API](https://api-docs.deepseek.com/) |
| 阿里云百炼 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | [兼容接口](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope) |
| 火山方舟 | `https://ark.cn-beijing.volces.com/api/v3` | [兼容接口](https://www.volcengine.com/docs/82379/1330626) |
| 硅基流动 | `https://api.siliconflow.cn/v1` | [聊天接口](https://docs.siliconflow.cn/docs/api/chat-completions-post) |
| Kimi | `https://api.moonshot.cn/v1` | [聊天接口](https://platform.kimi.com/docs/api/chat) |

如果供应商没有返回模型目录，可以手动填模型 ID。火山方舟也可以填写推理接入点 ID。

## 用户题库与 RAG

在工作台左侧「用户题库」（`/banks`）可导入和管理本地题库，答题时按以下流程工作：

1. **多格式解析导入**：零额外依赖支持 `.csv`、`.tsv`（自动识别 UTF-8 / UTF-16 / GB18030）、`.json`（对象数组、嵌套列表、平面 `{"题目": "答案"}`）、`.jsonl`/`.ndjson` 及 `.xlsx`/`.xlsm`（支持多工作表、多列选项 `A~F`、手动列映射与去重策略；旧版 `.xls` 请先另存为 `.xlsx` 或 `.csv`）。页面内提供 CSV/JSON 示例模板下载与题库导出。
2. **智能匹配与硬约束守卫**：可配置题目与选项相似度阈值（0–100%）及匹配策略（同时达标 / 仅题目 / 任一达标）。采用无序一对一选项匹配，可将字母答案（如 `B`、`BCD`）准确还原为乱序后的选项文本；同时启用 LaTeX 符号规范化（如 `U_{d}` → `Ud`）、去括号核心比对、字符 2-gram TF-IDF 融合评分、高置信（≥95%）唯一答案放宽，以及关键数值/型号、否定词极性和成对互斥术语（如 `单相/三相`、`阻性/感性`）硬约束守卫。
3. **未命中回退与 RAG 辅助**：低于阈值、触发守卫拦截或含图片题（默认）会自动回退到 AI 模型，并在启用 RAG 时检索 Top-K 相似参考题（自动跳过不可解析的图片答案，并附带变体差异警示）注入提示词辅助核对；命中的题库记录默认写入答题日志（`提供商=USER_BANK`，`模型=用户题库`，不计 Token 与费用）。

## 服务配置

大多数运行参数可在「服务设置」中编辑，也可参考 [环境变量模板](env.template)。模型连接、图片能力和题型路由在工作台中维护。

| 配置项 | 用途 |
| --- | --- |
| `TIMEOUT`、`MAX_RETRIES` | 控制模型调用超时和重试次数。 |
| `HTTP_PROXY`、`HTTPS_PROXY` | 为需要代理的模型供应商设置网络连接。 |
| `ENABLE_REASONING` | 设置全局思考开关。 |
| `AUTO_REASONING_FOR_MULTIPLE`、`AUTO_REASONING_FOR_IMAGES` | 为多选题和图片题自动选择思考模式。 |
| `HOST`、`PORT` | 修改服务监听地址和端口，重启后生效。 |
| `CSV_LOG_FILE`、`LOG_LEVEL` | 指定答题记录文件和服务日志级别。 |
| `OCS_QUESTION_BANK_FILE` | 指定用户题库 SQLite 数据库路径（默认 `user_question_banks.sqlite3`）。 |

## 答题接口

`POST /api/answer` 接收 OCS 答题请求。鉴权使用 `X-API-Key` 或 `Authorization: Bearer` 携带答题令牌。

```bash
curl http://127.0.0.1:5000/api/answer \
  -H 'Content-Type: application/json' \
  -H 'X-API-Key: YOUR_ANSWER_TOKEN' \
  -d '{"question":"1 + 1 等于多少？","type":"single","options":["1","2"]}'
```

请求的 `type` 支持 `single`、`multiple`、`judgement`、`completion`，也兼容旧脚本的数字题型。图片可通过 `images` 提交 URL 或 Base64 Data URL，并用题干、选项中的图片占位符保留位置。答题成功时，响应包含 `answer` 和 OCS 可消费的 `ocs_format`。

`GET /api/health` 查看各题型是否就绪。接口详情可在工作台的「接口文档」查看。

## 答题记录与统计

「答题记录」支持按题型、日期和思考模式筛选，并可搜索题目或答案。可查看题型分布、耗时分布、每日答题量和思考模式使用情况。

CSV 记录包含题目、原始回答、处理后的答案、使用的模型、耗时和用量。上游返回思考摘要时，也可在记录详情中查看。工作台支持将筛选结果导出为 CSV。

答题记录显示供应商返回的输入、输出和总 Token。供应商省略的字段显示为「未提供」，实际返回的 0 会保留。旧记录中已经写入的数值会原样保留。

## 升级与数据

升级前备份运行目录中的 `custom_models.json`、`user_question_banks.sqlite3`、`.secret_key`、`.env` 和答题记录 CSV。旧版模型配置会在启动时迁移到供应商与模型分开的结构，保留模型 ID、启停状态和有效的题型路由。供应商停用期间保留旗下模型的路由。删除供应商前需要先移除或转移关联模型。

换设备时，从工作台为该设备创建并导出答题令牌。配置文件里的供应商密钥、管理凭据和答题令牌请在本机或服务端保管。

## 常见问题

| 现象 | 检查项 |
| --- | --- |
| OCS 返回 401 或 403 | 检查配置里是否填了有效且已启用的答题令牌。更新令牌后，需要重新复制配置。 |
| 模型测试成功，搜题却无可用模型 | 在「题型路由」检查对应题型是否已保存模型。图片题还需要启用模型的图片输入能力。 |
| 保存了供应商，拉不到模型目录 | 确认协议、基础地址和密钥。如果网关没有提供模型目录，可以直接输入模型 ID。 |
| 从另一台设备访问不了服务 | OCS 配置中的服务地址应指向运行题库服务的设备，使用该设备的局域网地址或部署域名。 |
| Windows EXE 提示找不到 `flask_cors` | 从发行页下载最新便携版，解压后用新版 EXE 替换旧文件。 |

## 开发与打包

后端使用 `python ocs_ai_answerer_advanced.py`，默认端口为 5000。前端开发服务运行在 3000 端口，并代理后端请求。

```bash
python -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run dev
```

`npm --prefix frontend run build` 构建网页工作台，`python -m unittest test_ocs_integration` 运行集成测试。

在 Windows 上，用同一个 Python 环境安装依赖并运行打包脚本。脚本会启动新生成的 EXE，检查健康接口、工作台首页和静态资源。通过后，将 EXE 输出到 `dist/`（添加 `--zip` 可同时生成发行版 ZIP 与 SHA-256 校验值）。

```powershell
python -m pip install -r requirements.txt PyInstaller
python build_exe.py --zip
```

### 自动打包发版（GitHub Actions）

仓库内置日常测试（[`.github/workflows/ci.yml`](.github/workflows/ci.yml)）与自动发版（[`.github/workflows/release.yml`](.github/workflows/release.yml)）工作流：

1. 更新 `ocs_ai_answerer_advanced.py` 中的 `SERVICE_VERSION` 与 `CHANGELOG.md` 对应版本说明并提交推送。
2. 推送 `v*` 标签（附注信息会自动作为 Release 副标题）：

```bash
git tag -a v3.3.1 -m "版本摘要"
git push origin v3.3.1
```

也可以在 GitHub **Actions → Release → Run workflow** 中直接输入目标标签一键创建标签并发版，或留空标签仅测试打包并从 Artifacts 下载产物。工作流会自动运行集成测试、构建前端与 Windows x64 单文件 EXE、执行启动冒烟检查、从 `CHANGELOG.md` 生成含 SHA-256 校验值的发行说明并上传至 GitHub Releases。

后端使用 Flask、HTTPX 和 OpenAI SDK，答题记录存储在本地 CSV。项目由 AI 辅助设计、开发和维护。提交问题时，可附上相关版本、协议和报错内容。 [许可证](LICENSE)
