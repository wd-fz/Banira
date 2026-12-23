<script setup lang="ts">
import AnswerFeedback from './AnswerFeedback.vue'
import { defineAsyncComponent } from 'vue'
import { formatDate, questionTypes } from '../../app/format'
import type { StudentResult } from '../../app/models'
import { useResultPoll } from '../../app/useResultPoll'
import AppChip from '../../ui/components/AppChip.vue'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import RichContent from '../../ui/components/RichContent.vue'
import ScoreSummary from '../../ui/components/ScoreSummary.vue'
import ProgramInput from './ProgramInput.vue'

const props = defineProps<{ model: StudentResult }>()
const CodeEditor = defineAsyncComponent(() => import('../../ui/components/AppCodeEditor.vue'))
useResultPoll(() => props.model.assignment.status)
</script>

<template>
  <div class="page-stack">
    <PageHeading :assignment="model.assignment" :title="model.assignment.title" :description="`提交于 ${formatDate(model.submittedAt)}`"
      :back="{ to: { name: 'student-grades' }, label: '成绩记录' }">
      <template #actions><AssignmentChip :status="model.assignment.status" /></template>
    </PageHeading>
    <p v-if="model.scoresWithheld" class="surface-card" role="status">已交卷。{{ formatDate(model.assignment.deadlineAt) }} 截止后公开答案和成绩。</p>
    <ScoreSummary v-else :score="model" />
    <p v-if="model.assignment.status === 'PENDING_JUDGE'" role="status">已交卷。服务器正在判分，成绩会自动更新。</p>
    <section class="section-stack">
      <div class="section-heading"><h2>我的答卷</h2></div>
      <div v-if="!model.answers.length" class="surface-card"><AppEmpty title="暂无可查看的答题内容" /></div>
      <article v-for="(entry, index) in model.answers" :key="entry.question.id" class="surface-card section-stack">
        <div class="section-heading">
          <AppChip tone="primary">第 {{ index + 1 }} 题 · {{ questionTypes[entry.question.type] }}</AppChip>
        </div>
        <RichContent v-if="entry.question.contentFormat === 'markdown'" :value="entry.question.content" format="markdown" role="heading" aria-level="2" />
        <h2 v-else>{{ entry.question.content }}</h2>
        <template v-if="entry.question.type === 'programming'">
          <ProgramInput :code="entry.question.code" :blanks="entry.question.blanks" :samples="entry.question.samples" :ignore-input-prompts="entry.question.ignoreInputPrompts"
            :value="entry.answer" :checks="entry.blankMatches" disabled />
        </template>
        <template v-else-if="entry.question.type === 'programming_full'">
          <CodeEditor v-if="typeof entry.answer === 'string'" label="已提交的 Python 代码" :model-value="entry.answer" readonly />
          <p v-else>未作答</p>
        </template>
        <AnswerFeedback :entry="entry" :pending-judge="model.assignment.status === 'PENDING_JUDGE'" program-shown />
        <div v-if="entry.solution != null && entry.question.type === 'programming'" class="answer-review answer-solution section-stack">
          <strong>参考程序</strong>
          <ProgramInput :code="entry.question.code" :blanks="entry.question.blanks" :value="entry.solution" disabled code-only />
        </div>
        <div v-if="entry.explanation" class="answer-review answer-explanation">
          <strong>解析</strong><RichContent :value="entry.explanation" :format="entry.explanationFormat" />
        </div>
        <div v-if="entry.feedback" class="answer-review"><strong>教师评语</strong><p>{{ entry.feedback }}</p></div>
      </article>
    </section>
  </div>
</template>

<style scoped>
.answer-review { padding: .7rem .82rem; border-radius: 14px; background: var(--app-surface-low); }
.answer-review p { color: var(--app-muted); white-space: pre-wrap; overflow-wrap: anywhere; }
.answer-review > strong { display: block; margin-bottom: .2rem; }
.answer-solution { background: color-mix(in srgb, var(--app-mint) 55%, var(--app-surface-low)); }
.answer-solution p { color: var(--app-on-surface); }
.answer-explanation { background: color-mix(in srgb, var(--app-primary) 8%, var(--app-surface-low)); }
.answer-explanation p { color: var(--app-on-surface); }
.answer-note { padding: .7rem .9rem; border-radius: 14px; background: var(--app-surface-low); color: var(--app-muted); font-size: .92rem; }
</style>
