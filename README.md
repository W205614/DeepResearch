# DeepResearch 研究工作台

DeepResearch 帮助个人和小团队把公开网页或获准使用的内部资料整理成带引用的中文报告。你可以逐条回看原文，针对未回答的问题补查，再把草稿交给另一位工作空间管理员审核发布。

[快速上手](#v100-快速上手) · [两个研究示例](#两个研究示例) · [架构与目录](#架构与目录) · [v1.0.0 发布页](https://github.com/WangJinyangX/DeepResearch/releases/tag/v1.0.0)

## 从问题到报告

![v1.0.0 研究工作台，已切换到公开问题，可选择研究模式或填入示例](docs/images/v100-workspace.png)

任务执行结束后，先看「答题覆盖」。下方示例中，报告引用了第 2 页的资料，但还无法判断长期效果。审核人批准了已有证据支持的内容，正式版仍然保留这个缺口。

| 草稿中的引用与未答项 | 审核后的发布范围与冻结原文 |
| --- | --- |
| [![研究草稿标出未回答的长期效果和原文入口](docs/images/v100-research-report.png)](docs/images/v100-research-report.png) | [![正式版保留限定范围、批准说明与原文](docs/images/v100-report-review.png)](docs/images/v100-report-review.png) |

以上为 v1.0.0 隔离环境截图，审核流程使用预置报告和测试账号。[手机资料库](docs/images/v100-documents-mobile.png) · [截图来源](docs/images/README.md) · [真实联网研究结果](#版本镜像与安全状态)

## 研究流程

```mermaid
flowchart TD
  Q[输入问题并确认范围] --> P{资料范围}
  P -->|公开| W[检索网页并读取原文]
  P -->|内部| D[按当前权限检索资料片段]
  W --> V[核对事实、引用和冲突]
  D --> V
  V --> R[生成草稿并标出未答项]
  R -->|仅补查此项| S[补充来源并重新核验]
  S -->|保留原报告| R
  R -->|作者送审| A[另一位管理员审核]
  A -->|批准| F[冻结正文、证据与发布范围]
  A -->|驳回| R
```

- **研究 Agent** 使用 LangGraph 编排规划、检索、分析和写作。可以让系统自动判断研究方式，也可选快速问答或深度研究。需要澄清时，先调整时间、地区、对象和交付要求。
- **内部检索（RAG）** 结合 BM25 关键词和 Milvus 向量检索，融合后可用 GPT 重排。重排超时或响应无效时沿用融合排序，记录降级。检索和回看引用都受当前资料授权约束。[检索与重排](docs/retrieval-document-hardening.md)
- **证据核验** 区分有依据的结论、来源冲突和未回答项。选择「仅补查此项」可调整联网查询、指定网页，或在新资料索引完成后重查。通过核验且能填补所选缺口的结论才会合入草稿。
- **协作与交付** 支持会话追问、Markdown 导出、决策摘要、修订和撤回。正式报告保留审核说明和证据快照。模型结论仍需人工判断。[资料与报告生命周期](docs/evidence-lifecycle.md)

## 架构与目录

```mermaid
flowchart LR
  Browser[浏览器工作台] --> Web[Vue 3 / Nginx]
  Browser --> IdP[Keycloak / OIDC]
  Web --> Java[Spring Boot 业务入口]
  Java --> PG[(PostgreSQL)]
  Java --> Redis[(Redis)]
  Java --> Python[FastAPI / Worker / LangGraph]
  Python --> PG
  Python --> Redis
  Python --> Vector[Milvus / etcd]
  Python --> Objects[MinIO / Silo]
  Python --> Scan[ClamAV]
  Python --> External[模型 / 搜索 / 嵌入 / 可选重排]
```

Java 通过 Outbox 投递研究任务，Python Worker 执行研究图并保存检查点。任务有并发和用量限制，浏览器重新连接后可按事件进度继续查看。监控、日志与追踪按需启用。

| 路径 | 职责 |
| --- | --- |
| `business-backend/` | Java 业务控制面、权限、任务和审核 |
| `backend/` | Python 编排、检索、资料处理及 Worker |
| `frontend/` | Vue 工作台与前端测试 |
| `migrations/` | 数据库迁移与版本顺序 |
| `deployment/` | 编排、构建、第三方来源与安全证据 |
| `scripts/`、`tests/`、`eval/` | 维护工具、回归和评测 |

完整调用路径与本机文件边界见[源码导航](docs/project-structure.md)。云接入、多副本 Compose 和 Kubernetes 是部署入口；目标环境的 IAM、TLS、MFA／SMTP、告警和恢复仍需[部署后验收](docs/production-readiness.md#部署与发布验收)。

<a id="本地快速部署"></a>

## 选择启动方式

| 目的 | 来源与入口 | 需要的工具 |
| --- | --- | --- |
| 获取预构建应用镜像 | [v1.0.0 快速上手](#v100-快速上手)，应用镜像的身份见[发布页](https://github.com/WangJinyangX/DeepResearch/releases/tag/v1.0.0) | Git、Python 3.11.5 至 3.13、uv、Docker Linux/amd64、Compose v2 |
| 从固定源码构建 | 检出 `v1.0.0` 并使用[快速上手](#v100-快速上手)中的源码启动命令 | 同上，Java 和 Node 由 Docker 构建 |
| 修改当前开发源码 | `main` + Python 容器热更新，或独立组件开发检查；[开发指南](CONTRIBUTING.md#开发环境) | 完整开发检查另需 Python／uv、JDK 21／Maven、Node.js 22／npm |

使用 `v1.0.0` 的三个公开应用镜像时，首次安装仍需联网构建 MinIO 与 Milvus。完整观测栈另需准备 Grafana。依赖的固定输入和构建方式见[依赖获取说明](docs/source-release.md#运行依赖如何获取)。当前交付平台为 Linux/amd64，Windows 使用 Docker Desktop 的 Linux 容器。网络下载、外部账号和模型调用额度由使用者准备。

## v1.0.0 快速上手

**前置条件。** 以下命令面向 Windows PowerShell 和 Docker Desktop 的 Linux/amd64 引擎。准备 Git、Python 3.11.5 至 3.13、uv 和 Compose v2。首次安装需要联网下载并构建 Milvus、MinIO 等依赖。Docker 引擎需能访问镜像仓库、固定上游源码、Go 模块代理和 ClamAV 特征库。正式发布的镜像平台为 Linux/amd64。原生 arm64 和其他宿主系统的完整安装未验。已有部署请沿用原项目名和覆盖文件，先核对[升级与恢复条件](docs/deployment-security-operations.md#现有数据升级)。

三个应用镜像的摘要和安装验证范围见 [v1.0.0 发布页](https://github.com/WangJinyangX/DeepResearch/releases/tag/v1.0.0)。首次构建 Milvus 时，安装脚本还会构建 GCC 14.4.0 运行库和 Milvus 的 C++ 依赖。安装期间可通过 Docker 构建输出查看进度。

1. **配置。** 检出发布标签并初始化本机配置。

   ```powershell
   git clone --config core.autocrlf=false --branch v1.0.0 https://github.com/WangJinyangX/DeepResearch.git
   cd DeepResearch
   # v1.0.0 发布后账号已迁移。仅在新检出的标签中替换 GHCR 路径，保留版本与摘要。
   foreach ($path in 'deployment/compose/compose.packages.yaml','deployment/docker/Dockerfile.minio-alpine-20261121','business-backend/Dockerfile') {
       $file = (Resolve-Path $path).Path
       [IO.File]::WriteAllText($file, [IO.File]::ReadAllText($file).Replace('ghcr.io/w205614/', 'ghcr.io/wangjinyangx/'))
   }
   python scripts/local.py init
   ```

2. **配置模型与资料权限。** 在新建的私密 `.env` 中填写下表。模型、嵌入和搜索可能产生费用。已有配置不会被初始化命令覆盖。

   | 配置 | 新安装时如何填写 |
   | --- | --- |
   | `LLM_API_KEY`、`EMBEDDING_API_KEY` | 分别填入模型和嵌入凭据。默认均使用官方 OpenAI 端点，嵌入为 `text-embedding-3-large`，3072 维 |
   | `RERANKER_PROVIDER=openai` | 默认 `gpt-6-luna` 复用 `LLM_API_KEY`，留空 `RERANKER_API_KEY`。仅启用独立 `http` 重排时填写对应服务的专用密钥。关闭重排设 `RERANKER_ENABLED=false` |
   | `WEB_SEARCH_PROVIDER=openai` | 默认使用 OpenAI 联网搜索。改用 `bocha` 时另填 `BOCHA_API_KEY` |
   | `ALLOW_INTERNAL_MODEL_PROCESSING=false` | 默认禁止内部资料索引和内部研究。只试公开研究可保持默认。需要使用内部资料时，先确认供应商可处理问题、资料片段、会话和图片，再于启动前显式设为 `true` |

   数据库、存储和管理端凭据自动生成。需要平台治理时将身份服务的账号 `sub` 填入 `PLATFORM_OPERATOR_SUBJECTS`，多个值用逗号分隔。已有索引需保留原嵌入配置，变更前先做[影子索引迁移](docs/production-readiness.md#历史索引迁移与回退)。

3. **启动。** 在同一 PowerShell 会话逐条执行以下命令，每条成功后再执行下一条。首次启动时 ClamAV 还会下载病毒特征库。

   ```powershell
   $env:DEEPRESEARCH_PACKAGE_VERSION = 'v1.0.0'
   $composeFiles = @('-f', 'compose.yaml', '-f', 'deployment/compose/compose.core.yaml', '-f', 'deployment/compose/compose.packages.yaml')
   python scripts/local.py check --compose-file deployment/compose/compose.packages.yaml
   uv run --frozen --no-dev python scripts/build_minio_alpine_20261121.py
   python scripts/build_milvus_legacy.py
   docker compose --parallel 1 @composeFiles build postgres keycloak-postgres etcd milvus keycloak redis storage-init clamav alert-token-init
   docker compose @composeFiles pull agent backend web
   docker compose @composeFiles up -d --no-build --wait --wait-timeout 600
   ```

   从源码重建应用时，完成前两步后运行 `uv run --frozen --no-dev python scripts/local.py start`。启动器会准备依赖并构建核心栈。

4. **访问。** 工作台在 `http://localhost:8080`，默认 Keycloak 管理台在 `http://localhost:8180/admin`。

5. **首次使用。** 注册或登录业务账号。首次访问且尚未加入任何空间时，系统自动创建工作空间并授予管理员角色。接下来可[发起第一条研究](#启动后的第一条研究)。

6. **查看状态与暂停。** 镜像路线用 `docker compose @composeFiles ps` 查看状态，用 `docker compose @composeFiles stop --timeout 60` 暂停。源码路线用 `python scripts/local.py stop`。两种方式都保留配置和数据卷。完整观测栈启动和停止都加 `--observability`，Grafana 默认在 `http://localhost:3000`。

### 启动后的第一条研究

1. 在工作台确认当前空间。默认资料范围为内部资料。新安装建议先切换到「公开问题（联网检索）」，该模式不读取本地资料、私有历史和个人记忆。
2. 填入下面的公开问题，选择「快速问答」，点击「开始研究」。点击示例只会填入文本。若出现澄清建议，确认后继续。
3. 打开正文引用，核对原文和适用条件。在「答题覆盖」查看未答项，按需补查、追问或导出 Markdown。任务完成、回答完整和审核通过分别显示。

## 两个研究示例

**公开问题 · 核实数据库备份范围**

> 请根据 PostgreSQL 官方文档说明，pg_dump 能否备份整个集群的角色和表空间？请给出原文依据，并说明还需使用什么工具。

**内部资料 · 对照两轮评审**

完成内部资料处理授权后，在「本地资料库」上传[纸桥案例的四份合成 Markdown](docs/examples/paperbridge/README.md)，等待扫描和索引状态变为「可检索」，再选「内部资料（不搜索公开网页）」。该模式关闭公开搜索，配置的模型、嵌入和重排服务仍可能处理数据。

> 纸桥第一版应该只用关键词检索，还是加入向量检索？对照两次评审，说明平均延迟和 P95 能否直接比较，以及上线前还缺哪些证据。

支持 TXT、Markdown、DOCX、PDF 和图片，单文件上限 10 MB，每轮最多 4 张图片。详见[多模态说明](docs/multimodal.md)。

## 版本、镜像与安全状态

[**v1.0.0**](https://github.com/WangJinyangX/DeepResearch/releases/tag/v1.0.0) 发布源码为 [`754cf7e`](https://github.com/WangJinyangX/DeepResearch/commit/754cf7e3a6a789961cf8d91d409fce2b94f9bd61)。[应用镜像与部署](docs/container-packages.md#v100-启动入口) · [CI](https://github.com/WangJinyangX/DeepResearch/actions/runs/49104565937) · [Security](https://github.com/WangJinyangX/DeepResearch/actions/runs/49104565940) · [镜像发布](https://github.com/WangJinyangX/DeepResearch/actions/runs/49200293184)

| 验证范围 | 实际结果与限制 |
| --- | --- |
| 正式镜像隔离验收 | 企业冒烟和 7 项 Chromium 用例通过，覆盖登录、导出、资料权限、向量检索、GPT 重排和预置报告审核等流程 |
| 正式镜像真实联网研究 | PostgreSQL 用例读取同一官方域名下的 4 篇原文，8 条候选结论中保留 7 条。表所有者在特定场景下的证据仍有分歧，报告标为 `partial` |
| 发布前候选评测 | 隔离复测 27 项检索，Recall@5 和 nDCG@5 均为 1。重新配对的 10 项问答中基线通过 9 项，重排组通过 10 项。早期轮次出现延迟超标和重排回退，详见[评测范围](docs/evaluation-closeout.md) |

历次发布的扫描记录、失败和费用范围见[交付历史](docs/delivery-history.md)。部署到目标环境前还需核验身份、网络、告警和恢复能力，见[生产验收](docs/production-readiness.md)。

## 开发、测试与排错

Python 使用 `uv.lock`，Java 使用 `business-backend/pom.xml`，前端使用 `frontend/package-lock.json`。按[贡献指南](CONTRIBUTING.md)运行相关检查，回归示例：

```powershell
uv run pytest -q tests/test_consistency.py
mvn -B test -f business-backend/pom.xml
npm test --prefix frontend -- --run
```

集成测试使用隔离依赖，真实供应商评测按独立预算和账本执行。常规 CI 包括 Python、Java、前端、真实组件恢复演练与编排浏览器测试。各版实际结果见对应版本页和工作流，失败、取消和跳过状态按原记录保留。

| 现象 | 先检查 |
| --- | --- |
| 配置缺失或 Docker 不可用 | 所选源码版本、Linux/amd64 Engine、`python scripts/local.py check` 的明确错误；`check` 不验证 API 密钥有效性 |
| 下载断流或摘要不符 | 保留失败文件和日志，检查官方获取路径；不修改预期摘要接受错误页面 |
| 网页未就绪 | 用所选路线的同一套 Compose 参数执行 `ps`／`logs`，查看身份、数据库、迁移和 Worker；不要切换项目误查日常实例 |
| 无法调用模型或检索 | 检查对应官方端点、凭据、额度和嵌入配置；不要把官方密钥发给旧代理 |
| 首次构建或特征库下载失败 | `unexpected EOF` 时检查 Docker 引擎到源站的网络，从失败步骤继续。ClamAV 需主库和日更库，上传前用 `docker compose @composeFiles exec clamav clamdscan --version` 核对病毒库版本与日期 |
| Docker 地址池耗尽 | 用 `docker network ls` 和 `docker network inspect` 核对网段，为本项目配置未使用的网段 |
| 内部资料无法索引或研究 | 核对处理授权、扫描状态和文档权限。修改 `.env` 后用原编排参数更新相关服务，单纯重启旧容器不会应用新配置 |

[登录与注册](docs/local-keycloak-login.md) · [运维与备份](docs/operations.md) · [升级与恢复](docs/deployment-security-operations.md#现有数据升级) · [观测手册](docs/production-observability.md) · [源码导航](docs/project-structure.md) · [Java 与 Python 职责](docs/java-python-ownership.md)

## 许可证与参与

独立原创代码和文档采用 [MIT License](LICENSE)，Copyright (c) 2026 W205614。第三方代码、字体、模型、依赖和容器组件保留各自许可，见[第三方说明](THIRD_PARTY_NOTICES.md)。Grafana、Loki、Tempo 和 MinIO／Silo 涉及 AGPL，项目 MIT 不覆盖它们。问题与改进通过 [Issues](https://github.com/WangJinyangX/DeepResearch/issues)／[PR](https://github.com/WangJinyangX/DeepResearch/pulls)讨论；漏洞按[安全政策](SECURITY.md)私下报告。
