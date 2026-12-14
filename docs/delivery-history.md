# 历史交付与验证记录

这些记录描述对应日期的验收，不代表当前版本的自动验证结果。当前使用方法见 [README](../README.md)。

## 2026-12-14 v1.0.0

[正式发布](https://github.com/W205614/DeepResearch/releases/tag/v1.0.0)对应提交 `754cf7e3a6a789961cf8d91d409fce2b94f9bd61`。[CI 7 项](https://github.com/W205614/DeepResearch/actions/runs/49104565937)、[Security 22 项](https://github.com/W205614/DeepResearch/actions/runs/49104565940)和[应用镜像发布](https://github.com/W205614/DeepResearch/actions/runs/49200293184)通过。核验 46 个附件的大小和摘要，并按摘要匿名拉取三个 Linux/amd64 应用镜像。隔离整栈验证与[评测结果](evaluation-closeout.md)分开记录。日常环境仅切换 9 个应用角色和重排配置，保留原依赖与数据卷，企业冒烟和 3 项浏览器测试通过。

## 2026-12-05 v0.1.11

固定 MinIO 和 Milvus 的首次安装下载输入。Milvus 以 GCC 14.4.0 重建原生组件，RocksDB 和两个 Rust 构建使用同一份 Zstandard 1.6.0 共享库。OpenTelemetry Collector 使用 `golang.org/x/crypto v0.59.0`。

观测模式使用 Grafana 13.2.7 修复 `CVE-2026-88960`，同时保留 OpenFGA 1.23.0 和 13 个已核验的内置后端。固定源码、镜像摘要与该版本的验收范围见版本页。[Grafana 公告](https://grafana.com/security/security-advisories/cve-2026-88960/) · [v0.1.11 版本页](https://github.com/W205614/DeepResearch/releases/tag/v0.1.11)

## 2026-12-05 v0.1.10 发布制品复验

正式源码 `ee3f8d53fbcf89e50d0c77752416261d75ad584e` 对应三个 Linux/amd64 应用摘要。该提交的 CI 4 项、Security 22 项和 Packages 发布均通过。三个发布摘要再次完成扫描，使用 2026-12-04 扫描库，结果与发布记录逐项一致。Agent 保留 89 条原始发现，沿用该制品既有的逐项适用性结论。Backend、Web 原始漏洞发现和三个应用的密钥发现均为 0。[发布页](https://github.com/W205614/DeepResearch/releases/tag/v0.1.10) · [CI](https://github.com/W205614/DeepResearch/actions/runs/47336020439) · [Security](https://github.com/W205614/DeepResearch/actions/runs/47336020592) · [Packages](https://github.com/W205614/DeepResearch/actions/runs/47347892188)

用三个发布摘要，配合已验证的核心依赖镜像，在独立测试环境完成首次 OIDC 登录、合成资料上传和索引、真实嵌入检索、研究及报告读回。`gpt-6.1-sol` 6 次调用、`text-embedding-3-large` 2 次调用均返回 HTTP 200。报告三条结论获得支持，引用可定位到上传资料，原始问题已回答。资料未指明具体年月，报告质量标记为 `partial`。匿名访问工作区返回 HTTP 401。

公开标签的原样安装曾在 MinIO 固定 Alpine 包下载阶段因传输截断失败。该结果与使用已验证核心依赖镜像的实测分别记录。[发布页的原样安装复验](https://github.com/W205614/DeepResearch/releases/tag/v0.1.10)

## 2026-11-12 真实模型复验与版本入口整理

复用正式 `v0.1.3` 的同一 Agent/Backend/Web 镜像，在隔离环境完成真实官方模型与嵌入研究。常规问法结果为 `insufficient`，另一个明确表达约束的场景通过 1 个浏览器检查、0 跳过；研究状态 completed、2 条事实支持，但报告仍为 partial、`original_request_answered=false`。累计 23 次 HTTP（22 次 200、1 次 400），所有请求外发前完整上界累计预留 2.373213 USD，未超过本次新授权的 5 USD。失败、未知用量预留与原账本保留，不重新评价为全套通过。具体路径、费用边界、默认问法问题和真实截图见[本次验收](evidence/release-20261112/README.md)。

原 `artifact-applications-v0.1.1-r1` 的 88 个原资产及其 Release ID 已关联到 `v0.1.1`，源码 Tag 保持 b2da9da7、镜像分发来源保持 0005df53；远端引用迁移提交 e8b1e37 的完整字节核对后，已删除旧辅助 Tag。实际保留 9 个 Tag/9 个 Release：4 个产品版本、5 个有具体依赖的第三方例外，见[保留证据](release-asset-retention-20261112.md)。没有新版本、镜像重推、日常环境更新或历史产品 Tag 移动。

迁移提交的 Security 21 项成功、MinIO 1 项失败：两个实际二进制的 stdlib v1.27.3 新增 `CVE-2026-97054 / UNKNOWN`，适用性尚未判定，原门槛阻断并保留原始扫描；默认分支活动 Code scanning/Secret 项仍为 0，两者不混淆。本次没有改动安全门槛或旧第三方制品。日常 25 个容器身份、挂载、配置和停止状态保持，临时容器/进程结束，临时卷和账本保留。

## 2026-11-11 v0.1.3 正式交付

正式 [v0.1.3](https://github.com/W205614/DeepResearch/releases/tag/v0.1.3) 固定 `78a19df9dfa6f072af6ebe40ff99cf164d0c4ff8`，[CI](https://github.com/W205614/DeepResearch/actions/runs/42968387539)4 项、[Security](https://github.com/W205614/DeepResearch/actions/runs/42968387608)22 项全部成功；[Packages](https://github.com/W205614/DeepResearch/actions/runs/42977626649)实际发布成功。三个原有公开 Linux/amd64 GHCR 应用包完成匿名拉取，manifest、portable config、全部层、NOTICE 和全级别安全门槛通过。精确 digest 见[镜像表](container-packages.md#正式-v013)。Agent 原始 88 条逐项复核，适用未解决 0；Backend／Web 原始 0，secret 均为 0，原始扫描和失败保留。

Agent／Backend 保持 `v0.1.2` 完整 config、实际层和内置标签，Web 实际修复 libxslt r4 并扁平化、更新法律与对应源码；没有把保留组件写成重新编译。新 reference-v3 源码五分片已实际匿名完整获取，但仍依赖正常历史 `v0.1.2` 的 74 源码分片。该旧 Release 已正式公开，其 93 附件继续保留；当时 Packages 作业被新漏洞库阻断于 Registry 推送前，失败不改写为成功。

最终组合隔离核心浏览器 4 通过、0 跳过，完成资料研究与引用检查，使用受控模型夹具和 Windows 专用 TCP relay。随后实际拉取制品完成日常普通端口、接口和源码指纹验收：九个应用角色、Grafana、两个 PostgreSQL 角色更新，其余十三个角色身份保持；十四张业务表逐行摘要、十六卷、九网络、挂载及原配置保护项保持。最终恢复全部二十五容器停止。PostgreSQL 真实更新官方 Kerberos／libxslt／zlib，本机增量更新与源码干净 CI 分别记录；Grafana／PostgreSQL 没有新增公开第三方 Packages。

本阶段未追加付费调用，诚实复用下节 2026-11-10 从同一未变化 Agent 制品执行的两次官方 API 契约探针；它们不是本次新研究或全面模型质量评估。原 70 条源码告警及随后六条有依据处置；新探针固定 IV 告警通过随机密钥／nonce 真实修复，新分析自动 fixed。当前活动 Code scanning／Secret 为 0，不等于零漏洞。

以下保留各历史阶段的原状态、失败与待验描述，不能将其当成当前版本未发布的结论。

## 2026-11-10 工程候选阶段（当时发布及日常验收待完成）

工程来源 `488550ecb61e7f369dd4967c7fa35e4c64369e75`，同提交 [CI](https://github.com/W205614/DeepResearch/actions/runs/42827369515)4 项和 [Security](https://github.com/W205614/DeepResearch/actions/runs/42827369414)22 项均成功。单一 `v0.1.2` Release 仍是上传中的未公开草稿；Registry 发布、匿名拉取及本机日常升级尚未完成，不以本地候选替代这些阶段。

法律材料重封装后的三个实际候选完成全部级别安全复核：Agent 原始 83 条（3 HIGH、57 MEDIUM、23 LOW）按固定技术门槛处理，Backend／Web 原始为 0，适用未解决及 secret 均为 0；原始失败和全部 raw 保留。当时的候选 portable config 身份与 Registry manifest digest 分开记录，后续最终交付见[当前版本表](container-packages.md#正式-v013)。

同一候选的隔离核心浏览器 4 个用例通过、0 跳过，资料研究与引用检查通过。研究模型是固定夹具，应用禁止外发；Windows 宿主专用 TCP relay 仅是该隔离环境的入口，不冒充正常 Docker 端口映射或原日常环境验收。该阶段没有修改日常环境。

另在最终候选 Agent 运行时完成 2 次 `https://api.openai.com/v1` 官方 API 请求：合成文本 JSON、3072 维 Embedding，均 HTTP 200、契约通过、0 重试；预算上限 1 USD。宿主账本、原始响应契约结果和失败／未知记录保留，没有真实业务数据、历史向量重建或新的全面质量评测。这两次新调用不冒充下方 2026-11-08 历史研究结果，也不为补验证再次调用。

Grafana 仅作为本地 `grafana-source-20261110` 源码依赖构建，实际完整 15694 项文件清单（含权限）SHA `d0707a9f15c66427df74f6c39daa3836dc47d294cc9fdf971e976b7a7c360010` 与干净 CI 一致；没有新公开第三方镜像。工程、隔离候选、Registry 获取、日常升级和第三方二进制分发边界分别验收。

## 版本入口与候选归档（2026-11-10）

已经公开的历史源码版本为 `v0.1.0`、`v0.1.1`；三个旧公开应用镜像 `v0.1.1` 来自独立打包提交 `0005df53`，对应关系见[容器说明](container-packages.md#历史-v011-公开制品)。本轮安全修复没有回写旧公开镜像；新 `v0.1.2` 仍待公开交付，见上节及[全级别复核](application-security-status-20261110.md)。

下面四个候选的代码均已包含在正式 `v0.1.0`；不再以候选草稿或标签作为运行入口，保留准确提交用于追溯。正式历史 Tag 不移动，必要第三方制品、应用镜像分片和对应源码入口继续保留。

| 旧候选 | 固定源码 |
| --- | --- |
| `v0.1.0-rc.1` | [`a629899`](https://github.com/W205614/DeepResearch/commit/a62989980d039cdb0028b1d821d921f117a3003a) |
| `v0.1.0-rc.2` | [`abe35c5`](https://github.com/W205614/DeepResearch/commit/abe35c5c8eed68d0f80300f9b0bf7f9a1b0fbf4e) |
| `v0.1.0-rc.3` | [`e013031`](https://github.com/W205614/DeepResearch/commit/e013031afb5d93a5355d14de3d2bd574eb74ed00) |
| `v0.1.0-rc.4` | [`05a5e73`](https://github.com/W205614/DeepResearch/commit/05a5e730a6e6d73f6c34c031f4c4aea8c6abfca8) |

## 后端镜像安全补丁与键盘体验修复（2026-10-19）

前一提交 `d730c1b` 的 Security 在 Java 运行镜像中检出 `libexpat` 的 CVE-2026-77214。运行层通过 `apk add --no-cache --upgrade 'libexpat>=2.9.0-r0'` 更新这一系统库，保留 Java 21、应用启动参数、非 root 用户及业务代码；不忽略漏洞或降低扫描门槛。修复版本见 [Alpine 官方包记录](https://pkgs.alpinelinux.org/package/v3.24/main/x86_64/libexpat)。

体验检查复现并修复两项问题：JWT 中的 UTF-8 姓名被直接当成单字节字符串解析，导致中文及 emoji 乱码；来源抽屉缺少弹窗语义、键盘焦点管理和 Escape 关闭。姓名现按 UTF-8 解码；抽屉打开后焦点进入关闭按钮，Tab / Shift+Tab 在抽屉内循环，背景内容暂不可操作，关闭后返回打开它的控件。权限校验、令牌刷新、研究与审核规则均未调整。

本地认证定向单测 **9 项通过**；容器前端的浏览器体验测试 **5 项通过**，覆盖桌面、平板、手机的登录入口、研究输入与资料范围、导航、记忆、长报告目录与横向表格、引用抽屉，以及真实 OIDC 账号对固定完成报告的双人审核、发布、阅读和撤回。测试账号及其数据由原有验收脚本清理。本次未发起付费模型研究，固定样本的阅读与审核验收不代表开放问题的研究质量；最终交付仍以该提交的 CI、Answer Quality Gate、Security 三条工作流为准。

前端和 Java 后端镜像均已重建并替换对应容器。新后端容器实际安装 `libexpat-2.9.0-r0`，健康检查通过，工作台入口 `/readyz` 返回 `ready`。本轮服务原本均已停止，验收后恢复停止状态，保留原账号、资料和数据卷。

## 比较报告的证据边界修复（2026-10-12）

提交 `5d8fcaf` 的三条工作流均成功，但固定研究评测只有 29/30：`compare-2` 正确覆盖甲方案 19 名、乙方案 24 名及不能由人数推断效率，独立评分仍拒绝了 11 条可见结论中的两条。原因是报告把原文未陈述的统计口径和是否同批次、同范围等关系写成带引用的事实，内部核验未挡住。

本轮扩展现有主体关系门控，覆盖“是否同一批次／范围／对象”的表述；原文明示关系未知时仍可保留。核验与局部修订明确区分无依据的缺失断言、原文明示未提供的信息，以及有依据的推断边界。修订保留已获支持的人数和不能推断效率的回答，不增加模型调用流程、评分特判或通用框架。评测数据、独立评分脚本和质量／安全门槛均未修改。

修改前用原失败报告的两句结论复现两项失败；新增回归确认宽松模型也无法绕过确定性门控，并保留原文明示关系未知的正例。修改后 Ruff、30 项定向回归、Python 全量 **247 通过／4 条件跳过**及离线 7 项基线通过。真实模型定向检查中 `compare-2` 四次通过，其中前三次在初步修复后执行；补充推断边界说明的最终版本对 `compare-1/2/3` 整组重跑 **3/3**，引用支持与覆盖均为 100%。初步修复曾过度删除 `compare-3` 的效率推断边界，该次失败单独保留，不计入通过。真实模型结果受输出波动影响，最终提交仍须通过 CI、Answer Quality Gate、Security 三条工作流。

本轮开始时正式项目容器均已停止；Windows TCP 保留端口区间覆盖 8380/8480，原端口无法绑定。四个 Python 服务镜像已重建，修复文件哈希与源码一致；使用独立项目与新卷在 Web 18380、Keycloak 18480 验收，企业冒烟、部署检查及浏览器 **8 通过／3 付费研究跳过**，包含真实文档嵌入、上传检索替换删除与双人报告发布。首次隔离浏览器检查因新端口未在新建 OIDC 客户端的重定向白名单内失败；仅补充该隔离客户端的两个明确来源后完整重跑通过，正式客户端未更改。正式端口配置、原数据卷和其他项目保持原样，正式容器保留停止状态。旧 Python 镜像及 SHA-256 保存在忽略目录 `.cache/compare-2-20261012/`，前轮完整回滚包继续保留。验收结果与本轮失败记录均保存在该目录。

## 去重、安全更新与容器验收（2026-10-11）

SQLite/PostgreSQL 共用普通任务视图组装函数，各自保留连接、事务、锁和 SQL 适配。API 共用所属会话/任务查找以及限量上传读取，读取失败也会关闭文件；权限、审计、错误响应和数据库结构保持兼容。API 测试共用 `conftest.py` 夹具，任务等待和供应商替身放在 `tests/helpers.py`，消除测试文件之间的辅助函数引用。本轮保留并发、取消、隔离、证据核验和恢复测试，只补充上传读取异常时的资源关闭边界；没有以减少测试数量为目标，也没有拆大文件或引入通用框架。

CI 的完整 Compose 构建、存活/就绪检查、企业冒烟和浏览器流程由 `enterprise-compose-smoke` 执行一次，原 `compose-smoke` 检查名保留并检查其依赖结果。`Security` 修正 Trivy Action 标签为 `v0.36.0`，固定扫描器为 `v0.75.0`，增加 `main` 推送触发，并提前解析 Maven 依赖以减少扫描时的仓库请求；为等级字符串加引号，并让 SARIF 明确使用 HIGH/CRITICAL 筛选，保证这两个等级均会使门禁失败。真实模型回答仍由独立 `Answer Quality Gate` 检查，交付须等待该提交的三条工作流成功。

严格安全扫描促使本轮增加运行时更新：Python 保留 3.11.15 和 uid 10001，改用固定摘要的 Distroless Debian 13 基础镜像，仅复制所需原生库，并保留其 Debian 包记录供扫描。运行镜像没有 shell；Worker 进程检查使用 Python，运维检查通过 `docker compose exec -T agent python ...` 执行。供应商、数据库、PDF、向量库和压缩相关原生模块已验证。Java 从 Spring Boot 3.5.16 迁至受维护的 4.0.8 / Spring Framework 7，采用 Jackson 3 并启用官方 Jackson 2 默认行为兼容选项；升级 Jackson/Tomcat 安全补丁、PyJWT/pypdf/urllib3 和 `source-map-js`，保留 Java 21、原 API 字段及数据库版本。

| 本轮实际验收 | 结果与边界 |
| --- | --- |
| 修改前相关 Python 基线 | 98 项通过；此前审查中的 247 项收集不等于全量执行 |
| Ruff 与 Python 全量 | Ruff 通过；最终最小镜像内 244 项通过、4 项条件跳过，共 248 项；盲评规则测试使用固定 Git 元信息，不依赖镜像安装 Git |
| Java 全量 | 最终依赖组合 28 项通过、0 跳过，包含 22 项 PostgreSQL Testcontainers 集成测试 |
| 前端 | 12 项单测和生产构建通过 |
| 离线研究流程 | 固定 7 项基线通过，使用确定性模型/搜索替身 |
| 隔离真实组件 | PostgreSQL、Redis、Milvus、MinIO、ClamAV 真实适配器 4 项通过；Worker 崩溃恢复 52.59 秒，Redis 投递及 Milvus 就绪恢复通过；模型/搜索为替身 |
| 最终企业部署 | Compose 重建、企业冒烟、匿名拒绝、OIDC、迁移、两个 Worker 与观测链通过；迁移仍为 `0012_report_publication` |
| 浏览器 | 最终版本 8 项通过、3 项付费研究用例按计划跳过；开启真实文档嵌入验收，覆盖上传、检索、替换、删除和查看者权限，以及 PKCE、幂等/取消/SSE、双人报告发布与撤回 |
| 本地安全扫描 | 源码、最终 Python 镜像及完整 Java 镜像均无 HIGH/CRITICAL 命中；该结果是当时数据库下的扫描结果 |
| 构建产物核对 | 四个 Python 服务的 61 个源码/配置文件、Java 的 38 个类/资源、Web 的 3 个构建文件与工作区匹配；核对运行镜像 ID、挂载及端口 |
| 隔离回滚验证 | 11 个冷备数据卷逐文件 SHA-256 一致；20 个旧部署镜像可重新加载；旧 JAR、Java/Web 就绪、匿名拒绝、OIDC 和两份向量集合检索通过 |

保留本机 `deepresearch` 最终 21 个服务容器，包括退出码为 0 的迁移和令牌初始化容器；Web 为 8380、Keycloak 为 8480，原数据卷和其他项目资源保留。按明确 ID 删除 12 个旧应用/验证/探测镜像及一个验证别名标签；隔离验证容器和本次扫描缓存卷已清理，不执行全局 prune，也不对正式项目执行 `down -v`。清理清单与本轮日志位于忽略目录 `.cache/refactor-20261011/evidence/`。

磁盘回滚包位于 `.cache/refactor-20261011/rollback/`，含源代码归档、镜像、11 个卷、两份 PostgreSQL 逻辑备份、私有配置、`manifest.json` SHA-256 清单及 `ROLLBACK.md`。旧 Java/Web 原镜像记录已不可查询，因此这两个镜像由旧容器的原 JAR、静态文件和运行配置重建，是经过隔离验证的恢复镜像。回滚说明区分应用镜像回退与数据恢复；冷备先恢复到隔离卷，不能覆盖当前业务数据。回滚包含私有配置和业务数据，保持 Git 忽略。

失败尝试单独保留：验证镜像曾因 PyPI TLS 中断失败；Java 漏洞数据库下载中断后，通过分块下载及官方摘要校验完成扫描；首次浏览器收尾暴露 Compose 相对路径的执行目录问题并已修复，另一次文档索引因嵌入服务连接超时失败，最终完整重跑通过。这些失败与条件跳过不计入通过。下列日期章节记录历史结果，与本轮验收分开。

## 功能、界面与并发复测（2026-09-29）

在 Windows Docker Desktop 保留默认数据卷重建全栈，结束时恢复 Web、Java、Agent、两个 Worker 等服务；企业冒烟和本机部署检查通过。Python 全量测试 **240 通过、4 跳过**（在本轮最后的结构化输出约束修订前执行），修订后的相关定向测试 49 通过、provider 回归 17 通过；Java 28 通过，前端 12 通过且生产构建成功。真实 OIDC 浏览器流程覆盖权限、会话、研究、资料索引与检索、双人报告审核、撤回和导出；人工查看桌面与 390px 手机界面后，修正了公开/内部资料策略的误导性文案。

真实模型的 `live-redis` 首次扩展浏览器用例失败，后续重跑又暴露结构化输出长度边界；调整数据模型约束、提示词和回归测试后，单独重跑成功，但报告仍为 `partial`，不能视为稳定的完整回答。隔离栈用 64 个临时 OIDC 用户和确定性上游持续 30 秒测试 `GET /api/threads`：200/250 次每秒全部返回 200；300 次每秒有 **1253/9001** 次被 429/503 保护性拒绝。5 秒目标 500 次每秒的短压测出现排队，完成 2500 次请求耗时 21.07 秒、P95 18.64 秒，不能算作 500 次每秒容量。以上不代表真实模型研究吞吐或生产 SLA。完整覆盖、失败与未测项目见[本轮功能与并发记录](../docs/functional-concurrency-verification-20260929.md)；个人导学与面经自2026-10-20起保留在本地，不再随仓库分发。

交付复核中，首次提交 `774b96e` 的普通 CI 因 Quay 上固定 MinIO 镜像无法匿名拉取而失败；同次真实模型门禁在 `negation-2` 出现无来源的关系推断，新增版本冲突题也出现“旧版已被替代”与“能否替代待确认”的矛盾。现以固定版本的官方 MinIO 发布文件和 SHA-256 校验构建镜像，并对两类无依据结论加确定性门控；隔离组件测试 4/4 通过。真实模型题的单次重跑和后续 CI 须分别记录通过与失败，不能据此宣称模型稳定。该 MinIO 版本仅用于当前单机试用验证，正式运行前仍需评估受维护的对象存储方案。

## Agent 试用证据闭环（2026-09-28）

新增 [Agent 试用证据流程](../docs/agent-pilot-evidence.md)：提供真实任务同题人工/Agent 对照的盲评准备、揭盲汇总和只读任务遥测工具；新增合成失败场景独立回归集，保留原 30 题及门槛。仓库没有真实用户任务或人工盲评结果，工具本身不构成业务收益证明；告警实际收件、机外恢复和值守仍按运维验收表逐项完成。

## 报告人工审核与发布（2026-09-23）

迁移 `0012_report_publication` 增加 Java 独占写入的审核快照。任务作者可提交已完成、有已核验引用的 `complete` 或 `partial` 报告；低质量、未核验及作者不明的历史任务会在报告页显示不能提交的原因。`partial` 表示部分问题仍未回答或部分结论未获支持：它可以进入人工审核，但列表和正式详情必须标示“部分结果”，管理员批准时必须写明发布范围及缺口，不能将其当作完整回答。另一位工作空间管理员审核；在“工作台设置 → 工作空间成员”中，管理员可输入对方在设置页复制的账号 ID，添加为管理员，也可移除不再需要访问的成员，双方无需调用接口。移除立即撤销该成员后续访问并留下审计，不删除已有任务、正式报告或审核记录；创建者、当前操作者和最后一位管理员不能通过此入口移除。批准后，工作空间成员从独立的“正式报告”列表读取冻结的正文、证据、位置、文档版本和内容哈希；驳回及撤回必须填写原因，撤回会立即停止成员访问。草稿任务、会话导出、SSE 和图片附件仅作者及管理员可见。含审核记录的会话或研究数据不能直接清理，管理员须先撤回并显式清理审核记录，操作进入审计日志。原始资料热更新或删除后，快照仍保留，但页面会标示原文是否仍可访问。生成与检索仍由 Python Agent 负责，发布状态、权限和审计由 Java 负责。详见 [职责与数据契约](../docs/java-python-ownership.md)及[本轮验收记录](../docs/report-publication-verification-20260923.md)。

本轮在默认 Docker Compose 重建 Java 与 Web 服务，`0012_report_publication` 迁移保持有效；两个真实 OIDC 账号通过网页完成成员添加、作者提交部分结果、异人管理员审核、成员读取冻结快照、撤回和成员移除。移除后原线程报告访问返回 403，审计记录仍在。最新 Java 28/28（其中 PostgreSQL Testcontainers 22 项）、前端单测 12/12 和构建均通过；浏览器企业套件 6 项通过、4 项条件性跳过。上轮 Python 237 通过/4 跳过，另行运行的三份实时报告图外评分均通过，本轮未重新运行付费实时模型评测。隔离环境中 11 个卷和两份 PostgreSQL 逻辑备份冷恢复成功，观察恢复时间 253.47 秒。固定研究质量门禁上轮为 **29/30、整体通过**，其中 `compare-1` 单题未通过，不能描述为 30/30。

隔离压测使用 64 个临时 OIDC 用户和确定性 Agent 替身。对 `GET /api/threads` 的 30 秒恒定到达测试，200 与 250 QPS 分别完成 6000/6000、7501/7501 次 HTTP 200；300 QPS 有 1253/9001 次被 429/503 保护性拒绝。因而本机可复现的短时**只读控制面**容量约为 250 QPS；这不代表真实模型研究任务吞吐、长时间稳定容量或生产 SLA。24 个慢上游并发请求中 16 个在 500 ms 内拒绝，同时控制面请求 20/20 成功。详细负载条件和失败边界见[本轮验收记录](../docs/report-publication-verification-20260923.md)。

## 此前进展：Java 控制面与 RAG 链路加固（2026-09-19）

- **不是 Java 代理壳**：研究创建、重复请求判定、工作空间权限、并发准入、任务取消/恢复、线程与偏好 CRUD 均由 Java 直接执行；Nginx 不再把公网 API 指向 Python。
- **Agent 仍使用 Python**：LangGraph、检索与引用核验、模型/搜索、文档处理和 Worker 未重写，避免为了语言统一破坏已经验证的 AI 执行链。
- **命令可靠投递**：迁移 `0010_outbox_leases` 为业务 Outbox 增加原子抢占、`SKIP LOCKED`、租约回收、有限退避和可重投死信；Java 事务提交任务状态与命令，后台调度器通过内部令牌调用幂等的 Python Agent 入口。
- **并发冷启动可控**：Java、Agent 与 Worker 仍共享 PostgreSQL；Agent/Worker 使用数据库 advisory lock 串行执行 LangGraph checkpoint schema setup，避免多进程首次启动时并发 DDL 死锁。
- **可观测与部署同步拆分**：Compose 新增 `backend`（Java）并将 Python API 改名为 `agent`；Prometheus 分别采集 `deepresearch-business`、`deepresearch-api` 和两个 Worker，健康检查同时覆盖 Java 与 Agent。
- **本地知识检索可控增强**：BM25 与 Milvus 形成候选后调用可配置 HTTP Reranker，使用原始问题重排并保留融合分数；服务超时、鉴权失败或响应非法时无损回退，降级结果不进入缓存。
- **文档替换不中断旧版**：迁移 `0011_document_hot_update` 增加版本化暂存、发布围栏和清理队列；新版本完成解析与向量写入后再事务切换，失败时恢复 `ready` 并继续使用旧片段和旧原件。

| 2026-09-19 验证 | 当时结果 | 边界 |
| --- | --- | --- |
| Java | Maven 21/21 通过，其中 15 项使用真实 PostgreSQL Testcontainers | 覆盖 JWT/RBAC、工作空间与全局并发准入、事务回滚、任务状态、Outbox 抢占/租约/死信；不是多主机压测 |
| Python Agent | 全量 234 通过、4 个条件性用例跳过；Ruff 通过 | 没有把跳过项计为通过 |
| 前端与认证业务链 | Vue 12/12、生产构建通过；企业 Compose 冒烟覆盖 OIDC、Java、Agent、迁移、Redis、Worker 与观测链 | 冒烟不等于真实浏览器全流程或长期稳定性验证 |
| 离线流程 | 固定 7/7 路由、来源与引用流程通过 | 使用可控替代模型/搜索，不代表真实回答准确率 |
| Docker 真实组件 | 正式 Compose 已重建至 `0011_document_hot_update`，Java、Agent、两个 Worker、PostgreSQL、Redis、Milvus、MinIO、ClamAV 与 Web 健康 | 未验证外部告警收件、多机容量或长期稳定性 |

这次迁移仍保留共享 PostgreSQL 作为渐进式拆分阶段：Java 是公开业务写入和准入入口，Python Worker 更新执行状态与检查点；Outbox 已支持多实例竞争认领和崩溃租约回收，但内部命令仍是至少一次投递，不能描述成 Exactly Once 或数据库完全隔离的微服务。当前数据所有权见 [Java/Python 职责与数据契约](../docs/java-python-ownership.md)。

## 历史进展：可靠性加固与单机部署（2026-09-13）

- **控制失败成本**：任务总截止时间、调用次数和保守 Token 预算持久化；重启与人工继续不隐式清零。模型错误分类、有限退避、合法 `Retry-After`、熔断与单次请求绝对超时共同限制重试；不自动切换未经批准的供应商。
- **保护交付结果**：统一检查模型上下文预算，长资料按问题选择段落；保存分批核验成果，后续失败时只展示已验证部分。执行状态与完整、部分、证据不足、未核验等结果质量分开，普通聊天不能冒充已核验研究报告。
- **保护恢复过程**：检查点和结果写入校验执行所有权；恢复与交付重新检查权限、文档版本及原文片段，拒绝旧 Worker 和失效证据写入。
- **RAG 有限降级**：嵌入与向量检索共用独立短时限，超时后可走关键词检索；关键词计算、缓存与语料容量受限。未变更原文的索引重建保留可用旧版，成功后切换；降级不放宽证据标准。
- **运行可观察、数据可恢复**：独立文档 Worker、资源限制、终态与事件事务写入、核心就绪与能力状态分离；增加积压、心跳、供应商阻断、磁盘和服务失联告警。

| 验证层次 | 本轮结果 | 证据边界 |
| --- | --- | --- |
| 后端回归 | 全量 195 通过、4 跳过；随后 RAG/故障组合 37 通过，最终模型/故障组合 36 通过 | 组合测试与全量重叠，不累加；最后调用超时调整由组合回归验证 |
| 前端 | 12 项单测、构建、1 项浏览器模拟接口场景通过 | 不等于真实 OIDC 全流程复测 |
| 真实组件中断 | 单独 4 项集成测试通过；Worker 恢复观察 53.84 秒，Redis 和 Milvus 中断恢复通过 | 模型和搜索是可控替身；单次恢复时间不是 SLA |
| 真实模型 | 固定研究 30/30、独立回答 10/10、新增保留题 3/3 | 合成资料、同模型图外评分，未人工盲评；模型运行后仍有本地保护改动，未保存不可变源码快照 |
| 当前主机部署 | 迁移 `0008_reliability`，API/研究 Worker/文档 Worker 采集正常，9 条告警规则已加载 | 未验证外部告警收件或长期稳定运行 |
| 当前主机冷备恢复 | 11 个数据卷、两套 SQL 恢复、OIDC 配置和两组向量检索通过；观察 129.89 秒 | 隔离恢复副本不执行研究任务；同机恢复不等于异机容灾 |

详细说明见 [可靠性设计与边界](../docs/internal-pilot-reliability.md)、[本机运维与人工验收表](../docs/local-pilot-operations.md)、[测试汇总](../eval/reliability-acceptance-20260913.json)和[部署恢复证据](../eval/local-pilot-deployment-20260913.json)。备份、密钥和原始评审正文保留在本机，不提交仓库。

**尚未完成的试用放行项**：机外备份、独立监控、告警收件验证、人工盲评及值守人员安排。下方注明 2026-09-11/12 的性能与质量记录为历史结果，不能用来代表本次改动后的吞吐或稳定性。

后续质量回归：提交 `184b52b` 的远程 Answer Quality Gate 为 **28/30**，比较题出现来源口径扩写，关键注入题出现“结论仅有一条”的无依据排他范围，门禁正确失败。随后在业务链加入保守的枚举范围检查，并约束写作、核验和局部修订；没有降低门槛或改题。修复后本地完整 30 题一次通过，但远程门禁必须按修复提交另行确认。原始失败与验证边界见 [范围误扩张修复记录](../docs/answer-quality-scope-fix-20260913.md)。

## 历史改进（2026-09-12）：长任务登录续期、结构化重试与研究提速

- 前端保存并轮换 Refresh Token，请求前在 Access Token 临近过期时续期；API 轮询、SSE 重连与下载共用并发合并的刷新流程。临时续期失败保留凭证，刷新令牌失效或刷新后仍返回 401 时退出登录；重新登录后可恢复原会话。
- 结构化结果校验失败时，重试反馈包含字段路径与长度上限，区分 schema 的 `too_long` 与输出 token 截断 `output_truncated`，不回显原始模型文本。writer 增加章节与结论长度约束，最多重试一次。
- 搜索最多 3 路并发、网页读取最多 6 路并发；单轮检索上限仍由数据库原子控制。核验原文按来源 ID 去重传输，每条结论仅使用其引用的来源；分析输入完全一致才复用检查点结果。
- 报告修订只返回失败结论的替换或删除，保留已通过内容，随后再次核验，避免整篇重写导致结论膨胀和输出超限。

同题深度模式真实运行（DeepSeek v4 Flash + 博查，含 OIDC、Redis Worker）：

| 指标 | 原始运行 | 并发与去重初版 | 加入局部修订的最终版 |
| --- | ---: | ---: | ---: |
| 总耗时 | 214.016 秒 | 218.047 秒 | 139.344 秒 |
| 检索轮数（含首轮） | 3 | 3 | 2 |
| 模型调用 / 搜索调用 | 13 / 12 | 14 / 12 | 12 / 8 |
| 输入 tokens | 345,816 | 344,389 | 218,985 |
| 最终保留结论 / 来源 | 13 / 7 | 20 / 13 | 15 / 11 |

最终样本约 **2 分 19 秒**，比原始样本少约 75 秒。**这不是稳定提速 35% 的证明**：各版只有一次真实运行，最终版少补搜一轮，网页缓存、检索结果和模型输出也不同。固定相同结论与原文的核验请求体去重后缩小 **59.23%**，这是字节数变化，不是时延或 token 指标。

本次相关后端回归 **88 项通过**、前端 **12 项通过**及生产构建通过；真实模型聚焦复测 `conflict-1`、`negation-2`、`injection-1` 三项通过，**未重跑完整 30 题质量集**。最终联网运行仍有 writer `too_long` 首次失败、重试成功，未消除所有模型输出重试；任务在令牌有效期内结束，不能作为自动续期的真实长任务验收。详细口径见 [流程优化实测记录](../docs/research-flow-performance-20260912.md) 与 [脱敏汇总](../eval/research-flow-performance-20260912.json)。

升级后刷新页面并重新登录一次，以便保存新版所需的 Refresh Token。运行中的研究日志可用 `docker compose logs -f agent worker` 查看，Java 业务入口日志使用 `docker compose logs -f backend`。

## 历史改进（2026-09-12）：搜索调度与补搜诊断

对照 Hello Agents 第十四章，保留现有 LangGraph、引用核验和持久化恢复链路，将查询与候选选择规则抽为独立搜索策略模块：

- 统一折叠查询空白、过滤空查询及大小写变体；规划全空时回退原主题，计划事件与实际检索一致。
- 按每个查询的下一个有效、未重复 URL 轮转分配候选名额，避免重复链接挤占其他有效来源。
- 为停止补搜记录中文原因及结构化原因码，区分快速模式、无缺口、轮数上限、无搜索能力和无新查询；修正 `auto` 模式对博查备用配置的判断。

本次代码验证：后端 **131 项通过、4 项真实组件测试跳过**（含新增 14 项搜索策略测试），Ruff 通过，离线 7 题流程基线通过。该结果不代表重新执行了真实模型质量评测，也不证明答案准确率提升。设计取舍、反例和复现命令见 [教程对照评审与重构记录](../docs/chapter14-review-refactor.md)。

Docker 已执行 `docker compose up -d --build --wait --wait-timeout 300`，后端、Worker 和 Web 健康，容器中的研究图与搜索策略文件哈希与本地一致；`scripts/smoke-enterprise.py` 已通过 Web、OIDC、迁移、Redis、后端就绪、Worker 和监控链路检查。该冒烟不调用真实模型或搜索 API。

## 历史版本与安全记录

以下是从 v1.0.0 发布时的首页和源码手册移入的分版记录。各段的「本次」和「当前」均指对应验收时点。新安装使用[当前启动指南](../README.md#选择启动方式)。

| 对象 | 固定来源 | 获取与对应材料 |
| --- | --- | --- |
| `v0.1.13` | 修复人民币金额、PDF 引用定位和独立来源检索，更新运行时依赖 | [版本页与应用镜像摘要](https://github.com/W205614/DeepResearch/releases/tag/v0.1.13) |
| `v0.1.12` | 修复 PDF 导入、联网研究和定向补查 | [版本页与应用镜像摘要](https://github.com/W205614/DeepResearch/releases/tag/v0.1.12) |
| `v0.1.11` | 修复依赖下载、Collector 加密库和 Milvus 原生依赖 | [版本页与应用镜像摘要](https://github.com/W205614/DeepResearch/releases/tag/v0.1.11) |
| `v0.1.10` | 逐题取证、冲突和版本核验、定向补查与异人反馈 | [版本页与应用镜像摘要](https://github.com/W205614/DeepResearch/releases/tag/v0.1.10) |
| `v0.1.9` | Temurin 21.0.13.1+2、FastAPI 0.163.2、PostgreSQL 17.12 | [版本页与应用镜像摘要](https://github.com/W205614/DeepResearch/releases/tag/v0.1.9) |
| 历史 `v0.1.8` | 源码与镜像分发来源 `9ea416dbfdc03d02984351353d9349892c484510` | [Release 与精确 digest](https://github.com/W205614/DeepResearch/releases/tag/v0.1.8) · [CI 4 项成功](https://github.com/W205614/DeepResearch/actions/runs/45959319200) · [Security 22 项成功](https://github.com/W205614/DeepResearch/actions/runs/45959319211) · [Packages 发布成功](https://github.com/W205614/DeepResearch/actions/runs/45965471588) |
| 历史 `v0.1.7` | 源码与镜像分发来源 `28ae8767b18a4c4d8329cb5c38f3e0fa5d310e55` | [Release 与精确 digest](https://github.com/W205614/DeepResearch/releases/tag/v0.1.7) · [CI 4 项成功](https://github.com/W205614/DeepResearch/actions/runs/45408583120) · [Security 22 项成功](https://github.com/W205614/DeepResearch/actions/runs/45408583311) · [Packages 发布成功](https://github.com/W205614/DeepResearch/actions/runs/45421560733) |
| 历史 `v0.1.6` | 源码与镜像分发来源 `758b48f0a6e1111d6703a86f7dd206d6f07261ba` | [Release 与精确 digest](https://github.com/W205614/DeepResearch/releases/tag/v0.1.6) · [CI 4 项成功](https://github.com/W205614/DeepResearch/actions/runs/44994158344) · [Security 22 项成功](https://github.com/W205614/DeepResearch/actions/runs/44994158254) · [Packages 发布成功](https://github.com/W205614/DeepResearch/actions/runs/45000289391) |
| 历史 `v0.1.5` | 源码与镜像分发来源 `e6799f73b00144b9ef16b71dedac2759a5cf54af` | [Release 与精确 digest](https://github.com/W205614/DeepResearch/releases/tag/v0.1.5) · [CI：4 项成功](https://github.com/W205614/DeepResearch/actions/runs/43718297000) · [Security：22 项成功](https://github.com/W205614/DeepResearch/actions/runs/43718297049) · [Packages 发布成功](https://github.com/W205614/DeepResearch/actions/runs/43731414135) |
| 三个 `v0.1.5` Packages | Agent 更新研究提示词及 SoupSieve 4.1；Backend／Web 保留已验收应用运行字节，更新分发材料与源码指纹 | 完整匿名拉取通过；Agent 原始扫描 92 条、Backend 完整 Grype 3 条 MEDIUM、Web 原始 0，精确门禁通过；不称所有依赖零漏洞，见本版附件 |
| 历史 `v0.1.4` | 源码与镜像分发来源 `0b613f1386bcd7067cb54e236db6e29510c44b16` | [Release 与精确 digest](https://github.com/W205614/DeepResearch/releases/tag/v0.1.4) · [Security：22 项成功](https://github.com/W205614/DeepResearch/actions/runs/43437807857)；当时按用户要求豁免 CI，历史失败及取消保留 |
| 三个 `v0.1.4` Packages | Agent 修复自然资料归因；Backend 包含原生安全修补；Web 复用已验收内容 | [Agent](https://github.com/users/W205614/packages/container/package/deepresearch-agent) · [Backend](https://github.com/users/W205614/packages/container/package/deepresearch-backend) · [Web](https://github.com/users/W205614/packages/container/package/deepresearch-web)；实际镜像与本地停止替换分别记录 |
| 历史 `v0.1.3` | 源码与分发提交 `78a19df9dfa6f072af6ebe40ff99cf164d0c4ff8` | [Release](https://github.com/W205614/DeepResearch/releases/tag/v0.1.3) · [CI：4 项成功](https://github.com/W205614/DeepResearch/actions/runs/42968387539) · [Security：22 项成功](https://github.com/W205614/DeepResearch/actions/runs/42968387608) · [Packages 发布成功](https://github.com/W205614/DeepResearch/actions/runs/42977626649) |
| 三个 `v0.1.3` Packages | Agent／Backend 保留已验收的 `v0.1.2` 完整 config、层与标签；Web 包含新的 libxslt 修复与法律材料 | [Agent](https://github.com/users/W205614/packages/container/package/deepresearch-agent) · [Backend](https://github.com/users/W205614/packages/container/package/deepresearch-backend) · [Web](https://github.com/users/W205614/packages/container/package/deepresearch-web) · [精确身份与来源](container-packages.md) |
| 历史 `v0.1.2` | `488550ecb61e7f369dd4967c7fa35e4c64369e75`；正常公开源码与对应源码载体 | [Release](https://github.com/W205614/DeepResearch/releases/tag/v0.1.2)；其 Packages 作业在推送前被新告警阻断。74 个对应源码分片仍由 `v0.1.3` 引用，继续保留 |
| 历史源码 `v0.1.1` | `b2da9da7c390bd50944c2947afd1381613c37192` | [源码 Release](https://github.com/W205614/DeepResearch/releases/tag/v0.1.1) |
| 历史应用镜像 `v0.1.1` | 打包提交 `0005df53b742cdc2b79ef9196208cf0d00f8a0b8`；保留 `b8d1500` 的应用运行字节 | [版本页内的应用制品、许可与对应源码](https://github.com/W205614/DeepResearch/releases/tag/v0.1.1) · [旧 digest 表](container-packages.md#历史-v011-公开制品) |
| 70 条源码告警修复 | `679f499f24d99a677b1c15d96fa664f36ecb21fb` | [CI](https://github.com/W205614/DeepResearch/actions/runs/42768644693) · [Security](https://github.com/W205614/DeepResearch/actions/runs/42768644680) · [逐项依据](security-alert-review-20261110.md) |

三个应用镜像、对应源码、完整原始扫描与适用性核对见各版本的发布检查。历史 `v0.1.7` 为 MinIO 更新了 `gobwas/ws`，并为 Agent 应用了 OpenSSL 3.5 官方修复。

2026-11-11 核对：默认分支 Code scanning 与 Secret scanning 活动项均为 0。原 70 条告警为 1 条实际 fixed、68 条有依据误报关闭、1 条维护补丁缓解；随后 6 条 Go 清单告警按真实编译图逐项关闭。本轮新增两条验收探针静态 IV 告警已通过随机密钥／nonce 实际修复，新扫描自动标记为 fixed，没有 dismiss。原始报告、失败和依据保留，无活动告警不等于零漏洞，详见[全级别复核](application-security-status-20261110.md)。

历史 `v0.1.3` Agent 已更新官方 glibc，完整范围扫描仍保留 **3 HIGH、57 MEDIUM、23 LOW、5 UNKNOWN** 共 88 条原始记录。精确逐项门槛结合完整运行闭包、官方固定代码和当前调用路径，确认适用未解决及秘密发现为 0；默认 raw-zero 的失败也保留。Backend 与修复 libxslt 后的 Web 原始发现为 0。这些结论已对实际公开归档和匿名拉取制品核验，不能自动套用于旧镜像或任意新增插件。

`v0.1.4` Agent 完整原始扫描保留 94 条（4 HIGH、63 MEDIUM、23 LOW、4 UNKNOWN），精确应用范围中适用未解决为 0；SoupSieve 及相关 glibc 受影响条件和失效边界继续保留，不声称原始发现为零或受影响库已全面修复，见[glibc 依据](../deployment/security/agent-glibc-20261112-evidence/primary-sources.json)及本版安全附件。Backend/Web 的本轮 Trivy 原始发现为 0，Backend 原生完整库存与对应源码另行核验。

历史 `v0.1.3` 的 Grafana 使用 `grafana-source-20261110` 本地源码入口；其与 PostgreSQL 的原运行验收保持历史边界。`v0.1.4` 交付阶段的固定 Go 1.27.4 重建消除 16 条新增 stdlib 记录。MinIO 后续改用 `scripts/build_minio_os_20261113.py`：原 34 条 LOW/MEDIUM 中，17 条通过签名更新消除、4 条实际源码修复、13 条有精确不适用证据；另升级 curl／Thrift 消除补充扫描的 26 条记录。`v0.1.4` 交付阶段的 MinIO 制品保留 Trivy 21／Grype 23 条原始发现，静态 OpenSSL 仍受影响的条件单独说明，不声称 raw zero，见[MinIO 技术范围](minio-native-security-20261113.md)。Grafana Trivy 40／Grype 10 保留。Backend 另实际修补 BusyBox，完整三条原始 Medium 按固定代码和独立 helper 逐项核对，见[Backend 修补范围](backend-busybox-security-20261113.md)。这些安全证据不代替最终组合的真实模型复验，也没有新增公开第三方镜像。仍有输入、许可或对应源码职责的五个辅助发布有据保留，[迁移索引](release-asset-migration-20261113.md)说明不能删除的具体原因；不移动历史 Tag 或覆盖镜像版本。`v0.1.4` 新增 11 份 MinIO 来源输入集中在本版附件；旧版对应源码的补充包与固定分片仍按[历史获取说明](container-packages.md)保留。

### v0.1.9 安全更新

- Backend 保留 Jetty 12.1.15，运行时更新为 Temurin 21.0.13.1+2。JRE 和厂商 SBOM 均校验固定摘要与 Adoptium 签名。
- Agent 使用 FastAPI 0.163.2。文档上传、替换与图片读回已在本地候选镜像中验证。
- 应用库和 Keycloak 库均使用自建 PostgreSQL 17.12 镜像。隔离验收覆盖应用读写、Alembic 和 Keycloak 的 Liquibase 迁移，以及 OIDC 服务发现。

### v0.1.8 修复

- 工作空间的待处理队列默认最多 5 项，平台总量默认 20 项。一个工作空间达到自己的队列或模型额度上限时，其他空间仍可使用平台及供应商的剩余额度。工作空间待处理、执行并发和模型用量分别受控。
- 资料撤权后，热缓存中的检索结果、历史引用和导出按当前权限访问。工作空间 ZIP 在发送前再次确认管理员资格。实施与验收步骤见[多团队共用计划](multi-team-isolation-plan.md)。
- Backend 切换到 Jetty 12.1.15，保留线程、连接和等待队列的配置入口。修复 BusyBox 构建输入及 Agent、Web、ClamAV 和 Keycloak 的构建或扫描问题。

### v0.1.7 修复

- 报告会保留已经核验的事实，并明确标记仍未回答的问题。送审和批准会检查完整性标记。
- 会话 Markdown 下载会在写入时复核访问权限。草稿导出注明执行状态和核验质量。
- 后台任务更新不会切换正在阅读的历史报告。研究范围会说明是否搜索公开网页，以及配置的模型和嵌入服务可能处理哪些输入。

## 界面与验证范围

`v0.1.9` 的三个应用镜像通过了 Linux/amd64 匿名拉取和隔离核心栈验收。固定模型夹具场景完成 35 条研究，核对了 8 条 PostgreSQL 分块和对应的 8 条 Milvus 向量。[公开镜像运行验收](https://github.com/W205614/DeepResearch/releases/download/v0.1.9/public-runtime-v019.json)

### 历史案例与验收

`v0.1.8` 的三个应用镜像通过了匿名拉取、隔离核心栈启动和 5 项浏览器测试。浏览器测试使用固定模型夹具。[v0.1.8 发布页](https://github.com/W205614/DeepResearch/releases/tag/v0.1.8)

[正式审核画面](images/report-review.png)、[手机工作台](images/workspace-mobile.png)及[原工作台截图](images/workspace.png)展示其他操作。这些历史截图使用固定资料和合成账号。来源见[素材说明](images/README.md)。

[`v0.1.5` 的交付记录](https://github.com/W205614/DeepResearch/releases/tag/v0.1.5)绑定工程与镜像分发提交 `e6799f73b00144b9ef16b71dedac2759a5cf54af`。同提交 CI 的 4 项检查、Security 的 22 项检查及 Packages 发布均成功。三个应用镜像已实际匿名完整拉取，核对 manifest、config、各层及实际 Docker 拉取身份。29 份公开附件完整下载核验通过。

2026-11-16 本机日常环境更新 21 个角色、保留另 4 个角色的身份与配置；整套启动、只读健康与权限检查、5 个运行角色的源码指纹核对通过。14 张业务表共 572 行的逐行摘要一致，16 个卷及 9 个网络引用保持，验收后 25 个容器全部停止。此范围不代替异机恢复、生产高可用或完整第三方基础栈二进制分发验收。

`v0.1.5` 的真实本地资料案例回答原问题，实际 Milvus 检索得到 16 个有效候选，28 条结论获得支持、1 条移除，报告仍为 `partial`。真实联网 quick 案例正常完成，保留 `original_request_answered=false`：9 条支持、2 条移除、2 个官方来源；页面明确展示 6 个网页读取失败、资料缺口和未回答问题，只读页面核验通过。未完整覆盖不自动表示执行失败；该次验收没有实测深度补搜路径，也不将该案例称为完整比较。上方两张图片继续保留 `v0.1.4` 的历史结果。

`v0.1.5` 验收新增 46 次供应商请求均为 HTTP 200，保守费用上界为 **1.374595 USD / 25 USD**；包含未完整答题的测试费用，不是实际账单。历史 169 次请求与 24.694389 USD 保留，账本累计 215 次，不重置旧预留。

[`v0.1.3` 的拉取与日常验收](https://github.com/W205614/DeepResearch/releases/tag/v0.1.3)、[首次真实流程检查](evidence/release-20261112/README.md)和[此前候选失败](evidence/followup-20261113/README.md)保留各自时间与范围。恢复与组件负载证据见[2026-11-08 验收](evidence/daily-20261108/README.md)及[证据索引](evidence/production-20261107/README.md)；不同阶段结果不合并为一次全套通过。

2026-11-23 在 Windows Docker Desktop 上用 `v0.1.6` 固定镜像做了隔离回归。升级前后合成旧报告及引用一致，固定证据浏览器用例通过，覆盖引用查看、定向补查、回看原研究和正式报告修订。当时的范围是隔离功能回归。见[回归范围与镜像摘要](container-packages.md#2026-11-23-隔离回归)。

2026-11-24 使用 `v0.1.7` 候选组合验证了研究生命周期、权限、导出和历史页刷新。真实模型验收使用合成资料。明确归因的内部题完整通过，原始内部问法返回证据不足。联网题支持 7 条带引用事实，引用来自 3 份 PostgreSQL 官方文档，报告保留未回答项。发布后对三个镜像执行了 Linux/amd64 匿名拉取，并在本机日常环境核对了启动、权限入口和 14 张业务表。

## 纸桥历史案例

两份材料都给出了延迟数字，一份是平均值，另一份是 P95。打开报告的引用可以回到原文片段，核对统计口径和结论。下图来自 v0.1.4 候选版的真实模型验收，使用合成资料。该次向量检索不可用，报告使用关键词检索并保留「部分结果」。[四份样例材料](examples/paperbridge/README.md) · [案例提问与验收记录](#本地跨版本资料的方案评估)

![纸桥研究报告显示引用来源、原文入口和部分结果提示](images/paperbridge-local-v014.png)

### 本地：跨版本资料的方案评估

上传[纸桥案例的四份 Markdown](examples/paperbridge/README.md)，选择“内部资料（不搜索公开网页）”：

> 我准备先上线纸桥个人知识库的第一版。请综合资料库里的需求、两次评审和待验清单，判断先用关键词检索还是加入向量的混合检索；把材料里互相冲突或不能直接比较的数字讲清楚，并说明上线前还缺什么证据。

这个案例需要对照需求、旧评审、新试验和待验清单：区分文件与文本块、查询样本变化、平均延迟与 P95，再将技术路线建议和上线批准分开。所有输入数字都是合成记录，用来检查证据处理，不能当作项目性能评测。

2026-11-13 在 `v0.1.4` 候选上以 auto 模式完成真实模型复验：26 条结论全部获得支持，0 条删除，原问题回答标记为 true，浏览器用例通过。报告仍保留 `partial`：本次向量检索不可用，使用了关键词检索；资料中的待验项也没有被改写成已通过。[版本验收记录](https://github.com/W205614/DeepResearch/releases/tag/v0.1.4)区分本次通过与此前失败。

### 联网：带运行约束的数据库选型

另开研究，选择“公开问题（联网检索）”：

> 我想做一个个人技术笔记库：约 1,200 份中英混排 Markdown，单机 4 核、16 GB 内存，最多 3 个客户端，需要精确查找故障编号，也要用不同说法找同一问题，并按项目筛选、删除过期笔记。请基于官方资料比较 PostgreSQL 全文检索加 pgvector 与 Milvus 两条路线，说明各自需要怎样组合能力、版本限制和维护代价，再给出第一版的取舍及仍需实测的项目。

这要求核对官方功能、适用版本及能力组合，并保留单机资源、中文检索、删除一致性和维护成本的实测缺口。公开模式不读取前述本地资料；官方功能说明不能替代假设机器上的实际测量。

![真实联网研究：官方资料和未完成结果提示](images/paperbridge-network-limited-v014.png)

本次 quick 模式实际获取 3 份官方全文资料，保留已获取的资料和未完成结果；9 次供应商请求均为 HTTP 200。后续验证被本轮累计 25 USD 的额外费用守卫停止，整份报告与 Milvus 路线比较尚未完成验收，画面如实保留失败和部分结果提示。它展示联网检索与证据保留过程，不是完整比较报告的成功样例；旧超时失败记录仍见[历史证据](evidence/followup-20261113/README.md)。

## 早期源码发布与候选验证

正常历史 `v0.1.2` 源码为 `488550ecb61e7f369dd4967c7fa35e4c64369e75`，其 93 个公开附件（含 74 个对应源码分片）继续为新引用式源码包提供完整旧材料；该版 Packages 作业在推送前被新漏洞库阻断。历史 [对应源码获取方式](container-packages.md#制品来源与许可材料)要求同时获取新补充包和固定旧材料，不是只下载小包即可自包含重建。

历史源码 `v0.1.1` 保持 `b2da9da7`；2026-11-12 已把原 `artifact-applications-v0.1.1-r1` 的完整 88 个附件并入 [v0.1.1 版本页](https://github.com/W205614/DeepResearch/releases/tag/v0.1.1)，保留原 Release ID、asset ID、摘要和字节。旧应用分发来源仍为 `0005df53`，不冒充源码 Tag。独立第三方 `artifact-*` 的固定输入和来源绑定见[保留依据](release-asset-retention-20261112.md)。不移动产品标签，不因文档或验证轮次重复发布。

以下两段记录 `v0.1.4` 发布前的历史验证。2026-11-12 当时的 main 候选仍在验证，没有创建 `v0.1.4` Tag／Release、推送候选公开镜像或更新日常环境。第一轮 `607626a2…` 同题真实研究完成，累计 32 次请求的上界预留为 3.547734 USD；最终封装 Agent 与修复后 MinIO 的组合 `8e83be7f…` 返回 `insufficient`，累计 40 次、4.534515 USD。剩余额度不足完整复验，之后仅离线补齐较长资料归因和显式引用位置的解析，未再调用真实模型。详见[候选材料](evidence/release-v014-20261112/README.md)；目录名不代表正式 Release，安全修复通过也不代表最终流程通过。

2026-11-13 在累计 10 USD 新上限内继续真实复验：原常规问法通过，复杂本地案例仅部分回答，联网案例因搜索外层等待超时失败。累计完整预留 9.518317 USD，未知请求保留，后续付费调用已停止；[本轮原始结果和截图](evidence/followup-20261113/README.md)不冒充最终安全修补组合已验收。当时正式版本仍为 `v0.1.3`；该候选的正式结果见 [`v0.1.4` 版本页](https://github.com/W205614/DeepResearch/releases/tag/v0.1.4)。
