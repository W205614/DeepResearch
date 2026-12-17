# README 截图来源与边界

## v1.0.0 正式镜像

2026-12-14 在[正式版](https://github.com/WangJinyangX/DeepResearch/releases/tag/v1.0.0)隔离整栈中采集，使用临时 OIDC 测试账号。以下 PNG 保留原始画面。工作台主动切换到了公开问题，初始默认值仍为内部资料。

- [桌面工作台](v100-workspace.png)和[手机资料库](v100-documents-mobile.png)分别展示 1440 和 390 像素宽度下的界面。
- [研究草稿](v100-research-report.png)和[正式版](v100-report-review.png)来自双账号审核场景，使用预置的部分结果，展示引用、未答项和批准范围。真实联网研究的结果另见[评测记录](../evaluation-closeout.md)。

## 历史界面

下表四张旧图复用仓库已有页面截图，没有为这组历史素材重新启动日常环境或采集新业务资料。两张 v0.1.4 真实流程截图另见下节。画面使用 `research-demo`、研究体验工作空间和“展示样本”等合成内容；它们与本轮另外执行的隔离浏览器回归、两次官方 API 探针不是同一批输出。

| 文件 | 展示内容 | 已核对来源 |
| --- | --- | --- |
| `workspace.png` | 资料范围、研究输入和导航 | 当前文件最后变更于 `d730c1b710064fe87d1081de180163140f702215` |
| `research-report.png` | 部分结果、正文、局限和来源 | 同一提交 |
| `report-review.png` | 正式版本、限定范围和冻结原文 | 同一提交 |
| `workspace-mobile.png` | 手机宽度的工作台 | 同一提交 |

这些是实际界面的历史截图，不是实时在线演示，不证明图片中的报告由本轮真实模型生成，也不代替权限或部署验收。原截图的完整执行命令没有随 PNG 保存，不能仅凭文件名恢复当时全部环境。

仓库保留相关画面的自动化入口：

- [visual-ux.e2e.ts](../../frontend/e2e/visual-ux.e2e.ts)：不同宽度的登录、工作台、资料与阅读界面；部分用例使用页面路由替身，临时 OIDC 账号用例由企业测试器提供。
- [report-live.e2e.ts](../../frontend/e2e/report-live.e2e.ts)：真实 OIDC／Java／PostgreSQL／前端审核链，使用确定的已完成研究数据，避免把固定文本当作模型研究结论。
- [reading-report.ts](../../frontend/e2e/fixtures/reading-report.ts)：人工编写的长文排版样本，源码明确标记为展示夹具。

上述测试支持 `E2E_SCREENSHOT_DIR`；重新采集应使用项目约定的隔离环境、合成账号和数据，不将日常库当作截图夹具。不声称这些入口能逐像素重建历史 PNG。

正式 `v0.1.3`（工程提交 `78a19df9dfa6f072af6ebe40ff99cf164d0c4ff8`）的隔离核心浏览器 4 个用例使用模型夹具，均通过、0 跳过；实际 Packages 拉取与普通端口日常验收另行完成。两次官方 API 契约探针（合成文本 JSON、3072 维 Embedding）实际发生于 2026-11-10，新版本复用同一未变化 Agent 制品的结果，本阶段追加调用 0。这些结果没有被合成为 PNG 中的报告，也不改变旧图来源。历史供应商结果见[2026-11-08 日常验收](../evidence/daily-20261108/README.md)，当时交付见[版本记录](../delivery-history.md#2026-11-11-v013-正式交付)。模型、业务、负载和界面证据分别按实际范围解释。


## v0.1.4 真实流程截图

以下两图对应工程与镜像分发来源 `0b613f1386bcd7067cb54e236db6e29510c44b16`，从本轮隔离环境中已有的真实研究结果读取界面。使用合成账号和案例资料，不读取日常业务库；截图操作没有重新调用模型，也不改变研究响应。旧截图及此前失败记录继续保留。

| 文件 | 实际运行来源 | 展示范围与限制 |
| --- | --- | --- |
| `paperbridge-local-v014.png` | 本地案例 `9f9e362adb4a477294c1c47eb020e34a`，auto 模式 | 四份合成资料的跨版本方案评估；真实研究 completed，26 条检查全部支持、0 条删除，`original_request_answered=true`，经过修订。质量仍为 `partial`：向量检索不可用，使用关键词回退；资料中的待验项保留，不代表真实产品性能或上线验收 |
| `paperbridge-network-limited-v014.png` | 联网案例 `0179d8cc0791419e887137ac8092deea`，quick 模式 | 已获取的官方资料和未完成结果；实际取得 3 份官方全文，9 次供应商请求均为 HTTP 200，后续在验证前被累计 25 USD 的额外费用守卫停止。任务为 failed，结果 `partial`、`verification_pending=true`；不宣称整份报告或 Milvus 路线比较已经核验 |

本轮最终累计 169 次请求、24.694389 USD 完整费用预留，包含历史失败和结果未知；这不是供应商账单。停止付费后按用户确认的范围交付，不为补截图重跑研究。版本页的实际验收与费用说明保留各阶段边界，截图不能替代完整的联网验证、Registry 拉取或日常部署验收。

本地案例输入见[四份合成 Markdown](../examples/paperbridge/README.md)；[版本附件](https://github.com/WangJinyangX/DeepResearch/releases/tag/v0.1.4)给出本次结果及未完成范围，[此前候选记录](../evidence/followup-20261113/README.md)保留旧失败。图中正文由真实模型产生，仍需读者结合来源和限制判断；不把合成试验数字当作项目实测结果。
