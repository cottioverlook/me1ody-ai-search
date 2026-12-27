import { expect, test } from '@playwright/test'
import { SseParser } from '../src/services/sse'

test('SSE parser handles split event/data lines and UTF-8 decoded character chunks', () => {
  const wire = 'event: token\r\ndata: {"text":"检索"}\r\n\r\nevent: done\ndata: {"conversation_id":"abc"}\n\n'
  const parser = new SseParser()
  const frames = [...wire].flatMap(character => parser.feed(character))
  expect(frames).toEqual([
    { event: 'token', data: '{"text":"检索"}' },
    { event: 'done', data: '{"conversation_id":"abc"}' },
  ])
})

test('SSE parser joins multiline data and ignores heartbeat', () => {
  const parser = new SseParser()
  expect(parser.feed(': ping\n\nevent: custom\ndata: first\ndata: second\n\n'))
    .toEqual([{ event: 'custom', data: 'first\nsecond' }])
})

test('offline search shows evidence, real citation links, diagnostics and retained history', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('textbox', { name: '搜索问题' }).fill('RAG 检索增强生成是什么')
  await page.getByRole('button', { name: '搜索', exact: true }).click()
  await expect(page.getByText('Demo 模式：', { exact: true })).toBeVisible()
  await expect(page.getByText('检索诊断 · RRF 混合排序', { exact: true })).toBeVisible()
  await expect(page.getByText('编号有效 · 尚需核实事实', { exact: true })).toBeVisible()
  await expect(page.getByText('检索证据', { exact: true }).last()).toBeVisible()
  const citation = page.locator('a.citation-link').first()
  await expect(citation).toBeVisible()
  await expect(citation).toHaveAttribute('href', /^https:\/\//)
  await expect(page).toHaveURL(/\/search\/[a-f0-9-]+/)
  const url = page.url()
  await page.reload()
  await expect(page.getByText('检索诊断 · RRF 混合排序', { exact: true })).toBeVisible()
  await expect(page.getByText('编号有效 · 尚需核实事实', { exact: true })).toBeVisible()
  await expect(page).toHaveURL(url)
  await page.screenshot({ path: 'test-results/offline-search.png', fullPage: true })
})

test('strategy changes work and unrelated demo questions abstain without claiming results', async ({ page }) => {
  await page.goto('/search?q=RAG')
  await expect(page).toHaveURL(/\/search\/[a-f0-9-]+/)
  await page.getByLabel('检索策略').selectOption('lexical')
  await page.getByRole('textbox', { name: '搜索问题' }).fill('Me1ody Demo 如何工作')
  await page.getByRole('button', { name: '搜索', exact: true }).click()
  await expect(page.getByText('检索诊断 · BM25', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '停止' })).toHaveCount(0)
  await page.getByRole('textbox', { name: '搜索问题' }).fill('鲸鱼迁徙路线是什么？')
  await page.getByRole('button', { name: '搜索', exact: true }).click()
  await expect(page.getByText(/我不会在缺少来源的情况下给出确定结论/)).toBeVisible()
  await expect(page.getByRole('button', { name: '停止' })).toHaveCount(0)
})

test('home strategy selection reaches API and anonymous history rejects a fresh client', async ({ page, browser }) => {
  await page.goto('/')
  await page.getByLabel('检索策略').selectOption('lexical')
  await page.getByRole('textbox', { name: '搜索问题' }).fill('RAG 检索增强生成是什么')
  await page.getByRole('button', { name: '搜索', exact: true }).click()
  await expect(page.getByText('检索诊断 · BM25', { exact: true })).toBeVisible()
  await expect(page).toHaveURL(/\/search\/[a-f0-9-]+/)
  const id = page.url().split('/').pop()!
  const base = 'http://127.0.0.1:' + (process.env.ME1ODY_TEST_BACKEND_PORT || '18127')
  const isolated = await browser.newContext()
  try {
    const response = await isolated.request.get(base + '/api/history/' + id)
    expect(response.status()).toBe(404)
  } finally {
    await isolated.close()
  }
})
