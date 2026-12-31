import { expect, request, test, type Page } from '@playwright/test'

const program = [{
  id: 'program', type: 'programming_full', content: '输入一个整数并输出它的平方。', starterCode: '', language: 'python',
  maxScoreUnits: 100, samples: [{ input: '4', output: '16' }, { input: '3', output: '9' }, { input: '2', output: '4' }],
  grading: { tests: [{ input: '41', output: '1681', scoreUnits: 100 }], referenceCode: 'print(1681) # PRIVATE_EXAMPLE' },
}]

async function openAssignment(page: Page, baseURL: string | undefined, username: string, questions: object[] = program,
  teacherName = 'trial-teacher', openEnded = false, partner?: string, rules: object = {}) {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const teacher = await request.newContext({ baseURL })
  async function post(path: string, data: object) {
    const { csrfToken } = await (await teacher.get('/api/v1/auth/csrf')).json()
    const response = await teacher.post('/api/v1' + path, { data, headers: { 'X-CSRF-Token': csrfToken } })
    expect(response.ok(), await response.text()).toBe(true)
    return response.json()
  }
  await post('/auth/login', { username: teacherName, password: 'classroom-initial-2026' })
  const { id: classroom } = await post('/teacher/classes', { name: username })
  const { credentials } = await post(`/teacher/classes/${classroom}/students`, {
    username, displayName: '编程验收学生',
  })
  if (partner) await post('/teacher/classes/' + classroom + '/students', { username: partner, displayName: '编程验收学生' })
  const { csrfToken } = await (await teacher.get('/api/v1/auth/csrf')).json()
  const imported = await teacher.post('/api/v1/teacher/homeworks/import', {
    headers: { 'X-CSRF-Token': csrfToken },
    multipart: { file: { name: 'programming.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({
      schemaVersion: 2, renderer: 'native', title: '完整编程验收', questions,
    })) } },
  })
  expect(imported.status(), await imported.text()).toBe(201)
  const { versionId } = await imported.json()
  const { id } = await post('/teacher/assignments', {
    ...rules, versionId, classIds: [classroom], expectedAudienceCount: partner ? 2 : 1,
    deadlineLocal: openEnded ? undefined : new Date(Date.now() + 2 * 86_400_000).toISOString().slice(0, 16),
  })
  const teacherState = await teacher.storageState()
  await teacher.dispose()

  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await page.goto('/login')
  await page.getByLabel('账号', { exact: true }).fill(username)
  await page.getByLabel('密码', { exact: true }).fill(credentials[0].temporaryPassword)
  await button('登录').click()
  expect(credentials[0].temporaryPassword).toBe('123456')
  await expect(page).toHaveURL(/\/student\/assignments$/)
  const path = `/student/assignments/${id}/work`
  return { id, path, button, teacherState, classroom, versionId }
}

test('full Python work survives all three interfaces and receives a server grade', async ({ page, context, baseURL }) => {
  const { id, path, button } = await openAssignment(page, baseURL, 'full-program-browser')
  await page.goto(path)
  const code = 'print(int(input()) ** 2)'
  await page.locator('.cm-content').fill(code)
  for (const [label, engine] of [['Miuix', 'miuix'], ['MD3E', 'md3e']]) {
    await button('外观').click()
    await page.getByRole('dialog', { name: '外观' }).getByText(label!, { exact: true }).click()
    await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', engine!)
    await page.keyboard.press('Escape')
    await expect(page.locator('.cm-content')).toHaveText(code)
  }
  await button('保存草稿').click()
  await expect(page.locator('.draft-state')).toContainText('已保存')
  await page.goto('/lite.html#' + path)
  await expect(page.getByLabel('Python 代码')).toHaveValue(code)
  await expect(page.locator('link[rel="stylesheet"]')).toHaveCount(0)
  await expect(button('运行')).toBeVisible()
  await button('运行').click()
  await expect(page.getByText('与示例输出一致')).toBeVisible({ timeout: 35_000 })
  await expect(page.getByText('PRIVATE_EXAMPLE', { exact: false })).toHaveCount(0)
  await button('正式提交').click()
  const received = context.waitForEvent('response', response => response.url().endsWith('/submit'))
  await button('确认提交').click()
  const receipt = await received
  expect(receipt.status()).toBe(202)
  expect((await receipt.json()).totalScoreUnits).toBeNull()
  await expect.poll(async () => {
    const response = await page.request.get(`/api/v1/student/assignments/${id}/result`)
    return (await response.json()).totalScoreUnits
  }).toBe(100)
})

const submittedCode = 'print(int(input()) ** 2)'
const savedCode = 'print(0)'
const readCopy = (page: Page) => page.evaluate(() => {
  const key = Object.keys(sessionStorage).find(k => k.startsWith('banira.draft.'))
  return key ? JSON.parse(sessionStorage.getItem(key)!) : null
})

// Recreate a reload between the synchronous session write and the asynchronous
// IndexedDB commit. Only this test's single personal-device slot is rewound.
async function restoreEarlierDeviceWrite(page: Page, earlier: object) {
  await page.evaluate(copy => new Promise<void>((resolve, reject) => {
    const request = indexedDB.open('banira-personal-drafts')
    request.onerror = () => reject(request.error)
    request.onsuccess = () => {
      const db = request.result
      const transaction = db.transaction('drafts', 'readwrite')
      const cursor = transaction.objectStore('drafts').openCursor()
      cursor.onsuccess = () => {
        if (!cursor.result) return transaction.abort()
        const { owner, schema } = cursor.result.value
        cursor.result.update({ ...copy, owner, schema })
      }
      transaction.onabort = () => { db.close(); reject(new Error('Missing personal draft')) }
      transaction.oncomplete = () => { db.close(); resolve() }
    }
  }), earlier)
}

for (const lite of [false, true]) {
  const mode = lite ? 'lite' : 'md3e'
  const editor = (tab: Page) => lite ? tab.getByLabel('Python 代码') : tab.locator('.cm-content')
  const work = (path: string) => lite ? '/lite.html#' + path : path
  const saved = (tab: Page) => lite ? tab.getByText('草稿已保存', { exact: true }) : tab.locator('.draft-state').filter({ hasText: '已保存' })
  const codeIs = (tab: Page, expected: string) => lite
    ? expect(editor(tab)).toHaveValue(expected) : expect(editor(tab)).toHaveText(expected)

  test(mode + ' keeps the latest program through a lost request, a full queue and a lost receipt', async ({ page, baseURL }) => {
    const { path, id, button } = await openAssignment(page, baseURL, 'draft-retry-' + mode)
    if (lite) {
      await page.goto('/settings')
      const personal = page.getByLabel('在这台个人设备上保留草稿')
      await personal.check()
      await expect(personal).toBeEnabled()
      await expect(personal).toBeChecked()
    }
    await page.goto(work(path))
    await editor(page).fill(savedCode)
    await button('保存草稿').click()
    await expect(saved(page)).toBeVisible()
    await editor(page).fill(submittedCode)
    await expect.poll(() => readCopy(page)).toMatchObject({ answers: { program: submittedCode } })
    const beforeSubmit = await readCopy(page)
    const requests: { requestId: string; answers: { program: string } }[] = []
    let receipts = 0
    await page.route('**/assignments/*/submit', async route => {
      requests.push(route.request().postDataJSON())
      if (requests.length === 1) return route.abort()
      if (requests.length === 2) {
        return route.fulfill({ status: 429, json: { error: { code: 'JUDGE_QUEUE_LIMIT', message: '判分队列已满' } } })
      }
      const response = await route.fetch()
      expect(response.status()).toBe(202)
      receipts++
      await route.abort()
    })
    async function send(name: string) {
      await button(name).click()
      await button('确认提交').click()
    }
    await send('正式提交')
    await expect.poll(() => requests.length).toBe(1)
    await expect(page.getByText(/网络连接中断|提交结果待核对/).first()).toBeVisible()
    if (lite) {
      await expect(button('重试提交')).toBeVisible()
      await restoreEarlierDeviceWrite(page, beforeSubmit)
    }
    await page.reload()
    await codeIs(page, submittedCode)
    const pending = await readCopy(page)
    expect(pending.submission).toEqual(requests[0])
    await send('重试提交')
    await expect(page.getByText('判分队列已满').first()).toBeVisible()
    await expect(button('正式提交')).toBeEnabled()
    await expect(editor(page)).toBeEditable()
    expect(requests[1]).toEqual(requests[0])
    if (lite) await restoreEarlierDeviceWrite(page, pending)
    expect(await readCopy(page)).toMatchObject({ answers: { program: submittedCode } })
    await page.reload()
    await codeIs(page, submittedCode)
    await send('正式提交')
    await expect.poll(() => receipts).toBe(1)
    await expect(page.getByText(/网络连接中断|提交结果待核对/).first()).toBeVisible()
    await page.reload()
    await expect(page).toHaveURL(new RegExp(id + '/result'))
    expect(await readCopy(page)).toBeNull()
    expect(requests).toHaveLength(3)
    expect(requests[2]!.answers.program).toBe(submittedCode)
  })

  test(mode + ' resolves stale clean drafts across two tabs and reconnects without submitting', async ({ context, page, baseURL }) => {
    const { path, button } = await openAssignment(page, baseURL, 'draft-conflict-' + mode)
    await page.goto(work(path))
    await editor(page).fill(savedCode)
    await button('保存草稿').click()
    await expect(saved(page)).toBeVisible()
    const second = await context.newPage()
    await second.goto(work(path))
    await codeIs(second, savedCode)
    async function otherEdit(value: string) {
      await editor(second).fill(value)
      const sent = second.waitForResponse(r => r.url().endsWith('/draft') && r.request().method() === 'PUT')
      await second.getByRole('button', { name: '保存草稿', exact: true }).click()
      expect((await sent).ok()).toBeTruthy()
    }
    await otherEdit('print(1)')
    let posts = 0
    page.on('request', r => { if (r.url().endsWith('/submit')) posts++ })
    if (lite) {
      await page.route('**/assignments/*/submit', route => route.abort(), { times: 1 })
      await button('正式提交').click()
      await button('确认提交').click()
      await expect(button('重试提交')).toBeVisible()
      await page.reload()
      await button('重试提交').click()
    } else await button('正式提交').click()
    await button('确认提交').click()
    await expect(button('保留本机作答')).toBeVisible()
    await otherEdit('print(2)')
    await button('保留本机作答').click()
    if (lite) await page.getByText('比较两份草稿').click()
    await expect(page.getByText(/服务端：.*print\(2\)/)).toBeVisible()
    await context.setOffline(true)
    await button('保留本机作答').click()
    await expect(page.getByText(/尚未同步|有未同步/).first()).toBeVisible()
    expect(await readCopy(page)).toMatchObject({ revision: 3, answers: { program: savedCode } })
    let writes = 0
    await page.route('**/assignments/*/draft', route => {
      if (route.request().method() === 'PUT' && ++writes === 1) return route.abort('timedout')
      return route.continue()
    })
    await context.setOffline(false)
    await expect(saved(page)).toBeVisible()
    expect(writes).toBe(2)
    expect(posts).toBe(lite ? 2 : 1)
    await page.reload()
    await codeIs(page, savedCode)
    await second.reload()
    await otherEdit(submittedCode)
    await button('正式提交').click()
    await button('确认提交').click()
    await button('采用服务端草稿').click()
    await codeIs(page, submittedCode)
    expect(await readCopy(page)).toBeNull()
    await button('正式提交').click()
    await button('确认提交').click()
    await expect(page).toHaveURL(/\/result$/)
    expect(posts).toBe(lite ? 4 : 3)
  })

  test(mode + ' invalidates trial output on input, engine and in-flight code changes', async ({ page, baseURL }) => {
    const { path, button } = await openAssignment(page, baseURL, 'trial-stale-' + mode)
    await page.goto(work(path))
    await editor(page).fill('print(int(input()) + 1)')
    await expect(button('运行')).toBeVisible()
    const input = page.getByLabel('运行时的输入')
    const output = page.getByText('运行完成', { exact: false })
    await input.fill('3')
    await button('运行').click()
    await expect(output).toBeVisible({ timeout: 35_000 })
    await input.fill('2')
    await expect(page.getByText('与示例输出一致')).toHaveCount(0)
    await expect(output).toHaveCount(0)
    await button('运行').click()
    await expect(output).toBeVisible({ timeout: 35_000 })
    await expect(page.getByText('与示例输出一致')).toHaveCount(0)
    await page.getByLabel('运行环境').selectOption('pyodide')
    await expect(output).toHaveCount(0)
    await page.getByLabel('运行环境').selectOption('micropython')
    let resume!: () => void
    const hold = new Promise<void>(resolve => { resume = resolve })
    await page.route('**/python-runner.html*', async route => { await hold; await route.continue().catch(() => undefined) })
    const frame = page.waitForRequest(r => r.url().includes('python-runner.html'))
    await button('运行').click()
    await frame
    await editor(page).fill(submittedCode)
    resume()
    await expect(button('运行')).toBeEnabled({ timeout: 35_000 })
    await expect(output).toHaveCount(0)
    await button('运行').click()
    await expect(page.getByText('与示例输出一致')).toBeVisible({ timeout: 35_000 })
  })
}

test('blank labels agree on the standard, lite, result and grading screens', async ({ page, browser, baseURL }) => {
  const blanks = [{ id: 'a' }, { id: 'b', label: '' }, { id: 'c', label: '   ' }, { id: 'd', label: '自定义' }]
  const { path, id, button, teacherState } = await openAssignment(page, baseURL, 'blank-labels', [{
    id: 'fill', type: 'fill_blank', content: '补全作答', maxScoreUnits: 100, blanks,
    grading: { blanks: Object.fromEntries(blanks.map(({ id }) => [id, { scoreUnits: 25, accepted: [id] }])) },
  }])
  await page.goto(path)
  const names = ['第 1 空', '第 2 空', '第 3 空', '自定义']
  for (const [index, name] of names.entries()) {
    await page.getByLabel(name, { exact: true }).fill(blanks[index]!.id)
  }
  await button('保存草稿').click()
  await expect(page.locator('.draft-state')).toContainText('已保存')
  await page.goto('/lite.html#' + path)
  for (const [index, name] of names.entries()) {
    await expect(page.getByLabel(name, { exact: true })).toHaveValue(blanks[index]!.id)
  }
  await button('正式提交').click()
  await button('确认提交').click()
  await expect(page).toHaveURL(/\/result$/)
  for (const [index, name] of names.entries()) {
    await expect(page.getByText(name + '：' + blanks[index]!.id).first()).toBeVisible()
  }
  await page.goto(path.replace('/work', '/result'))
  await expect(page.locator('.answer-review').first()).toContainText('第 2 空：b')
  const teacher = await browser.newPage({ baseURL, storageState: teacherState, reducedMotion: 'reduce' })
  await teacher.goto('/teacher/submissions?assignment=' + id)
  await teacher.getByRole('link', { name: '查看答卷' }).click()
  await expect(teacher).toHaveURL(/\/teacher\/submissions\/[^/]+$/)
  const grade = teacher.url()
  for (const [index, name] of names.entries()) {
    await expect(teacher.locator('.answer-review')).toContainText(name + '：' + blanks[index]!.id)
  }
  await teacher.goto('/lite.html#' + new URL(grade).pathname)
  await expect(teacher.locator('.answer-review').filter({ hasText: /学生作答.*第 2 空：b/s })).toBeVisible()
  await teacher.close()
})

test('reconnect stops after three retries, keeps the draft and still allows a manual save', async ({ page, context, baseURL }) => {
  const { path, button } = await openAssignment(page, baseURL, 'draft-backoff', program, 'offline-teacher')
  const now = Date.now()
  await page.clock.install({ time: new Date(now) })
  await page.goto('/lite.html#' + path)
  const input = page.getByLabel('Python 代码')
  await expect(input).toBeVisible()
  await page.clock.pauseAt(new Date(now + 60_000))
  let writes = 0
  let submissions = 0
  let rechecks = 0
  page.on('request', request => {
    if (request.url().endsWith('/submit')) submissions++
    if (request.url().endsWith('/auth/me')) rechecks++
  })
  await page.route('**/assignments/*/draft', route => {
    if (route.request().method() !== 'PUT' || ++writes > 4) return route.continue()
    return route.fulfill({
      status: writes === 1 ? 408 : 503,
      json: { error: { code: 'TEMPORARY', message: '写入超时 ' + writes } },
    })
  })
  await context.setOffline(true)
  await input.fill(submittedCode)
  await context.setOffline(false)
  await expect(page.getByText('写入超时 1')).toBeVisible()
  for (const [index, delay] of [2000, 4000, 8000].entries()) {
    await page.clock.fastForward(delay - 1)
    expect(writes).toBe(index + 1)
    await page.clock.fastForward(1)
    await expect(page.getByText('写入超时 ' + (index + 2))).toBeVisible()
  }
  await page.clock.fastForward(60_000)
  await expect(button('保存草稿')).toBeEnabled()
  expect(await readCopy(page)).toMatchObject({ answers: { program: submittedCode } })
  expect(rechecks).toBe(4)
  expect(writes).toBe(4)
  await button('保存草稿').click()
  await expect(page.getByText('草稿已保存', { exact: true })).toBeVisible()
  expect(writes).toBe(5)
  expect(submissions).toBe(0)
  expect(await readCopy(page)).toBeNull()
})

test('confirm one question, restore the lock in lite and collect the last answer', async ({ page, baseURL }) => {
  const { path, button } = await openAssignment(page, baseURL, 'single-confirm', [
    { id: 'square', type: 'programming', content: '输出平方', code: 'print(3 ** {{power}})',
      blanks: [{ id: 'power', label: '指数' }], maxScoreUnits: 100, explanation: '平方的指数是二。',
      grading: { blanks: { power: { accepted: ['2'], scoreUnits: 100 } } } },
    { id: 'check', type: 'true_false', content: '三的平方等于九。', maxScoreUnits: 100,
      grading: { answer: true }, explanation: '三乘三等于九。' },
  ], 'trial-teacher', true)
  await page.goto(path)
  await expect(page.getByText('无截止时间', { exact: false })).toBeVisible()
  await expect(button('提交本题')).toBeDisabled()
  await button('定位未填的空').click()
  const field = page.getByRole('textbox', { name: '指数', exact: true })
  await expect(field).toBeFocused()
  await field.fill('2')
  await button('提交本题').click()
  await button('确认提交本题').click()
  await expect(page.getByText('平方的指数是二。')).toBeVisible()
  await expect(page.getByText('三乘三等于九。')).toHaveCount(0)
  await expect(field).toHaveCount(0)
  await page.goto('/lite.html#' + path)
  await expect(page.getByText('第 1 题已提交，不能修改')).toBeVisible()
  await expect(button('提交本题')).toHaveCount(0)
  await button('下一题').click()
  await page.getByRole('radio', { name: '正确', exact: true }).check()
  await button('提交本题').click()
  await button('确认提交本题').click()
  await expect(page).toHaveURL(/\/result$/)
  await expect(page.getByText('三乘三等于九。', { exact: false })).toBeVisible()
  await expect(page.getByText('2 / 2 分', { exact: true }).last()).toBeVisible()
})


test('public samples can be run together, compared and corrected without submitting', async ({ page, baseURL }) => {
  const { path, button } = await openAssignment(page, baseURL, 'trial-all')
  await page.goto(path)
  const code = page.locator('.cm-content')
  await code.fill('print("标点（中文）") # １０')
  await expect(page.getByText(/发现全角/)).toHaveCount(0)
  await code.fill('print（１０）')
  await expect(page.getByText(/发现全角/)).toBeVisible()
  await code.fill('print(11)')
  await button('运行全部示例').click()
  await expect(page.locator('.run-output')).toHaveCount(3, { timeout: 60_000 })
  await expect(page.locator('.run-output').first()).toContainText('第 1 行第 2 列')
  await expect(page.locator('.run-output').first()).toContainText('期望输出16')
  await expect(page.locator('.run-output').first()).toContainText('实际输出11')
  await expect(page.getByText(/与示例输出不一致/)).toHaveCount(3)
  // Only the first group that differs is open, the others show their verdict in one line.
  await expect(page.locator('details.run-output[open]')).toHaveCount(1)
  await code.fill('n = int(input())\nprint(n * 4)')
  await expect(page.locator('.run-output')).toHaveCount(0)
  await button('运行全部示例').click()
  await expect(page.getByText('3 组示例，1 组一致')).toBeVisible({ timeout: 60_000 })
  await expect(page.locator('details.run-output[open]')).toContainText('示例 2')
  await code.fill('print(int(input()) ** 2）')
  await button('运行').click()
  await expect(page.locator('.run-output')).toContainText('第 1 行的「）」是中文标点，要换成英文的「)」。', { timeout: 35_000 })
  await code.fill(submittedCode)
  await expect(page.locator('.run-output')).toHaveCount(0)
  await button('运行全部示例').click()
  await expect(page.getByText('3 组示例全部一致')).toBeVisible({ timeout: 60_000 })
  await button('用这组运行').last().click()
  await expect(page.getByLabel('运行时的输入')).toHaveValue('2')
  await expect(page.locator('.run-output')).toContainText('与示例输出一致', { timeout: 35_000 })
  await code.fill('print(missing)')
  await button('运行').click()
  await expect(page.locator('.run-output')).toContainText('尚未定义', { timeout: 35_000 })
  await expect(page.locator('.run-stderr')).toContainText('NameError')
})


test('confirmed answers show an accessible outcome, formatted options, accepted alternatives and private verdicts', async ({ page, browser, baseURL }) => {
  const { path, id, button, teacherState } = await openAssignment(page, baseURL, 'feedback-browser', [
    { id: 'choice', type: 'single_choice', content: '选择复杂度。', contentFormat: 'markdown', maxScoreUnits: 200,
      options: [{ id: 'first', text: '$O(n)$' }, { id: 'last', text: '\x6015\x60' }, { id: 'another', text: '都不对', textFormat: 'plain' }],
      grading: { answer: 'first' } },
    { id: 'len', type: 'fill_blank', content: '获取长度。', maxScoreUnits: 100, blanks: [{ id: 'name' }],
      grading: { blanks: { name: { accepted: ['len', 'len()'], scoreUnits: 100 } } } },
    ...program,
  ], 'trial-teacher', true)
  await page.goto(path)
  await page.getByRole('radio', { name: /B\. 15/ }).check()
  await button('提交本题').click()
  await button('确认提交本题').click()
  const review = page.locator('.answer-feedback')
  await expect(review).toContainText('答错，得 0 / 2 分')
  await expect(page.getByRole('button', { name: '第 1 题，答错' })).toHaveAttribute('data-state', 'wrong')
  await expect(page.locator('.attempt-meta')).toContainText('作答中')
  await expect(review.locator('.katex').first()).toBeVisible()
  await expect(review.locator('li').nth(1).locator('code')).toHaveText('15')
  await expect(review.locator('li').nth(1)).toContainText('我选的')
  await expect(review.locator('li').first()).toContainText('正确选项')
  await expect(review.locator('li')).toHaveCount(3)
  await button('下一题').click()
  const blank = page.getByLabel('第 1 空', { exact: true })
  await blank.fill('len（）')
  await expect(page.getByRole('alert').filter({ hasText: '发现全角' })).toBeVisible()
  await blank.fill('len()')
  await button('提交本题').click()
  await button('确认提交本题').click()
  await expect(review).toContainText('你的写法正确')
  await expect(page.getByRole('button', { name: '第 2 题，答对' })).toHaveAttribute('data-state', 'correct')
  await button('下一题').click()
  await page.locator('.cm-content').fill('x = int(input("请输入数字"))\nprint(x * x)')
  await button('正式提交').click()
  await button('确认提交').click()
  await expect(page).toHaveURL(/\/result$/)
  await expect(review.last()).toContainText('输出不符', { timeout: 30_000 })
  await expect(review.last()).toContainText('提示文字也会算作输出')
  await expect(review.last()).not.toContainText('1681')
  const teacher = await browser.newPage({ baseURL, storageState: teacherState, reducedMotion: 'reduce' })
  await teacher.goto('/teacher/submissions?assignment=' + id)
  await teacher.getByLabel('姓名或账号').fill('feedback-browser')
  await teacher.getByRole('button', { name: '搜索', exact: true }).click()
  await expect(teacher.locator('tbody')).toContainText('feedback-browser')
  await teacher.getByRole('link', { name: '查看答卷' }).click()
  await expect(teacher.locator('.choices-review .katex').first()).toBeVisible()
  await expect(teacher.locator('.program-tests')).toContainText('请输入数字1681')
  await expect(teacher.locator('.blank-results')).toContainText('len()')
  await teacher.close()
})


test('teacher browses automatic results in the chosen class without confusing duplicate names', async ({ page, browser, baseURL }) => {
  const { id, teacherState, classroom } = await openAssignment(page, baseURL, 'parallel-a', [
    { id: 'p', type: 'programming', content: '输出 1', code: 'print({{value}})', maxScoreUnits: 100,
      blanks: [{ id: 'value' }], grading: { blanks: { value: { accepted: ['1'], scoreUnits: 100 } } } },
  ], 'trial-teacher', true, 'parallel-b')
  const other = await request.newContext({ baseURL })
  const token = async (student: typeof other) => ({ 'X-CSRF-Token': (await (await student.get('/api/v1/auth/csrf')).json()).csrfToken })
  expect((await other.post('/api/v1/auth/login', {
    data: { username: 'parallel-b', password: '123456' }, headers: await token(other),
  })).ok()).toBe(true)
  for (const student of [page.request, other]) {
    const response = await student.post('/api/v1/student/assignments/' + id + '/submit', {
      headers: await token(student), data: { answers: { p: { value: '0' } }, requestId: 'paired-answer-1', baseRevision: 0 },
    })
    expect(response.ok(), await response.text()).toBe(true)
  }
  await other.dispose()
  const teacher = await browser.newPage({ baseURL, storageState: teacherState, reducedMotion: 'reduce' })
  await teacher.goto('/teacher/submissions?assignment=' + id)
  await teacher.getByLabel('班级', { exact: true }).selectOption(classroom)
  await expect(teacher).toHaveURL(new RegExp('class=' + classroom))
  await expect(teacher.locator('tbody tr')).toHaveCount(2)
  await teacher.getByRole('row').filter({ has: teacher.locator('td p').filter({ hasText: 'parallel-a' }) }).getByRole('link', { name: '查看答卷' }).click()
  await expect(teacher.getByText(/^账号 parallel-a/)).toBeVisible()
  await expect(teacher.getByLabel('第 1 题得分')).toHaveCount(0)
  await teacher.getByRole('link', { name: '下一份' }).click()
  await expect(teacher.getByText(/^账号 parallel-b/)).toBeVisible()
  await expect(teacher.getByLabel('第 1 题得分')).toHaveCount(0)
  await teacher.getByRole('link', { name: '上一份' }).click()
  await expect(teacher.getByText(/^账号 parallel-a/)).toBeVisible()
  await expect(teacher.getByLabel('第 1 题得分')).toHaveCount(0)
  await teacher.close()
})


const policyQuestions = [
  { id: 'first', type: 'single_choice', content: '选择内置函数。', maxScoreUnits: 200, explanation: '公开后才能看到的讲解',
    options: [{ id: 'x', text: 'len' }, { id: 'y', text: 'length' }], grading: { answer: 'x', retryHint: '回忆一下求列表长度的写法。' } },
  { id: 'last', type: 'true_false', content: '列表可修改。', maxScoreUnits: 300, grading: { answer: true } },
]

test('publication preview identifies the material and classes, and withdrawal hides unstarted work', async ({ page, browser, baseURL }) => {
  const { teacherState, versionId } = await openAssignment(page, baseURL, 'preview-student', policyQuestions)
  const teacher = await browser.newPage({ baseURL, storageState: teacherState, reducedMotion: 'reduce' })
  const action = (name: string) => teacher.getByRole('button', { name, exact: true })
  await teacher.goto('/teacher/publish?version=' + versionId)
  await teacher.getByLabel('作业显示名称（可留空）').fill('第 2 课 · 练习')
  await teacher.getByRole('checkbox', { name: 'preview-student' }).check()
  const policy = teacher.getByLabel('答案公开时机')
  await expect(policy.locator('option')).toHaveCount(2)
  await teacher.getByLabel('截止时间', { exact: true }).fill(new Date(Date.now() + 86400000).toISOString().slice(0, 16))
  await policy.selectOption('deadline')
  await teacher.getByRole('checkbox', { name: /答错允许再试一次/ }).check()
  await action('预览发布').click()
  const confirm = teacher.getByRole('dialog', { name: '确认发布作业' })
  for (const text of ['第 2 课 · 练习', '完整编程验收 · 版本 1', 'preview-student', '2 题', '总分 5 分', '1 名学生', '截止后公开答案', '再试一次']) {
    await expect(confirm).toContainText(text)
  }
  await action('确认发布').click()
  await teacher.getByRole('link', { name: '第 2 课 · 练习' }).click()
  await action('修改显示名称').click()
  await teacher.getByLabel('作业显示名称', { exact: true }).fill('订正第 3 课')
  await action('保存显示名称').click()
  await expect(teacher.getByRole('heading', { name: '订正第 3 课' })).toBeVisible()
  await page.reload()
  await expect(page.getByText('订正第 3 课', { exact: true }).first()).toBeVisible()
  await action('撤回作业').click()
  await action('确认撤回').click()
  await expect(teacher.getByText(/撤回，学生不可见/)).toBeVisible()
  await page.reload()
  await expect(page.getByText('完整编程验收', { exact: true }).first()).toBeVisible()
  await expect(page.getByText('订正第 3 课', { exact: true })).toHaveCount(0)
  await teacher.close()
})

test('answer embargo survives a retry, lite restoration, final submission and local draft caching', async ({ page, baseURL }) => {
  const { path, button } = await openAssignment(page, baseURL, 'embargo-student', policyQuestions, 'trial-teacher', false, undefined,
    { solutionPolicy: 'deadline', allowRetry: true })
  await page.goto(path)
  await expect(page.getByText(/截止后公开答案/).first()).toBeVisible()
  await expect(page.getByText(/回忆一下求列表长度/)).toHaveCount(0)
  await page.getByRole('radio', { name: 'B. length' }).check()
  await button('提交本题').click()
  await button('确认提交本题').click()
  await expect(page.getByText(/第一次作答不正确/)).toBeVisible()
  await expect(page.getByText(/回忆一下求列表长度/)).toBeVisible()
  await expect(page.getByText('公开后才能看到的讲解')).toHaveCount(0)
  await page.goto('/lite.html#' + path)
  await expect(page.getByText(/第一次作答不正确/)).toBeVisible()
  await expect(page.getByText(/回忆一下求列表长度/)).toBeVisible()
  await page.getByRole('radio', { name: 'A. len' }).check()
  await button('再次提交本题').click()
  await button('确认提交本题').click()
  await expect(page.locator('.answer-feedback')).toContainText('公开后显示')
  await expect(page.getByText(/回忆一下求列表长度/)).toHaveCount(0)
  await expect(page.locator('link[rel="stylesheet"]')).toHaveCount(0)
  await page.goto(path)
  await expect(page.locator('.answer-feedback')).not.toContainText('正确选项')
  await button('正式提交').click()
  await button('确认提交').click()
  await expect(page).toHaveURL(/\/result$/)
  await expect(page.getByText(/截止后公开答案和成绩/)).toBeVisible()
  await expect(page.getByText('公开后才能看到的讲解')).toHaveCount(0)
  await expect(page.getByText('正确选项')).toHaveCount(0)
  const storage = await page.evaluate(() => JSON.stringify([sessionStorage, localStorage]))
  expect(storage).not.toContain('公开后才能看到的讲解')
  expect(storage).not.toContain('solution"')
})

test('whole-program retries wait for the real judge and show both scores on hand-in', async ({ page, baseURL }) => {
  const { path, button } = await openAssignment(page, baseURL, 'first-py-student', program, 'trial-teacher', true, undefined,
    { allowRetry: true })
  await page.goto(path)
  await page.locator('.cm-content').fill('print(0)')
  await button('提交本题').click()
  await button('确认提交本题').click()
  await expect(page.getByText(/第一次作答不正确/)).toBeVisible({ timeout: 30_000 })
  await page.locator('.cm-content').fill(submittedCode)
  await button('再次提交本题').click()
  await button('确认提交本题').click()
  await expect(page).toHaveURL(/\/result$/)
  await expect(page.locator('.answer-feedback')).toContainText('首次得分 0 分', { timeout: 30_000 })
  await expect(page.locator('.answer-feedback')).toContainText('答对，得 1 / 1 分', { timeout: 30_000 })
})

async function prepareReview(page: Page, baseURL: string | undefined, name: string) {
  const { id, button } = await openAssignment(page, baseURL, name, [1, 2, 3].map(i => ({
    id: 'logic' + i, type: 'true_false', content: '布尔判断条件 ' + i, knowledgePoints: ['条件判断'],
    maxScoreUnits: 100, grading: { answer: true }, explanation: '尝试代入具体数值 ' + i,
  })), 'trial-teacher', true)
  const { csrfToken } = await (await page.request.get('/api/v1/auth/csrf')).json()
  const result = await page.request.post('/api/v1/student/assignments/' + id + '/submit', {
    headers: { 'X-CSRF-Token': csrfToken }, data: {
      answers: { logic1: false, logic2: false, logic3: false }, requestId: name + '-submit', baseRevision: 0,
    },
  })
  expect(result.ok(), await result.text()).toBe(true)
  return button
}

for (const mode of ['lite', 'md3e']) {
  test(mode + ' resumes a private practice draft and flags missing questions before submitting', async ({ page, baseURL, context }) => {
    const button = await prepareReview(page, baseURL, 'practice-' + mode)
    const lite = mode === 'lite'
    if (!lite) {
      await page.goto('/settings')
      const personal = page.getByLabel('在这台个人设备上保留草稿')
      await personal.check()
      await expect(personal).toBeEnabled()
      await expect(personal).toBeChecked()
    }
    await page.route('**/api/v1/ai/status', route => route.fulfill({ json: { enabled: false } }))
    await page.goto((lite ? '/lite.html#' : '') + '/student/review')
    await expect(button('开始专项练习')).toBeVisible()
    await expect(page.getByRole('link', { name: /AI/ })).toHaveCount(0)
    const row = page.locator('article').first()
    await row.getByRole('button', { name: '标为掌握' }).click()
    await expect(row.getByRole('button', { name: '取消掌握' })).toHaveAttribute('aria-pressed', 'true')
    await row.getByRole('button', { name: '取消掌握' }).click()
    await expect(row.getByRole('button', { name: '标为掌握' })).toHaveAttribute('aria-pressed', 'false')
    await button('开始专项练习').click()
    await expect(button('提交练习')).toBeDisabled()
    await button('第 2 题，未完成').click()
    const wrong = page.getByRole('radio', { name: '错误' })
    await wrong.check()
    await expect(page.getByText('已答 1 / 3', { exact: true })).toBeVisible()
    expect(Object.values((await readCopy(page)).answers)).toEqual([false])
    const path = page.url()
    page.once('dialog', dialog => dialog.accept())
    await page.reload()
    await expect(wrong).toBeChecked()
    await expect(button('第 2 题，已作答')).toHaveAttribute('aria-current', 'step')
    page.once('dialog', async dialog => {
      expect(dialog.message()).toContain('练习尚未提交')
      await dialog.accept()
    })
    await page.getByRole('link', { name: '复习', exact: true }).last().click()
    await expect(button('开始专项练习')).toBeVisible()
    await page.goBack()
    await expect(wrong).toBeChecked()
    const other = await context.newPage()
    await other.goto(path)
    await expect(other.getByRole('button', { name: '提交练习' })).toBeVisible()
    if (lite) {
      await expect(other.getByRole('button', { name: '提交练习' })).toBeDisabled()
      expect(await readCopy(other)).toBeNull()
    } else {
      await expect(other.getByRole('radio', { name: '错误' })).toBeChecked()
    }
    await other.close()
    let prompt: string | null = ''
    if (lite) {
      page.once('dialog', async dialog => {
        prompt = dialog.message()
        await dialog.accept()
      })
      await button('提交练习').click()
    } else {
      await button('提交练习').click()
      prompt = await page.getByRole('dialog').textContent()
      await button('提交并查看结果').click()
    }
    await expect(button('再练一次').or(page.getByRole('link', { name: '再练一次' }))).toBeVisible()
    expect(prompt).toContain('第 1、3 题未完成')
    await expect(page.getByRole('link', { name: /AI/ })).toHaveCount(0)
    expect(await readCopy(page)).toBeNull()
    if (lite) {
      await page.getByRole('link', { name: '再练一次' }).click()
      await wrong.check()
      expect(await readCopy(page)).not.toBeNull()
      await button('退出登录').click()
      await expect(button('登录')).toBeVisible()
      expect(await readCopy(page)).toBeNull()
      await expect(page.locator('link[rel="stylesheet"]')).toHaveCount(0)
    }
  })
}

test('a review question sends only explicitly selected fields after an exact preview', async ({ page, baseURL }) => {
  const button = await prepareReview(page, baseURL, 'review-ai-fields')
  await page.goto('/student/review')
  await page.getByRole('link', { name: 'AI 错题讲解' }).first().click()
  await button('开启错题讲解').click()
  await page.getByLabel('本次学习问题').fill('请给我一个提示')
  const preview = page.getByRole('region', { name: '发送预览' })
  await expect(preview).toContainText('条件判断')
  await expect(preview).not.toContainText('布尔判断条件 1')
  await page.getByLabel('附上题干').check()
  await expect(preview).toContainText('布尔判断条件 1')
  const consent = page.getByLabel('我已检查发送内容', { exact: false })
  await consent.check()
  await page.getByLabel('附上我的作答').check()
  await expect(consent).not.toBeChecked()
  await expect(button('发送学习问题')).toBeDisabled()
  await expect(preview).toContainText('错误')
  await expect(preview).not.toContainText('尝试代入具体数值')
  await consent.check()
  const outgoing = page.waitForRequest(request => request.url().endsWith('/messages'))
  await button('发送学习问题').click()
  const body = (await outgoing).postDataJSON()
  expect(body.include).toEqual(['question', 'answer'])
  expect(body.previewRevision).toMatch(/^[a-f0-9]{64}$/)
  await expect(page.getByText('先用两个不同的值检查条件。')).toBeVisible()
  await page.getByLabel('附上本会话最近两轮', { exact: false }).check()
  await expect(preview).toContainText('请给我一个提示')
  await expect(preview).toContainText('先用两个不同的值检查条件。')
})

test('teachers project an anonymous, class-filtered discussion ordered by question success', async ({ page, baseURL, browser }) => {
  const { id, classroom, teacherState } = await openAssignment(page, baseURL, 'anonymous-discussion', [
    { id: 'first', type: 'true_false', content: '字符串长度可用 len 计算。', grading: { answer: true }, maxScoreUnits: 100 },
    { id: 'second', type: 'single_choice', content: '哪个是输出函数？', maxScoreUnits: 100,
      options: [{ id: 'a', text: 'print()' }, { id: 'b', text: 'input()' }], grading: { answer: 'a' },
      explanation: 'print 把内容写入标准输出。' },
  ], 'trial-teacher', true)
  const { csrfToken } = await (await page.request.get('/api/v1/auth/csrf')).json()
  const result = await page.request.post('/api/v1/student/assignments/' + id + '/submit', {
    headers: { 'X-CSRF-Token': csrfToken }, data: {
      answers: { first: true, second: 'b' }, requestId: 'discussion-check', baseRevision: 0,
    },
  })
  expect(result.ok(), await result.text()).toBe(true)
  const teacher = await browser.newPage({ baseURL, storageState: teacherState, reducedMotion: 'reduce' })
  await teacher.goto('/teacher/analytics?assignment=' + id + '&class=' + classroom + '&from=2020-01-01')
  await teacher.getByText('关注提醒设置', { exact: true }).click()
  await teacher.getByLabel('知识点最少作答次数').selectOption('4')
  await expect(teacher).toHaveURL(/samples=4/)
  const launch = teacher.getByRole('link', { name: '打开匿名讲评与作答分布' })
  const popup = teacher.waitForEvent('popup')
  await launch.click()
  const screen = await popup
  await expect(screen).toHaveURL(new RegExp('discussion.*class=' + classroom))
  await expect(screen).toHaveURL(/from=2020-01-01/)
  const title = screen.getByRole('heading', { name: /第 2 题/ })
  await expect(title).toBeVisible()
  await expect(screen.getByText('B.', { exact: true })).toBeVisible()
  await expect(screen.locator('.discussion-choice').nth(1)).toContainText('1 人')
  await expect(screen.locator('.discussion-choice').first()).toContainText('正确选项')
  for (const name of ['编程验收学生', 'anonymous-discussion', 'trial-teacher', '试运行教师']) {
    await expect(screen.locator('body')).not.toContainText(name)
  }
  await screen.getByRole('button', { name: '显示解析' }).click()
  await expect(screen.getByText('print 把内容写入标准输出。')).toBeVisible()
  await screen.keyboard.press('ArrowRight')
  await expect(screen.getByRole('heading', { name: /第 1 题/ })).toBeVisible()
  await screen.getByRole('button', { name: '上一题' }).click()
  await expect(screen.getByText('print 把内容写入标准输出。')).toHaveCount(0)
  await screen.goto('/lite.html#/teacher/analytics/' + id + '/discussion?class=' + classroom)
  await expect(title).toBeVisible()
  await expect(screen.locator('link[rel="stylesheet"]')).toHaveCount(0)
  await expect(screen.locator('body')).not.toContainText('编程验收学生')
  await screen.close()
  await teacher.close()
})

for (const engine of ['md3e', 'miuix', 'lite']) {
  test(engine + ' automatically grades passing programs and allows optional adjustments', async ({ page, baseURL, browser }) => {
    const lite = engine === 'lite'
    const { teacherState, id, classroom } = await openAssignment(page, baseURL, 'auto-' + engine, [{
      id: 'even', type: 'programming', content: '判断输入的整数是否为偶数。', maxScoreUnits: 2000,
      code: 'n = int(input())\nprint({{test}})', blanks: [{ id: 'test', label: '偶数条件' }],
      grading: { blanks: { test: { accepted: ['n % 2 == 0'], scoreUnits: 500 } },
        tests: [{ input: '74', output: 'True', scoreUnits: 750 }, { input: '-5', output: 'False', scoreUnits: 750 }] },
    }])
    const path = '/api/v1/student/assignments/' + id
    const sent = await page.request.post(path + '/submit', {
      headers: { 'X-CSRF-Token': (await (await page.request.get('/api/v1/auth/csrf')).json()).csrfToken },
      data: { answers: { even: { test: '0 == n % 2' } }, requestId: 'sample-spelling', baseRevision: 0 },
    })
    expect(sent.ok(), await sent.text()).toBe(true)
    const submission = await sent.json()
    expect(submission.status).toBe('GRADED')
    await page.goto((lite ? '/lite.html#' : '') + '/student/assignments/' + id + '/result')
    await expect(page.locator('.answer-feedback')).toContainText('通过 2 / 2 组')
    await expect(page.locator('.answer-feedback')).not.toContainText(/未匹配参考写法|待教师复核/)
    const result = await (await page.request.get(path + '/result')).json()
    expect(result.answers[0].scoreUnits).toBe(2000)
    expect(result.answers[0].solution).toEqual({ test: 'n % 2 == 0' })
    const teacher = await browser.newPage({ baseURL, storageState: teacherState, reducedMotion: 'reduce' })
    try {
      const filter = new URLSearchParams({ assignment: id, class: classroom, status: 'GRADED', q: 'auto-' + engine })
      await teacher.goto((lite ? '/lite.html#' : '') + '/teacher/submissions?' + filter)
      if (engine === 'miuix') {
        await teacher.getByRole('button', { name: '外观', exact: true }).click()
        await teacher.getByRole('dialog', { name: '外观' }).getByText('Miuix', { exact: true }).click()
        await expect(teacher.locator('.banira')).toHaveAttribute('data-ui-engine', engine)
        await teacher.keyboard.press('Escape')
      }
      await teacher.getByRole('link', { name: '查看答卷' }).click()
      await expect(teacher.locator('.answer-feedback')).toContainText('通过 2 / 2 组')
      if (!lite) {
        if (engine === 'miuix') await teacher.getByRole('button', { name: /按题号查看/ }).click()
        await teacher.getByRole('button', { name: '第 1 题，答对', exact: true }).press('Enter')
        await expect(teacher.getByRole('article', { name: '第 1 题' })).toBeFocused()
      }
      await expect(teacher.getByLabel('第 1 题得分')).toHaveCount(0)
      await expect(teacher.getByRole('button', { name: '保存评分' })).toHaveCount(0)
      if (lite) await expect(teacher.locator('link[rel="stylesheet"]')).toHaveCount(0)
      const adjust = teacher.getByRole('button', { name: '调整分数', exact: true })
      await adjust.click()
      const score = teacher.getByLabel('第 1 题得分')
      await expect(score).toHaveValue('20')
      await score.fill('18')
      await teacher.getByRole('button', { name: '取消调整' }).click()
      await adjust.click()
      await expect(score).toHaveValue('20')
      await score.fill('18.75')
      await teacher.getByLabel('第 1 题评语').fill('请补充思路')
      await teacher.getByRole('button', { name: '保存评分', exact: true }).click()
      await expect(teacher.getByText('教师已调整，系统原评分为 20 分。')).toBeVisible()
      await expect(teacher.locator('.answer-feedback')).toContainText('通过 2 / 2 组')
      const adjusted = await (await page.request.get(path + '/result')).json()
      expect(adjusted.totalScoreUnits).toBe(1875)
      expect(adjusted.answers[0].feedback).toBe('请补充思路')
      expect(adjusted.answers[0].tests).toEqual({ passed: 2, total: 2 })
    } finally {
      await teacher.close()
    }
  })
}

test('the optional prompt policy matches both Python engines and still compares explicit output', async ({ page, baseURL }) => {
  const { path, button } = await openAssignment(page, baseURL, 'prompt-student', [{ ...program[0], ignoreInputPrompts: true }])
  await page.goto(path)
  await expect(page.getByText(/本题忽略 input/)).toBeVisible()
  const code = page.locator('.cm-content')
  await code.fill('print(int(input("输入数字：")) ** 2)')
  for (const engine of ['micropython', 'pyodide']) {
    await page.locator('.program-run select').selectOption(engine)
    await button('运行').click()
    await expect(page.locator('.run-output')).toContainText('与示例输出一致', { timeout: 35_000 })
    await expect(page.locator('.run-output')).not.toContainText('输入数字')
  }
  await code.fill('print("额外文字")\nprint(int(input("输入数字：")) ** 2)')
  await button('运行').click()
  const output = page.locator('.run-output')
  await expect(output).toContainText('与示例输出不一致', { timeout: 35_000 })
  await expect(output).toContainText('额外文字')
  await expect(output).not.toContainText('去掉提示文字')
})

for (const lite of [false, true]) {
  test('idle exit clears unsynced code without submitting or blocking navigation in ' + (lite ? 'HTML' : 'MD3E'),
    async ({ page, context, baseURL }) => {
      const { path } = await openAssignment(page, baseURL, lite ? 'idle-code-lite' : 'idle-code-main')
      await page.clock.install()
      await page.goto((lite ? '/lite.html#' : '') + path)
      const editor = lite ? page.getByLabel('Python 代码') : page.locator('.cm-content')
      await expect(editor).toBeVisible()
      const posts: string[] = []
      page.on('request', req => { if (req.url().includes('/submit')) posts.push(req.url()) })
      await context.setOffline(true)
      await editor.fill(submittedCode)
      await expect.poll(() => readCopy(page)).toMatchObject({ answers: { program: submittedCode } })
      await page.clock.fastForward(242_000)
      await expect(page.getByRole('dialog', { name: '登录即将超时' })).toBeVisible()
      await page.clock.fastForward(61_000)
      await expect(editor).toHaveCount(0)
      expect(await readCopy(page)).toBeNull()
      expect(posts).toEqual([])
      await expect(page).toHaveURL(/\/login$/)
    })
}
