import { expect, test, type Page } from '@playwright/test'
import { createHash, randomUUID } from 'node:crypto'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

const input = readFileSync(new URL('../../eval/research_closure_cases.json', import.meta.url))
const cases: {id:string; cohort:string; question:string; sources:string[]; expect:string}[] = JSON.parse(input.toString()).cases
const phase = process.env.E2E_CLOSURE_STATE

async function signIn(page:Page, username:string, password:string) {
  await page.goto('/')
  await page.getByRole('button', {name:'登录并开始研究'}).click()
  await page.locator('#username').fill(username)
  await page.locator('#password').fill(password)
  await page.locator('#kc-login').click()
  await expect(page.getByRole('button', {name:/退出/})).toBeVisible({timeout:30_000})
  return {Authorization:`Bearer ${await page.evaluate(() => sessionStorage.getItem('dr-token'))}`,
    'X-Workspace-ID':process.env.E2E_AUTHOR_SUBJECT!}
}

type Headers = Awaited<ReturnType<typeof signIn>>
async function request(page:Page, headers:Headers, method:string, path:string, data?:unknown, status=200) {
  const response = await page.request.fetch(path, { headers, method, data })
  expect(response.status(), `${method} ${path}`).toBe(status)
  return response.json()
}

async function terminalRun(page:Page, headers:Headers, id:string) {
  let value:any
  await expect.poll(async () => {
    value = await request(page, headers, 'GET', `/api/research/runs/${id}`)
    return value.status
  }, {timeout:120_000}).toMatch(/^(completed|insufficient|failed)$/)
  return value
}

test('isolated research closure evaluates fixed cases and records their full result', async ({browser}) => {
  test.skip(!phase, 'Explicit isolated research closure acceptance only')
  expect(process.env.E2E_COMPOSE_PROJECT).toBe('dr-lifecycle-acceptance')
  expect(new URL(process.env.E2E_BASE_URL!).port).toBe('28080')
  test.setTimeout(600_000)
  const authorContext = await browser.newContext()
  const reviewerContext = await browser.newContext()
  const page = await authorContext.newPage(), reviewer = await reviewerContext.newPage()
  const directory = resolve('../.cache/research-closure-20261204')
  mkdirSync(directory, {recursive:true})
  const evidence = {phase, fixture_sha256:createHash('sha256').update(input).digest('hex'), cases:[] as any[], workflow:{} as Record<string, unknown>}
  const save = () => writeFileSync(resolve(directory, `${phase}-cases-and-workflow.json`), JSON.stringify(evidence,null,2))
  try {
    const author = await signIn(page, process.env.E2E_USERNAME!, process.env.E2E_PASSWORD!)
    const review = await signIn(reviewer, process.env.E2E_REVIEWER_USERNAME!, process.env.E2E_REVIEWER_PASSWORD!)
    await request(page, author, 'PUT', `/api/workspaces/${process.env.E2E_AUTHOR_SUBJECT}/members`,
      {subject:process.env.E2E_REVIEWER_SUBJECT, role:'admin'})

    let conflict:any, ordinary:any
    for (const item of cases.filter(row => row.cohort === (phase==='holdout' ? 'holdout' : 'development'))) {
      const queued = await request(page, author, 'POST', '/api/research/runs', {
        topic:`[${item.id}] ${item.question}`, mode:'deep', data_policy:'public', client_request_id:randomUUID(),
      }, 202)
      const result = await terminalRun(page, author, queued.id)
      const observed = result.validation.source_comparisons?.[0]?.status || result.validation.quality
      evidence.cases.push({id:item.id, question:item.question, inputs:item.sources, expected:item.expect, observed,
        passed:observed===item.expect, run_id:result.id, thread_id:result.thread_id, status:result.status,
        error:result.error_info, usage:result.usage, report:result.report,
        sources:result.sources.map((source:any) => ({id:source.id, title:source.title, url:source.url,
          index_version:source.index_version, content_hash:source.content_hash, locator:source.locator})), validation:result.validation})
      save()
      if (item.id === 'closure-conflict') conflict = result
      if (item.id === 'closure-ordinary') ordinary = result
    }
    if (phase === 'baseline') {
      expect(ordinary.validation.quality).toBe('complete')
      const submitted = await request(page, author, 'POST', `/api/research/runs/${ordinary.id}/publication`, undefined, 201)
      const historical = await request(reviewer, review, 'POST', `/api/reports/${submitted.id}/approve`, {reason:'验收升级前的快照'})
      evidence.workflow = {historical_report:historical.id, historical_sha:historical.content_sha256,
        source_hashes:historical.sources.map((source:any) => source.content_hash)}
      save()
      return
    }
    expect(evidence.cases.filter(item => !item.passed)).toEqual([])
    if (phase !== 'candidate') return

    const requirement = conflict.validation.requirements[0]
    await page.evaluate(id => sessionStorage.setItem('dr-thread', id), conflict.thread_id)
    await page.reload()
    await page.getByText('查看冲突原文', {exact:true}).click()
    await page.getByRole('button', {name:/查看来源 W-/}).first().click()
    await expect(page.getByRole('dialog').getByRole('heading', {name:/北区巡检手册/})).toBeVisible()
    await page.keyboard.press('Escape')
    await page.getByText('逐条结论核验', {exact:true}).click()
    await expect(page.getByText('直接通过', {exact:true})).toHaveCount(2)

    const rejected = await request(page, author, 'POST', `/api/research/runs/${conflict.id}/publication`, undefined, 201)
    const rejection = await request(reviewer, review, 'POST', `/api/reports/${rejected.id}/reject`, {
      reason:'需要现行版本的明确书面依据', feedback:{category:'insufficient_evidence', requirement_id:requirement.id},
    })
    expect(rejection.review_feedback).toMatchObject({run_id:conflict.id, requirement_id:requirement.id, stage:'evidence'})
    expect(rejection.review_feedback.sources).toHaveLength(2)

    // The rejected snapshot is immutable. Repeat the same question, then supplement only its unresolved requirement.
    const replay = await request(page, author, 'POST', '/api/research/runs', {
      topic:conflict.topic, mode:'deep', data_policy:'public', client_request_id:randomUUID(),
    }, 202)
    const sameQuestion = await terminalRun(page, author, replay.id)
    const target = sameQuestion.validation.requirements[0]
    await page.evaluate(id => sessionStorage.setItem('dr-thread', id), sameQuestion.thread_id)
    await page.reload()
    const coverage = page.locator(`[data-requirement="${target.id}"]`)
    await coverage.getByRole('button', {name:'仅补查此项'}).click()
    await coverage.getByLabel('检索词').fill('closure-authority')
    const [supplementResponse] = await Promise.all([
      page.waitForResponse(response => response.url().endsWith(`/api/research/runs/${sameQuestion.id}/supplements`)),
      coverage.getByRole('button', {name:'开始补查'}).click(),
    ])
    expect(supplementResponse.status()).toBe(202)
    const supplement = await supplementResponse.json()
    const draft = await terminalRun(page, author, supplement.id)
    evidence.workflow = {supplement_run:draft.id, status:draft.status, error:draft.error_info, draft:draft.validation}
    save()
    expect(draft.validation.supplement).toMatchObject({target_id:target.id, merged:true})
    expect(draft.validation.source_comparisons[0]).toMatchObject({status:'superseded', requirement_id:target.id})
    const submitted = await request(page, author, 'POST', `/api/research/runs/${draft.id}/publication`, undefined, 201)
    await request(page, author, 'POST', `/api/reports/${submitted.id}/approve`, {reason:'自审应拒绝'}, 403)
    const approved = await request(reviewer, review, 'POST', `/api/reports/${submitted.id}/approve`, {reason:'核对替代文件及历史适用范围'})
    expect(approved.status).toBe('published')
    await page.reload()
    const readBack = await request(page, author, 'GET', `/api/reports/${approved.id}`)
    const archived = await request(page, author, 'GET', `/api/reports/${rejected.id}`)
    expect(readBack.content_sha256).toBe(approved.content_sha256)
    expect(archived.content_sha256).toBe(rejected.content_sha256)
    expect(archived.status).toBe('rejected')
    expect(readBack.sources.map((row:any) => row.content_hash)).toEqual(approved.sources.map((row:any) => row.content_hash))
    const budget = await request(page, author, 'POST', '/api/research/runs', {
      topic:'冷启动实测结果是什么？', mode:'deep', data_policy:'public', client_request_id:randomUUID(),
    }, 202)
    const stopped = await terminalRun(page, author, budget.id)
    expect(stopped.error_info.code).toBe('budget_exhausted')
    expect(stopped.validation.verification_pending).toBe(true)
    expect(stopped.report).toContain('预算已耗尽')
    expect(stopped.sources).toHaveLength(0)
    evidence.workflow = {conflict_run:conflict.id, feedback:archived.review_feedback, same_question:replay.id,
      supplement_run:draft.id, draft:draft.validation, published:approved.id, rejected:archived.id,
      published_sha:approved.content_sha256, rejected_sha:archived.content_sha256, self_review_http:403,
      budget:{run_id:budget.id, status:stopped.status, stage:stopped.error_info.stage, report:stopped.report, usage:stopped.usage}}
    save()
  } finally {
    await Promise.all([authorContext.close(), reviewerContext.close()])
  }
})
