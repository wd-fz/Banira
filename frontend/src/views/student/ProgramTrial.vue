<script lang="ts">
import { computed, defineAsyncComponent, onMounted, onScopeDispose, ref, useId, watch } from 'vue'

const AppVerdict = defineAsyncComponent(() => import('../../ui/components/AppVerdict.vue'))
</script>

<script setup lang="ts">
import type { Sample } from '../../app/models'
import LiteText from '../../lite/LiteText.vue'
import { engineNames, needsFullPython, python, type RunResult } from '../../ui/python'
import { preloadPython, useProgramRunner } from '../../ui/python/programRunner'
import { explainRun, firstDifference, fullWidthWarning } from '../../ui/python/trial'
import EditorButton from '../teacher/editor/EditorButton.vue'

const props = defineProps<{
  code: string
  samples?: Sample[]
  ignoreInputPrompts?: boolean
  /** How many blanks are still empty: the first thing to check when a program won't run. */
  unfilled?: number
  lite?: boolean
  full?: boolean
  readonly?: boolean
}>()

interface Report { index: number; result: RunResult; expected?: string; difference: string; hint: string }

const titleId = useId()
const samples = computed(() => props.samples ?? [])
const stdin = ref(samples.value[0]?.input ?? '')
const { running, result, engine, run, stop } = useProgramRunner()
if (props.lite && !props.full) engine.value = 'micropython'
const warning = computed(() => fullWidthWarning(props.code))
const labels = { ok: '运行完成', error: '运行出错', timeout: '运行超时', unavailable: '运行环境未就绪' }
const reports = ref<Report[]>([])
const matches = ({ expected, difference, result: { status } }: Report) => status === 'ok' && expected !== undefined && !difference
const firstWrong = computed(() => reports.value.find(report => !matches(report)))
const summary = computed(() => {
  const all = samples.value.length, right = reports.value.filter(matches).length, left = all - reports.value.length
  if (right === all) return `${all} 组示例全部一致`
  return `${all} 组示例，${right} 组一致${left ? `，后面 ${left} 组没有运行` : ''}`
})
const wantsFullPython = computed(() => reports.value.some(({ result: item }) => needsFullPython(item)
  || (item.status === 'unavailable' && item.engine === 'micropython')))
const busy = ref(false)
const stopped = ref(false)
/** The sample that runs now, in a run of all of them. */
const current = ref(0)
const progress = computed(() => python.loading ? `正在加载 ${engineNames[python.loading]}…` : current.value ? `正在运行示例 ${current.value}…` : '正在运行…')
let generation = 0

function invalidate() {
  generation++
  stop()
  stopped.value = false
  reports.value = []
}
watch([() => props.code, () => props.samples, () => props.ignoreInputPrompts, stdin, engine], invalidate, { flush: 'sync', deep: true })
onScopeDispose(invalidate)

function cancel() {
  invalidate()
  stopped.value = true
}

async function start(index?: number, all = false) {
  if (busy.value || running.value) return
  if (index != null) stdin.value = samples.value[index]!.input
  const at = index ?? samples.value.findIndex(sample => sample.input === stdin.value)
  invalidate()
  const ticket = generation
  const done: Report[] = []
  busy.value = true
  try {
    for (const i of all ? samples.value.keys() : [at]) {
      const sample = samples.value[i]
      current.value = all ? i + 1 : 0
      await run(props.code, sample?.input ?? stdin.value, props.ignoreInputPrompts)
      if (ticket !== generation || !result.value) return
      const outcome = result.value
      const hint = outcome.status === 'error' && props.unfilled ? `还有 ${props.unfilled} 个空没有填写，先填好再运行。`
        : explainRun(outcome, props.code, sample?.output, props.ignoreInputPrompts)
      done.push({ index: i, result: outcome, expected: sample?.output, hint: done.some(report => report.hint === hint) ? '' : hint,
        difference: sample && outcome.status === 'ok' ? firstDifference(outcome.stdout, sample.output) : '' })
      // An endless loop would cost five seconds for every sample left.
      if (outcome.status === 'unavailable' || outcome.status === 'timeout') break
    }
    reports.value = done
  } finally {
    busy.value = false
  }
}

function useFullPython() {
  const all = reports.value.length > 1
  engine.value = 'pyodide'
  void start(undefined, all)
}

// MicroPython is half a megabyte: fetch it while the student reads the question,
// once the page is idle, so the first run starts at once. Pyodide waits to be chosen.
onMounted(() => {
  if (props.lite || props.readonly || python.preferred !== 'micropython') return
  const idle = window.requestIdleCallback ?? ((job: () => void) => window.setTimeout(job, 600))
  idle(() => preloadPython('micropython'))
})
</script>

<template>
  <div class="program-trial">
    <dl v-if="samples.length" class="program-samples">
      <div v-for="(sample, index) in samples" :key="index">
        <dt>示例{{ samples.length > 1 ? ` ${index + 1}` : '' }}</dt>
        <dd><span>输入<template v-if="lite">：</template></span><LiteText v-if="lite" :value="sample.input || '（无）'" /><pre v-else>{{ sample.input || '（无）' }}</pre></dd>
        <dd><span>输出<template v-if="lite">：</template></span><LiteText v-if="lite" :value="sample.output" /><pre v-else>{{ sample.output }}</pre></dd>
        <dd v-if="!readonly"><EditorButton :lite="lite" quiet :disabled="busy" @click="start(index)">用这组运行</EditorButton></dd>
      </div>
    </dl>
    <!-- Beside an answer that is already in, running it again is a side activity. -->
    <component :is="readonly ? 'details' : 'section'" class="program-run" :aria-labelledby="readonly ? undefined : titleId">
      <summary v-if="readonly">试运行 Python</summary>
      <h3 v-else :id="titleId">试运行 Python</h3>
      <p v-if="ignoreInputPrompts" class="run-note">本题忽略 input() 的提示文字。print() 的输出仍须与示例一致。正式评分使用服务器上的 CPython。</p>
      <p v-else class="run-note">输出要与示例一致。请去掉 input() 里的提示文字，也不要在结果前后加说明。正式评分使用服务器上的 CPython。</p>
      <p v-if="warning && !readonly" class="run-warning" role="alert">{{ warning }}</p>
      <label class="run-input">运行时的输入（每行对应一次 input()）<br v-if="lite">
        <textarea v-model="stdin" :rows="Math.min(8, Math.max(2, stdin.split('\n').length))" cols="25" maxlength="20000" spellcheck="false" />
      </label>
      <div class="run-bar">
        <EditorButton :lite="lite" primary :disabled="busy" @click="start()">运行</EditorButton>
        <EditorButton v-if="samples.length > 1 && !busy" :lite="lite" @click="start(undefined, true)">运行全部示例</EditorButton>
        <EditorButton v-if="busy" :lite="lite" @click="cancel">停止</EditorButton>
        <label class="run-engine">运行环境
          <select v-model="engine" :disabled="busy">
            <option v-for="(name, value) in engineNames" :key="value" :value="value">{{ name }}</option>
          </select>
        </label>
      </div>
      <div v-if="busy || stopped || reports.length" class="run-results" role="status">
        <p v-if="busy">{{ progress }}</p>
        <p v-else-if="stopped">运行已停止。</p>
        <p v-if="reports.length > 1"><strong>{{ summary }}</strong></p>
        <!-- After a run of all samples only the first one that went wrong is spelled out; the rest open on demand. -->
        <component :is="reports.length > 1 && !matches(entry) ? 'details' : 'div'" v-for="entry in reports" :key="entry.index"
          class="run-output" :data-status="entry.result.status" :open="entry === firstWrong || undefined">
          <component :is="reports.length > 1 && !matches(entry) ? 'summary' : 'p'" class="run-head">
            <strong>{{ reports.length > 1 ? `示例 ${entry.index + 1} · ` : '' }}{{ labels[entry.result.status] }}</strong>{{ ' ' }}
            <template v-if="entry.expected !== undefined && entry.result.status === 'ok'">
              <template v-if="lite">{{ matches(entry) ? '✓ 与示例输出一致' : '× 与示例输出不一致' }}</template>
              <AppVerdict v-else :result="matches(entry) ? { state: 'correct', text: '与示例输出一致' } : { state: 'wrong', text: '与示例输出不一致' }" />
            </template>{{ ' ' }}
            <span v-if="entry.result.ms != null" class="muted">{{ entry.result.ms }} ms · {{ engineNames[entry.result.engine] }}</span>
          </component>
          <p v-if="entry.difference">{{ entry.difference }}。</p>
          <p v-if="entry.hint" class="run-hint">{{ entry.hint }}</p>
          <dl v-if="entry.difference" class="trial-comparison">
            <div><dt>期望输出</dt><dd><LiteText v-if="lite" :value="entry.expected || '（无）'" /><pre v-else>{{ entry.expected || '（无）' }}</pre></dd></div>
            <div><dt>实际输出</dt><dd><LiteText v-if="lite" :value="entry.result.stdout || '（无）'" /><pre v-else class="run-stdout">{{ entry.result.stdout || '（无）' }}</pre></dd></div>
          </dl>
          <template v-else-if="reports.length === 1 || !matches(entry)">
            <template v-if="entry.result.stdout">
              <label v-if="lite">运行输出<br><textarea :value="entry.result.stdout" cols="25" rows="3" readonly /></label>
              <pre v-else class="run-stdout">{{ entry.result.stdout }}</pre>
            </template>
            <p v-else-if="entry.result.status === 'ok'">程序没有输出。</p>
          </template>
          <template v-if="entry.result.stderr">
            <label v-if="lite">错误信息<br><textarea :value="entry.result.stderr" cols="25" rows="4" readonly /></label>
            <pre v-else class="run-stderr">{{ entry.result.stderr }}</pre>
          </template>
        </component>
        <EditorButton v-if="wantsFullPython" :lite="lite" @click="useFullPython">改用完整 Python 运行</EditorButton>
      </div>
    </component>
  </div>
</template>
