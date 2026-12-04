<script setup lang="ts">
import { computed, defineAsyncComponent, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useUiController, type UiAction } from '../../app/controller'
import { answerText, formatScore, hasAnswer } from '../../app/format'
import { quizStateName, type LiveQuizState, type QuizAction } from '../../app/live'
import type { Answer } from '../../app/models'
import { online } from '../../app/offline'
import { useLiveRefresh } from '../../app/useLiveRefresh'
import { useOperation } from '../../app/useOperation'
import LiteQuestionInput from '../../lite/LiteQuestionInput.vue'
import EditorButton from '../teacher/editor/EditorButton.vue'
import EditorField from '../teacher/editor/EditorField.vue'

const props = defineProps<{ model: LiveQuizState; lite?: boolean }>()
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
const { disconnected, refresh } = useLiveRefresh(() => props.model.state !== 'ENDED' && props.model.state !== 'CANCELLED',
  () => props.model.state === 'ACTIVE')
const { run, pending, error, code, clear } = useOperation()
const answer = ref<Answer>(null)
const revision = ref(0)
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
  <div class="page-stack">
    <header class="page-heading"><div>
      <RouterLink v-if="!projection" :to="{ name: teacher ? 'teacher-live' : 'student-live' }">实时课堂</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">{{ model.title }}</h1><h2 v-else>{{ model.title }}</h2>
      <p>{{ quizStateName[model.state] }} · {{ model.joinedCount }} / {{ model.audienceCount }} 人已加入</p>
    </div></header>
    <p v-if="disconnected && online" role="status">正在重新连接课堂…</p>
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
    </section>
    <section v-if="!teacher && !model.joined && model.state === 'ACTIVE'" class="surface-card">
      <EditorButton :lite="lite" primary :disabled="pending || !online" @click="run({ type: 'live:join', id: model.id })">加入课堂</EditorButton>
    </section>
    <section v-if="!teacher && model.joined && model.state === 'ENDED' && model.unrevealedCount" class="surface-card stack">
      <p>还有 {{ model.unrevealedCount }} 题待教师公布。</p>
      <div><EditorButton :lite="lite" :disabled="!online" @click="refresh">刷新个人结果</EditorButton></div>
    </section>
    <article v-if="round" class="surface-card stack">
      <h2>第 {{ round.number }} / {{ model.roundCount }} 题</h2>
      <p>{{ open ? '剩余 ' + seconds + ' 秒' : round.state === 'REVEALED' ? '结果已公布' : '已停止接收作答' }} · {{ round.responseCount }} 人已答</p>
      <p v-if="lite" id="live-question">{{ round.question.content }}</p>
      <RichContent v-else id="live-question" :value="round.question.content" :format="round.question.contentFormat" />
      <template v-if="!teacher && model.joined">
        <template v-if="open && (model.allowChanges || !revision)">
          <LiteQuestionInput v-if="lite" :question="round.question" label-id="live-question" :model-value="answer"
            :disabled="pending || Boolean(snapshot)" @update:model-value="change" />
          <QuestionInput v-else :question="round.question" label-id="live-question" :value="answer" :disabled="pending || Boolean(snapshot)" @change="change" />
        </template>
        <p v-if="revision" role="status">已接收本题作答。</p>
        <div v-if="conflict" class="button-row"><p>其他窗口更新了本题答案。</p>
          <EditorButton :lite="lite" @click="restoreLatest">同步最新作答</EditorButton>
        </div>
        <EditorButton v-else-if="snapshot || (open && (model.allowChanges || !revision))" :lite="lite" primary
          :disabled="pending || !online || (!snapshot && (!dirty || !hasAnswer(round.question, answer)))" @click="respond">
          {{ snapshot ? '核对作答' : '提交本题' }}
        </EditorButton>
      </template>
      <p v-if="round.solution != null">参考答案 {{ answerText(round.question, round.solution) }}</p>
      <p v-if="round.scoreUnits != null">本题 {{ formatScore(round.scoreUnits) }} / {{ formatScore(round.question.maxScoreUnits) }} 分</p>
      <ul v-if="round.distribution?.length">
        <li v-for="item in round.distribution" :key="item.id">{{ item.label }} · {{ item.count }} 人</li>
      </ul>
      <p v-else-if="round.distribution === null">作答人数不足 5 人，暂不显示分布。</p>
    </article>
    <section v-if="model.results?.length" class="surface-card stack">
      <h2>已公布题目的个人结果</h2>
      <ol><li v-for="item in model.results" :key="item.number">
        第 {{ item.number }} 题 · {{ formatScore(item.scoreUnits) }} 分
        <p>我的答案 {{ answerText(item.question, item.answer) }}</p>
        <p>参考答案 {{ answerText(item.question, item.solution) }}</p>
      </li></ol>
    </section>
  </div>
</template>
