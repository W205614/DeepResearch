# DeepResearch 评测与真实流程验收

## 2026-12-14 v1.0.0 正式镜像

[正式镜像](https://github.com/WangJinyangX/DeepResearch/releases/tag/v1.0.0)隔离验收通过企业冒烟和 7 项 Chromium 用例，覆盖 OIDC、导出、文档权限、向量检索和 GPT 重排。双账号审核与撤回使用预置报告，见[截图说明](images/README.md)。

另一次真实联网任务验证取消、恢复、事件重放、报告读回和页面刷新。PostgreSQL 案例取回同一官方域名的 4 篇原文，支持 8 条候选结论中的 7 条，移除 1 条。涉及 `pg_dump` 特殊场景的表所有者问题仍有分歧，保留 `partial`。该案例没有验证跨域独立来源，也不计作完整回答。

## 2026-12-13 发布前重排评测

[候选提交](https://github.com/WangJinyangX/DeepResearch/commit/c0d6da3045a9a711afc1678893274b5f45519cbb)使用 `gpt-6-luna` 重排和 3072 维嵌入。下表每行独立计量，不合并不同轮次的最优结果。

| 轮次 | 观察与限制 |
| --- | --- |
| 并行构建期间 | 27 项检索的 P95 增量为 2590.91 ms，超过 2000 ms 门槛。10 项问答全部通过，P95 增量为 1754.28 ms |
| 停止并行构建与浏览器测试后 | 检索 P95 增量 1619.98 ms，Recall@5 和 nDCG@5 均为 1。问答最后一题重排回退且对话中断，门禁失败 |
| 重新配对的完整问答 | 基线通过 9/10，重排组通过 10/10，引用覆盖率 100%，未发生重排回退。两组 P95 分别为 27800.45 ms 和 12714.34 ms。样本有限且延迟波动，无法据此保证加速 |

## 2026-12-10 模型对照

本轮以 `gpt-6.1-sol` 为当前基线，比较 `gpt-6.2-sol`，两组保存的报告都交给 `gpt-6.1-terra` 做图外评分。原质量门禁沿用现有模型和判定规则。固定来源的换模实验、真实联网验收和人工核查各有独立回执。

## 2026-12-10 评测结果

| 同题首轮对照 | 通过题数 | 事实覆盖率 | 中位时延 | 生成 HTTP | 已知输入 / 输出 Token | 金额未知请求 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `gpt-6.1-sol` | 9/10 | 90.0% | 90.56 秒 | 111 | 144,580 / 23,926 | 10 |
| `gpt-6.2-sol` | 9/10 | 90.0% | 100.68 秒 | 127 | 155,638 / 23,671 | 12 |

通过题数、事实覆盖率和时延采用首轮十题。用量包含三道疑难题的额外重复。两道受传输故障影响的同题补验两组均通过 2/2。联网验收中基线通过官网限定、独立双来源和定向补查，候选通过官网限定。保留 `gpt-6.1-sol`。每份合格报告的实际成本未知。

四套质量门禁均完成。研究首轮为 26/30，按原标准补验未通过题后累计 30/30。稳定性首轮为 7/9，完整重跑为 9/9。本轮由参与实施的 Codex 完成 4 对匿名复核，独立人工盲评为 0 对。含门禁、对照和复验的账本共记 951 次供应商 HTTP，已知用量估算 3.8775 美元，金额未知请求预留 10.5217 美元。

## 日常真实模型验收

在本机日常容器用合成 PDF、Markdown、图片和公开网站验证全链路。首次实测复现了人民币写法、PDF 页码与字符范围的误拒，以及深度研究漏执行独立来源查询。修复后，同一 PDF 的首次问答和同会话追问均达到 `complete`。未提供网址的跨站用例从 PostgreSQL 17 官网和独立教程取到原文，同一结论引用两站并验证默认升序。官网限定的初稿保留待查项，定向补查补出 `length()` 并保留原报告。

三账号登录、Viewer 写入拦截、资料索引、图片理解、证据不足、报告自审拦截、异账号批准、Markdown 与 ZIP 导出、撤回均通过验收。最终修订后重跑本地问答、追问和报告流程，跨站和补查来自同轮前段验收。测试资料、工作区与身份随后清理。

修复验收新增 91 次预算记账尝试，87 次返回 HTTP 200，2 次记录未连接，2 次记录结果未知。模型和搜索的已知用量为 158,628 输入 Token、9,854 输出 Token。按保守验收计价累计 0.673601 美元等值。连同修复前实测，两次共 176 次、1.702491 美元等值，低于单独授权的 180 次和 20 美元。该账本独立于上面的换模实验。

## 运行评测

从仓库根目录执行。使用项目已有官方 OpenAI 凭据，评测工作目录位于 `.cache`。首次冻结题集前完成代码修订。`provider.sqlite` 是本轮共用的累计账本，上限为 40 美元预留和 1,000 次付费 HTTP。失败请求也在账本内。请使用同一个目录续跑，保留所有原始文件。定价采用 [OpenAI Standard 费率](https://developers.openai.com/api/docs/pricing)，每题金额为估算。

```powershell
uv sync --all-groups --frozen
$outDir = '.cache/eval/closeout-20261210'
uv run python scripts/evaluate_closeout.py --output $outDir freeze
uv run python scripts/evaluate_closeout.py --output $outDir probe

foreach ($suite in 'answers','research','stability','extensions') {
    uv run python scripts/evaluate_closeout.py --output $outDir gate --suite $suite
    if ($LASTEXITCODE) { throw "Quality gate failed: $suite" }
}

foreach ($arm in 'baseline','candidate') {
    uv run python scripts/evaluate_closeout.py --output $outDir generate --arm $arm
    if ($LASTEXITCODE) { throw "Generation stage failed: $arm" }
    uv run python scripts/evaluate_closeout.py --output $outDir grade --arm $arm
    if ($LASTEXITCODE) { throw "Grading stage failed: $arm" }
}

uv run python scripts/evaluate_closeout.py --output $outDir report
uv run python scripts/closeout_summary.py $outDir
uv run python scripts/evaluate_closeout.py --output $outDir blind
```

根据 `closeout.json` 的 `preliminary_arm` 运行 `live --arm baseline` 或 `live --arm candidate`。如果候选未通过，执行 `live --arm baseline` 确认回退基线。补查在隔离数据库从 Java 到 Worker 的持久化命令边界进入，实际执行原文读取、模型调用、核验与报告合并。用户与权限入口仍由仓库原有组件回归覆盖。

官网限定用例在隔离评测中显式信任 PostgreSQL 官方域名。双来源用例仍要求同一条结论同时引用官方和独立来源。首次联网收据保留在 `live/`。修正评测入口后使用 `live-recheck`，复验收据保存在 `live-recheck/`，两次尝试共用账本。

`generation/` 保存报告和证据，`scores/` 保存图外评分，`comparison.jsonl` 每行对应一个题目和重复序号。报告以首轮的 10 道题作为通过数和覆盖率主比较样本，3 道疑难题的额外重复计入稳定性、生成费用及合格报告费用。`grade` 读取相应生成原件。精确文本去重事实数按最终可见结论计算，汇总时保留自动评分的边界与测试夹具来源。

## 独立人工核查

只将 `blind-review/` 交给评审人。`review-key/` 和 `review-input/` 由执行人保存。请打开 `review.csv`，对照 `answers/`、`sources/` 和题目标准填写 8 行。来源文件包含冻结的文档摘要和官方链接。结论有无引用及是否被原文支持纳入事实错误，相同事实重复出现只算一个可用结论。

| 字段 | 填写口径 |
| --- | --- |
| `reviewer_id` | 同一评审人统一使用一个匿名标识 |
| `usable_claims` | 可在来源定位且与问题相关的去重结论数 |
| `factual_errors`、`serious_factual_errors` | 错误总数及其中会改变研究结论的错误数，包含错误引用 |
| `missing_requirements`、`edit_count` | 未回答的要求数和需要实质修改的处数 |
| `insight`、`readability` | 每项 0 至 2 分，0 表示无法采用，1 表示基本可用，2 表示明确、可交付 |
| `accepted`、`rejection_reason` | 接受填 `1`，不接受填 `0` 并写明理由，严重错误也可在此定位 |

收到完整评分后再揭盲并生成结项结果。

```powershell
uv run python scripts/evaluate_closeout.py --output $outDir unblind
uv run python scripts/evaluate_closeout.py --output $outDir report
uv run python scripts/closeout_summary.py $outDir
```

用户委托 Codex 填写匿名评分表时，使用以下命令生成单独的 Codex 复核回执。结项报告记录本轮采用的评审方式及实际完成的人工评审数。

```powershell
uv run python scripts/pilot_evidence.py summarize --review-dir "$outDir/blind-review" --private-dir "$outDir/review-key" --output "$outDir/codex-review.json" --reviewer-kind codex
uv run python scripts/closeout_summary.py $outDir --accept-codex-review
```

结项文件为 `CLOSEOUT.md`。判断结项前核对门禁、选定模型的联网三项、四对盲评及用量账本。若需修复，先保留失败原件与账本，再在同一累计预算下复核直接受影响的对照。隐私、账单、原始报告和模型配置只保存在本机评测目录。
