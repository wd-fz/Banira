<script setup lang="ts">
import { CircleCheck, CloudUpload, FileText, Send } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter } from 'vue-router'
import { useUiController } from '../../app/controller'
import { answerText, formatDate, formatScore, hasAnswer, questionTypes, timeZoneLabel } from '../../app/format'
import type { Answer, Attempt } from '../../app/models'
import { useAppearance } from '../../stores/appearance'
import { token } from '../../ui/motion/tokens'
import { beginMotion, retireLayer } from '../../ui/motion/activity'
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

const props = defineProps<{ model: Attempt }>()
const router = useRouter()
const controller = useUiController()
const questionIndex = ref(0)
const questionEntry = ref<'move-forward' | 'move-back'>()
const questionHeading = ref<HTMLElement>()
const card = ref<HTMLElement>()
const paper = ref<HTMLElement>()
const controls = ref<HTMLElement>()
const viewport = ref<HTMLElement>()
const appearance = useAppearance()
const step = computed(() => token(appearance.active.uiEngine, 'spatial', 'default'))
let layout: Animation[] = []
let finishStep: (() => void) | undefined
let sizes = { height: 0, body: 0 }
let origin: typeof sizes | undefined
// Read natural border-box sizes after layout. Starting a question only needs
// a synchronous style sample if a previous FLIP is being interrupted.
watch([paper, viewport, questionHeading], ([surface, body, heading], _, cleanup) => {
  if (!surface || !body || !heading) return
  const observer = new ResizeObserver(entries => {
    for (const entry of entries) {
      const height = entry.borderBoxSize[0]?.blockSize ?? entry.contentRect.height
      if (entry.target === surface) sizes.height = height
      if (entry.target === body) sizes.body = height
    }
    if (!origin || !controls.value) return
    const previous = origin
    origin = undefined
    const timing = { duration: step.value.duration('component'), easing: step.value.easing }
    if (sizes.height && Math.abs(previous.height - sizes.height) > .5) {
      layout.push(surface.animate([{ transform: 'scaleY(' + previous.height / sizes.height + ')' }, { transform: 'none' }], timing))
    }
    const dy = previous.body - sizes.body
    if (Math.abs(dy) > .5) layout.push(controls.value.animate([{ transform: 'translateY(' + dy + 'px)' }, { transform: 'none' }], timing))
  })
  observer.observe(surface, { box: 'border-box' })
  observer.observe(body, { box: 'border-box' })
  cleanup(() => observer.disconnect())
}, { flush: 'post' })
watch(() => appearance.motionEnabled, on => {
  if (!on) { origin = undefined; layout.forEach(animation => animation.cancel()); finishStep?.() }
})
const dialog = ref<'submit' | 'conflict' | 'leave' | null>(null)
const submitted = ref(false)
const { pending, error, notice, run, clear } = useOperation()
const assignment = computed(() => props.model.assignment)
const draft = computed(() => props.model.draft)
const editable = computed(() => props.model.editable && !submitted.value)
const question = computed(() => props.model.questions[questionIndex.value])
const answered = computed(() => props.model.questions.filter(item => hasAnswer(item, props.model.answers[item.id])).length)
const unanswered = computed(() => Math.max(0, props.model.questions.length - answered.value))
const dirty = computed(() => editable.value && ['dirty', 'saving', 'error', 'conflict'].includes(draft.value.status))
const stateLabel = computed(() => {
  switch (draft.value.status) {
    case 'dirty': return '有未同步的修改'
    case 'saving': return '正在保存…'
    case 'saved': return draft.value.savedAt ? `已保存 · ${formatDate(draft.value.savedAt)}` : '草稿已保存'
    case 'conflict': return '草稿有冲突'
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
  finishStep?.()
  layout.forEach(a => a.cancel())
  window.removeEventListener('beforeunload', beforeUnload)
  finishLeave?.(false)
})

function close(leave = false) {
  dialog.value = null
  finishLeave?.(leave)
  finishLeave = undefined
}

async function select(index: number) {
  if (index === questionIndex.value) { questionHeading.value?.focus(); return }
  const animate = appearance.motionEnabled && card.value && sizes.height > 0
  if (animate) {
    origin = { ...sizes }
    if (layout.some(animation => animation.playState === 'running') && paper.value && controls.value) {
      origin.height *= new DOMMatrix(getComputedStyle(paper.value).transform).m22
      origin.body += new DOMMatrix(getComputedStyle(controls.value).transform).m42
    }
  }
  layout.forEach(animation => animation.cancel())
  layout = []
  finishStep?.()
  finishStep = animate ? beginMotion(card.value!) : undefined
  questionEntry.value = index > questionIndex.value ? 'move-forward' : 'move-back'
  questionIndex.value = index
  await nextTick()
  if (index !== questionIndex.value) return
  questionHeading.value?.focus({ preventScroll: true })
}

function change(answer: Answer) {
  if (question.value && editable.value && !props.model.submissionRetry) controller.setAnswer?.(assignment.value.id, question.value.id, answer)
}

function askSubmit() {
  if (!editable.value || pending.value || finishLeave) return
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
  if (!await run({ type: 'submit', assignmentId: assignment.value.id })) {
    if (draft.value.status === 'conflict') dialog.value = 'conflict'
    return
  }
  submitted.value = true
  close()
  await router.push({ name: 'student-result', params: { id: assignment.value.id } })
}

async function resolve(choice: 'local' | 'server') {
  if (await run({ type: 'draft:resolve', assignmentId: assignment.value.id, choice })) close()
}

function setFrame(frame: HTMLIFrameElement | null) {
  controller.setFrame?.(assignment.value.id, frame)
}
</script>

<template>
  <div class="page-stack">
    <PageHeading :assignment="assignment" :title="assignment.title" :description="assignment.description"
      :back="{ to: { name: 'student-assignments' }, label: '我的作业' }">
      <template #summary>
        <div class="attempt-meta"><AssignmentChip :status="assignment.status" /> <span>{{ formatDate(assignment.deadlineAt) }} 截止 · {{ timeZoneLabel() }}</span></div>
      </template>
      <template v-if="editable" #actions>
        <AppButton variant="outlined" :loading="pending && !dialog" :disabled="draft.status === 'saving' || model.submissionRetry"
          @click="draft.status === 'conflict' ? (dialog = 'conflict') : run({ type: 'draft:save', assignmentId: assignment.id })">
          <CloudUpload :size="18" aria-hidden="true" /> {{ draft.status === 'conflict' ? '处理冲突' : '保存草稿' }}
        </AppButton>
        <AppButton :disabled="pending" @click="askSubmit"><Send :size="18" aria-hidden="true" /> {{ model.submissionRetry ? '重试提交' : '正式提交' }}</AppButton>
      </template>
    </PageHeading>

    <div class="attempt-layout">
      <div class="section-stack">
        <AppNotice v-if="!dialog" :notice="notice" :error="error || (draft.status === 'error' || draft.status === 'conflict' ? draft.message : '')" />
        <AppNotice v-if="model.submissionRetry && !dialog">提交结果待核对，重试会使用同一份答卷。</AppNotice>
        <HtmlFrame v-if="assignment.renderer === 'html' && editable" :resource="model.html" :title="assignment.title"
          :busy="pending" :inert="model.submissionRetry" can-retry @frame="setFrame" @retry="run({ type: 'html:reload', assignmentId: assignment.id })" />
        <article v-else-if="question" ref="card" class="surface-card question-card">
          <div ref="paper" class="surface-card question-paper" aria-hidden="true" />
          <div ref="viewport" class="question-viewport" :class="questionEntry">
          <Transition :name="questionEntry" :css="appearance.motionEnabled"
              :duration="{ enter: step.duration('component'), leave: Math.round(step.duration('component') * .7) }"
              @before-leave="el => retireLayer(el as HTMLElement)" @after-enter="finishStep?.()">
            <div :key="question.id" class="question-body">
              <div class="section-heading">
                <div class="button-row"><AppChip tone="primary">{{ questionTypes[question.type] }}</AppChip><span class="muted">{{ questionIndex + 1 }} / {{ model.questions.length }}</span></div>
                <span class="muted">{{ formatScore(question.maxScoreUnits) }} 分</span>
              </div>
              <h2 id="question-title" ref="questionHeading" tabindex="-1">{{ question.content }}</h2>
              <QuestionInput v-if="editable" :question="question" :value="model.answers[question.id]"
                :disabled="pending || model.submissionRetry" label-id="question-title" @change="change" />
              <p v-else class="saved-answer">{{ answerText(question, model.answers[question.id]) }}</p>
            </div>
          </Transition>
          </div>
          <div ref="controls" class="question-controls">
            <AppButton variant="outlined" :disabled="questionIndex === 0 || pending" @click="select(questionIndex - 1)">上一题</AppButton>
            <AppButton v-if="editable && !model.submissionRetry && model.answers[question.id] != null" variant="text" :disabled="pending" @click="change(null)">清空作答</AppButton>
            <AppButton variant="tonal" :disabled="questionIndex >= model.questions.length - 1 || pending" @click="select(questionIndex + 1)">下一题</AppButton>
          </div>
        </article>
        <div v-else class="surface-card"><AppEmpty title="暂无题目" /></div>
      </div>
      <aside class="surface-card section-stack progress-card" aria-labelledby="progress-title">
        <div class="section-heading"><h2 id="progress-title"><FileText :size="20" aria-hidden="true" /> 作答进度</h2></div>
        <div class="progress-label"><strong>{{ answered }} / {{ model.questions.length }} 题</strong><span>{{ unanswered }} 题未完成</span></div>
        <AppProgress :value="answered" :max="model.questions.length" label="本作业作答进度" />
        <nav v-if="assignment.renderer === 'native' || !editable" class="question-nav" aria-label="题号导航">
          <button v-for="(item, index) in model.questions" :key="item.id" type="button"
            :data-answered="hasAnswer(item, model.answers[item.id])" :aria-current="questionIndex === index ? 'step' : undefined"
            :aria-label="`第 ${index + 1} 题，${hasAnswer(item, model.answers[item.id]) ? '已作答' : '未完成'}`"
            :disabled="pending" @click="select(index)">{{ index + 1 }}</button>
        </nav>
        <p v-if="editable" class="draft-state" role="status">
          <CircleCheck v-if="draft.status === 'saved'" :size="17" aria-hidden="true" />
          {{ stateLabel }}
        </p>
      </aside>
    </div>

    <AppDialog :open="dialog === 'submit'" title="确认正式提交" :busy="pending" @close="close()">
      <p>{{ unanswered ? `还有 ${unanswered} 题未完成。` : '全部题目已作答。' }}正式提交后无法修改答案。</p>
      <AppNotice :error="error" />
      <div class="dialog-actions">
        <AppButton variant="text" :disabled="pending" @click="close()">继续作答</AppButton>
        <AppButton :loading="pending" @click="submit">确认提交</AppButton>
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
.banira[data-ui-engine] .question-card { position: relative; isolation: isolate; display: grid; gap: 1.12rem; background: transparent; border-color: transparent; box-shadow: none; backdrop-filter: none; }
.question-paper { position: absolute; inset: 0; z-index: -1; pointer-events: none; transform-origin: top; }
.question-viewport { position: relative; overflow: clip; overflow-clip-margin: 3px; }
.question-viewport.move-back { --question-offset: -22px; }
.question-viewport.move-forward { --question-offset: 22px; }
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
</style>
