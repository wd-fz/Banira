<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { RouterLink } from 'vue-router'
import { assignmentStates, formatDate, formatScore } from '../../../app/format'
import type { ListPage } from '../../../app/models'
import type { PracticeResult } from '../../../app/practice'
import { useQuery } from '../../../app/useQuery'
import { useResultPoll } from '../../../app/useResultPoll'
import LitePagination from '../../../lite/LitePagination.vue'
import AnswerFeedback from '../AnswerFeedback.vue'

const props = defineProps<{ model: ListPage<PracticeResult> | PracticeResult; lite?: boolean }>()
const AppButton = defineAsyncComponent(() => import('../../../ui/components/AppButton.vue'))
const AppEmpty = defineAsyncComponent(() => import('../../../ui/components/AppEmpty.vue'))
const Pagination = defineAsyncComponent(() => import('../../../ui/components/AppPagination.vue'))
const ResultSheet = defineAsyncComponent(() => import('../ResultSheet.vue'))
const { page } = useQuery()
useResultPoll(() => 'state' in props.model ? props.model.state : undefined)
</script>
<template>
  <div class="page-stack">
    <header class="page-heading"><div><RouterLink class="back-link" :to="{ name: 'student-review' }">复习</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">{{ 'items' in model ? '练习记录' : model.title }}</h1>
      <p v-if="!('items' in model)">{{ assignmentStates[model.state].label }} · 提交于 {{ formatDate(model.submittedAt) }}</p>
    </div>
      <div v-if="!('items' in model)" class="button-row">
        <RouterLink v-if="model.aiEnabled" :to="{ name: 'student-learn', query: { context: 'practice', id: model.setId } }">AI 专项辅导</RouterLink>
        <component :is="lite ? RouterLink : AppButton" :to="{ name: 'student-practice', params: { id: model.setId } }">再练一次</component>
      </div>
    </header>
    <template v-if="'items' in model">
      <p v-if="!model.items.length && lite">暂无练习记录。</p>
      <div v-else-if="!model.items.length" class="surface-card"><AppEmpty title="暂无练习记录" description="在“复习”中选一个知识点，或重做一道错题。" /></div>
      <section v-else class="surface-card"><ul class="row-list"><li v-for="row in model.items" :key="row.id">
        <div class="row-main"><RouterLink :to="{ name: 'student-practice-result', params: { id: row.id } }">{{ row.title }}</RouterLink>
          <span class="row-meta">{{ formatDate(row.submittedAt) }} · {{ assignmentStates[row.state].label }}</span></div>
        <strong class="row-score">{{ formatScore(row.scoreUnits) }} / {{ formatScore(row.maxScoreUnits) }} 分</strong>
      </li></ul></section>
      <LitePagination v-if="lite" :rows="model" />
      <Pagination v-else :total="model.total" :page="model.page" :page-size="model.pageSize" @page="page" />
    </template>
    <template v-else-if="lite">
      <p role="status">{{ formatScore(model.scoreUnits) }} / {{ formatScore(model.maxScoreUnits) }} 分</p>
      <p v-if="model.state === 'PENDING_REVIEW'">本次判分遇到运行问题，可稍后再练习。</p>
      <article v-for="entry in model.answers" :key="entry.question.id">
        <p>{{ entry.question.content }}</p>
        <AnswerFeedback :entry="entry" lite :pending-judge="model.state === 'PENDING_JUDGE'" />
        <p v-if="entry.explanation">{{ entry.explanation }}</p>
      </article>
    </template>
    <ResultSheet v-else :answers="model.answers ?? []" label="本次得分" title="本次作答" :judging="model.state === 'PENDING_JUDGE'"
      :score-units="model.scoreUnits" :max-units="model.maxScoreUnits">
      <p v-if="model.state === 'PENDING_JUDGE'" role="status">服务器正在判分，成绩会自动更新。</p>
      <p v-else-if="model.state === 'PENDING_REVIEW'">本次判分遇到运行问题，可稍后再练习。</p>
    </ResultSheet>
  </div>
</template>
