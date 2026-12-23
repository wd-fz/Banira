<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { RouterLink } from 'vue-router'
import { answerText, assignmentStates, formatDate, formatScore } from '../../../app/format'
import type { ListPage } from '../../../app/models'
import type { PracticeResult } from '../../../app/practice'
import { useQuery } from '../../../app/useQuery'
import { useResultPoll } from '../../../app/useResultPoll'
import LitePagination from '../../../lite/LitePagination.vue'

const props = defineProps<{ model: ListPage<PracticeResult> | PracticeResult; lite?: boolean }>()
const RichContent = defineAsyncComponent(() => import('../../../ui/components/RichContent.vue'))
const AppButton = defineAsyncComponent(() => import('../../../ui/components/AppButton.vue'))
const Pagination = defineAsyncComponent(() => import('../../../ui/components/AppPagination.vue'))
const { page } = useQuery()
useResultPoll(() => 'state' in props.model ? props.model.state : undefined)
</script>
<template>
  <div class="page-stack">
    <header class="page-heading"><div><RouterLink :to="{ name: 'student-review' }">复习</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">{{ 'items' in model ? '练习记录' : model.title }}</h1>
    </div></header>
    <template v-if="'items' in model">
      <p v-if="!model.items.length">暂无练习记录。</p>
      <ul v-else class="surface-card stack"><li v-for="row in model.items" :key="row.id">
        <RouterLink :to="{ name: 'student-practice-result', params: { id: row.id } }">{{ row.title }}</RouterLink>
        · {{ formatDate(row.submittedAt) }} · {{ assignmentStates[row.state].label }}
        · {{ formatScore(row.scoreUnits) }} / {{ formatScore(row.maxScoreUnits) }} 分
      </li></ul>
      <LitePagination v-if="lite" :rows="model" />
      <Pagination v-else :total="model.total" :page="model.page" :page-size="model.pageSize" @page="page" />
    </template>
    <template v-else>
      <p role="status">{{ assignmentStates[model.state].label }} · {{ formatScore(model.scoreUnits) }} / {{ formatScore(model.maxScoreUnits) }} 分</p>
      <p v-if="model.state === 'PENDING_REVIEW'">本次判分遇到运行问题，可稍后再练习。</p>
      <div class="button-row">
        <component :is="lite ? RouterLink : AppButton" :to="{ name: 'student-practice', params: { id: model.setId } }">再练一次</component>
        <RouterLink :to="{ name: 'student-practice-history' }">练习记录</RouterLink>
        <RouterLink :to="{ name: 'student-learn', query: { context: 'practice', id: model.setId } }">AI 专项辅导</RouterLink>
      </div>
      <article v-for="entry in model.answers" :key="entry.question.id" class="surface-card stack">
        <p v-if="lite">{{ entry.question.content }}</p><RichContent v-else :value="entry.question.content" :format="entry.question.contentFormat" />
        <p>作答</p><pre>{{ answerText(entry.question, entry.answer) }}</pre>
        <p v-if="entry.scoreUnits != null">得分 {{ formatScore(entry.scoreUnits) }} / {{ formatScore(entry.question.maxScoreUnits) }}</p>
        <p v-if="entry.tests">用例通过 {{ entry.tests.passed }} / {{ entry.tests.total }}</p>
        <template v-if="entry.solution != null"><p>参考答案</p><pre>{{ answerText(entry.question, entry.solution) }}</pre></template>
        <p v-if="lite && entry.explanation">{{ entry.explanation }}</p>
        <RichContent v-else-if="entry.explanation" :value="entry.explanation" :format="entry.explanationFormat" />
      </article>
    </template>
  </div>
</template>
