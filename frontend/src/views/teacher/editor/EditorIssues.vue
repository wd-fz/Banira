<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref } from 'vue'
import type { FieldIssue } from '../../../app/controller'
import { optionLabel } from '../../../app/format'
import type { AuthorQuestion } from '../../../app/homeworkEditor'
import EditorButton from './EditorButton.vue'

const props = defineProps<{
  lite?: boolean
  issues: FieldIssue[]
  questions?: AuthorQuestion[]
  assembly?: boolean
}>()
const emit = defineEmits<{ select: [index: number] }>()
const list = ref<HTMLElement>()

function describe({ path, message }: FieldIssue) {
  // Schema failures use brackets, input validation uses dotted indexes.
  const location = /^(questions|groups)\[(\d+)\]\.?(.*)$/.exec(path.replace(/\.(\d+)(?=\.|$)/g, '[$1]'))
  const index = location ? Number(location[2]) : undefined
  const question = index == null ? undefined : props.questions?.[index]
  const prefix = index == null ? '' : `第 ${index + 1} ${props.assembly ? '组' : '题'}：`
  const key = location?.[3] ?? path
  const generic = message.includes('HWF 格式') || message.includes('该字段的格式')
  function entry(field: string, hint?: string) {
    return { index, field, text: prefix + (hint ?? (generic ? `请检查${field}` : message)) }
  }
  const option = /^options\[(\d+)\](?:\.(.*))?/.exec(key)
  if (option) {
    const label = `选项 ${optionLabel(Number(option[1]))}`
    return option[2] === 'textFormat' ? entry(label + ' 格式') : entry(label, `请填写${label} 的内容`)
  }
  const sample = /^(samples|grading\.tests)\[(\d+)\](?:\.(.*))?/.exec(key)
  if (sample) {
    const test = sample[1] === 'grading.tests'
    const part = sample[3] === 'scoreUnits' ? 'score' : sample[3] === 'output' ? 'output' : 'input'
    const name = `${test ? '隐藏用例' : '样例'} ${Number(sample[2]) + 1}`
    const hint = part === 'score' ? '分值须大于 0，最多两位小数' : `请检查${part === 'output' ? '输出' : '输入'}文本`
    return entry(`${test ? 'test' : 'sample'}-${sample[2]}-${part}`, `${name}，${hint}`)
  }
  const label = /^blanks\[(\d+)\]/.exec(key)
  if (label) return entry(`blank-${label[1]}-label`, `请检查第 ${Number(label[1]) + 1} 空的提示文字`)
  if (key.startsWith('grading.blanks.')) {
    const num = question?.blanks?.findIndex(blank => key.startsWith(`grading.blanks.${blank.id}.`) || key === `grading.blanks.${blank.id}`) ?? -1
    const blank = Math.max(num, 0)
    if (key.endsWith('.scoreUnits')) return entry(`blank-${blank}-score`, `第 ${blank + 1} 空的分值须大于 0，最多两位小数`)
    const answer = Number(/accepted\[(\d+)\]$/.exec(key)?.[1] ?? 0)
    return entry(`blank-${blank}-answer-${answer}`, `请检查第 ${blank + 1} 空的第 ${answer + 1} 个可接受答案`)
  }
  if (key.startsWith('knowledgePoints')) return entry('知识点（每行一个）', '请填写不重复的知识点，最多 8 个，每个 1 至 40 字')
  switch (key) {
    case 'title': return entry(props.assembly ? '试卷名称' : '作业名称', props.assembly ? '请填写试卷名称' : '请填写作业名称')
    case 'questions': return entry('添加题目', props.questions?.length ? message : '请至少添加一道题')
    case 'content': return entry('题干', '请填写题干')
    case 'maxScoreUnits': return entry('满分（分）', '满分应为 0.01 至 10000 分，最多两位小数')
    case 'grading.answers': return entry('正确选项', '请至少勾选一个正确选项')
    case 'grading.answer': return question?.type === 'true_false' ? entry('正确答案', '请选择正确答案') : entry('正确选项', '请选择正确选项')
    case 'grading.blanks': return entry('blank-0-score', message)
    case 'grading.tests': return question?.grading.tests?.length ? entry('test-0-score', message) : entry('添加隐藏用例', '请至少添加一个隐藏用例')
    case 'grading.fullCreditOnPass': return entry('添加隐藏用例')
    case 'grading.retryHint': return entry('重试提示（可选）', '提示可留空，填写时最多 500 字，不能只有空格')
    case 'ignoreInputPrompts': return entry('忽略输入提示', '只有编程题可以设置是否忽略输入提示')
    case 'count': return entry('题数', generic ? '请检查抽题数' : message.replace(/^第 \d+ 组/, ''))
    case 'scoreUnits': return entry('每题分值（分，可留空）', '请检查每题分值，最多两位小数')
  }
  const labels: Record<string, string> = {
    description: '作业说明', descriptionFormat: '说明格式', type: '题型', contentFormat: '题干格式',
    explanation: '答案公开时显示的解析', explanationFormat: '解析格式', code: '代码模板', starterCode: '起始代码',
    'grading.referenceCode': '参考程序（可选）', options: '选项 A', chapter: '章节', difficulty: '难度（1 至 5）',
    kind: '题型', minDifficulty: '最低难度', maxDifficulty: '最高难度', knowledge: '知识点（逗号分隔）', seed: '随机种子（可留空）',
  }
  return entry(labels[key] ?? (props.assembly ? '试卷名称' : question ? '题干' : '作业名称'))
}

const entries = computed(() => [...new Map(props.issues.map(issue => {
  const row = describe(issue)
  return [row.text, row]
})).values()])

let stopWaiting: (() => void) | undefined
onUnmounted(() => stopWaiting?.())

async function locate(row: ReturnType<typeof describe>) {
  stopWaiting?.()
  const root = list.value?.closest(props.assembly ? 'details' : '.page-stack')
  if (!root) return
  if (row.index !== undefined && !props.assembly) emit('select', row.index)
  await nextTick()
  const group = props.assembly && row.index !== undefined ? root.querySelectorAll('[data-editor-group]')[row.index] : root
  if (!group) return

  // The field wrapper is synchronous. Its themed input or code editor may still
  // be loading when Vue finishes switching to another question.
  function focusField() {
    const field = Array.from(group?.querySelectorAll<HTMLElement>('[data-editor-field]') ?? []).find(node => node.dataset.editorField === row.field)
    const input = field?.querySelector<HTMLElement>('input:not([type=hidden]), textarea, select, [contenteditable=true], button')
    if (!input) return false
    input.focus({ preventScroll: true })
    input.scrollIntoView({ block: 'center' })
    return document.activeElement === input
  }
  if (focusField()) return
  const observer = new MutationObserver(() => { if (focusField()) disconnect() })
  const timeout = window.setTimeout(disconnect, 3000)
  function disconnect() {
    observer.disconnect()
    window.clearTimeout(timeout)
    stopWaiting = undefined
  }
  stopWaiting = disconnect
  observer.observe(group, { childList: true, subtree: true })
}
</script>

<template>
  <ul v-if="entries.length" ref="list" class="stack" aria-label="检查结果">
    <li v-for="row in entries" :key="row.text"><EditorButton :lite="lite" @click="locate(row)">{{ row.text }}</EditorButton></li>
  </ul>
</template>
