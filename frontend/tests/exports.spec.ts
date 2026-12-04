import { expect, test } from '@playwright/test'

test('teacher queues and downloads a private workbook in the lite interface', async ({ page }) => {
  await page.goto('/lite.html')
  await page.getByLabel('账号', { exact: true }).fill('ai-browser-teacher')
  await page.getByLabel('密码', { exact: true }).fill('classroom-initial-2026')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await page.getByRole('link', { name: '学情分析', exact: true }).click()
  await page.getByRole('link', { name: '生成 Excel 工作簿' }).click()
  await page.getByLabel('导出内容').selectOption('bank')
  await page.getByRole('button', { name: '生成工作簿' }).click()
  await page.getByRole('button', { name: '下载工作簿' }).click()
  await page.getByLabel('当前密码').fill('classroom-initial-2026')
  const saved = page.waitForEvent('download')
  await page.getByRole('button', { name: '确认下载' }).click()
  expect((await saved).suggestedFilename()).toBe('banira-bank.xlsx')
  await expect(page.locator('link[rel="stylesheet"]')).toHaveCount(0)
})
