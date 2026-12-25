<script setup lang="ts">
import { computed, defineAsyncComponent, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useUiController, type UiAction } from '../../app/controller'
import { answerText, blankLabel, formatScore, hasAnswer, optionLabel, outcome, questionTypes } from '../../app/format'
import { clockText, quizStateName, type LiveQuizState, type QuizAction } from '../../app/live'
import type { Answer, AnswerReview, Question } from '../../app/models'
import { online } from '../../app/offline'
import { usePageRefresh } from '../../app/usePageRefresh'
import { useOperation } from '../../app/useOperation'
import LiteQuestionInput from '../../lite/LiteQuestionInput.vue'
import EditorButton from '../teacher/editor/EditorButton.vue'
import EditorField from '../teacher/editor/EditorField.vue'
import LiveChoices from './LiveChoices.vue'
import QuizReport from './QuizReport.vue'

const props = defineProps<{ model: LiveQuizState; lite?: boolean }>()
if (!props.lite) void import('./classroom.css')
const AnswerFeedback = defineAsyncComponent(() => import('../student/AnswerFeedback.vue'))
const AppVerdict = defineAsyncComponent(() => import('../../ui/components/AppVerdict.vue'))
const RichContent = defineAsyncComponent(() => import('../../ui/components/RichContent.vue'))
const QuestionInput = defineAsyncComponent(() => import('../student/QuestionInput.vue'))
const ResultSheet = defineAsyncComponent(() => import('../student/ResultSheet.vue'))
const route = useRoute()
const { demo } = useUiController()
const teacher = computed(() => route.meta.role === 'teacher')
const projection = computed(() => route.name === 'teacher-live-projection')
const ms = ref(Date.now())
const offset = ref(0)
const timer = window.setInterval(() => { ms.value = Date.now() }, 250)
let settled = 0
onUnmounted(() => {
  window.clearInterval(timer)
  window.clearTimeout(settled)
})
watch(() => props.model.serverNow, next => { offset.value = Date.parse(next) - Date.now() }, { immediate: true })
const round = computed(() => props.model.round)
const seconds = computed(() => round.value ? Math.max(0, Math.ceil((Date.parse(round.value.closesAt) - ms.value - offset.value) / 1000)) : 0)
const open = computed(() => round.value?.state === 'OPEN' && seconds.value > 0)
const { disconnected, refresh } = usePageRefresh(
  () => props.model.state !== 'CANCELLED' && (projection.value || props.model.state !== 'ENDED'),
  () => props.model.state === 'ACTIVE' || props.model.state === 'LOBBY',
)
const { run, pending, error, code, clear } = useOperation()
const answer = ref<Answer>(null)
const revision = ref(0)
const answering = computed(() => !teacher.value && props.model.joined && open.value && (props.model.allowChanges || !revision.value))
const dirty = ref(false)
const conflict = ref(false)
const duration = ref('')
type AnswerRequest = Extract<UiAction, { type: 'live:answer' }>
const snapshot = ref<AnswerRequest>()
watch(() => round.value?.id, () => {
  answer.value = round.value?.receipt?.answer ?? null
  revision.value = round.value?.receipt?.revision ?? 0
  dirty.value = false
  conflict.value = false
  snapshot.value = undefined
  clear()
}, { immediate: true })
watch(() => round.value?.receipt?.revision, value => {
  if (value !== undefined && value > revision.value && !snapshot.value) {
    if (dirty.value) conflict.value = true
    else restoreLatest()
  }
})

// Choice text is already rendered as rich content, so repeat only the labels here.
function liveAnswer(question: Question, value: Answer) {
  if (!('options' in question)) return answerText(question, value)
  const ids = Array.isArray(value) ? value : [value]
  return question.options.flatMap((option, index) => ids.includes(option.id) ? [optionLabel(index)] : []).join('、') || '未作答'
}

const attendance = computed(() => `${props.model.joinedCount} / ${props.model.audienceCount} 人已加入`)
/** On the styled page a student reads the result on the options themselves. */
const own = computed((): AnswerReview | undefined => {
  const item = round.value
  if (!item || props.lite || teacher.value) return undefined
  return { question: item.question, answer: item.receipt?.answer ?? null, solution: item.solution,
    scoreUnits: item.state === 'REVEALED' ? item.scoreUnits ?? 0 : undefined }
})
const receiptNote = computed(() => {
  if (!round.value || round.value.state === 'REVEALED') return revision.value ? '已接收本题作答。' : ''
  if (!revision.value) return open.value ? '' : '已停止接收作答，等待教师公布结果。'
  return '已接收本题作答。' + (!open.value ? '等待教师公布结果。' : props.model.allowChanges ? '停止作答前可以修改。' : '')
})
const results = computed(() => props.model.results ?? [])
const total = (values: number[]) => values.reduce((sum, value) => sum + value, 0)

const hasNext = computed(() => Boolean(round.value && round.value.number < props.model.roundCount))
/** What the lesson needs next comes first, then what else is possible. */
const steps = computed((): { action: QuizAction; label: string }[] => {
  const end = { action: 'end', label: '结束课堂' } as const
  const { state, unrevealedCount } = props.model
  if (state === 'LOBBY') return [{ action: 'start', label: '开始测验' }, { action: 'cancel', label: '取消测验' }]
  if (state === 'ENDED' && unrevealedCount) return [{ action: 'reveal-all', label: `公布剩余 ${unrevealedCount} 题结果` }]
  if (state !== 'ACTIVE') return []
  if (open.value) return [{ action: 'close', label: '停止作答' }, end]
  return [...round.value?.state === 'REVEALED' ? [] : [{ action: 'reveal', label: '公布结果' } as const],
    ...hasNext.value ? [{ action: 'next', label: '下一题' } as const] : [], end]
})
/** Whether the next step opens a round, so its time can be set. */
const timed = computed(() => props.model.state === 'LOBBY' || (props.model.state === 'ACTIVE' && !open.value && hasNext.value))
const panel = computed(() => teacher.value && !projection.value && Boolean(steps.value.length || round.value?.state === 'REVEALED'))
const confirmations: Partial<Record<QuizAction, string>> = {
  end: '结束本次测验？结束后不能再开放题目，已停止但未公布的题仍可公布。',
  cancel: '取消本次测验？取消后不能再开始。',
  'reveal-all': '向已参加的学生公布所有已作答轮次的结果？公布后不能收回。',
}
// 公布结果 takes the place of 停止作答, so a double click must not press both.
const settling = ref(false)
const busy = computed(() => pending.value || settling.value || !online.value)

function change(value: Answer) {
  if (snapshot.value) return
  answer.value = value
  dirty.value = true
}

function restoreLatest() {
  answer.value = round.value?.receipt?.answer ?? null
  revision.value = round.value?.receipt?.revision ?? 0
  dirty.value = false
  conflict.value = false
}

async function respond() {
  const item = round.value
  if (!item || !online.value || conflict.value) return
  if (!snapshot.value) {
    if (!open.value || !hasAnswer(item.question, answer.value)) return
    snapshot.value = {
      type: 'live:answer', id: props.model.id, roundId: item.id, requestId: crypto.randomUUID(),
      baseRevision: revision.value, answer: answer.value,
    }
  }
  const sent = snapshot.value
  const result = await run(sent)
  if (round.value?.id !== sent.roundId) return
  if (result?.liveReceipt) {
    answer.value = result.liveReceipt.answer
    revision.value = result.liveReceipt.revision
    snapshot.value = undefined
    dirty.value = false
  } else if (code.value && code.value !== 'NETWORK_ERROR' && code.value !== 'SERVICE_UNAVAILABLE' && code.value !== 'DATABASE_BUSY') {
    snapshot.value = undefined
  }
  await refresh()
}

async function control(action: QuizAction) {
  const question = confirmations[action]
  if (question && !window.confirm(question)) return
  settling.value = true
  await run({ type: 'live:control', id: props.model.id, action, revision: props.model.revision,
    durationSeconds: duration.value && (action === 'start' || action === 'next') ? Number(duration.value) : undefined })
  await refresh()
  settled = window.setTimeout(() => { settling.value = false }, 400)
}
</script>

<template>
  <div :class="projection ? 'live-projection' : 'page-stack'">
    <header v-if="projection">
      <h1 id="page-title" tabindex="-1">{{ model.title }}</h1>
      <p>{{ quizStateName[model.state] }}<template v-if="model.state !== 'LOBBY'"> · {{ attendance }}</template></p>
    </header>
    <header v-else class="page-heading">
      <div>
        <RouterLink class="back-link" :to="{ name: teacher ? 'teacher-live' : 'student-live' }">实时课堂</RouterLink>
        <h1 v-if="!lite" id="page-title" tabindex="-1">{{ model.title }}</h1><h2 v-else>{{ model.title }}</h2>
        <p>{{ quizStateName[model.state] }} · {{ attendance }}</p>
      </div>
      <EditorButton v-if="teacher" :lite="lite" :to="{ name: 'teacher-live-projection', params: { id: model.id } }"
        :target="demo ? undefined : '_blank'" rel="noopener">打开匿名投影</EditorButton>
    </header>
    <p v-if="disconnected || !online" role="status">正在重新连接课堂…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <section v-if="projection && model.state === 'LOBBY'" class="live-lobby">
      <p>请打开「实时课堂」加入候场</p>
      <p class="muted">{{ attendance }}</p>
    </section>
    <template v-if="!teacher">
      <section v-if="!model.joined && (model.state === 'ACTIVE' || model.state === 'LOBBY')" class="surface-card lead-card">
        <p class="lead-copy">{{ model.state === 'LOBBY' ? '测验尚未开始，可以先加入候场。' : '课堂正在进行，加入后可以看到当前题目并作答。' }}</p>
        <EditorButton :lite="lite" primary :disabled="pending || !online" @click="run({ type: 'live:join', id: model.id })">加入课堂</EditorButton>
      </section>
      <p v-else-if="model.state === 'LOBBY'" class="surface-card" role="status">已加入候场。请留在本页，教师开始后将自动显示第 1 题。</p>
      <section v-if="model.joined && model.state === 'ENDED' && model.unrevealedCount" class="surface-card lead-card">
        <p class="lead-copy">还有 {{ model.unrevealedCount }} 题待教师公布。</p>
        <EditorButton :lite="lite" :disabled="!online" @click="refresh">刷新个人结果</EditorButton>
      </section>
    </template>
    <div :class="{ 'live-room': panel, 'live-stage': projection && round }">
      <aside v-if="panel" class="surface-card live-panel" aria-label="课堂控制">
        <p v-if="open" class="live-clock" role="timer" aria-label="剩余时间">{{ clockText(seconds) }}</p>
        <p v-else-if="round" class="live-clock" data-ended role="status">{{ round.state === 'REVEALED' ? '结果已公布' : '已停止作答' }}</p>
        <div v-if="round" class="live-count">
          <p>本题 {{ round.responseCount }} / {{ model.joinedCount }} 人已答</p>
          <progress :value="round.responseCount" :max="model.joinedCount || 1" aria-label="本题作答人数" />
        </div>
        <EditorField v-if="timed" v-model="duration" :lite="lite" type="number" label="本题时长（秒，可留空）" :disabled="pending" />
        <div v-if="steps.length" class="live-actions">
          <!-- Keyed by place: the first button stays the next step, and keeps the focus as the lesson moves on. -->
          <EditorButton v-for="(step, index) in steps" :key="index" :lite="lite" :primary="index === 0" :quiet="step.action !== 'next'"
            :disabled="busy" @click="control(step.action)">{{ step.label }}</EditorButton>
        </div>
        <div v-if="round?.state === 'REVEALED'" class="live-actions live-screen">
          <p role="status">匿名投影 · {{ round.projectionMode === 'explanation' ? '显示答案和解析' : round.projectionMode === 'answer' ? '仅显示答案' : '答案与解析已隐藏' }}</p>
          <EditorButton v-if="round.projectionMode !== 'answer'" :lite="lite" :disabled="busy" @click="control('project-answer')">投影仅显示答案</EditorButton>
          <EditorButton v-if="round.explanation && round.projectionMode !== 'explanation'" :lite="lite" :disabled="busy"
            @click="control('project-explanation')">投影显示答案和解析</EditorButton>
          <EditorButton v-if="round.projectionMode !== 'hidden'" :lite="lite" quiet :disabled="busy" @click="control('hide-answer')">隐藏投影答案和解析</EditorButton>
        </div>
      </aside>
      <div class="section-stack">
        <p v-if="teacher && !projection && model.state === 'LOBBY'" class="surface-card">学生现在可以加入候场。开始时核对班级名单，并启动第 1 题倒计时。</p>
        <QuizReport v-if="teacher && !projection && model.state === 'ENDED'" :key="model.id" :lite="lite" :quiz-id="model.id" />
        <article v-if="round && (!projection || (online && !disconnected)) && !(results.length && round.state === 'REVEALED')" :key="round.id"
          :class="projection ? undefined : 'surface-card section-stack live-sheet'">
          <div class="live-round-header">
            <h2>第 {{ round.number }} / {{ model.roundCount }} 题 · {{ questionTypes[round.question.type] }}</h2>
            <p v-if="!panel">
              <strong v-if="open" class="live-countdown" role="timer">剩余 {{ clockText(seconds) }}</strong>
              <span v-else>{{ round.state === 'REVEALED' ? '结果已公布' : '已停止接收作答' }}</span>
              <span>{{ round.responseCount }} 人已答</span>
            </p>
          </div>
          <p v-if="lite" id="live-question">{{ round.question.content }}</p>
          <RichContent v-else id="live-question" class="question-text" :value="round.question.content" :format="round.question.contentFormat" :no-links="projection" />
          <template v-if="answering">
            <LiteQuestionInput v-if="lite" :question="round.question" label-id="live-question" :model-value="answer"
              :disabled="pending || Boolean(snapshot)" @update:model-value="change" />
            <QuestionInput v-else :question="round.question" label-id="live-question" :value="answer" :disabled="pending || Boolean(snapshot)" @change="change" />
          </template>
          <template v-else>
            <AnswerFeedback v-if="own && round.question.type === 'fill_blank'" :entry="own" />
            <p v-else-if="own && round.state === 'REVEALED'" class="result-status">
              <AppVerdict :result="outcome(own)" /><span class="result-points">得 {{ formatScore(own.scoreUnits) }} / {{ formatScore(round.question.maxScoreUnits) }} 分</span>
            </p>
            <LiveChoices :lite="lite" :question="round.question" :solution="round.solution" :mine="own?.answer"
              :responses="round.responseCount" :distribution="round.distribution" />
            <ol v-if="!own && round.question.type === 'fill_blank'">
              <li v-for="(blank, index) in round.question.blanks" :key="blank.id">{{ blankLabel(blank.label, index) }}</li>
            </ol>
          </template>
          <template v-if="!teacher && model.joined">
            <p v-if="receiptNote" role="status">{{ receiptNote }}</p>
            <p v-if="lite && !answering && round.receipt">我的答案 {{ liveAnswer(round.question, round.receipt.answer) }}</p>
            <div v-if="conflict" class="button-row"><p>其他窗口更新了本题答案。</p>
              <EditorButton :lite="lite" @click="restoreLatest">同步最新作答</EditorButton>
            </div>
            <div v-else-if="snapshot || (open && (model.allowChanges || !revision))">
              <EditorButton :lite="lite" primary :disabled="pending || !online || (!snapshot && (!dirty || !hasAnswer(round.question, answer)))" @click="respond">
                {{ snapshot ? '核对作答' : revision ? '更新作答' : '提交本题' }}
              </EditorButton>
            </div>
          </template>
          <template v-if="!own">
            <p v-if="round.solution != null">参考答案 {{ liveAnswer(round.question, round.solution) }}</p>
            <p v-if="round.scoreUnits != null">本题 {{ formatScore(round.scoreUnits) }} / {{ formatScore(round.question.maxScoreUnits) }} 分</p>
          </template>
          <section v-if="round.explanation" class="live-explanation">
            <h3>解析</h3>
            <p v-if="lite">{{ round.explanation }}</p>
            <RichContent v-else :value="round.explanation" :format="round.explanationFormat" :no-links="projection" />
          </section>
        </article>
      </div>
    </div>
    <section v-if="lite && results.length">
      <h2>已公布题目的个人结果</h2>
      <ol><li v-for="item in results" :key="item.number">
        第 {{ item.number }} 题 · {{ formatScore(item.scoreUnits) }} 分
        <p>{{ item.question.content }}</p>
        <LiveChoices lite :question="item.question" :solution="item.solution"
          :distribution="round?.number === item.number ? round.distribution : undefined" :responses="round?.responseCount" />
        <p>我的答案 {{ liveAnswer(item.question, item.answer) }}</p>
        <p>参考答案 {{ liveAnswer(item.question, item.solution) }}</p>
        <template v-if="item.explanation"><h3>解析</h3><p>{{ item.explanation }}</p></template>
      </li></ol>
    </section>
    <ResultSheet v-else-if="results.length" :answers="results" :numbers="results.map(item => item.number)" label="已公布题目得分" title="已公布题目的个人结果"
      :score-units="total(results.map(item => item.scoreUnits))" :max-units="total(results.map(item => item.question.maxScoreUnits))">
      <p>课堂测验不计入作业成绩。</p>
    </ResultSheet>
  </div>
</template>
