# 用 Playwright 获取妙手采集原片

适用于同款商品在妙手预览中可正常播放的 MP4。已登录的 Microsoft Playwright MCP 会话可直接将媒体响应体保存到商品目录。

1. 用 `browser_tabs` 列出并选中已登录的妙手标签页。打开采集箱对应记录，核对标题和采集箱 ID。定位「产品视频」，打开预览并确认视频可正常加载。需要重新触发请求时，重开预览或对预览里的 `video` 调用 `load()`。在这次实测界面，可用 `page.frameLocator('.iframe-video:not(.video) iframe').locator('video[controls]')` 定位已打开的预览播放器。选择器失效时重新检查当前页面元素。
2. 用 `browser_network_requests` 查看媒体请求。可按预览播放器 `currentSrc` 中的视频 ID 过滤。沿实际请求的重定向找到最终 MP4 响应。优先选成功的 `200`，或 `Content-Range` 完整覆盖原片的 `206`。例如完整文件 326,101 字节应覆盖 `bytes 0-326100/326101`。列表中的重定向、失败请求、只覆盖一段的分片均不能单独作为原片归档。
3. 用 `browser_network_request` 的 `part: "response-body"` 将响应体直接导出。`filename` 指向允许的工作区内本件商品的 `视频` 子目录，目录须已存在并选用未占用的文件名。只有分段响应时，先重新加载预览尝试取得完整响应。仍取不到完整原片时记录「原片待取得」及卡点，以便续跑。
4. 检查文件字节数是否匹配 `Content-Length` 或完整 `Content-Range` 的总长度，核对 MP4 可解码和时长与预览一致。已有独立归档原片时比对 SHA-256。记录采集箱 ID、原始视频 ID、归档路径、大小和核验结果。归档后按商品视频规则判断是否保留用于上货。

## 实测样例：224 号柠檬压汁器

先记录本次公用采集箱和原视频 ID。打开预览后，正常媒体请求从 `cloud.video.taobao.com` 跳转到 `caiyuanbao.alicdn.com`。CDN 返回完整的 `206` 响应，`Content-Type` 为 `video/mp4`，`Content-Range` 为 `bytes 0-326100/326101`。

先调用 `browser_network_requests`：

```json
{"static": true, "filter": "<原视频 ID>"}
```

再调用 `browser_network_request`：

```json
{
  "index": 72,
  "part": "response-body",
  "filename": "相对工作区的商品归档目录/视频/采集原片.mp4"
}
```

`72` 是实测会话里的请求序号，每次按实际列表替换。样例路径展示正式归档位置。如客户端先导出到它的临时目录，从实际工具回执读取位置，再拷贝到归档目录并核对原尺寸和字节。文件为 326,101 字节，时长 15 秒，SHA-256 与已归档原片一致：

```text
815cb99dcfbff30d3af8e99888048a2ec09da4f8483ce9f0897b6d8503494ebb
```

实测中等待浏览器 `download` 事件超时。处理同类预览时优先直接导出响应体，无需调用浏览器原生「另存为」。此样例原片为静态图片轮播，归档后记录「原片舍弃」。
