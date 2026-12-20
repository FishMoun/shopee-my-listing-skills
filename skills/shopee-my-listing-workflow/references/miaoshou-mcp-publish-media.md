# 妙手 MCP：全球库发布、站点数据与本地媒体

本参考整理已核验的全球库发布、站点保存和媒体处理步骤。工具名均为妙手 MCP 注册名称。

## 1. 仅发布到 Shopee 全球商品库

1. 用 `productShopGetShopList` 分别核对两个身份：
   - `platform="shopeeGlobal"`：返回跨境全球商家，例如 `shopId=<全球商家 ID>`，`site=SHOPEEGLOBAL`。
   - `platform="shopee", site="MY"`：返回马来站店铺 `shopId=<MY 店铺 ID>`，`parentShopId=<全球商家 ID>`。
2. 用 `productCollectBoxShopeeSaveMoveCollectTask`，`shopIds` 只传同次回读的全球商家 ID，`detailIds` 传目标 Shopee 草稿 ID。实测请求返回 `success`，发布记录只生成一条 `site=SHOPEEGLOBAL` 成功记录，未产生 MY 店铺发布记录。
3. 用 `productCollectBoxShopeeSearchMoveCollectList` 按 `sourceItemId` 轮询终态。记录 `moveCollectTaskDetailId`、站点、状态和 `platformItemId`。不要仅凭提交接口立即返回判断成功。
4. 用 `productItemShopeeGlobalSearchItemList` 与 `productItemShopeeGlobalGetItemDetail` 回读全球商品：标题、类目、品牌、属性、图片、视频、模型与人民币价格。全球库存可能被平台按单 SKU 上限 500,000 截断，原始采集库存仍保存在本地采集记录。
5. `productCollectBoxShopeeSaveMoveCollectGlobalTask` 是「把已经存在的全球商品发到店铺」，不用于首次全球库发布。目标店铺发布仍受人工价格审核和店铺端回读闸门约束。

实测产生一条全球商品记录，3 个规格，5 张商品图，无 MY 发布记录。

## 2. 站点数据同步与保存

- 用 `SaveEditItem` 改标题、规格名、描述或源数据后，分别重新读取 `GetSiteDetailSimpleData(site="SHOPEEGLOBAL")` 和 `GetSiteDetailSimpleData(site="MY")`。源数据会自动同步到部分站点字段，但不能假设所有值正确。
- 某次自动同步后，全球站点 `Region of Origin` 被写成了错误的 `UK`，与源数据 `Mainland China` 不一致。随后通过 `SaveSiteDetailData` 显式写入 `valueId=35, Mainland China` 并回读修正。站点属性需单独核验，不能只看源详情。
- `SaveSiteDetailData` 必须带最新 `ossMd5` 和完整站点对象。若返回「宽度必须是整数」，是 SKU 包装尺寸含小数所致。用户明确暂不考虑外包装尺寸时，可清空 SKU 的 `packageLength/packageWidth/packageHeight` 及顶层包裹尺寸，再保存并回读，不把四舍五入后的尺寸伪造成实测值。重量可独立保留。
- `logisticList` 可由 `logisticOptions` 的 ID 构造并写入。回读时部分展示字段可能为 `null`，以 `logisticId` 列表为准。MY 草稿实测回读四项：`28016`、`28052`、`28056`、`28079`。
- 清除视频时需检查源数据 `mainImgVideoUrl`、`videoInfo` 以及站点数据 `mainImgVideoUrl`。修改源数据后重新读取两个站点，确认视频链接均为空。

- `SaveEditItem` 前检查保留的原始 `sourceAttrs[*].value` 是否超过接口的 255 字符限制。同一信息已完整保存在结构化 SKU 中时，先归档原始字段，再把超长的重复描述精简为准确的摘要。保留 SKU 编码、选项、库存、价格、图片与其他原始属性，保存后逐项回读。字段有不可丢失的独有信息、无法可靠概括或精简后仍被拒绝时，保留原记录并按批次约定切换编辑路径。实测「颜色分类」480 字符精简为颜色、尖型、件数和包装范围后，39 款草稿保存并回读通过。

## 3. 本地翻译图片与视频上传

### 图片

- 本地已验收 JPG 默认上传到已授权的七牛云 Kodo 私有空间。生成可下载的短时 HTTPS 签名链接，用妙手 MCP 的 `productPicturePictureSpaceUploadPictureLink`，传入 `imgUrl` 和 `scene="product"`。续跑先按文件哈希和本地入库回执复用已核验的妙手图片。
- 检查 `result=success`，下载回读妙手返回的 `picturePath`，核对尺寸、图片内容和对应商品图，在本地商品记录登记七牛对象键、源图 SHA-256、`appPictureId`、`picturePath`、宽高和 MD5。失败或回执不明时先回读图片空间再判断是否重传。签名到期且七牛对象仍存在时，重新签发同一对象的下载链接。
- 获准绑定草稿时，用回读通过的妙手 `picturePath` 写入 `SaveEditItem` 的商品图 `imgUrls` 和 SKU 图 `colorMap[*].imgUrl/imgUrls`，保存后重开核对图序和 SKU 映射。暂时无法使用七牛或直链导入时，按批次约定切换到独立 Edge 会话的网页文件上传。独立 Edge 路径已验证单张 JPG 入妙手图片空间。

#### 七牛云临时图片与七天清理

1. 使用本机已授权的七牛配置。地域、空间和 S3 Endpoint 从本机配置读取。对象键使用 `miaoshou-temp/<商品编号>/`，文件名带内容哈希。同一商品的新版本生成新对象键。
2. Windows 已配置的本机工具在 `~/.config/shopee-my-suite/qiniu/`。用该目录的 `.venv/Scripts/python.exe` 执行 `qiniu_local.py check` 验证空间可访问。上传时用 `qiniu_local.py stage "<已验收的 JPG 本地路径>" --product <商品编号> --receipt "<本机临时目录中的新 JSON 路径>"`。工具上传单张 JPG，生成一小时签名，使用 GET 回读并比对 SHA-256。妙手的 `imgUrl` 取临时回执的 `signed_url`。密钥由本机凭据管理器提供，有效签名链接只用于当前导入，留痕时保存对象键和妙手地址。
3. 七牛生命周期规则按上传时间清理 `miaoshou-temp/` 下满七天的新对象。该规则也适用于尚未导入妙手的对象。保留本地成品，远端对象到期后，按需用本地验收件重新发起导入。签名有效期与对象的七天保留期独立。
4. 已实测私有 S3 HTTPS 预签名链接导入单张 JPG，妙手返回 800 × 800 图片，回读 SHA-256 与原件相同。批量导入与草稿绑定分别核验。


### 视频

- 采集原片与上传成片分别核验。妙手预览可播放时，按视频子技能归档完整原片。上传前对照商品和原片，检查本地成片的时长、编码、音轨、字幕及全片能否正常解码。按当前页面限制验收，已实测显示 MP4、最大 30 MB、10–60 秒。
- 先核对全球商品 ID 和标题。在已登录的 Shopee 卖家中心打开「全球商品 → 对应商品 → 编辑」，从「基本信息 → 商品视频 → 添加视频」使用 Edge 原生文件选择窗口。如果调试会话拦截文件选择，先通过 Edge 的调试提示结束该会话并保留商品编辑页，再从同一编辑页重新选择文件。原生窗口需要用户交互时，保留页面和成片，交给用户选择文件。
- 在「编辑视频」核对预览与时长，无需裁剪则保留全程并确认。等待处理完成和封面、时长显示正常，再点全球商品的「保存」。只获准补传视频时，保持操作范围为全球商品视频。
- 保存后重开同一商品核对封面、时长、主图和 SKU。如可用，同时回读全球商品详情的视频 URL、封面 URL 和时长。页面和元数据都正常时即完成验收，完整解码等检查集中在上传前的本地成片。目标为已刊登店铺商品时，另核对应店铺商品的视频状态。
- 处理状态仍未结束或回执不明时先回读，再判断是否需要重试。仍有未采用的来源视频时，按第 2 节清理草稿字段，并记录当前状态和续跑位置。

## 4. 验收清单

- 全球发布记录仅出现 `SHOPEEGLOBAL`，没有未经授权的 MY/店铺记录。
- 全球详情标题、类目、属性、规格、价格、图片、视频元数据、封面、时长和库存回读与预期一致；上传后的视频只核对元数据与页面显示，不下载官方转码片重复验收。
- MY 草稿的类目、属性、品牌、物流 ID、图片和空视频字段回读一致。
- 本地原图、英文成品图、原视频、英文成片和处理日志完整保存在商品目录。
- 任何上传失败或超时均写入商品记录，不以接口已调用代替实际落库。
