# OCS AI 题库

为 OCS 网课助手提供题库接口。通过网页管理模型供应商和答题令牌，为题型设置主用和备用模型，再将生成的题库配置导入 OCS。支持文字和图片题。

[下载发行版](https://github.com/lkd6666/ocs-ai-answerer/releases) · [更新日志](CHANGELOG.md) · [OCS 安装与更新](https://github.com/ocsjs/ocsjs/releases) · [问题反馈](https://github.com/lkd6666/ocs-ai-answerer/issues)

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

国内预设使用 OpenAI Chat Completions 兼容协议。自定义供应商也支持 OpenAI Responses、Claude Messages 和 Gemini generateContent。

| 供应商 | 默认 API 基础地址 | 官方文档 |
| --- | --- | --- |
| DeepSeek | `https://api.deepseek.com` | [DeepSeek API](https://api-docs.deepseek.com/) |
| 阿里云百炼 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | [兼容接口](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope) |
| 火山方舟 | `https://ark.cn-beijing.volces.com/api/v3` | [兼容接口](https://www.volcengine.com/docs/82379/1330626) |
| 硅基流动 | `https://api.siliconflow.cn/v1` | [聊天接口](https://docs.siliconflow.cn/docs/api/chat-completions-post) |
| Kimi | `https://api.moonshot.cn/v1` | [聊天接口](https://platform.kimi.com/docs/api/chat) |

如果供应商没有返回模型目录，可以手动填模型 ID。火山方舟也可以填写推理接入点 ID。

## 接口与用量

`POST /api/answer` 接收 OCS 答题请求。鉴权使用 `X-API-Key` 或 `Authorization: Bearer` 携带答题令牌。

```bash
curl http://127.0.0.1:5000/api/answer \
  -H 'Content-Type: application/json' \
  -H 'X-API-Key: YOUR_ANSWER_TOKEN' \
  -d '{"question":"1 + 1 等于多少？","type":"single","options":["1","2"]}'
```

`GET /api/health` 查看各题型是否就绪。接口详情可以在工作台的「接口文档」查看。

答题记录显示供应商返回的输入、输出和总 Token。供应商省略的字段显示为「未提供」，实际返回的 0 会保留。旧记录中已经写入的数值会原样保留。

## 升级与数据

升级前备份运行目录中的 `custom_models.json`、`.secret_key`、`.env` 和答题记录 CSV。旧版模型配置会在启动时迁移到供应商与模型分开的结构，保留模型 ID、启停状态和有效的题型路由。供应商停用期间保留旗下模型的路由。删除供应商前需要先移除或转移关联模型。

换设备时，从工作台为该设备创建并导出答题令牌。配置文件里的供应商密钥、管理凭据和答题令牌请在本机或服务端保管。

## 开发与打包

后端使用 `python ocs_ai_answerer_advanced.py`，默认端口为 5000。前端开发服务运行在 3000 端口，并代理后端请求。

```bash
python -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run dev
```

`npm --prefix frontend run build` 构建网页工作台，`python -m unittest test_ocs_integration` 运行集成测试。Windows 便携版可通过 `python -m pip install PyInstaller` 安装打包工具，再运行 `python build_exe.py`。可执行文件输出到 `dist/`。

本项目采用 MIT 许可证。 [许可证](LICENSE)
