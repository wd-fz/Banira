import { createHmac } from 'node:crypto'
import { expect, test } from '@playwright/test'

test.skip(process.env.BANIRA_OPS_BROWSER !== '1', 'Runs against the independent Operations fixture.')

function currentCode(source: string) {
  let value = 0
  let bits = 0
  const decoded: number[] = []
  for (const letter of source) {
    const digit = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'.indexOf(letter)
    value = (value << 5) | digit
    bits += 5
    if (bits >= 8) { bits -= 8; decoded.push((value >>> bits) & 255) }
  }
  const counter = Buffer.alloc(8)
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000)))
  const mac = createHmac('sha1', Buffer.from(decoded)).update(counter).digest()
  return String((mac.readUInt32BE(mac[mac.length - 1]! & 15) & 0x7fffffff) % 1_000_000).padStart(6, '0')
}

test('an independent Operations login survives reload and keeps truthful unavailable status', async ({ page }) => {
  // Password reset requires a second MFA challenge. Allow a full TOTP period without reusing a code.
  test.setTimeout(90_000)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByLabel('运维账号').fill('ops-browser')
  await page.getByLabel('运维密码').fill('browser-fixture-ops-only')
  await page.getByRole('button', { name: '继续' }).click()
  await page.getByRole('button', { name: '设置身份验证器' }).click()
  const secret = await page.getByLabel('身份验证器密钥').inputValue()
  const enrolled = currentCode(secret)
  await page.getByLabel('六位验证码').fill(enrolled)
  await page.getByRole('button', { name: '验证', exact: true }).click()
  await expect(page.getByRole('heading', { name: '运行概况', exact: true })).toBeVisible()
  await expect(page.getByText('等待宿主代理采样')).toBeVisible()
  await page.getByRole('link', { name: '安全审计' }).click()
  await expect(page.getByText('accepted', { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: '安全审计', exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: '安全审计' })).toHaveAttribute('aria-current', 'page')
  await page.getByRole('link', { name: '维护申请' }).click()
  await page.getByRole('button', { name: '提交申请' }).click()
  await expect(page.getByText('已提交', { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByText('已提交', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '取消申请', exact: true }).click()
  await expect(page.getByText('取消申请已提交，等待宿主确认。')).toBeVisible()
  await page.getByRole('link', { name: '教学管理' }).click()
  await page.getByRole('combobox', { name: '业务归属教师', exact: true }).selectOption({ label: '合成教师（teacher-browser）' })
  await page.getByRole('link', { name: '班级与学生' }).click()
  await page.getByRole('link', { name: '运维验收班', exact: true }).click()
  await page.getByLabel('代管理由').fill('学校授权重置学生密码')
  await page.getByRole('button', { name: '管理 代管学生' }).click()
  await page.getByRole('button', { name: '重置密码' }).click()
  const confirm = page.getByRole('button', { name: '确认操作' })
  await confirm.click()
  const reauth = page.getByRole('region', { name: '再次认证' })
  await expect(reauth.getByLabel('运维密码')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(reauth).toBeHidden()
  await expect(confirm).toBeEnabled()
  await confirm.click()
  await expect(reauth).toBeVisible()
  await reauth.getByLabel('运维密码').fill('browser-fixture-ops-only')
  await reauth.getByRole('button', { name: '继续' }).click()
  await expect.poll(() => currentCode(secret), { timeout: 35_000 }).not.toBe(enrolled)
  await reauth.getByLabel('六位验证码').fill(currentCode(secret))
  await reauth.getByRole('button', { name: '验证', exact: true }).click()
  const reset = page.getByRole('dialog', { name: '已恢复初始密码' })
  await expect(reset.locator('code')).toHaveText('123456')
  await reset.getByRole('button', { name: '完成' }).click()
  await page.getByRole('link', { name: '班级与学生' }).click()
  await page.getByLabel('代管理由').fill('学校授权导入合成测试名单')
  await page.locator('details.school-import summary').click()
  await page.getByLabel('全校学生名单').setInputFiles({
    name: 'school.csv', mimeType: 'text/csv', buffer: Buffer.from('年级,班级,姓名,学号\n测试年级,代管测试班,合成学生,00501'),
  })
  await page.getByRole('button', { name: '预览全校名单' }).click()
  await page.getByRole('button', { name: '确认导入全校学生' }).click()
  await expect(page.getByRole('link', { name: '代管测试班', exact: true })).toBeVisible()
  await page.getByRole('link', { name: '运维验收班', exact: true }).click()
  await expect(page.getByRole('heading', { name: '运维验收班', exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: '运维验收班', exact: true })).toBeVisible()
  await page.getByText('Excel 批量导入', { exact: true }).click()
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: '下载 Excel 模板', exact: true }).click()
  expect((await download).suggestedFilename()).toMatch(/\.xlsx$/)
  const pythonRunner = await page.request.get('/api/v1/python-runner')
  expect(await pythonRunner.json()).toEqual({ url: 'https://files.ops-fixture.test/python-runner.html' })
  await page.getByRole('link', { name: '系统管理' }).click()
  await expect(page.getByRole('heading', { name: '管理后台', exact: true })).toBeVisible()
  await page.getByRole('link', { name: '高级运维' }).click()
  await page.getByRole('button', { name: '退出登录' }).click()
  await expect(page.getByRole('heading', { name: '登录运维控制台', exact: true })).toBeVisible()
})
