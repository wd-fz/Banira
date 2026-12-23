const sdk = window.HomeworkSDK
const state = document.querySelector('#state')
const questions = document.querySelector('#questions')
const save = document.querySelector('#save')
const submit = document.querySelector('#submit')

function applyTheme(theme) {
  document.documentElement.style.colorScheme = theme.colorMode
  document.body.dataset.mode = theme.colorMode
  document.body.dataset.engine = theme.uiEngine
  document.body.style.setProperty('--work-bg', theme.tokens.surface)
  document.body.style.setProperty('--work-text', theme.tokens.onSurface)
  document.body.style.setProperty('--work-accent', theme.tokens.primary)
}

// Keep the display order used in Banira's results. The SDK only stores option IDs.
function optionLabel(index) {
  let label = ''
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) label = String.fromCharCode(65 + (n - 1) % 26) + label
  return label
}

function render(context) {
  questions.replaceChildren()
  for (const question of context.questions) {
    const field = document.createElement('fieldset')
    const legend = document.createElement('legend')
    legend.textContent = question.content
    field.append(legend)
    if (question.type === 'single_choice') {
      for (const [index, option] of question.options.entries()) {
        const label = document.createElement('label')
        const input = document.createElement('input')
        input.type = 'radio'
        input.name = question.id
        input.checked = sdk.getAnswer(question.id) === option.id
        input.addEventListener('change', () => sdk.setAnswer(question.id, option.id))
        label.append(input, optionLabel(index) + '. ' + option.text)
        field.append(label)
      }
    } else if (question.type === 'fill_blank') {
      for (const blank of question.blanks) {
        const label = document.createElement('label')
        const input = document.createElement('input')
        input.maxLength = 20000
        input.value = sdk.getAnswer(question.id)?.[blank.id] ?? ''
        input.addEventListener('input', () => sdk.setAnswer(question.id, { ...sdk.getAnswer(question.id), [blank.id]: input.value }))
        label.append(blank.label ?? '答案', input)
        field.append(label)
      }
    }
    field.disabled = Boolean(context.readOnly || context.lockedQuestionIds?.includes(question.id))
    questions.append(field)
  }
}

sdk.ready().then(context => {
  applyTheme(context.theme)
  render(context)
  save.disabled = submit.disabled = Boolean(context.readOnly)
  state.textContent = context.readOnly ? '作业预览' : '已连接，可以开始作答。'
  sdk.on('THEME_CHANGED', applyTheme)
  sdk.on('DRAFT_STATUS', event => {
    const labels = { dirty: '有未同步的修改', saving: '正在保存…', saved: '草稿已保存', error: '保存失败', conflict: '草稿冲突，请在主界面处理。' }
    state.textContent = labels[event.status] ?? ''
    if (event.restored) {
      context.lockedQuestionIds = event.lockedQuestionIds ?? context.lockedQuestionIds
      render(context)
    }
  })
}).catch(() => { state.textContent = '连接超时，请在 Banira 中重新加载作业。' })
save.addEventListener('click', sdk.saveDraft)
submit.addEventListener('click', sdk.submit)
