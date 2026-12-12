<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import type { Question } from '../../app/models'
import { useProgramRunner } from '../../ui/python/programRunner'
import { useTrialOutput } from '../../ui/python/trial'

const AppCodeEditor = defineAsyncComponent(() => import('../../ui/components/AppCodeEditor.vue'))
const AppButton = defineAsyncComponent(() => import('../../ui/components/AppButton.vue'))
const props = defineProps<{ question: Extract<Question, { type: 'programming_full' }>; lite?: boolean; readonly?: boolean }>()
const answer = defineModel<string | undefined>({ required: true })
const code = computed({ get: () => answer.value ?? (props.readonly ? '' : props.question.starterCode), set: value => { answer.value = value } })
const stdin = ref(props.question.samples?.[0]?.input ?? '')
const { running, result, engine, run: execute, stop } = useProgramRunner()
const { begin, visible } = useTrialOutput(running, [() => props.question, code, stdin, engine], stop)
function run() {
  begin()
  void execute(code.value, stdin.value)
}
const expected = computed(() => props.question.samples?.find(item => item.input === stdin.value)?.output)
const normalize = (value: string) => value.replace(/\r\n/g, '\n').split('\n').map(line => line.trimEnd()).join('\n').replace(/\n+$/, '')
const matches = computed(() => visible.value && result.value?.status === 'ok' && expected.value !== undefined
  && normalize(result.value.stdout) === normalize(expected.value))
</script>

<template>
  <div class="program stack">
    <label v-if="lite">Python 代码<br>
      <textarea v-model="code" :readonly="readonly" rows="9" cols="36" maxlength="20000" spellcheck="false" />
    </label>
    <AppCodeEditor v-else v-model="code" label="Python 代码" :readonly="readonly" />
    <dl v-if="question.samples?.length">
      <template v-for="(sample, index) in question.samples" :key="index">
        <dt>样例 {{ index + 1 }}</dt>
        <dd><p>输入</p><pre>{{ sample.input || '（无）' }}</pre><p>输出</p><pre>{{ sample.output }}</pre></dd>
      </template>
    </dl>
    <details v-if="!readonly" class="stack">
      <summary>试运行 Python</summary>
      <p>试运行只使用本次填写的输入。正式评分使用服务器上的 CPython。</p>
      <label>运行时的输入<br><textarea v-model="stdin" rows="2" maxlength="20000" :disabled="running" /></label>
      <label>运行环境
        <select v-model="engine" :disabled="running">
          <option value="micropython">MicroPython</option>
          <option value="pyodide">完整 Python（Pyodide）</option>
        </select>
      </label>
      <div class="button-row">
        <template v-if="lite">
          <button type="button" :disabled="running" @click="run">运行</button>
          <button v-if="running" type="button" @click="stop">停止</button>
        </template>
        <template v-else>
          <AppButton variant="tonal" :loading="running" @click="run">运行</AppButton>
          <AppButton v-if="running" variant="outlined" @click="stop">停止</AppButton>
        </template>
      </div>
      <div v-if="visible && result" role="status">
        <p>{{ { ok: '运行完成', error: '运行出错', timeout: '运行超时', unavailable: '运行环境未就绪' }[result.status] }}
          <span v-if="result.ms != null"> · {{ result.ms }} ms</span>
          <span v-if="matches"> · 与样例输出一致</span>
        </p>
        <pre v-if="result.stdout">{{ result.stdout }}</pre>
        <pre v-if="result.stderr">{{ result.stderr }}</pre>
      </div>
    </details>
  </div>
</template>
