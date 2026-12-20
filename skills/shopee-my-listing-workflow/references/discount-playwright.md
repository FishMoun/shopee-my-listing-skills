# Shopee 马来站折扣活动：Playwright 实测路径

适用于 Shopee 中国卖家中心的马来西亚店铺折扣活动创建与回读。页面组件可能更新；执行前先确认当前店铺、目标商品 ID、活动时间、折扣口径和价格版本均为用户已确认内容。

## 1. 进入创建页

- 折扣列表入口：`/portal/marketing/list/discount?cnsc_shop_id=<店铺ID>&discountType=all&status=all&page=1`。
- 在「我的折扣活动」卡片点击 `创建`，进入 `/portal/marketing/discount/create?cnsc_shop_id=<店铺ID>`。
- 新建页、商品选择页和详情页都可能被调研弹窗挡住。先检查并关闭可见的 `.survey-window-modal .eds-modal__close`；弹窗可能再次出现，每次操作页面前重新检查。

```js
const surveyClose = page.locator('.survey-window-modal .eds-modal__close');
if (await surveyClose.count()) await surveyClose.last().click({force: true});
```

## 2. 填写活动名称与时间

- 活动名称是页面第一个可见的 `input.eds-input__input`。
- 起止时间不是普通 input，分别点击 `.picker-item.start-picker .eds-selector` 和 `.picker-item.end-picker .eds-selector`，在可见 `.eds-date-picker__picker` 中选择日期、小时、分钟后点该面板的 `确认`。
- 开始时间必须晚于当前时间，否则提交时提示「请输入比当前较晚的开始时间。」。活动期间必须小于 180 天。
- 先用 `Get-Date` 核对本机上海时间。实测在 01:02 提交时，默认 01:00 不可用，改为 01:30 后通过。
- 名称、起止时间必须来自用户确认或本批明确约定；不要因默认值可点就直接采用。

日期面板可用 DOM 点击，避免日历滚动或焦点造成偏差：

```js
await page.evaluate(() => {
  const picker = [...document.querySelectorAll('.eds-date-picker__picker')]
    .find((el) => el.getClientRects().length);
  const day = [...picker.querySelectorAll('.eds-date-table__cell')]
    .find((el) => el.textContent.trim() === '31' && !el.className.includes('disabled'));
  day.click();
  const lists = [...picker.querySelectorAll('.eds-time-spinner__list')];
  const pick = (list, text) =>
    [...list.querySelectorAll('li')].find((el) => el.textContent.trim() === text).click();
  pick(lists[0], '23');
  pick(lists[1], '59');
  [...picker.querySelectorAll('button')].find((el) => el.textContent.trim() === '确认').click();
});
```

## 3. 选择目标商品

- 点击 `添加商品`，等待可见 `.eds-modal__mask` 中出现 `tr.mkt-product-selector-row`。
- 每行商品名下有 `编号: <店铺商品ID>`。按已确认的店铺商品 ID 精确定位，每行只选一次：

```js
const modal = page.locator('.eds-modal__mask').filter({visible: true}).last();
for (const id of targetStoreItemIds) {
  const row = modal.locator('tr.mkt-product-selector-row').filter({hasText: id});
  if (await row.count() !== 1) throw new Error(`目标商品不唯一: ${id}`);
  const checked = row.locator('input[type=checkbox]');
  if (!(await checked.isChecked())) {
    await row.locator('label.eds-checkbox').click();
    await page.waitForTimeout(250);
  }
}
```

- 不要用一个同步 `evaluate` 连续点击多个标签，也不依赖主勾选或虚拟列表默认顺序。实测列表加载后包含大量非本批商品，且 DOM 勾选状态与 React 已选计数可能短暂不一致。
- 选择完成时弹窗必须显示 `已选择 N 个商品`，N 等于目标商品数。点弹窗的 `确认` 后，主页面必须显示 `共 N 件商品`。

## 4. 逐 SKU 设置活动价

主页面中，每个商品对应一个 `.discount-item-component`，每个 SKU 对应 `.discount-edit-item-model-component`。按商品名称识别组件，不依赖组件索引；实测五款显示顺序并非台账顺序，且 React 重绘可能改变节点顺序。

每个 SKU 有两个可编辑 input：

- 第 1 个是固定活动价（RM）。
- 第 2 个是整数 `%折扣`。
- 每行文本含 `跨境价格: RM<当前折前价>`，用当前价与已批准的活动价映射，不靠行号。

先按百分比填第 2 个 input、`Tab` 可自动计算；但平台取整不保证活动价以指定尾数结尾。例如活动前价 RM19.82 填 40% 后可能自动得到 RM11.90。若用户要求活动价以 9 结尾，应把第 2 个 input 设为 40% 后，再逐行把第 1 个 input 改为已批准的目标价并失焦提交：

```js
const input = skuRow.locator('input').nth(0);
await input.fill(targetPromoPrice);
await input.evaluate((el) => el.blur());
```

固定价会产生 40% 或 41% 的整数显示比例，但真实活动价必须以第 1 个 input 为准。逐项记录平台显示百分比和实际活动价。每改若干行后重新从 DOM 读取 `input.value`；React 可能重排或恢复部分行，应循环修正直到所有 SKU 与批准映射一致。不要保留静态 `nth()` 引用跨多次重绘使用。

例如已批准的活动价为 RM11.89 时，填写该价格并回读第一个价格字段。实际执行时逐 SKU 使用本批批准的价格快照。

### 本次环境避坑

- 实测点击「更新全部」会使 Playwright 调试标签关闭并丢失未保存草稿，原因未完全确认，可能与该页内调研 iframe、扩展或大规模重绘有关。已验证的稳定路线是逐商品、逐 SKU 填价并失焦，再重复扫描校验。
- 不要依赖成功弹窗的「查看详情」链接；弹窗可能约 3 秒后自动跳回列表，再点击会超时。回列表后从本活动所在行点 `编辑` 进入详情。

## 5. 提交前闸门

先检查页面可见校验错误和所有 SKU：

```js
const summary = await page.evaluate(() =>
  [...document.querySelectorAll('.discount-item-component')].map((component) => ({
    skuCount: component.querySelectorAll('.discount-edit-item-model-component').length,
    prices: [...component.querySelectorAll('.discount-edit-item-model-component')]
      .map((row) => row.querySelector('input').value),
  }))
);
```

- 商品数、SKU 总数、每个 SKU 的活动价必须与本地批准快照完全一致。
- 要求活动价以 9 结尾时，所有 `prices` 都必须以 `9` 结尾。
- 页面存在价格史、虚假折扣或店铺计分警告时按 `pricing-and-promotion.md` 的停止规则退出，不点继续或确认。
- 确认无误后才点页面底部最后一个 `确认` 创建活动。

## 6. 重开活动并回读

创建成功的弹窗会给出起止时间；列表页新活动位于「接下来的活动」或「进行中的活动」。在包含该活动名称的行点 `编辑`，详情 URL 形如：

```text
/portal/marketing/discount/<discountId>?cnsc_shop_id=<店铺ID>
```

从 URL 记录活动 ID。详情页标题、状态、名称和起止时间以重开页面为准。用正文正则提取每个 SKU 的折前价、活动价、平台显示折扣比例和税后活动价：

```js
const text = await page.locator('body').innerText();
const re = /跨境价格:\s*RM([\d.]+)\s+跨境价格:\s*RM([\d.]+)\s+(\d+)%折扣\s+RM([\d.]+)/g;
const rows = [...text.matchAll(re)].map((m) => ({
  base: m[1],
  promo: m[2],
  displayedPct: Number(m[3]),
  taxPromo: m[4],
}));
```

验收至少包括：活动 ID、状态、名称、起止时间、目标商品集合、SKU 总数、每个 SKU 活动价、是否全部符合尾数要求、平台显示百分比及有无价格史警告。把结果写入本批活动回读 JSON，并更新各商品记录、选品台账和已上架信息表。
