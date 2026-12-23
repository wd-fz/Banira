<script setup lang="ts">
import { computed, defineAsyncComponent, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useUiController, type UiAction } from '../../app/controller'
import { answerText, formatScore, hasAnswer, optionLabel, questionTypes } from '../../app/format'
import { quizStateName, type LiveQuizState, type QuizAction } from '../../app/live'
import type { Answer, Question } from '../../app/models'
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
const RichContent = defineAsyncComponent(() => import('../../ui/components/RichContent.vue'))
const QuestionInput = defineAsyncComponent(() => import('../student/QuestionInput.vue'))
const route = useRoute()
const { demo } = useUiController()
const teacher = computed(() => route.meta.role === 'teacher')
const projection = computed(() => route.name === 'teacher-live-projection')
const ms = ref(Date.now())
const offset = ref(0)
const timer = window.setInterval(() => { ms.value = Date.now() }, 250)
onUnmounted(() => window.clearInterval(timer))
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
  if (['end', 'cancel'].includes(action) && !window.confirm(action === 'end' ? '结束本次测验？' : '取消本次测验？')) return
  if (action === 'reveal-all' && !window.confirm('向已参加的学生公布所有已作答轮次的结果？')) return
  await run({ type: 'live:control', id: props.model.id, action, revision: props.model.revision,
    durationSeconds: duration.value && (action === 'start' || action === 'next') ? Number(duration.value) : undefined })
  await refresh()
}

</script>

<template>
  <div :class="projection ? 'live-projection' : 'page-stack'">
    <header v-if="projection">
      <h1 id="page-title" tabindex="-1">{{ model.title }}</h1>
      <p>{{ quizStateName[model.state] }} · {{ model.joinedCount }} / {{ model.audienceCount }} 人已加入</p>
    </header>
    <header v-else class="page-heading"><div>
      <RouterLink :to="{ name: teacher ? 'teacher-live' : 'student-live' }">实时课堂</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">{{ model.title }}</h1><h2 v-else>{{ model.title }}</h2>
      <p>{{ quizStateName[model.state] }} · {{ model.joinedCount }} / {{ model.audienceCount }} 人已加入</p>
    </div></header>
    <p v-if="disconnected || !online" role="status">正在重新连接课堂…</p>
    <section v-if="model.state === 'LOBBY'" class="live-lobby">
      <p v-if="projection">请打开「实时课堂」加入候场</p>
      <p v-else-if="teacher">学生现在可以加入候场。开始时核对班级名单，并启动第 1 题倒计时。</p>
      <p v-else-if="model.joined" role="status">已加入候场。请留在本页，教师开始后将自动显示第 1 题。</p>
      <p v-else>测验尚未开始，可以先加入候场。</p>
    </section>
    <p v-if="error" role="alert">{{ error }}</p>
    <section v-if="teacher && !projection" class="surface-card stack">
      <EditorField v-if="model.state === 'LOBBY' || (!open && round && round.number < model.roundCount && model.state === 'ACTIVE')"
        v-model="duration" :lite="lite" type="number" label="本题时长（秒，可留空）" :disabled="pending" />
      <div class="button-row">
        <EditorButton v-if="model.state === 'LOBBY'" :lite="lite" primary :disabled="pending || !online" @click="control('start')">开始测验</EditorButton>
        <EditorButton v-if="model.state === 'LOBBY'" :lite="lite" :disabled="pending || !online" @click="control('cancel')">取消测验</EditorButton>
        <template v-if="model.state === 'ACTIVE'">
          <EditorButton v-if="open" :lite="lite" :disabled="pending || !online" @click="control('close')">停止作答</EditorButton>
          <EditorButton v-if="!open && round?.state !== 'REVEALED'" :lite="lite" :disabled="pending || !online" @click="control('reveal')">公布结果</EditorButton>
          <EditorButton v-if="!open && round && round.number < model.roundCount" :lite="lite" primary :disabled="pending || !online" @click="control('next')">下一题</EditorButton>
          <EditorButton :lite="lite" :disabled="pending || !online" @click="control('end')">结束课堂</EditorButton>
        </template>
        <EditorButton v-if="model.state === 'ENDED' && model.unrevealedCount" :lite="lite" :disabled="pending || !online"
          @click="control('reveal-all')">公布剩余 {{ model.unrevealedCount }} 题结果</EditorButton>
        <RouterLink :to="{ name: 'teacher-live-projection', params: { id: model.id } }" :target="demo ? undefined : '_blank'" rel="noopener">打开匿名投影</RouterLink>
      </div>
      <div v-if="round?.state === 'REVEALED'" class="stack">
        <p role="status">匿名投影 · {{ round.projectionMode === 'explanation' ? '显示答案和解析' : round.projectionMode === 'answer' ? '仅显示答案' : '答案与解析已隐藏' }}</p>
        <div class="button-row">
          <EditorButton v-if="round.projectionMode !== 'answer'" :lite="lite" :disabled="pending || !online" @click="control('project-answer')">投影仅显示答案</EditorButton>
          <EditorButton v-if="round.explanation && round.projectionMode !== 'explanation'" :lite="lite" :disabled="pending || !online"
            @click="control('project-explanation')">投影显示答案和解析</EditorButton>
          <EditorButton v-if="round.projectionMode !== 'hidden'" :lite="lite" :disabled="pending || !online" @click="control('hide-answer')">隐藏投影答案和解析</EditorButton>
        </div>
      </div>
    </section>
    <QuizReport v-if="teacher && !projection && model.state === 'ENDED'" :key="model.id" :lite="lite" :quiz-id="model.id" />
    <section v-if="!teacher && !model.joined && (model.state === 'ACTIVE' || model.state === 'LOBBY')" class="surface-card">
      <EditorButton :lite="lite" primary :disabled="pending || !online" @click="run({ type: 'live:join', id: model.id })">加入课堂</EditorButton>
    </section>
    <section v-if="!teacher && model.joined && model.state === 'ENDED' && model.unrevealedCount" class="surface-card stack">
      <p>还有 {{ model.unrevealedCount }} 题待教师公布。</p>
      <div><EditorButton :lite="lite" :disabled="!online" @click="refresh">刷新个人结果</EditorButton></div>
    </section>
    <article v-if="round && (!projection || (online && !disconnected)) && !(model.results?.length && round.state === 'REVEALED')" :key="round.id" :class="projection ? undefined : 'surface-card stack'">
      <div class="live-round-header">
        <h2>第 {{ round.number }} / {{ model.roundCount }} 题 · {{ questionTypes[round.question.type] }}</h2>
        <p>
          <strong v-if="open" class="live-countdown" role="timer">剩余 {{ seconds }} 秒</strong>
          <span v-else>{{ round.state === 'REVEALED' ? '结果已公布' : '已停止接收作答' }}</span>
          <span>{{ round.responseCount }} 人已答</span>
        </p>
      </div>
      <p v-if="lite" id="live-question">{{ round.question.content }}</p>
      <RichContent v-else id="live-question" :value="round.question.content" :format="round.question.contentFormat" :no-links="projection" />
      <LiveChoices v-if="!answering" :lite="lite" :question="round.question" :solution="round.solution"
        :responses="round.responseCount" :distribution="round.distribution" />
      <ol v-if="!answering && round.question.type === 'fill_blank'">
        <li v-for="(blank, index) in round.question.blanks" :key="blank.id">{{ blank.label || '第 ' + (index + 1) + ' 空' }}</li>
      </ol>
      <template v-if="!teacher && model.joined">
        <template v-if="answering">
          <LiteQuestionInput v-if="lite" :question="round.question" label-id="live-question" :model-value="answer"
            :disabled="pending || Boolean(snapshot)" @update:model-value="change" />
          <QuestionInput v-else :question="round.question" label-id="live-question" :value="answer" :disabled="pending || Boolean(snapshot)" @change="change" />
        </template>
        <p v-if="revision" role="status">已接收本题作答。</p>
        <p v-if="!answering && round.receipt">我的答案 {{ liveAnswer(round.question, round.receipt.answer) }}</p>
        <div v-if="conflict" class="button-row"><p>其他窗口更新了本题答案。</p>
          <EditorButton :lite="lite" @click="restoreLatest">同步最新作答</EditorButton>
        </div>
        <EditorButton v-else-if="snapshot || (open && (model.allowChanges || !revision))" :lite="lite" primary
          :disabled="pending || !online || (!snapshot && (!dirty || !hasAnswer(round.question, answer)))" @click="respond">
          {{ snapshot ? '核对作答' : '提交本题' }}
        </EditorButton>
      </template>
      <p v-if="round.solution != null">参考答案 {{ liveAnswer(round.question, round.solution) }}</p>
      <p v-if="round.scoreUnits != null">本题 {{ formatScore(round.scoreUnits) }} / {{ formatScore(round.question.maxScoreUnits) }} 分</p>
      <section v-if="round.explanation" class="live-explanation">
        <h3>解析</h3>
        <p v-if="lite">{{ round.explanation }}</p>
        <RichContent v-else :value="round.explanation" :format="round.explanationFormat" :no-links="projection" />
      </section>
    </article>
    <section v-if="model.results?.length" class="surface-card stack">
      <h2>已公布题目的个人结果</h2>
      <ol><li v-for="item in model.results" :key="item.number">
        第 {{ item.number }} 题 · {{ formatScore(item.scoreUnits) }} 分
        <p v-if="lite">{{ item.question.content }}</p>
        <RichContent v-else :value="item.question.content" :format="item.question.contentFormat" />
        <LiveChoices :lite="lite" :question="item.question" :solution="item.solution"
          :distribution="round?.number === item.number ? round.distribution : undefined" :responses="round?.responseCount" />
        <p>我的答案 {{ liveAnswer(item.question, item.answer) }}</p>
        <p>参考答案 {{ liveAnswer(item.question, item.solution) }}</p>
        <template v-if="item.explanation">
          <h3>解析</h3>
          <p v-if="lite">{{ item.explanation }}</p>
          <RichContent v-else :value="item.explanation" :format="item.explanationFormat" />
        </template>
      </li></ol>
    </section>
  </div>
</template>
