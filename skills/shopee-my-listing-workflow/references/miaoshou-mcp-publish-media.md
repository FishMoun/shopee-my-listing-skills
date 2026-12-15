# 妙手 MCP：全球库发布、站点数据与本地媒体

本参考记录 2026-12-14 在 225 号手动打蛋器上的实测，供上货流程复用。工具名均为妙手 MCP 注册名称。

## 1. 仅发布到 Shopee 全球商品库

1. 用 `productShopGetShopList` 分别核对两个身份：
   - `platform="shopeeGlobal"`：返回跨境全球商家，例如 `shopId=<全球商家 ID>`，`site=SHOPEEGLOBAL`。
   - `platform="shopee", site="MY"`：返回马来站店铺 `shopId=<MY 店铺 ID>`，`parentShopId=<全球商家 ID>`。
2. 用 `productCollectBoxShopeeSaveMoveCollectTask`，`shopIds` 只传同次回读的全球商家 ID，`detailIds` 传目标 Shopee 草稿 ID。225 实测请求返回 `success`，发布记录只生成一条 `site=SHOPEEGLOBAL` 成功记录，未产生 MY 店铺发布记录。
3. 用 `productCollectBoxShopeeSearchMoveCollectList` 按 `sourceItemId` 轮询终态。记录 `moveCollectTaskDetailId`、站点、状态和 `platformItemId`。不要仅凭提交接口立即返回判断成功。
4. 用 `productItemShopeeGlobalSearchItemList` 与 `productItemShopeeGlobalGetItemDetail` 回读全球商品：标题、类目、品牌、属性、图片、视频、模型与人民币价格。全球库存可能被平台按单 SKU 上限 500,000 截断，原始采集库存仍保存在本地采集记录。
5. `productCollectBoxShopeeSaveMoveCollectGlobalTask` 是「把已经存在的全球商品发到店铺」，不用于首次全球库发布。目标店铺发布仍受人工价格审核和店铺端回读闸门约束。

实测产生一条全球商品记录，3 个规格，5 张商品图，无 MY 发布记录。

## 2. 站点数据同步与保存

- 用 `SaveEditItem` 改标题、规格名、描述或源数据后，分别重新读取 `GetSiteDetailSimpleData(site="SHOPEEGLOBAL")` 和 `GetSiteDetailSimpleData(site="MY")`。源数据会自动同步到部分站点字段，但不能假设所有值正确。
- 225 自动同步后，全球站点 `Region of Origin` 被写成了错误的 `UK`，与源数据 `Mainland China` 不一致。随后通过 `SaveSiteDetailData` 显式写入 `valueId=35, Mainland China` 并回读修正。站点属性需单独核验，不能只看源详情。
- `SaveSiteDetailData` 必须带最新 `ossMd5` 和完整站点对象。若返回「宽度必须是整数」，是 SKU 包装尺寸含小数所致。用户明确暂不考虑外包装尺寸时，可清空 SKU 的 `packageLength/packageWidth/packageHeight` 及顶层包裹尺寸，再保存并回读，不把四舍五入后的尺寸伪造成实测值。重量可独立保留。
- `logisticList` 可由 `logisticOptions` 的 ID 构造并写入。回读时部分展示字段可能为 `null`，以 `logisticId` 列表为准。225 的 MY 草稿回读四项齐全：`28016`、`28052`、`28056`、`28079`。
- 清除视频时需检查源数据 `mainImgVideoUrl`、`videoInfo` 以及站点数据 `mainImgVideoUrl`。修改源数据后重新读取两个站点，确认视频链接均为空。

## 3. 本地翻译图片与视频上传

### 图片

- 妙手 MCP `productPicturePictureSpaceUploadPictureLink` 只接受可公开下载的网络 URL。本地绝对路径和 `data:image/jpeg;base64,...` 均不可用，后者返回「请填写正确的网络地址」。
- 本地生成的英文 JPG 需走已授权的 Playwright 文件上传，或先放到可被妙手下载的短时效公开 HTTPS URL，再调用 URL 上传。短时效链接可能在上游下载前失效，也可能被妙手侧拒绝；必须检查返回 `result=success`，记录 `picturePath`、宽高和 MD5，并下载回读确认尺寸、体积和英文内容。
- 上传成功后，用 `SaveEditItem` 写入 `imgUrls` 商品图顺序和 `colorMap[*].imgUrl/imgUrls` 的 SKU 映射，随后重开回读。225 最终绑定 5 张商品图，三款 SKU 共用同一张供应商通用三尺寸白底图。

### 视频

- 采集原片与上传成片是两个步骤。妙手预览可播放时，优先用 Playwright 捕获并归档完整原片。上传使用已验收的对应商品视频。合格原片可直接使用，需要本地化时上传验收过的成片。
- **后续直接在 Shopee 卖家中心用 Edge 原生文件选择窗口上传本地视频。** 先核对目标全球商品 ID 和标题，再打开「全球商品 → 对应商品 → 编辑」。

1. 在 Edge 的商品编辑页核对视频限制。225 实测页面显示最大 30 MB、时长 10–60 秒、格式 MP4。若 Playwright 调试会话正在拦截文件选择，先通过 Edge 调试提示的「取消」结束该调试会话，保留当前商品编辑页。
2. 直接在 Edge 点击「基本信息 → 商品视频 → 添加视频」，在原生「打开」窗口选中已验收的本地 MP4，再点「打开」。跳过 Playwright 的本地文件上传。若出现站点访问限制或上传拒绝，记录具体错误。
3. 在「编辑视频」预览核对时长和内容。无需裁剪时保留完整时间范围，点「确认」。上传达到 100% 后继续确认处理结果，再点页面底部的「保存」。若本次只授权补传全球商品视频，店铺刊登入口「保存并发布」另按店铺刊登流程处理。
4. 保存后用 Playwright 重新打开同一全球商品。商品视频须显示已保存的封面和正确时长。无封面、仍在处理或上传结果不明时，先回读状态再决定是否重试。商品记录写入实际结果。若目标是已刊登的店铺商品，还需打开对应店铺商品独立核验视频状态。

225 号实测在对应全球商品上传本地英文 MP4，文件为 11,647,915 字节。Playwright 的文件选择受调试路径限制，使用 Edge 原生窗口选文件后，保留整段并保存。重新打开全球商品，已回读封面和 `00:37`。先前妙手 `productItemShopeeGlobalUploadItemVideo` 使用临时 HTTPS URL 两次返回 `httpGatewayTimeout`，本次成功通过卖家中心直接上传本地文件。

若草稿仍有未本地化的来源视频，按第 2 节清理后再发布全球商品。可在全球商品创建后补传英文成片。

## 4. 验收清单

- 全球发布记录仅出现 `SHOPEEGLOBAL`，没有未经授权的 MY/店铺记录。
- 全球详情标题、类目、属性、规格、价格、图片、视频状态和库存回读与预期一致。
- MY 草稿的类目、属性、品牌、物流 ID、图片和空视频字段回读一致。
- 本地原图、英文成品图、原视频、英文成片和处理日志完整保存在商品目录。
- 任何上传失败或超时均写入商品记录，不以接口已调用代替实际落库。
