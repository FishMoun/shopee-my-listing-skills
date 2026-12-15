# 客户端连接与验证

## Codex 和 Claude Code

| 宿主 | 用户级技能目录 | 项目级技能目录 | 调用 |
| --- | --- | --- | --- |
| Codex | `~/.agents/skills` | `.agents/skills` | `$shopee-my-listing-workflow` |
| Claude Code | `~/.claude/skills` | `.claude/skills` | `/shopee-my-listing-workflow` |
| 其他 MCP 客户端 | 按该客户端的说明 | 按该客户端的说明 | 先确认能加载技能及相邻引用、运行本地脚本，并提供需要的工具和授权 |

已有且正在生效的 Codex 旧目录可用安装器的 `--destination` 接管。请只从一个位置加载同名技能。两个 Codex `agents/openai.yaml` 文件只提供 Codex 界面元数据。业务步骤由各技能的 `SKILL.md` 提供。[Codex 技能文档](https://learn.chatgpt.com/docs/build-skills) · [Claude Code 技能文档](https://code.claude.com/docs/en/skills)

## 网页操作

Windows 和 macOS 都需要本机安装 Node.js 和 Edge，以及对应浏览器配置中的 Playwright 扩展。配置客户端的 MCP 服务时，命令位置以该客户端进程能解析的路径为准。Playwright MCP 的 Edge 扩展启动参数为 `npx @playwright/mcp@latest --extension --browser msedge`。生产环境可在确认版本后将 `@latest` 换成已验证的版本。若 Windows 客户端无法直接启动 `npx`，在该客户端的本机配置里设置实际可执行文件或受支持的包装命令。浏览器的登录和扩展配对按客户端实际提示完成。[Playwright MCP](https://github.com/microsoft/playwright-mcp) · [Edge 扩展连接说明](https://github.com/microsoft/playwright/blob/main/packages/extension/README.md)

- Codex CLI 可用 `codex mcp add playwright -- npx @playwright/mcp@latest --extension --browser msedge`。桌面端按 MCP 设置添加对应 stdio 服务，再用会话工具列出已登录标签。[Codex MCP](https://learn.chatgpt.com/docs/extend/mcp)
- Claude Code 可用 `claude mcp add --transport stdio playwright -- npx @playwright/mcp@latest --extension --browser msedge`，再在会话用 `/mcp` 核对连接，并实际读取对应标签。[Claude Code MCP](https://code.claude.com/docs/en/mcp)

若浏览器弹出连接审批，原因是扩展需要用户授权当前 MCP 客户端连接登录中的浏览器。查看页面给出的权限范围再决定。可关闭审批页，继续本地步骤。为店铺网页操作单独使用浏览器配置可减少同一会话中的无关标签。

## 妙手、飞书和桌面能力

- 妙手 MCP 使用服务商提供的地址、认证方式和本机凭据。若已有连接，复用对应环境。在只读店铺查询中确认目标 MY 店铺、归属的跨境全球商家及本步所需工具。卖家中心店铺标识与妙手店铺标识分别核对。
- 飞书先用已授权的表格连接器或官方 `lark-cli`。对本批实际子表做限定范围的读取，再按工作流完成授权写入和回读。API 有卡点时才核对网页回退。[飞书开放平台](https://open.feishu.cn/)
- 表格、参考图编辑和桌面操作按实际客户端能力加载。Claude Code 需要另接合适的表格和原图编辑工具，或采用子技能记录的本地工具路线。Edge 原生文件选择可由具备桌面能力的客户端或用户完成。先验证页面、保存和回读能力，再操作实际商品。
- 本地安装入口包括 [Python](https://www.python.org/downloads/)、[Pillow](https://pillow.readthedocs.io/en/stable/installation/basic-installation.html)、[Node.js](https://nodejs.org/en/download)、[Edge](https://www.microsoft.com/edge/download) 和 [FFmpeg](https://ffmpeg.org/download.html)。PaddleOCR、语音模型等按图片、视频子技能的本地参考选择。Windows 副屏运费 OCR 使用系统语言能力。

## 兼容性与验收

| 环境 | 当前状态 | 要核对的实际环节 |
| --- | --- | --- |
| Windows / 当前 Codex | 已有上货实测记录。本次用 Windows 执行套件安装、预检和离线回归。 | 新工作区及新账号仍核对登录、台账、桌面文件选择及本地 OCR。 |
| Windows / 通用 MCP 或 Claude Code | 提供安装及连接适配，待客户端实测。 | 技能发现、终端及脚本、工具连接、各项回读和桌面文件选择。 |
| macOS / Codex 或 Claude Code | 提供安装、配置与本地脚本的自动化矩阵，待 Mac 真机使用。 | 登录、浏览器及媒体响应、文件权限和 GUI 上传。副屏运费 OCR 未启用。 |
| 其他宿主 | 按[能力表](../skills/shopee-my-listing-workflow/references/environment.md)验收后才能执行对应阶段。 | 从只读检查和本地素材开始，逐项验证后再进入本批授权的写入。 |

新客户端先跑安装及预检，分别确认缺本地依赖、缺可选组件和预检通过的情况。以已有非发布数据核验登录态、只读表格、工作簿公式、媒体下载和回读。需要验证实际发布时，使用用户明确批准的商品、店铺和价格范围。
