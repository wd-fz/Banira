<script setup lang="ts">
import AnswerFeedback from './AnswerFeedback.vue'
import { online } from '../../app/offline'
import { CircleCheck, CloudUpload, FileText, Send } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter } from 'vue-router'
import { useUiController } from '../../app/controller'
import { useResultPoll } from '../../app/useResultPoll'
import { disclosureLabel, retryLabel, answerText, formatDeadline, formatDate, formatScore, hasAnswer, outcome, questionTypes, timeZoneLabel } from '../../app/format'
import type { Answer, Attempt } from '../../app/models'
import { useAppearance } from '../../stores/appearance'
import { token } from '../../ui/motion/tokens'
import { retireLayer } from '../../ui/motion/activity'
import { place, reset, sample, springTo } from '../../ui/motion/spring'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppChip from '../../ui/components/AppChip.vue'
import AppDialog from '../../ui/components/AppDialog.vue'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppProgress from '../../ui/components/AppProgress.vue'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import HtmlFrame from '../../ui/components/HtmlFrame.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import QuestionInput from './QuestionInput.vue'
import RichContent from '../../ui/components/RichContent.vue'
import DraftRecovery from './DraftRecovery.vue'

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
function navStatus(id: string) {
  const item = locked.value.get(id)
  if (retries.value.has(id)) return retries.value.get(id)?.pending ? { icon: '…', text: '判分中' } : { icon: '↻', text: '可再试一次' }
  return item ? outcome(item) : undefined
}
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
        <details v-if="assignment.description" class="assignment-instructions">
          <summary>作业说明</summary>
          <RichContent :value="assignment.description" :format="assignment.descriptionFormat" />
        </details>
        <p v-if="assignment.stoppedAt">教师已停止收题。</p>
        <p v-else>{{ disclosureLabel(assignment.solutionPolicy) }}。<template v-if="assignment.allowRetry">{{ retryLabel(true) }}</template></p>
        <div class="attempt-meta"><AssignmentChip :status="status" /> <span>{{ formatDeadline(assignment.deadlineAt) }} · {{ timeZoneLabel() }}</span></div>
      </template>
      <template v-if="editable && !choosing" #actions>
        <AppButton variant="outlined" :loading="pending && !dialog" :disabled="draft.status === 'saving' || model.submissionRetry || !online"
          @click="draft.status === 'conflict' ? (dialog = 'conflict') : run({ type: 'draft:save', assignmentId: assignment.id })">
          <CloudUpload :size="18" aria-hidden="true" /> {{ draft.status === 'conflict' ? '处理冲突' : '保存草稿' }}
        </AppButton>
        <AppButton :disabled="pending || !online" @click="askSubmit()"><Send :size="18" aria-hidden="true" /> {{ model.submissionRetry ? '重试提交' : '正式提交' }}</AppButton>
      </template>
    </PageHeading>

    <div class="attempt-layout">
      <div class="section-stack">
        <p v-if="checking" class="surface-card" role="status">正在检查首次提交的 Python 程序，判分后自动更新。</p>
        <p v-else-if="retry && editable" class="surface-card" role="status">{{ retry.unavailable ? '首次判分服务暂不可用。' : '第一次作答不正确。' }}可再试一次，按最终得分计分。<span v-if="retry.hint"> 教师提示：{{ retry.hint }}</span></p>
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
              <div class="section-heading">
                <div class="button-row"><AppChip tone="primary">{{ questionTypes[question.type] }}</AppChip><span class="muted">{{ questionIndex + 1 }} / {{ model.questions.length }}</span></div>
                <span class="muted">{{ formatScore(question.maxScoreUnits) }} 分</span>
              </div>
              <div v-if="question.contentFormat === 'markdown'" id="question-title" ref="questionHeading" role="heading" aria-level="2" tabindex="-1">
                <RichContent :value="question.content" format="markdown" />
              </div>
              <h2 v-else id="question-title" ref="questionHeading" tabindex="-1">{{ question.content }}</h2>
              <QuestionInput v-if="editable && !review" :question="question" :value="model.answers[question.id]"
                :disabled="pending || model.submissionRetry" label-id="question-title" @change="change" />
              <p v-else-if="!review" class="saved-answer">{{ answerText(question, model.answers[question.id]) }}</p>
            </div>
          </Transition>
          </div>
          <div v-if="editable && !review && !model.submissionRetry && (model.answers[question.id] != null || cleared[question.id] != null)" class="clear-answer">
            <AppButton variant="text" size="xs" :disabled="pending" @click="resetAnswer">
              {{ model.answers[question.id] == null ? '撤销清空' : '清空作答' }}
            </AppButton>
          </div>
          <div ref="controls" class="question-controls">
            <AppButton variant="outlined" :disabled="questionIndex === 0 || pending" @click="select(questionIndex - 1)">上一题</AppButton>
            <AppButton v-if="editable && !review" :disabled="pending || !online || model.submissionRetry || !hasAnswer(question, model.answers[question.id])"
              @click="askSubmit(question.id)">{{ retry ? '再次提交本题' : '提交本题' }}</AppButton>
            <AppButton variant="tonal" :disabled="questionIndex >= model.questions.length - 1 || pending" @click="select(questionIndex + 1)">下一题</AppButton>
          </div>
        </article>
        <div v-else class="surface-card"><AppEmpty title="暂无题目" /></div>
        <section v-if="question && !choosing && (editable || review)" class="surface-card section-stack">
          <label v-if="assignment.renderer === 'html'">选择要提交或查看的题目
            <select ref="htmlSelector" v-model="questionIndex" :disabled="pending">
              <option v-for="(item, i) in model.questions" :key="item.id" :value="i">第 {{ i + 1 }} 题 · {{ item.content }}{{ locked.has(item.id) ? '（已提交）' : '' }}</option>
            </select>
          </label>
          <div v-if="review" class="section-stack" role="status">
            <strong>第 {{ questionIndex + 1 }} 题已提交，不能修改</strong>
            <AnswerFeedback :entry="review" />
            <div v-if="review.explanation"><strong>解析</strong><RichContent :value="review.explanation" :format="review.explanationFormat" /></div>
            <p v-if="!review.withheld && !review.explanation && review.solution == null">本题未提供公开参考答案或解析。</p>
          </div>
          <div v-else class="section-heading">
            <span>{{ retry ? '再次提交后将锁定本题。' : disclosureLabel(assignment.solutionPolicy) + '。其他题仍可作答。' }}</span>
            <AppButton v-if="assignment.renderer === 'html'" :disabled="pending || !online || model.submissionRetry || !hasAnswer(question, model.answers[question.id])"
              @click="askSubmit(question.id)">{{ retry ? '再次提交本题' : '提交本题' }}</AppButton>
          </div>
        </section>
      </div>
      <aside class="surface-card section-stack progress-card" :class="{ 'show-navigation': showNavigation }" aria-label="作答进度">
        <button type="button" class="progress-toggle" :aria-expanded="showNavigation" @click="showNavigation = !showNavigation">
          <strong>已答 {{ answered }}/{{ model.questions.length }}</strong>
          <span>已提交 {{ locked.size }}</span>
          <span>{{ showNavigation ? '收起' : '展开' }}题号</span>
        </button>
        <div class="section-heading"><h2 id="progress-title"><FileText :size="20" aria-hidden="true" /> 作答进度</h2></div>
        <p>已提交 {{ locked.size }} / {{ model.questions.length }} 题</p>
        <div class="progress-label"><strong>{{ answered }} / {{ model.questions.length }} 题</strong><span>{{ unanswered }} 题未完成</span></div>
        <AppProgress :value="answered" :max="model.questions.length" label="本作业作答进度" />
        <nav v-if="assignment.renderer === 'native' || !editable" class="question-nav" aria-label="题号导航">
          <button v-for="(item, index) in model.questions" :key="item.id" type="button"
            :data-answered="hasAnswer(item, model.answers[item.id])" :aria-current="questionIndex === index ? 'step' : undefined"
            :aria-label="`第 ${index + 1} 题，${navStatus(item.id)?.text ?? (hasAnswer(item, model.answers[item.id]) ? '已作答' : '未完成')}`"
            :disabled="pending" @click="select(index)">{{ index + 1 }}{{ navStatus(item.id)?.icon }}</button>
        </nav>
        <p v-if="editable" class="draft-state" role="status">
          <CircleCheck v-if="draft.status === 'saved'" :size="17" aria-hidden="true" />
          {{ stateLabel }}
        </p>
      </aside>
    </div>

    <AppDialog :open="dialog === 'submit'" @closed="afterSubmitDialog" :title="target ? '确认提交本题' : '确认正式提交'" :busy="pending" @close="close()">
      <p v-if="target">第 {{ targetIndex + 1 }} 题{{ assignment.allowRetry && !retries.has(target) ? '首次答错可再试一次。' : '提交后无法修改。' }}{{ locked.size + 1 === model.questions.length ? '这是最后一题，锁定后将自动交卷。'  : '其他题会保存为草稿。' }}</p>
      <p v-else>{{ unanswered ? `还有 ${unanswered} 题未完成。` : '全部题目已作答。' }}正式提交后无法修改答案。</p>
      <p>{{ disclosureLabel(assignment.solutionPolicy) }}。<template v-if="!target && assignment.allowRetry">交卷后将放弃剩余的重试机会。</template></p>
      <nav v-if="!target && unanswered && !model.submissionRetry" class="question-nav missing-nav" aria-label="跳至未完成的题目">
        <button v-for="index in missing" :key="index" type="button" :aria-label="'跳至第 ' + (index + 1) + ' 题'" :disabled="pending" @click="jump(index)">{{ index + 1 }}</button>
      </nav>
      <AppNotice :error="error" />
      <div class="dialog-actions">
        <AppButton variant="text" :disabled="pending" @click="close()">继续作答</AppButton>
        <AppButton :loading="pending" :disabled="!online" @click="submit">{{ target ? '确认提交本题' : '确认提交' }}</AppButton>
      </div>
    </AppDialog>
    <AppDialog :open="dialog === 'conflict'" title="选择保留的草稿" :busy="pending" @close="close()">
      <template v-if="draft.status === 'conflict'">
        <p>{{ draft.message }}</p>
        <div class="conflict-answers" tabindex="0" aria-label="本机与服务端草稿">
          <div v-for="(item, index) in model.questions" :key="item.id">
            <strong>第 {{ index + 1 }} 题</strong>
            <p>本机：{{ answerText(item, model.answers[item.id]) }}</p>
            <p>服务端：{{ answerText(item, draft.remoteAnswers[item.id]) }}</p>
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
.attempt-meta { display: flex; align-items: center; gap: .65rem; flex-wrap: wrap; margin-top: .65rem; color: var(--app-muted); font-size: .9rem; }
.attempt-layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(180px, 265px); gap: 1rem; align-items: start; }
.banira[data-ui-engine] .question-card { position: relative; isolation: isolate; display: grid; gap: 1.12rem; background: transparent; border-color: transparent; box-shadow: none; }
.question-paper { position: absolute; inset: 0; z-index: -1; pointer-events: none; transform-origin: top; }
.question-viewport { position: relative; overflow: clip; overflow-clip-margin: 3px; }
.question-body { display: grid; min-width: 0; gap: 1.12rem; }
.question-card h2 { font-size: 1.3rem; line-height: 1.55; white-space: pre-wrap; }
.question-controls { display: flex; justify-content: space-between; flex-wrap: wrap; gap: .5rem; margin-top: .55rem; }
.progress-card h2 { display: flex; align-items: center; gap: .45rem; }
.progress-label { display: flex; align-items: baseline; justify-content: space-between; gap: .4rem; }
.progress-label span, .draft-state { color: var(--app-muted); font-size: .88rem; }
.question-nav { display: grid; grid-template-columns: repeat(auto-fill, minmax(38px, 1fr)); gap: .36rem; }
.question-nav button { min-height: 39px; border: 1px solid var(--app-border); border-radius: 11px; color: var(--app-muted); font-weight: 700; }
.question-nav button[data-answered="true"] { background: var(--app-primary-container); color: var(--app-on-primary-container); }
.question-nav button[aria-current] { background: var(--app-primary); color: var(--app-on-primary); }
.draft-state { display: flex; align-items: center; gap: .38rem; }
.saved-answer { white-space: pre-wrap; overflow-wrap: anywhere; color: var(--app-muted); }
.conflict-answers { display: grid; gap: .6rem; max-height: 32vh; overflow: auto; overflow-wrap: anywhere; padding: .5rem; }
@media (max-width: 910px) {
  .attempt-layout { grid-template-columns: minmax(0, 1fr); }
  .progress-card { grid-row: 1; }
}
#question-title, select { scroll-margin-top: 130px; }
.assignment-instructions { margin-top: .45rem; }
.assignment-instructions summary { cursor: pointer; color: var(--app-primary); }
.progress-toggle { display: none; }
.clear-answer { justify-self: end; }
.missing-nav { max-height: 32vh; overflow-y: auto; padding: .25rem; }
@media (max-width: 720px) {
  .banira[data-ui-engine] .attempt-page { gap: .65rem; grid-template-columns: minmax(0, 1fr); }
  .attempt-page :deep(.page-heading) { gap: .5rem; align-items: center; }
  .attempt-page :deep(.page-heading h1) { font-size: 1.2rem; }
  .attempt-page :deep(.heading-symbol), .attempt-page :deep(.back-link) { display: none; }
  .attempt-meta { font-size: .79rem; gap: .4rem; margin-top: .3rem; }
  .attempt-layout { gap: .6rem; }
  .banira[data-ui-engine] .question-card { gap: .6rem; padding: .75rem; grid-template-columns: minmax(0, 1fr); }
  .question-body { gap: .7rem; }
  .question-card h2 { font-size: 1.12rem; line-height: 1.42; }
  .question-card :deep(.choice-list) { gap: .4rem; }
  .question-card :deep(.choice) { min-height: 46px; padding: .48rem .7rem; }
  .question-controls {
    position: sticky; bottom: calc(86px + env(safe-area-inset-bottom)); z-index: 2;
    padding: .35rem 0; margin: 0; background: var(--app-paper); gap: .25rem;
  }
  .question-controls :deep(.app-button) { padding-inline: .6rem; min-width: 0; width: auto; }
  .banira[data-ui-engine] .progress-card {
    position: sticky; top: 55px; z-index: 3; gap: .35rem; padding: .45rem .8rem;
    max-height: 46dvh; overflow: auto; grid-template-columns: minmax(0, 1fr);
  }
  .progress-toggle { display: flex; align-items: center; justify-content: space-between; font-size: .86rem; min-height: 32px; }
  .progress-toggle span:last-child { color: var(--app-primary); }
  .progress-card > :is(.section-heading, .progress-label, p:not(.draft-state)), .progress-card:not(.show-navigation) .question-nav { display: none; }
  .draft-state { font-size: .78rem; }
}
</style>
