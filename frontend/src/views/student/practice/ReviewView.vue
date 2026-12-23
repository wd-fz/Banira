<script setup lang="ts">
import AnswerFeedback from '../AnswerFeedback.vue'
import { defineAsyncComponent, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { formatDate, questionTypes } from '../../../app/format'
import { authorQuestionTypes } from '../../../app/homeworkEditor'
import type { ReviewItem, ReviewPage, ReviewState } from '../../../app/practice'
import { useOperation } from '../../../app/useOperation'
import { useQuery } from '../../../app/useQuery'
import LitePagination from '../../../lite/LitePagination.vue'
import EditorButton from '../../teacher/editor/EditorButton.vue'
import EditorField from '../../teacher/editor/EditorField.vue'

defineProps<{ model: ReviewPage; lite?: boolean }>()
const RichContent = defineAsyncComponent(() => import('../../../ui/components/RichContent.vue'))
const Pagination = defineAsyncComponent(() => import('../../../ui/components/AppPagination.vue'))
const router = useRouter()
const { field, update, page } = useQuery()
const { run, pending, error } = useOperation()
const due = field('due')
const topic = ref(field('knowledge').value)
const kind = ref(field('kind').value)
const state = ref(field('status').value)
const length = ref('5')
const kinds = [{ id: '', text: '全部题型' }, ...authorQuestionTypes.map(id => ({ id, text: questionTypes[id] }))]
const states: Record<ReviewState, string> = { NEW: '待复习', SAVED: '已收藏', REVIEWED: '已复习', MASTERED: '已掌握' }

const toggles = [
  { state: 'SAVED', label: '收藏', undo: '取消收藏' },
  { state: 'REVIEWED', label: '标为已复习', undo: '取消已复习' },
  { state: 'MASTERED', label: '标为掌握', undo: '取消掌握' },
] as const

function filter() {
  void update({ knowledge: topic.value.trim() || undefined, kind: kind.value || undefined, status: state.value || undefined })
}

async function practice(topic?: string, item?: ReviewItem) {
  const result = await run({ type: 'practice:create', count: Number(length.value) as 5 | 10 | 20, topic, reviewId: item?.id })
  if (!result?.practiceSet) return
  const requested = item ? 1 : Number(length.value)
  await router.push({
    name: 'student-practice', params: { id: result.practiceSet.id },
    query: result.practiceSet.questionCount < requested ? { requested: String(requested) } : {},
  })
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div>
      <h1 v-if="!lite" id="page-title" tabindex="-1">复习</h1>
      <RouterLink :to="{ name: 'student-practice-history' }">练习记录</RouterLink>
      <template v-if="model.aiEnabled"> · <RouterLink :to="{ name: 'student-learn' }">AI 学习助手</RouterLink></template>
      <template v-else-if="model.canEnableAI"> · <RouterLink :to="{ name: 'student-learn' }">个人 AI 学习设置</RouterLink></template>
    </div></header>
    <p v-if="error" role="alert">{{ error }}</p>
    <section class="surface-card stack">
      <h2>专项练习</h2>
      <EditorField v-model="length" :lite="lite" label="题量" :options="['5', '10', '20'].map(id => ({ id, text: id + ' 题' }))" />
      <p v-if="!model.recommendations.length">已公开的题目样本不足，可从下方错题开始复习。</p>
      <ul v-else>
        <li v-for="entry in model.recommendations" :key="entry.topic">
          {{ entry.topic }} · {{ entry.sampleSize }} 道已判分题目中有 {{ entry.missed }} 道失分待掌握
          <small v-if="entry.sampleSize < 3">（样本较少）</small>
          <EditorButton :lite="lite" :disabled="pending" @click="practice(entry.topic)">开始专项练习</EditorButton>
        </li>
      </ul>
    </section>
    <section class="surface-card stack">
      <h2>错题本</h2>
      <p>答错 1 天后提醒。标为已复习后，下一次间隔 3 天，之后每隔 7 天提醒，直至掌握。</p>
      <div><EditorButton :lite="lite" :aria-pressed="due === '1'" @click="update({ due: due === '1' ? undefined : '1' })">
        {{ due === '1' ? '显示全部错题' : '只看今天可复习的题' }}
      </EditorButton></div>
      <div class="form-grid">
        <EditorField v-model="topic" :lite="lite" label="知识点" />
        <EditorField v-model="kind" :lite="lite" label="题型" :options="kinds" />
        <EditorField v-model="state" :lite="lite" label="复习状态" :options="[{ id: '', text: '全部状态' }, ...Object.entries(states).map(([id, text]) => ({ id, text }))]" />
      </div>
      <div><EditorButton :lite="lite" @click="filter">筛选错题</EditorButton></div>
      <p v-if="!model.items.items.length">当前没有符合条件的已公开错题。</p>
      <article v-for="item in model.items.items" :key="item.id" class="surface-card stack">
        <p>{{ item.assignmentTitle }} · {{ formatDate(item.submittedAt) }} 提交 · {{ states[item.state] }}</p>
        <p v-if="lite">{{ item.question.content }}</p>
        <RichContent v-else :value="item.question.content" :format="item.question.contentFormat" />
        <AnswerFeedback :entry="item" :lite="lite" />
        <details v-if="item.explanation"><summary>解析</summary>
          <pre v-if="lite && item.explanation">{{ item.explanation }}</pre>
          <RichContent v-else-if="item.explanation" :value="item.explanation" :format="item.explanationFormat" />
        </details>
        <div class="button-row">
          <EditorButton v-if="item.question.type !== 'short_answer' && item.question.type !== 'essay'" :lite="lite" :disabled="pending"
            @click="practice(undefined, item)">重做此题</EditorButton>
          <EditorButton v-if="item.due && item.state === 'REVIEWED'" :lite="lite" primary :disabled="pending"
            @click="run({ type: 'review:mark', id: item.id, state: 'REVIEWED' })">完成本轮复习</EditorButton>
          <EditorButton v-for="toggle in toggles" :key="toggle.state" :lite="lite" :disabled="pending"
            :aria-pressed="item.state === toggle.state" :primary="item.state === toggle.state"
            @click="run({ type: 'review:mark', id: item.id, state: item.state === toggle.state ? 'NEW' : toggle.state })">
            {{ item.state === toggle.state ? toggle.undo : toggle.label }}
          </EditorButton>
          <RouterLink v-if="model.aiEnabled" :to="{ name: 'student-learn', query: { context: 'review', id: item.id } }">AI 错题讲解</RouterLink>
        </div>
      </article>
    </section>
    <LitePagination v-if="lite" :rows="model.items" />
    <Pagination v-else :total="model.items.total" :page="model.items.page" :page-size="model.items.pageSize" @page="page" />
  </div>
</template>
