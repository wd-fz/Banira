<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onUnmounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter } from 'vue-router'
import { useUiController } from '../app/controller'
import { answerText, assignmentStates, blankLabel, formatDate, formatScore, hasAnswer, questionTypes, timeZoneLabel } from '../app/format'
import type { Answer, Attempt } from '../app/models'
import { online } from '../app/offline'
import { useOperation } from '../app/useOperation'
import DraftRecovery from '../views/student/DraftRecovery.vue'
import LiteNotice from './LiteNotice.vue'
import LiteProgram from './LiteProgram.vue'
import LiteSandbox from './LiteSandbox.vue'
import LiteText from './LiteText.vue'

const props = defineProps<{ model: Attempt }>()
const FullProgram = defineAsyncComponent(() => import('../views/student/FullProgram.vue'))
const controller = useUiController()
const router = useRouter()
const { run, pending, error, notice, clear } = useOperation(controller)
const index = ref(0)
const questionHeading = ref<HTMLElement>()
const confirmation = ref<HTMLElement>()
const confirmSubmit = ref(false)
const submitted = ref(false)

const assignment = computed(() => props.model.assignment)
const draft = computed(() => props.model.draft)
const editable = computed(() => props.model.editable && !submitted.value)
const html = computed(() => assignment.value.renderer === 'html' && editable.value)
const question = computed(() => props.model.questions[index.value])
const value = computed(() => question.value && props.model.answers[question.value.id])
const answers = computed(() => Array.isArray(value.value) ? value.value : [])
const filled = computed(() => value.value && typeof value.value === 'object' && !Array.isArray(value.value) ? value.value : {})
const written = computed({
  get: () => typeof value.value === 'string' ? value.value : '',
  set: change,
})
const answered = computed(() => props.model.questions.filter(item => hasAnswer(item, props.model.answers[item.id])).length)
const dirty = computed(() => editable.value && ['dirty', 'saving', 'error', 'conflict'].includes(draft.value.status))

function permitLeave() {
  return !pending.value && (!dirty.value || window.confirm('有作答尚未同步，确定离开？'))
}
onBeforeRouteLeave(permitLeave)
onBeforeRouteUpdate((to, from) => to.params.id === from.params.id || permitLeave())

function unload(event: BeforeUnloadEvent) {
  if (!dirty.value && !pending.value) return
  event.preventDefault()
  event.returnValue = ''
}
window.addEventListener('beforeunload', unload)
onUnmounted(() => window.removeEventListener('beforeunload', unload))

function change(answer: Answer) {
  if (question.value && editable.value && !pending.value && !props.model.submissionRetry) {
    controller.setAnswer?.(assignment.value.id, question.value.id, answer)
  }
}

function tick(id: string, event: Event) {
  change((event.target as HTMLInputElement).checked ? [...answers.value, id] : answers.value.filter(item => item !== id))
}

function fill(id: string, event: Event) {
  if ((event as InputEvent).isComposing) return
  const value = (event.target as HTMLInputElement).value
  if (value !== filled.value[id]) change({ ...filled.value, [id]: value })
}

async function select(next: number) {
  index.value = next
  await nextTick()
  questionHeading.value?.focus()
}

function editHelp() {
  if (!editable.value || pending.value || draft.value.status === 'conflict' || !online.value) return
  clear()
  confirmSubmit.value = true
  void nextTick(() => confirmation.value?.focus())
}

watch(() => controller.requestSubmit?.value, id => {
  if (id === assignment.value.id) {
    controller.clearSubmitRequest?.()
    editHelp()
  }
})

async function submit() {
  if (await run({ type: 'submit', assignmentId: assignment.value.id })) {
    submitted.value = true
    await router.push({ name: 'student-result', params: { id: assignment.value.id } })
  } else {
    confirmSubmit.value = false
  }
}
</script>

<template>
  <h2>{{ assignment.title }}</h2>
  <p v-if="assignment.description">{{ assignment.description }}</p>
  <p>{{ assignmentStates[assignment.status].label }} · {{ formatDate(assignment.deadlineAt) }} 截止 · {{ timeZoneLabel() }}</p>
  <p v-if="model.questions.length">已答 {{ answered }} / {{ model.questions.length }} 题</p>
  <p v-if="model.submissionRetry" role="status">提交结果待核对，重试会使用同一份答卷。</p>
  <LiteNotice :error="error || (draft.status === 'error' ? draft.message : '')" :notice="notice" />
  <DraftRecovery v-if="draft.status === 'local-conflict'" :assignment-id="assignment.id" :draft="draft" :questions="model.questions" lite />
  <LiteSandbox v-else-if="html" :id="assignment.id" :resource="model.html" :title="assignment.title" can-retry
    :inert="pending || model.submissionRetry || confirmSubmit" @retry="run({ type: 'html:reload', assignmentId: assignment.id })" />
  <template v-else-if="question">
    <label>题号
      <select :value="index" @change="select(Number(($event.target as HTMLSelectElement).value))">
        <option v-for="(item, number) in model.questions" :key="item.id" :value="number">第 {{ number + 1 }} 题</option>
      </select>
    </label>
    <article :key="question.id">
      <h3 ref="questionHeading" tabindex="-1" id="question-title"><LiteText :value="question.content" /></h3>
      <p>{{ questionTypes[question.type] }} · {{ formatScore(question.maxScoreUnits) }} 分</p>
      <fieldset v-if="editable" :disabled="pending || model.submissionRetry || confirmSubmit" aria-labelledby="question-title">
        <template v-if="question.type === 'single_choice' || question.type === 'multiple_choice'">
          <p v-for="option in question.options" :key="option.id">
            <label>
              <input v-if="question.type === 'single_choice'" type="radio" name="answer" :checked="value === option.id" @change="change(option.id)">
              <input v-else type="checkbox" :checked="answers.includes(option.id)" @change="tick(option.id, $event)">
              {{ option.text }}
            </label>
          </p>
        </template>
        <template v-else-if="question.type === 'true_false'">
          <p v-for="choice in [true, false]" :key="String(choice)">
            <label><input type="radio" name="answer" :checked="value === choice" @change="change(choice)"> {{ choice ? '正确' : '错误' }}</label>
          </p>
        </template>
        <template v-else-if="question.type === 'fill_blank'">
          <p v-for="(blank, number) in question.blanks" :key="blank.id">
            <label>{{ blankLabel(blank.label, number) }}<br>
              <input :value="filled[blank.id] ?? ''" maxlength="20000" @input="fill(blank.id, $event)" @compositionend="fill(blank.id, $event)">
            </label>
          </p>
        </template>
        <LiteProgram v-else-if="question.type === 'programming'" :question="question" :value="value" editable @change="change" />
        <FullProgram v-else-if="question.type === 'programming_full'" :question="question" lite
          :model-value="typeof value === 'string' ? value : undefined" @update:model-value="change($event ?? '')" />
        <label v-else>作答内容<br><textarea v-model="written" cols="25" :rows="question.type === 'essay' ? 8 : 4" maxlength="20000"></textarea></label>
        <p v-if="value != null"><button type="button" @click="change(null)">清空作答</button></p>
      </fieldset>
      <LiteProgram v-else-if="question.type === 'programming'" :question="question" :value="value" />
      <p v-else><LiteText :value="answerText(question, value)" /></p>
    </article>
    <p>
      <button type="button" :disabled="index === 0" @click="select(index - 1)">上一题</button>
      <button type="button" :disabled="index >= model.questions.length - 1" @click="select(index + 1)">下一题</button>
    </p>
  </template>
  <p v-else>暂无题目。</p>
  <template v-if="editable && draft.status !== 'local-conflict'">
    <fieldset v-if="draft.status === 'conflict'">
      <legend>草稿冲突</legend>
      <p role="alert">{{ draft.message }}</p>
      <details>
        <summary>比较两份草稿</summary>
        <ol>
          <li v-for="item in model.questions" :key="item.id">
            <LiteText :value="item.content" />
            <p>本机：<LiteText :value="answerText(item, model.answers[item.id])" /></p>
            <p>服务端：<LiteText :value="answerText(item, draft.remoteAnswers[item.id])" /></p>
          </li>
        </ol>
      </details>
      <button type="button" :disabled="pending" @click="run({ type: 'draft:resolve', assignmentId: assignment.id, choice: 'local' })">保留本机作答</button>
      <button type="button" :disabled="pending" @click="run({ type: 'draft:resolve', assignmentId: assignment.id, choice: 'server' })">采用服务端草稿</button>
    </fieldset>
    <fieldset v-else-if="confirmSubmit">
      <legend ref="confirmation" tabindex="-1">确认正式提交</legend>
      <p>还有 {{ model.questions.length - answered }} 题未完成。正式提交后无法修改。</p>
      <button type="button" :disabled="pending || !online" @click="submit">确认提交</button>
      <button type="button" :disabled="pending" @click="confirmSubmit = false">继续作答</button>
    </fieldset>
    <template v-else>
      <p v-if="draft.status !== 'idle'" role="status">
        {{ draft.status === 'saved' ? '草稿已保存' : draft.status === 'saving' ? '正在保存…' : '草稿尚未同步' }}
      </p>
      <p>
        <button type="button" :disabled="pending || draft.status === 'saving' || model.submissionRetry || !online"
          @click="run({ type: 'draft:save', assignmentId: assignment.id })">保存草稿</button>
        <button type="button" :disabled="pending || !online" @click="editHelp">{{ model.submissionRetry ? '重试提交' : '正式提交' }}</button>
      </p>
    </template>
  </template>
</template>
