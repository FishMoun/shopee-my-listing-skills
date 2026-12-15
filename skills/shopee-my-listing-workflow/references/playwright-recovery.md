# Playwright 返回 Transport closed 时恢复连接

这里的 `Transport closed` 指当前客户端与 Playwright MCP 的通信已经关闭。上货时若已观察到这个错误，直接用本机原有配置启动独立 Playwright MCP。已在 Windows/Codex 验证可复用 Edge 扩展令牌及浏览器登录态并打开目标 Shopee 马来站商品页。独立连接成功后，原工具会话仍可能报错，因此后续调用在新连接内完成。本机测试时 Codex 控制接口未能完成热重载，无需先重启 Codex。

## 先做只读检查

1. 使用本机已经启用的 `[mcp_servers.playwright]` stdio 配置，沿用其浏览器通道、浏览器配置和已授权的扩展令牌。令牌保存在本机环境或客户端配置中。脚本只读取该服务所需配置。
2. 从主 Skill 目录找到 `runtime/playwright_reconnect.py`。在目标工作区运行下列命令，路径和入口替换成当次已核对的值。Windows 可用已验证的 `py -3` 或 `python`。不带参数只列出本次空白标签。需要检查目标网站时加 `--probe-url`，核对响应中的域名、登录状态、目标店铺及页签身份。脚本关闭本次测试标签。

```text
python3 -u <主Skill目录>/runtime/playwright_reconnect.py --probe-url <已核实的HTTPS入口>
```

3. 扩展要求批准、网站拒绝访问或登录态失效时，按实际提示停在该步。此脚本用于通信断开，遵守原平台、插件和用户的授权范围。

## 用独立连接续跑

以当前商品工作区为工作目录，启动一个可继续写入 stdin 的终端进程，并保留返回的终端会话。进程启动后先列出它自己的空白标签。

```text
python3 -u <主Skill目录>/runtime/playwright_reconnect.py --interactive
```

每行输入一条 JSON。可以先发导航和快照，在核对目标记录后，再发当次已授权的实际操作。工具名称使用同一 Playwright MCP 的注册名称。新连接里的标签编号和元素引用必须重新读取。一个 JSONL 会话中的操作按顺序执行；遇工具错误或通信关闭时停住。用空白标签开始，按需打开核实过的已登录入口。进行媒体导出时遵守工具的工作区路径边界。

```jsonl
{"name":"browser_navigate","arguments":{"url":"https://seller.shopee.cn/portal/product/list/all"}}
{"name":"browser_snapshot","arguments":{}}
```

- 如果旧连接在保存、上传或提交后中断，先按草稿 ID、店铺商品 ID、任务 ID 或稳定表格行标识回读。根据后台已保存的结果判断剩余步骤；已成功的动作直接接续。
- 记录原连接的错误、目标店铺或文档、新连接回读结果与续跑位置。完成后按需定向关闭本次独立打开的标签，再结束终端会话。保持用户原有标签及其他任务的会话。
- 若独立连接也失败，说明缺少的本机配置、授权或工具能力，按主流程记录卡点和可用的已授权备选路径。
