<script setup lang="ts">
import AnswerFeedback from '../views/student/AnswerFeedback.vue'
import { fullWidthWarning } from '../ui/python/trial'
import { computed, defineAsyncComponent, nextTick, onUnmounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter } from 'vue-router'
import { useUiController } from '../app/controller'
import { useResultPoll } from '../app/useResultPoll'
import { disclosureLabel, retryLabel, answerText, assignmentStates, blankLabel, formatDeadline, formatScore, hasAnswer, optionLabel, questionTypes, timeZoneLabel } from '../app/format'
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
const target = ref<string>()
const locked = computed(() => new Map(props.model.confirmed?.map(item => [item.question.id, item])))
const review = computed(() => locked.value.get(question.value?.id ?? ''))

const assignment = computed(() => props.model.assignment)
const draft = computed(() => props.model.draft)
const retries = computed(() => new Map(props.model.retries?.map(entry => [entry.questionId, entry])))
const checking = computed(() => Boolean(props.model.retries?.some(entry => entry.pending)))
const retry = computed(() => retries.value.get(question.value?.id ?? ''))
useResultPoll(() => checking.value && props.model.editable && !props.model.submissionRetry
  && draft.value.status === 'saved' ? 'PENDING_JUDGE' : undefined)
const editable = computed(() => props.model.editable && !submitted.value && (!checking.value || props.model.submissionRetry))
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
  if (!controller.viewer.value) return true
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
  if (question.value && editable.value && !review.value && !pending.value && !props.model.submissionRetry) {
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

function editHelp(id?: string) {
  target.value = props.model.retryQuestion ?? id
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
  const result = await run({ type: 'submit', assignmentId: assignment.value.id, questionId: target.value })
  if (result?.partial) {
    confirmSubmit.value = false
    const current = props.model.questions.findIndex(item => item.id === target.value)
    if (current >= 0) await select(current)
  } else if (result) {
    submitted.value = true
    await router.push({ name: 'student-result', params: { id: assignment.value.id } })
  } else {
    confirmSubmit.value = false
  }
}
</script>

<template>
  <h2>{{ assignment.title }}</h2>
  <p v-if="assignment.stoppedAt">教师已停止收题。</p>
  <p>{{ disclosureLabel(assignment.solutionPolicy) }}。<template v-if="assignment.allowRetry">{{ retryLabel(true) }}</template></p>
  <p v-if="checking" role="status">正在检查首次提交的 Python 程序，判分后自动更新。</p>
  <p v-else-if="retry && editable" role="status">{{ retry.unavailable ? '首次判分服务暂不可用。' : '第一次作答不正确。' }}可再试一次，按最终得分计分。<span v-if="retry.hint"> 教师提示：{{ retry.hint }}</span></p>
  <p v-if="assignment.description">{{ assignment.description }}</p>
  <p>{{ assignmentStates[assignment.status === 'NOT_STARTED' && (locked.size || draft.status === 'saved') ? 'IN_PROGRESS' : assignment.status].label }} · {{ formatDeadline(assignment.deadlineAt) }} · {{ timeZoneLabel() }}</p>
  <p v-if="model.questions.length">已答 {{ answered }} / {{ model.questions.length }} 题</p>
  <p>已提交 {{ locked.size }} / {{ model.questions.length }} 题</p>
  <p v-if="model.submissionRetry" role="status">提交结果待核对，重试会使用同一份答卷。</p>
  <LiteNotice :error="error || (draft.status === 'error' ? draft.message : '')" :notice="notice" />
  <DraftRecovery v-if="draft.status === 'local-conflict'" :assignment-id="assignment.id" :draft="draft" :questions="model.questions" lite />
  <LiteSandbox v-else-if="html" :id="assignment.id" :resource="model.html" :title="assignment.title" can-retry
    :inert="pending || model.submissionRetry || confirmSubmit" @retry="run({ type: 'html:reload', assignmentId: assignment.id })" />
  <template v-else-if="question">
    <label>题号
      <select :value="index" @change="select(Number(($event.target as HTMLSelectElement).value))">
        <option v-for="(item, number) in model.questions" :key="item.id" :value="number">第 {{ number + 1 }} 题{{ retries.has(item.id) ? '（' + (checking ? '判分中' : '可再试一次') + '）' : locked.has(item.id) ? '（已提交）' : '' }}</option>
      </select>
    </label>
    <article :key="question.id">
      <h3 ref="questionHeading" tabindex="-1" id="question-title"><LiteText :value="question.content" /></h3>
      <p>{{ questionTypes[question.type] }} · {{ formatScore(question.maxScoreUnits) }} 分</p>
      <fieldset v-if="editable && !review" :disabled="pending || model.submissionRetry || confirmSubmit" aria-labelledby="question-title">
        <template v-if="question.type === 'single_choice' || question.type === 'multiple_choice'">
          <p v-for="(option, optionIndex) in question.options" :key="option.id">
            <label>
              <input v-if="question.type === 'single_choice'" type="radio" name="answer" :checked="value === option.id" @change="change(option.id)">
              <input v-else type="checkbox" :checked="answers.includes(option.id)" @change="tick(option.id, $event)">
              {{ optionLabel(optionIndex) }}. {{ option.text }}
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
            </label><span v-if="fullWidthWarning(filled[blank.id] ?? '')" role="alert">{{ fullWidthWarning(filled[blank.id] ?? '') }}</span>
          </p>
        </template>
        <LiteProgram v-else-if="question.type === 'programming'" :question="question" :value="value" editable @change="change" />
        <FullProgram v-else-if="question.type === 'programming_full'" :question="question" lite
          :model-value="typeof value === 'string' ? value : undefined" @update:model-value="change($event ?? '')" />
        <label v-else>作答内容<br><textarea v-model="written" cols="25" :rows="question.type === 'essay' ? 8 : 4" maxlength="20000"></textarea></label>
        <p v-if="value != null"><button type="button" @click="change(null)">清空作答</button></p>
      </fieldset>
      <LiteProgram v-else-if="question.type === 'programming'" :question="question" :value="value" />
      <p v-else-if="!review"><LiteText :value="answerText(question, value)" /></p>
    </article>
    <p>
      <button type="button" :disabled="index === 0" @click="select(index - 1)">上一题</button>
      <button type="button" :disabled="index >= model.questions.length - 1" @click="select(index + 1)">下一题</button>
    </p>
  </template>
  <p v-else>暂无题目。</p>
  <template v-if="question && draft.status !== 'local-conflict'">
    <label v-if="html">选择要提交或查看的题目
      <select v-model="index" :disabled="pending || confirmSubmit">
        <option v-for="(item, i) in model.questions" :key="item.id" :value="i">第 {{ i + 1 }} 题{{ retries.has(item.id) ? '（' + (checking ? '判分中' : '可再试一次') + '）' : locked.has(item.id) ? '（已提交）' : '' }}</option>
      </select>
    </label>
    <p v-if="html"><LiteText :value="question.content" /></p>
    <div v-if="review" role="status">
      <strong>第 {{ index + 1 }} 题已提交，不能修改</strong>
      <AnswerFeedback :entry="review" lite :program-shown="!html && question.type === 'programming'" />
      <p v-if="review.explanation">解析　<LiteText :value="review.explanation" /></p>
      <p v-if="!review.withheld && !review.explanation && review.solution == null">本题未提供公开参考答案或解析。</p>
    </div>
    <p v-else-if="editable && !confirmSubmit">
      <button type="button" :disabled="pending || model.submissionRetry || !online || draft.status === 'conflict' || !hasAnswer(question, value)"
        @click="editHelp(question.id)">{{ retry ? '再次提交本题' : '提交本题' }}</button> {{ retry ? '再次提交后将锁定本题。' : disclosureLabel(assignment.solutionPolicy) + '。其他题仍可作答。' }}
    </p>
  </template>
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
      <legend ref="confirmation" tabindex="-1">{{ target ? '确认提交本题' : '确认正式提交' }}</legend>
      <p v-if="target">第 {{ model.questions.findIndex(item => item.id === target) + 1 }} 题{{ assignment.allowRetry && !retries.has(target) ? '首次答错可再试一次。' : '提交后无法修改。' }}{{ locked.size + 1 === model.questions.length ? '这是最后一题，锁定后将自动交卷。'  : '其他题会保存为草稿。' }}</p>
      <p v-else>还有 {{ model.questions.length - answered }} 题未完成。正式提交后无法修改。</p>
      <p>{{ disclosureLabel(assignment.solutionPolicy) }}。<template v-if="!target && assignment.allowRetry">交卷后将放弃剩余的重试机会。</template></p>
      <button type="button" :disabled="pending || !online" @click="submit">{{ target ? '确认提交本题' : '确认提交' }}</button>
      <button type="button" :disabled="pending" @click="confirmSubmit = false">继续作答</button>
    </fieldset>
    <template v-else>
      <p v-if="draft.status !== 'idle'" role="status">
        {{ draft.status === 'saved' ? '草稿已保存' : draft.status === 'saving' ? '正在保存…' : '草稿尚未同步' }}
      </p>
      <p>
        <button type="button" :disabled="pending || draft.status === 'saving' || model.submissionRetry || !online"
          @click="run({ type: 'draft:save', assignmentId: assignment.id })">保存草稿</button>
        <button type="button" :disabled="pending || !online" @click="editHelp()">{{ model.submissionRetry ? '重试提交' : '正式提交' }}</button>
      </p>
    </template>
  </template>
</template>
