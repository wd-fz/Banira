<script setup lang="ts">
import { online } from '../../app/offline'
import { ChevronDown, CircleAlert, CircleCheck, Clock3 } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter } from 'vue-router'
import { useUiController } from '../../app/controller'
import {
  answerText, disclosureLabel, formatDeadline, formatDate, formatScore, hasAnswer, openCell, outcome, questionTypes, retryLabel, timeLeft, timeZoneLabel,
} from '../../app/format'
import type { AnswerCell } from '../../app/format'
import type { Answer, Attempt } from '../../app/models'
import { useAppearance } from '../../stores/appearance'
import { token } from '../../ui/motion/tokens'
import { retireLayer } from '../../ui/motion/activity'
import { place, reset, sample, springTo } from '../../ui/motion/spring'
import { useNow } from '../../app/useNow'
import { useOperation } from '../../app/useOperation'
import { useResultPoll } from '../../app/useResultPoll'
import AppButton from '../../ui/components/AppButton.vue'
import AppDialog from '../../ui/components/AppDialog.vue'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppProgress from '../../ui/components/AppProgress.vue'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import HtmlFrame from '../../ui/components/HtmlFrame.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import RichContent from '../../ui/components/RichContent.vue'
import AnswerCard from './AnswerCard.vue'
import DraftRecovery from './DraftRecovery.vue'
import QuestionInput from './QuestionInput.vue'
import QuestionReview from './QuestionReview.vue'
import RetryNote from './RetryNote.vue'

const props = defineProps<{ model: Attempt }>()
const router = useRouter()
const controller = useUiController()
const questionIndex = ref(0)
const showNavigation = ref(false)
const cleared = ref<Record<string, Answer>>({})
const htmlSelector = ref<HTMLSelectElement>()
const questionEntry = ref<'move-forward' | 'move-back'>()
const questionHeading = ref<HTMLElement>()
const paper = ref<HTMLElement>()
const controls = ref<HTMLElement>()
const appearance = useAppearance()
/*
 * Changing question moves three things on one spring each: the old and new
 * question bodies travel in the direction of the step and cross-fade, the
 * card's paper grows or shrinks to the new height, and the controls follow
 * its lower edge. The old body fades out quickly and the new one starts once
 * it is nearly gone, so two questions never show through each other. A step taken mid-motion carries on from where each part is.
 */
let stepFrom: { height: number; controls: number } | undefined
const offset = () => questionEntry.value === 'move-back' ? -24 : 24
const springs = () => ({
  spatial: token(appearance.active.uiEngine, 'spatial', 'default'),
  effects: token(appearance.active.uiEngine, 'effects', 'default'),
})
function measure() {
  if (!paper.value || !controls.value) return undefined
  const s = sample(paper.value).value, c = sample(controls.value).value
  return { height: paper.value.offsetHeight * s.scale * s.sy, controls: controls.value.offsetTop + c.y }
}
function enterQuestion(element: Element, done: () => void) {
  const body = element as HTMLElement
  const from = stepFrom
  stepFrom = undefined
  if (!from || !appearance.motionEnabled) { done(); return }
  const { spatial, effects } = springs()
  place(body, { x: offset(), opacity: 0 })
  // Fade through: the old question is nearly gone before this one shows.
  const delay = Math.round(token(appearance.active.uiEngine, 'effects', 'fast').natural * .45)
  const jobs = [springTo(body, { x: 0, opacity: 1 }, { spatial, effects, delay, id: 'banira-step-in' })]
  if (paper.value && controls.value) {
    const height = paper.value.offsetHeight, top = controls.value.offsetTop
    if (height && Math.abs(from.height - height) > .5) jobs.push(springTo(paper.value, { sy: 1 }, { from: { sy: from.height / height }, spatial }))
    if (Math.abs(from.controls - top) > .5) jobs.push(springTo(controls.value, { y: 0 }, { from: { y: from.controls - top }, spatial }))
  }
  void Promise.all(jobs).finally(() => { reset(body); done() })
}
function leaveQuestion(element: Element, done: () => void) {
  const body = element as HTMLElement
  retireLayer(body)
  if (!appearance.motionEnabled) { done(); return }
  void springTo(body, { x: -offset() * .6, opacity: 0 }, { spatial: springs().spatial, effects: token(appearance.active.uiEngine, 'effects', 'fast') }).finally(done)
}
watch(() => appearance.motionEnabled, on => {
  if (!on) for (const element of [paper.value, controls.value]) if (element) reset(element)
})
const dialog = ref<'submit' | 'conflict' | 'leave' | null>(null)
const submitted = ref(false)
const target = ref<string>()
const locked = computed(() => new Map(props.model.confirmed?.map(item => [item.question.id, item])))
const review = computed(() => locked.value.get(question.value?.id ?? ''))
const targetIndex = computed(() => props.model.questions.findIndex(item => item.id === target.value))
const { pending, error, notice, run, clear } = useOperation()
const assignment = computed(() => props.model.assignment)
const draft = computed(() => props.model.draft)
const retries = computed(() => new Map(props.model.retries?.map(entry => [entry.questionId, entry])))
const checking = computed(() => Boolean(props.model.retries?.some(entry => entry.pending)))
const retry = computed(() => retries.value.get(question.value?.id ?? ''))
useResultPoll(() => checking.value && props.model.editable && !props.model.submissionRetry
  && draft.value.status === 'saved' ? 'PENDING_JUDGE' : undefined)
const editable = computed(() => props.model.editable && !submitted.value && (!checking.value || props.model.submissionRetry))
const choosing = computed(() => draft.value.status === 'local-conflict')
const question = computed(() => props.model.questions[questionIndex.value])
const missing = computed(() => props.model.questions.flatMap((item, index) =>
  hasAnswer(item, props.model.answers[item.id]) || locked.value.has(item.id) ? [] : [index]))
const unanswered = computed(() => missing.value.length)
const answered = computed(() => props.model.questions.length - unanswered.value)
const last = computed(() => questionIndex.value >= props.model.questions.length - 1)
const navigable = computed(() => assignment.value.renderer === 'native' || !editable.value)
const cells = computed(() => props.model.questions.map((item, index): AnswerCell => {
  const confirmed = locked.value.get(item.id), again = retries.value.get(item.id)
  const cell = (state: AnswerCell['state'], text: string) => ({ index, state, label: `第 ${index + 1} 题，${text}` })
  if (again) return again.pending ? cell('pending', '判分中') : cell('retry', '可再试一次')
  if (!confirmed) return openCell(item, props.model.answers[item.id], index)
  const { state, text } = outcome(confirmed)
  return cell(state, text)
}))
const missingCells = computed(() => missing.value.map((index): AnswerCell => ({ ...cells.value[index]!, label: `跳至第 ${index + 1} 题` })))
const now = useNow()
const left = computed(() => editable.value ? timeLeft(assignment.value.deadlineAt, now.value) : '')
/** What handing in this question alone does, said beside its button. */
const confirmHint = computed(() => retry.value ? '再次提交后将锁定本题。'
  : assignment.value.allowRetry ? '第一次答错可再试一次，其他题仍可作答。' : '提交本题后不能再修改，其他题仍可作答。')
// Two drafts of a long paper usually differ in a question or two: compare only those.
const differing = computed(() => {
  const state = draft.value
  if (state.status !== 'conflict') return []
  return props.model.questions.flatMap((item, index) => {
    const local = answerText(item, props.model.answers[item.id]), remote = answerText(item, state.remoteAnswers[item.id])
    return local === remote ? [] : [{ id: item.id, index, local, remote }]
  })
})
const status = computed(() => assignment.value.status === 'NOT_STARTED' && (locked.value.size || draft.value.status === 'saved')
  ? 'IN_PROGRESS' : assignment.value.status)
const dirty = computed(() => editable.value && ['dirty', 'saving', 'error', 'conflict'].includes(draft.value.status))
const stateLabel = computed(() => {
  switch (draft.value.status) {
    case 'dirty': return '有未同步的修改'
    case 'saving': return '正在保存…'
    case 'saved': return draft.value.savedAt ? `已保存 · ${formatDate(draft.value.savedAt)}` : '草稿已保存'
    case 'conflict': return '草稿有冲突'
    case 'local-conflict': return '请选择一份本机草稿'
    case 'error': return '保存失败'
    default: return '暂无草稿'
  }
})

let finishLeave: ((value: boolean) => void) | undefined
function guard() {
  if (!controller.viewer.value) return true
  if (pending.value) return false
  if (!dirty.value) return true
  if (finishLeave) return false
  dialog.value = 'leave'
  return new Promise<boolean>(resolve => { finishLeave = resolve })
}
onBeforeRouteLeave(guard)
onBeforeRouteUpdate((to, from) => to.params.id === from.params.id || guard())

function beforeUnload(event: BeforeUnloadEvent) {
  if (!dirty.value && !pending.value) return
  event.preventDefault()
  event.returnValue = ''
}
window.addEventListener('beforeunload', beforeUnload)
onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', beforeUnload)
  finishLeave?.(false)
})

function close(leave = false) {
  dialog.value = null
  finishLeave?.(leave)
  finishLeave = undefined
}

async function select(index: number) {
  showNavigation.value = false
  if (index !== questionIndex.value) {
    stepFrom = appearance.motionEnabled ? measure() : undefined
    questionEntry.value = index > questionIndex.value ? 'move-forward' : 'move-back'
    questionIndex.value = index
  }
  await nextTick()
  if (index !== questionIndex.value) return
  const focus = questionHeading.value ?? htmlSelector.value
  focus?.focus({ preventScroll: true })
  if (focus && (focus.getBoundingClientRect().top < 120 || focus.getBoundingClientRect().bottom > window.innerHeight - 150))
    focus.scrollIntoView({ block: 'start' })
}

let jumpTo: number | undefined
function jump(index: number) {
  jumpTo = index
  close()
}
function afterSubmitDialog() {
  if (jumpTo != null) void select(jumpTo)
  jumpTo = undefined
}

function resetAnswer() {
  if (!question.value) return
  const id = question.value.id
  const previous = props.model.answers[id]
  if (previous != null) {
    cleared.value[id] = previous
    change(null)
  } else if (cleared.value[id] != null) {
    change(cleared.value[id])
  }
}

function change(answer: Answer) {
  if (!question.value || !editable.value || review.value || pending.value || props.model.submissionRetry) return
  if (answer != null) delete cleared.value[question.value.id]
  controller.setAnswer?.(assignment.value.id, question.value.id, answer)
}

function askSubmit(id?: string) {
  target.value = props.model.retryQuestion ?? id
  if (!editable.value || choosing.value || pending.value || finishLeave || !online.value) return
  clear()
  dialog.value = draft.value.status === 'conflict' ? 'conflict' : 'submit'
}

watch(() => controller.requestSubmit?.value, id => {
  if (id === assignment.value.id) {
    controller.clearSubmitRequest?.()
    askSubmit()
  }
})

async function submit() {
  if (!editable.value) return
  const result = await run({ type: 'submit', assignmentId: assignment.value.id, questionId: target.value })
  if (!result) {
    if (draft.value.status === 'conflict') dialog.value = 'conflict'
    else if (!props.model.submissionRetry) dialog.value = null
    return
  }
  if (result.partial) {
    close()
    if (targetIndex.value >= 0) await select(targetIndex.value)
    return
  }
  submitted.value = true
  close()
  await router.push({ name: 'student-result', params: { id: assignment.value.id } })
}

async function resolve(choice: 'local' | 'server') {
  const resolved = await run({ type: 'draft:resolve', assignmentId: assignment.value.id, choice })
  if (resolved) close()
  else if (draft.value.status !== 'conflict') dialog.value = null
}

function setFrame(frame: HTMLIFrameElement | null) {
  controller.setFrame?.(assignment.value.id, frame)
}
</script>

<template>
  <div class="page-stack attempt-page">
    <PageHeading :assignment="assignment" :title="assignment.title"
      :back="{ to: { name: 'student-assignments' }, label: '我的作业' }">
      <template #summary>
        <div class="meta-line attempt-meta">
          <AssignmentChip :status="status" />
          <span>{{ assignment.stoppedAt ? '教师已停止收题' : formatDeadline(assignment.deadlineAt) }}</span>
          <span v-if="left" class="due-soon"><Clock3 :size="15" aria-hidden="true" />{{ left }}</span>
          <span v-if="assignment.deadlineAt && !assignment.stoppedAt" class="time-zone">{{ timeZoneLabel() }}</span>
          <span v-if="!assignment.stoppedAt">{{ disclosureLabel(assignment.solutionPolicy) }}</span>
        </div>
        <p v-if="assignment.allowRetry && !assignment.stoppedAt" class="attempt-rules">{{ retryLabel(true) }}</p>
        <details v-if="assignment.description" class="assignment-instructions">
          <summary>作业说明</summary>
          <RichContent :value="assignment.description" :format="assignment.descriptionFormat" />
        </details>
      </template>
    </PageHeading>

    <div class="answering">
      <div class="section-stack">
        <AppNotice v-if="checking">正在检查首次提交的 Python 程序，判分后自动更新。</AppNotice>
        <AppNotice v-if="!dialog" :notice="notice" :error="error || (draft.status === 'error' || draft.status === 'conflict' ? draft.message : '')" />
        <AppNotice v-if="model.submissionRetry && !dialog">提交结果待核对，重试会使用同一份答卷。</AppNotice>
        <DraftRecovery v-if="draft.status === 'local-conflict'" :assignment-id="assignment.id" :draft="draft" :questions="model.questions" />
        <HtmlFrame v-else-if="assignment.renderer === 'html' && editable" :resource="model.html" :title="assignment.title"
          :busy="pending" :inert="model.submissionRetry" can-retry @frame="setFrame" @retry="run({ type: 'html:reload', assignmentId: assignment.id })" />
        <article v-else-if="question" class="surface-card question-card">
          <div ref="paper" class="surface-card question-paper" aria-hidden="true" />
          <div class="question-viewport">
          <Transition :css="false" @enter="enterQuestion" @leave="leaveQuestion">
            <div :key="question.id" class="question-body">
              <div class="question-head">
                <strong>{{ questionTypes[question.type] }}</strong>
                <span>{{ questionIndex + 1 }} / {{ model.questions.length }}</span>
                <span v-if="question.type === 'multiple_choice'">全部选对才得分</span>
                <span class="question-points">{{ formatScore(question.maxScoreUnits) }} 分</span>
              </div>
              <div v-if="question.contentFormat === 'markdown'" id="question-title" ref="questionHeading" role="heading" aria-level="2" tabindex="-1">
                <RichContent :value="question.content" format="markdown" />
              </div>
              <h2 v-else id="question-title" ref="questionHeading" tabindex="-1">{{ question.content }}</h2>
              <template v-if="review">
                <QuestionReview :entry="review" />
                <p v-if="!review.withheld && review.solution == null && !review.explanation" class="muted">本题未提供公开参考答案或解析。</p>
              </template>
              <template v-else-if="editable">
                <RetryNote v-if="retry && !checking" :retry="retry" />
                <QuestionInput :question="question" :value="model.answers[question.id]"
                  :disabled="pending || model.submissionRetry" label-id="question-title" @change="change" />
              </template>
              <QuestionReview v-else :entry="{ question, answer: model.answers[question.id] ?? null }" />
            </div>
          </Transition>
          </div>
          <p v-if="review" class="question-hint" role="status">第 {{ questionIndex + 1 }} 题已提交，不能修改。</p>
          <div v-else-if="editable && !model.submissionRetry" class="question-foot">
            <p class="question-hint">{{ confirmHint }}</p>
            <AppButton v-if="model.answers[question.id] != null || cleared[question.id] != null" variant="text" size="xs" :disabled="pending" @click="resetAnswer">
              {{ model.answers[question.id] == null ? '撤销清空' : '清空作答' }}
            </AppButton>
          </div>
          <div ref="controls" class="question-controls">
            <AppButton variant="outlined" :disabled="questionIndex === 0 || pending" @click="select(questionIndex - 1)">上一题</AppButton>
            <AppButton v-if="editable && !review" variant="tonal" :disabled="pending || !online || model.submissionRetry || !hasAnswer(question, model.answers[question.id])"
              @click="askSubmit(question.id)">{{ retry ? '再次提交本题' : '提交本题' }}</AppButton>
            <AppButton v-if="last && editable" :disabled="pending || !online" @click="askSubmit()">检查并提交</AppButton>
            <AppButton v-else :disabled="last || pending" @click="select(questionIndex + 1)">下一题</AppButton>
          </div>
        </article>
        <div v-else class="surface-card"><AppEmpty title="暂无题目" /></div>
        <section v-if="question && !choosing && assignment.renderer === 'html' && editable" class="surface-card section-stack">
          <label class="app-field"><span class="app-field-label">选择要提交或查看的题目</span>
            <select ref="htmlSelector" v-model="questionIndex" :disabled="pending">
              <option v-for="(item, i) in model.questions" :key="item.id" :value="i">第 {{ i + 1 }} 题 · {{ item.content }}{{ locked.has(item.id) ? '（已提交）' : '' }}</option>
            </select>
          </label>
          <template v-if="review">
            <p role="status">第 {{ questionIndex + 1 }} 题已提交，不能修改。</p>
            <QuestionReview :entry="review" />
          </template>
          <RetryNote v-else-if="retry && !checking" :retry="retry" />
          <div v-if="!review" class="section-heading">
            <p class="question-hint">{{ confirmHint }}</p>
            <AppButton variant="tonal" :disabled="pending || !online || model.submissionRetry || !hasAnswer(question, model.answers[question.id])"
              @click="askSubmit(question.id)">{{ retry ? '再次提交本题' : '提交本题' }}</AppButton>
          </div>
        </section>
      </div>
      <aside class="surface-card answer-panel" :data-expanded="showNavigation || undefined" aria-label="答题卡">
        <div class="panel-summary"><h2>答题卡</h2><span>已答 {{ answered }} / {{ model.questions.length }}</span></div>
        <button v-if="navigable" type="button" class="panel-toggle" :aria-expanded="showNavigation" @click="showNavigation = !showNavigation">
          <strong>已答 {{ answered }}/{{ model.questions.length }}</strong>
          <span>{{ showNavigation ? '收起' : '展开' }}答题卡<ChevronDown class="toggle-mark" :size="15" aria-hidden="true" /></span>
        </button>
        <AppProgress :value="answered" :max="model.questions.length" label="本作业作答进度" />
        <AnswerCard v-if="navigable" :cells="cells" :current="questionIndex" label="题号导航" :disabled="pending" @select="select" />
        <p v-if="editable" class="draft-state" role="status" :data-saved="draft.status === 'saved' || undefined"
          :data-failed="draft.status === 'error' || draft.status === 'conflict' || undefined">
          <CircleCheck v-if="draft.status === 'saved'" :size="16" aria-hidden="true" />
          <CircleAlert v-else-if="draft.status === 'error' || draft.status === 'conflict'" :size="16" aria-hidden="true" />
          {{ stateLabel }}
        </p>
        <div v-if="editable && !choosing" class="panel-actions">
          <AppButton variant="outlined" :loading="pending && !dialog" :disabled="draft.status === 'saving' || model.submissionRetry || !online"
            @click="draft.status === 'conflict' ? (dialog = 'conflict') : run({ type: 'draft:save', assignmentId: assignment.id })">
            {{ draft.status === 'conflict' ? '处理冲突' : '保存草稿' }}
          </AppButton>
          <AppButton :disabled="pending || !online" @click="askSubmit()">{{ model.submissionRetry ? '重试提交' : '正式提交' }}</AppButton>
        </div>
      </aside>
    </div>

    <AppDialog :open="dialog === 'submit'" @closed="afterSubmitDialog" :title="target ? '确认提交本题' : '确认正式提交'" :busy="pending" @close="close()">
      <p v-if="target">第 {{ targetIndex + 1 }} 题{{ assignment.allowRetry && !retries.has(target) ? '首次答错可再试一次。' : '提交后无法修改。' }}{{ locked.size + 1 === model.questions.length ? '这是最后一题，锁定后将自动交卷。' : '其他题会保存为草稿。' }}</p>
      <p v-else>{{ unanswered ? `还有 ${unanswered} 题未完成。` : '全部题目已作答。' }}正式提交后无法修改答案。</p>
      <p class="muted">{{ disclosureLabel(assignment.solutionPolicy) }}。<template v-if="!target && assignment.allowRetry">交卷后将放弃剩余的重试机会。</template></p>
      <AnswerCard v-if="!target && unanswered && !model.submissionRetry" class="missing-card" :cells="missingCells"
        label="跳至未完成的题目" :disabled="pending" @select="jump" />
      <AppNotice :error="error" />
      <div class="dialog-actions">
        <AppButton variant="text" :disabled="pending" @click="close()">继续作答</AppButton>
        <AppButton :loading="pending" :disabled="!online" @click="submit">{{ target ? '确认提交本题' : '确认提交' }}</AppButton>
      </div>
    </AppDialog>
    <AppDialog :open="dialog === 'conflict'" title="选择保留的草稿" :busy="pending" @close="close()">
      <template v-if="draft.status === 'conflict'">
        <p>{{ draft.message }}</p>
        <div class="conflict-answers" tabindex="0" role="region" aria-label="本机与服务端草稿">
          <p v-if="!differing.length" class="muted">两份草稿的答案相同。</p>
          <div v-for="item in differing" :key="item.id">
            <strong>第 {{ item.index + 1 }} 题</strong>
            <p>本机：{{ item.local }}</p>
            <p>服务端：{{ item.remote }}</p>
          </div>
        </div>
      </template>
      <AppNotice :error="error" />
      <div class="dialog-actions">
        <AppButton variant="outlined" :disabled="pending" @click="resolve('server')">采用服务端草稿</AppButton>
        <AppButton :loading="pending" @click="resolve('local')">保留本机作答</AppButton>
      </div>
    </AppDialog>
    <AppDialog :open="dialog === 'leave'" title="离开作答页面？" @close="close()">
      <p>有修改尚未同步。离开时，这些修改可能丢失。</p>
      <div class="dialog-actions">
        <AppButton variant="text" @click="close()">继续作答</AppButton>
        <AppButton color="error" @click="close(true)">离开页面</AppButton>
      </div>
    </AppDialog>
  </div>
</template>

<style scoped>
/* The card itself is clear: .question-paper is its painted surface, so its height can follow a spring. */
.banira[data-ui-engine] .question-card { position: relative; isolation: isolate; display: grid; grid-template-columns: minmax(0, 1fr); gap: 1.1rem; padding-bottom: 0; background: transparent; border-color: transparent; box-shadow: none; }
.question-paper { position: absolute; inset: 0 0 60px; z-index: -1; pointer-events: none; transform-origin: top; }
.question-controls { margin-inline: calc(-1 * clamp(16px, 1.8vw, 22px)); }
.question-viewport { position: relative; overflow: clip; overflow-clip-margin: 3px; }
.question-foot { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .2rem .75rem; min-height: 32px; }
.attempt-rules { font-size: .9rem; }
.toggle-mark { display: inline-block; vertical-align: -.2em; }
.answer-panel[data-expanded] .toggle-mark { transform: rotate(180deg); }
.missing-card { max-height: 32vh; overflow-y: auto; padding: 3px; }
.conflict-answers { display: grid; gap: .75rem; max-height: 32vh; overflow: auto; overflow-wrap: anywhere; white-space: pre-wrap; padding: .5rem; }
.assignment-instructions { margin-top: .35rem; }
.assignment-instructions summary { width: fit-content; cursor: pointer; color: var(--app-primary); font-size: .92rem; }
select { scroll-margin-top: 130px; }
@media (max-width: 720px) {
  .banira[data-ui-engine] .attempt-page { gap: .75rem; }
  .attempt-page :deep(.heading-symbol) { display: none; }
  /* A phone keeps its own time right; a desktop in a computer room may not. */
  .time-zone { display: none; }
  .banira[data-ui-engine] .attempt-page :deep(.page-heading h1) { font-size: 1.25rem; }
  .banira[data-ui-engine] .question-card { gap: .8rem; }
  .question-paper { bottom: 72px; }
}
</style>
