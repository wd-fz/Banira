<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { formatDate, questionTypes } from '../../../app/format'
import { authorQuestionTypes } from '../../../app/homeworkEditor'
import type { ReviewItem, ReviewPage, ReviewState } from '../../../app/practice'
import { useOperation } from '../../../app/useOperation'
import { useQuery } from '../../../app/useQuery'
import LitePagination from '../../../lite/LitePagination.vue'
import EditorButton from '../../teacher/editor/EditorButton.vue'
import EditorField from '../../teacher/editor/EditorField.vue'
import AnswerFeedback from '../AnswerFeedback.vue'

const props = defineProps<{ model: ReviewPage; lite?: boolean }>()
const AppChip = defineAsyncComponent(() => import('../../../ui/components/AppChip.vue'))
const AppEmpty = defineAsyncComponent(() => import('../../../ui/components/AppEmpty.vue'))
const AppSegmented = defineAsyncComponent(() => import('../../../ui/components/AppSegmented.vue'))
const PracticePicker = defineAsyncComponent(() => import('../../../ui/components/PracticePicker.vue'))
const QuestionReview = defineAsyncComponent(() => import('../QuestionReview.vue'))
const RichContent = defineAsyncComponent(() => import('../../../ui/components/RichContent.vue'))
const Pagination = defineAsyncComponent(() => import('../../../ui/components/AppPagination.vue'))
const router = useRouter()
const { field, draft, update, page } = useQuery()
const { run, pending, error } = useOperation()
const due = field('due')
const topic = draft('knowledge')
const kind = draft('kind')
const state = draft('status')
const length = ref('5')
const topics = computed(() => props.model.recommendations.map(({ topic, missed, sampleSize }) => ({
  title: topic, summary: `${sampleSize} 道已判分题目中有 ${missed} 道失分待掌握${sampleSize < 3 ? '（样本较少）' : ''}`,
})))
const kinds = [{ id: '', text: '全部题型' }, ...authorQuestionTypes.map(id => ({ id, text: questionTypes[id] }))]
const states: Record<ReviewState, string> = { NEW: '待复习', SAVED: '已收藏', REVIEWED: '已复习', MASTERED: '已掌握' }
const toggles = [
  { state: 'SAVED', label: '收藏', undo: '取消收藏' },
  { state: 'REVIEWED', label: '标为已复习', undo: '取消已复习' },
  { state: 'MASTERED', label: '标为掌握', undo: '取消掌握' },
] as const
const sizes = ['5', '10', '20'].map(value => ({ value, label: value + ' 题' }))
const spans = [{ value: '', label: '全部错题' }, { value: '1', label: '今天可复习' }]
const filtered = computed(() => ['due', 'knowledge', 'kind', 'status'].some(name => field(name).value))
const redoable = (item: ReviewItem) => item.question.type !== 'short_answer' && item.question.type !== 'essay'
const heading = computed(() => `错题本 · ${filtered.value ? '符合条件 ' : ''}${props.model.items.total} 题`)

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
      <p class="meta-line">
        <RouterLink :to="{ name: 'student-practice-history' }">练习记录</RouterLink>{{ ' ' }}
        <RouterLink v-if="model.aiEnabled || model.canEnableAI" :to="{ name: 'student-learn' }">{{ model.aiEnabled ? 'AI 学习助手' : '个人 AI 学习设置' }}</RouterLink>
      </p>
    </div></header>
    <p v-if="error" role="alert">{{ error }}</p>
    <section v-if="lite">
      <h2>专项练习</h2>
      <EditorField v-model="length" lite label="题量" :options="sizes.map(size => ({ id: size.value, text: size.label }))" />
      <p v-if="!topics.length">已公开的题目样本不足，可从下方错题开始复习。</p>
      <ul v-else>
        <li v-for="item in topics" :key="item.title">
          <strong>{{ item.title }}</strong> {{ item.summary }}
          <button type="button" :disabled="pending" @click="practice(item.title)">开始专项练习</button>
        </li>
      </ul>
    </section>
    <PracticePicker v-else v-model="length" :sizes="sizes" :topics="topics" :disabled="pending" @start="practice" />
    <section class="section-stack">
      <div class="section-heading">
        <h2>{{ heading }}</h2>
        <EditorButton v-if="lite" lite :aria-pressed="due === '1'" @click="update({ due: due === '1' ? undefined : '1' })">{{ due === '1' ? '显示全部错题' : '只看今天可复习的题' }}</EditorButton>
        <AppSegmented v-else :model-value="due" label="显示哪些错题" :options="spans" @update:model-value="update({ due: $event || undefined })" />
      </div>
      <p class="muted">答错 1 天后提醒。标为已复习后，下一次间隔 3 天，之后每隔 7 天提醒，直至掌握。</p>
      <form class="surface-card review-filter" @submit.prevent="filter">
        <EditorField v-model="topic" :lite="lite" label="知识点" />
        <EditorField v-model="kind" :lite="lite" label="题型" :options="kinds" @update:model-value="filter" />
        <EditorField v-model="state" :lite="lite" label="复习状态" :options="[{ id: '', text: '全部状态' }, ...Object.entries(states).map(([id, text]) => ({ id, text }))]"
          @update:model-value="filter" />
        <EditorButton :lite="lite" submit>筛选错题</EditorButton>
      </form>
      <p v-if="!model.items.items.length && lite">当前没有符合条件的已公开错题。</p>
      <div v-else-if="!model.items.items.length" class="surface-card">
        <AppEmpty :title="filtered ? '没有符合条件的错题' : '还没有错题'" :description="filtered ? '换一个条件再试。' : '作业公布答案后，失分的题目会收进这里。'" />
      </div>
      <article v-for="item in model.items.items" :key="item.id" class="surface-card stack">
        <p class="question-head">
          <strong>{{ questionTypes[item.question.type] }}</strong> <span>{{ item.assignmentTitle }} · {{ formatDate(item.submittedAt) }} 提交 · {{ states[item.state] }}</span>
          <template v-if="item.due"><span v-if="lite"> · 今天可复习</span><AppChip v-else tone="primary">今天可复习</AppChip></template>
        </p>
        <p v-if="lite">{{ item.question.content }}</p>
        <RichContent v-else class="question-text" :value="item.question.content" :format="item.question.contentFormat" />
        <!-- Folded, so the question can be thought through again before its answer is read. -->
        <details><summary>查看作答和解析</summary>
          <template v-if="lite">
            <AnswerFeedback :entry="item" lite />
            <pre v-if="item.explanation">{{ item.explanation }}</pre>
          </template>
          <QuestionReview v-else :entry="item" />
        </details>
        <div class="button-row">
          <EditorButton v-if="redoable(item)" :lite="lite" :disabled="pending" @click="practice(undefined, item)">重做此题</EditorButton>
          <EditorButton v-if="item.due && item.state === 'REVIEWED'" :lite="lite" primary :disabled="pending"
            @click="run({ type: 'review:mark', id: item.id, state: 'REVIEWED' })">完成本轮复习</EditorButton>
          <EditorButton v-for="toggle in toggles" :key="toggle.state" :lite="lite" quiet :disabled="pending" :aria-pressed="item.state === toggle.state"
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
