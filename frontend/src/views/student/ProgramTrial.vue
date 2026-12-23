<script setup lang="ts">
import { computed, defineAsyncComponent, onScopeDispose, ref, watch } from 'vue'
import type { Sample } from '../../app/models'
import { engineNames, needsFullPython, python, type RunResult } from '../../ui/python'
import { useProgramRunner } from '../../ui/python/programRunner'
import { explainRun, firstDifference, fullWidthWarning } from '../../ui/python/trial'
import LiteText from '../../lite/LiteText.vue'

const props = defineProps<{ code: string; samples?: Sample[]; ignoreInputPrompts?: boolean; lite?: boolean; full?: boolean; readonly?: boolean }>()
const AppButton = defineAsyncComponent(() => import('../../ui/components/AppButton.vue'))
const button = computed(() => props.lite ? 'button' : AppButton)
const stdin = ref(props.samples?.[0]?.input ?? '')
const { running, result, engine, run, stop } = useProgramRunner()
if (props.lite && !props.full) engine.value = 'micropython'
const warning = computed(() => fullWidthWarning(props.code))
const labels = { ok: '运行完成', error: '运行出错', timeout: '运行超时', unavailable: '运行环境未就绪' }
const reports = ref<{ result: RunResult; index: number; difference: string; expected?: string; hint: string }[]>([])
const busy = ref(false)
let generation = 0

function invalidate() {
  generation++
  stop()
  reports.value = []
}
watch([() => props.code, () => props.samples, () => props.ignoreInputPrompts, stdin, engine], invalidate, { flush: 'sync', deep: true })
onScopeDispose(invalidate)

async function start(index?: number, all = false) {
  if (busy.value || running.value) return
  if (index != null) stdin.value = props.samples![index]!.input
  const samples = props.samples ?? []
  const at = index ?? samples.findIndex(sample => sample.input === stdin.value)
  const cases = all ? samples.map((_, i) => i) : [at]
  const ticket = ++generation
  reports.value = []
  busy.value = true
  try {
    for (const i of cases) {
      const sample = samples[i]
      await run(props.code, sample?.input ?? stdin.value, props.ignoreInputPrompts)
      if (ticket !== generation || !result.value) return
      const outcome = result.value
      const difference = sample && outcome.status === 'ok' ? firstDifference(outcome.stdout, sample.output) : ''
      reports.value.push({ index: i, result: outcome, expected: sample?.output, difference,
        hint: explainRun(outcome, props.code, Boolean(difference), props.ignoreInputPrompts) })
      if (outcome.status === 'unavailable') break
    }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="program-run" aria-label="运行程序">
    <strong>试运行 Python</strong>
    <p v-if="ignoreInputPrompts">本题忽略 input() 的提示文字。print() 的输出仍须与示例一致。正式评分使用服务器上的 CPython。</p>
    <p v-else>输出要与示例一致。请去掉 input() 里的提示文字，也不要在结果前后加说明。正式评分使用服务器上的 CPython。</p>
    <p v-if="warning && !readonly" class="run-warning" role="alert">{{ warning }}</p>
    <dl v-if="samples?.length" class="program-samples">
      <div v-for="(sample, index) in samples" :key="index">
        <dt>示例 {{ index + 1 }}</dt>
        <dd><span>输入</span><pre v-if="!lite">{{ sample.input || '（无）' }}</pre><LiteText v-else :value="sample.input || '（无）'" /></dd>
        <dd><span>输出</span><pre v-if="!lite">{{ sample.output }}</pre><LiteText v-else :value="sample.output" /></dd>
        <dd><component :is="button" type="button" :disabled="busy" @click="start(index)">用这组运行</component></dd>
      </div>
    </dl>
    <label class="run-input">
      <span>{{ lite && !full ? '运行输入' : '运行时的输入（每行对应一次 input()）' }}</span><br v-if="lite">
      <textarea v-model="stdin" rows="2" cols="25" maxlength="20000" spellcheck="false" />
    </label>
    <label class="run-input">{{ lite && !full ? 'Python 运行环境' : '运行环境' }}
      <select v-model="engine" :disabled="busy">
        <option v-for="(name, value) in engineNames" :key="value" :value="value">{{ name }}</option>
      </select>
    </label>
    <div class="button-row">
      <component :is="button" type="button" :disabled="busy" @click="start()">运行</component>
      <component :is="button" v-if="samples?.length" type="button" :disabled="busy" @click="start(undefined, true)">运行全部示例</component>
      <component :is="button" v-if="busy" type="button" @click="invalidate">停止</component>
      <span v-if="busy" role="status">{{ python.loading ? '正在加载 ' + engineNames[python.loading] : '正在运行…' }}</span>
    </div>
    <div v-for="entry in reports" :key="entry.index" class="run-output" role="status" :data-status="entry.result.status">
      <div class="run-head">
        <strong><template v-if="reports.length > 1">示例 {{ entry.index + 1 }} · </template>{{ labels[entry.result.status] }}</strong>
        <span v-if="entry.result.ms != null" class="muted">{{ entry.result.ms }} ms · {{ engineNames[entry.result.engine] }}</span>
        <span v-if="entry.difference" class="run-warning">与示例输出不一致，{{ entry.difference }}</span>
        <span v-else-if="entry.expected != null && entry.result.status === 'ok'" class="run-match">{{ full ? '与样例输出一致' : '与示例输出一致' }}</span>
      </div>
      <div class="trial-comparison">
        <div v-if="entry.difference">期望输出<pre v-if="!lite">{{ entry.expected || '（无）' }}</pre><LiteText v-else :value="entry.expected || '（无）'" /></div>
        <div>
          <span v-if="entry.difference">实际输出</span>
          <template v-if="entry.result.stdout">
            <label v-if="lite">运行输出<br><textarea :value="entry.result.stdout" cols="25" rows="3" readonly /></label>
            <pre v-else class="run-stdout">{{ entry.result.stdout }}</pre>
          </template>
          <p v-else-if="entry.result.status === 'ok'">程序没有输出。</p>
        </div>
      </div>
      <p v-if="entry.hint">{{ entry.hint }}</p>
      <template v-if="entry.result.stderr">
        <label v-if="lite">错误信息<br><textarea :value="entry.result.stderr" cols="25" rows="4" readonly /></label>
        <pre v-else class="run-stderr">{{ entry.result.stderr }}</pre>
      </template>
      <component :is="button" v-if="needsFullPython(entry.result) || (entry.result.status === 'unavailable' && entry.result.engine === 'micropython')"
        type="button" :disabled="busy" @click="engine = 'pyodide'; start(entry.index < 0 ? undefined : entry.index)">改用完整 Python 运行</component>
    </div>
  </section>
</template>
