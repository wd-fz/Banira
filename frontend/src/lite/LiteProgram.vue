<script setup lang="ts">
import { useTrialOutput } from '../ui/python/trial'
import { computed, ref } from 'vue'
import { assemble, blankLabel } from '../app/format'
import type { Answer, Question } from '../app/models'
import type { PythonEngine, RunResult } from '../ui/python'
import LiteText from './LiteText.vue'

const props = defineProps<{
  question: Extract<Question, { type: 'programming' }>
  value?: Answer
  editable?: boolean
  checks?: Record<string, boolean>
}>()
const emit = defineEmits<{ change: [value: Record<string, string>] }>()

const filled = computed(() => props.value && typeof props.value === 'object' && !Array.isArray(props.value) ? props.value : {})
const blanks = computed(() => props.question.blanks.map(({ id, label }, index) => ({
  id, label: blankLabel(label, index), number: '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'[index] ?? `[${index + 1}]`,
})))
const preview = computed(() => assemble(props.question.code, Object.fromEntries(blanks.value.map(({ id, number }) => [id, filled.value[id] || number]))))
const stdin = ref(props.question.samples?.[0]?.input ?? '')
const runtime = ref<PythonEngine>('micropython')
const running = ref(false)
const result = ref<RunResult>()
const labels = { ok: '运行完成', error: '运行出错', timeout: '运行超时', unavailable: 'Python 运行环境加载失败' }

const { begin, visible } = useTrialOutput(running, [
  () => props.question, () => assemble(props.question.code, filled.value), stdin, runtime,
])

function edit(id: string, event: Event) {
  if ((event as InputEvent).isComposing) return
  const value = (event.target as HTMLInputElement).value
  emit('change', { ...filled.value, [id]: value })
}

async function run() {
  if (running.value) return
  running.value = true
  const engine = runtime.value
  const code = assemble(props.question.code, filled.value)
  const input = stdin.value
  try {
    const { runPython } = await import('../ui/python')
    result.value = await runPython(code, input, engine)
  } catch {
    result.value = { status: 'unavailable', stdout: '', stderr: '', engine }
  } finally {
    running.value = false
  }
}
</script>

<template>
  <p><label>Python 代码<br><textarea :value="preview" cols="25" rows="6" readonly spellcheck="false"></textarea></label></p>
  <template v-if="editable">
    <p v-for="blank in blanks" :key="blank.id">
      {{ blank.number }} <label>{{ blank.label }}<br>
        <input :value="filled[blank.id] ?? ''" size="18" maxlength="2000" spellcheck="false" autocomplete="off" autocapitalize="off"
          @input="edit(blank.id, $event)" @compositionend="edit(blank.id, $event)">
      </label>
    </p>
  </template>
  <ul v-if="checks">
    <li v-for="blank in blanks" :key="blank.id">{{ blank.label }}：{{ checks[blank.id] ? '正确' : '未得分' }}</li>
  </ul>
  <details v-if="question.samples?.length">
    <summary>示例输入和输出</summary>
    <ol>
      <li v-for="(sample, index) in question.samples" :key="index">
        <p>输入：<LiteText :value="sample.input || '（无）'" /></p>
        <p>输出：<LiteText :value="sample.output" /></p>
      </li>
    </ol>
  </details>
  <details>
    <summary>试运行 Python</summary>
    <p><label>运行输入<br><textarea v-model="stdin" cols="25" rows="3" spellcheck="false"></textarea></label></p>
    <p><label>Python 运行环境<br>
      <select v-model="runtime" :disabled="running">
        <option value="micropython">MicroPython</option>
        <option value="pyodide">完整 Python（Pyodide）</option>
      </select>
    </label></p>
    <button type="button" :disabled="running" @click="begin(); run()">运行</button>
    <p v-if="running" role="status">正在运行…</p>
    <template v-else-if="visible && result">
      <p role="status">{{ labels[result.status] }}{{ result.status === 'ok' && !result.stdout ? '，程序没有输出。' : '' }}</p>
      <p v-if="result.stdout"><label>运行输出<br><textarea :value="result.stdout" cols="25" rows="3" readonly></textarea></label></p>
      <p v-if="result.stderr"><label>错误信息<br><textarea :value="result.stderr" cols="25" rows="4" readonly></textarea></label></p>
    </template>
  </details>
</template>
