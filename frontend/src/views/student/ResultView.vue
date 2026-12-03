<script setup lang="ts">
import { answerText, formatDate, formatScore, questionTypes } from '../../app/format'
import type { StudentResult } from '../../app/models'
import AppChip from '../../ui/components/AppChip.vue'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import ScoreSummary from '../../ui/components/ScoreSummary.vue'
import ProgramInput from './ProgramInput.vue'

defineProps<{ model: StudentResult }>()
</script>

<template>
  <div class="page-stack">
    <PageHeading :assignment="model.assignment" :title="model.assignment.title" :description="`提交于 ${formatDate(model.submittedAt)}`"
      :back="{ to: { name: 'student-grades' }, label: '成绩记录' }">
      <template #actions><AssignmentChip :status="model.assignment.status" /></template>
    </PageHeading>
    <ScoreSummary :score="model" />
    <section class="section-stack">
      <div class="section-heading"><h2>我的答卷</h2></div>
      <div v-if="!model.answers.length" class="surface-card"><AppEmpty title="暂无可查看的答题内容" /></div>
      <article v-for="(entry, index) in model.answers" :key="entry.question.id" class="surface-card section-stack">
        <div class="section-heading">
          <AppChip tone="primary">第 {{ index + 1 }} 题 · {{ questionTypes[entry.question.type] }}</AppChip>
          <span v-if="entry.scoreUnits != null" class="muted">{{ formatScore(entry.scoreUnits) }} / {{ formatScore(entry.question.maxScoreUnits) }} 分</span>
        </div>
        <h2>{{ entry.question.content }}</h2>
        <template v-if="entry.question.type === 'programming'">
          <ProgramInput :code="entry.question.code" :blanks="entry.question.blanks" :samples="entry.question.samples"
            :value="entry.answer" disabled />
          <p v-if="entry.tests" class="answer-review"><strong>测试用例</strong>通过 {{ entry.tests.passed }} / {{ entry.tests.total }} 组</p>
        </template>
        <div v-else class="answer-review"><strong>我的答案</strong><p>{{ answerText(entry.question, entry.answer) }}</p></div>
        <div v-if="entry.feedback" class="answer-review"><strong>教师评语</strong><p>{{ entry.feedback }}</p></div>
      </article>
    </section>
  </div>
</template>

<style scoped>
.answer-review { padding: .7rem .82rem; border-radius: 14px; background: var(--app-surface-low); }
.answer-review p { color: var(--app-muted); white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
