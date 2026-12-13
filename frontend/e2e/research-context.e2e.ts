import { expect, test, type Page } from '@playwright/test'
import { fixtureIssuer, fixtureAuthConfig, simulateIdentity } from './fixtures/identity'

async function workspace(page: Page) {
  await simulateIdentity(page)
  const token = Buffer.from(JSON.stringify({ sub:'researcher', iss:fixtureIssuer, exp:Math.floor(Date.now()/1000)+3600 })).toString('base64url')
  await page.addInitScript(value => sessionStorage.setItem('dr-token', value), 'e30.' + token + '.fixture')
  const data:Record<string,unknown> = {
    '/api/auth/config':fixtureAuthConfig(),
    '/api/workspaces':[{id:'first',name:'产品组',role:'researcher'},{id:'second',name:'架构组',role:'researcher'}],
    '/api/status':{mode:'enterprise',missing:[]},
    '/api/capabilities':{reasons:[],submit_research:true},
    '/api/usage':{scopes:[],processing:{internal_model_allowed:true,reranker_enabled:true}},
  }
  await page.route('**/api/**', route => route.fulfill({json:data[new URL(route.request().url()).pathname] ?? []}))
  await page.goto('/')
  await expect(page.getByLabel('研究主题')).toBeVisible()
}

for (const stage of ['intakes','runs']) {
  test('switching workspace discards delayed ' + stage, async ({ page }) => {
    await workspace(page)
    const posts:string[]=[]
    let resume!:()=>void
    const paused = new Promise<void>(resolve=>{resume=resolve})
    await page.route(/\/api\/research\/(intakes|runs)$/, async route => {
      const request = route.request()
      if(request.method()!=='POST')return route.fallback()
      const kind = request.url().split('/').pop()!
      posts.push(kind+'/'+request.headers()['x-workspace-id'])
      if(kind===stage)await paused
      return route.fulfill({json:kind==='intakes'?{required:false}:
        {id:'old',topic:'旧问题',thread_id:'old',status:'queued',validation:{},sources:[]}})
    })
    await page.getByLabel('资料范围').selectOption('public')
    await page.getByLabel('研究主题').fill('旧问题')
    await page.getByRole('button',{name:'开始研究',exact:true}).click()
    await expect.poll(()=>posts.at(-1)).toBe(stage+'/first')
    await page.getByLabel('切换工作空间').selectOption('second')
    await expect(page.getByLabel('资料范围')).toHaveValue('internal')
    await page.getByLabel('研究主题').fill('新空间的草稿')
    resume()
    await expect(page.getByRole('button',{name:'开始研究',exact:true})).toBeEnabled()
    expect(posts).toEqual(stage==='intakes'?['intakes/first']:['intakes/first','runs/first'])
    await expect(page.getByLabel('研究主题')).toHaveValue('新空间的草稿')
    await expect(page.locator('.workspace-name')).toHaveText('架构组')
  })
}

test('workspace is tab-local and IME confirmation does not submit', async ({page,context})=>{
  await workspace(page)
  const other = await context.newPage()
  await workspace(other)
  await other.getByLabel('切换工作空间').selectOption('second')
  const requests:string[]=[]
  await page.route('**/api/research/intakes', route=>{
    if(route.request().method()!=='POST')return route.fallback()
    requests.push(route.request().headers()['x-workspace-id'])
    return route.fulfill({json:{required:false}})
  })
  await page.route('**/api/research/runs',route=>{
    requests.push(route.request().headers()['x-workspace-id'])
    return route.fulfill({status:409,json:{message:'测试请求已记录'}})
  })
  await page.bringToFront()
  const input=page.getByLabel('研究主题')
  await input.fill('核对两份方案')
  await input.dispatchEvent('keydown',{key:'Enter',code:'Enter',isComposing:true,keyCode:229})
  await input.press('Shift+Enter')
  await expect(page.getByRole('button',{name:'开始研究',exact:true})).toBeEnabled()
  expect(requests).toEqual([])
  await input.press('Enter')
  await expect(page.getByText('测试请求已记录')).toBeVisible()
  expect(requests).toEqual(['first','first'])
})

test('research examples respect the selected scope at all three widths', async ({page})=>{
  await workspace(page)
  for(const width of [1440,768,390]){
    await page.setViewportSize({width,height:width===390?844:1000})
    await page.getByLabel('资料范围').selectOption('internal')
    await expect(page.getByRole('heading',{name:'开始一项深度研究'})).toBeVisible()
    await expect(page.getByRole('link',{name:'纸桥研究案例'})).toBeVisible()
    await expect(page.getByRole('button',{name:'开始研究',exact:true})).toBeInViewport()
    await expect(page.getByRole('button',{name:/对比两份方案/})).toBeInViewport()
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy()
    if(process.env.E2E_SCREENSHOT_DIR)await page.screenshot({path:`${process.env.E2E_SCREENSHOT_DIR}/home-${width}.png`,fullPage:true})
    await page.getByRole('button',{name:/对比两份方案/}).click()
    await expect(page.getByLabel('研究主题')).toHaveValue(/资料库中的两份方案/)
    await expect(page.getByLabel('资料范围')).toHaveValue('internal')
    await page.getByLabel('资料范围').selectOption('public')
    await page.getByRole('button',{name:/技术选型/}).click()
    await expect(page.getByLabel('研究主题')).toHaveValue(/PostgreSQL/)
    await expect(page.getByLabel('资料范围')).toHaveValue('public')
    await page.getByLabel('研究主题').fill('')
    await page.evaluate(()=>scrollTo(0,0))
  }
})
