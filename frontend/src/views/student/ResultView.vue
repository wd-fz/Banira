<script setup lang="ts">
import { computed } from 'vue'
import { formatDate, formatScore } from '../../app/format'
import type { StudentResult } from '../../app/models'
import { useResultPoll } from '../../app/useResultPoll'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import ResultSheet from './ResultSheet.vue'

const props = defineProps<{ model: StudentResult }>()
useResultPoll(() => props.model.assignment.status)
const judging = computed(() => props.model.assignment.status === 'PENDING_JUDGE')
// Until a teacher has marked the rest, the objective part is the only score there is.
const graded = computed(() => props.model.totalScoreUnits != null)
</script>

<template>
  <div class="page-stack">
    <PageHeading :assignment="model.assignment" :title="model.assignment.title" :back="{ to: { name: 'student-grades' }, label: '成绩记录' }">
      <template #summary>
        <div class="meta-line"><AssignmentChip :status="model.assignment.status" /><span>提交于 {{ formatDate(model.submittedAt) }}</span></div>
      </template>
    </PageHeading>
    <section v-if="model.teacherComment" class="surface-card stack"><h2>教师总评</h2><p>{{ model.teacherComment }}</p></section>
    <ResultSheet :answers="model.answers" title="我的答卷" :judging="judging" :withheld="model.scoresWithheld"
      :label="model.scoresWithheld ? '已交卷' : graded ? '最终成绩' : '客观题得分'"
      :score-units="graded ? model.totalScoreUnits : model.objectiveScoreUnits" :max-units="graded ? model.maxScoreUnits : model.objectiveMaxUnits">
      <p v-if="model.scoresWithheld" role="status">{{ formatDate(model.assignment.deadlineAt) }} 截止后公开答案和成绩。</p>
      <p v-else-if="judging" role="status">已交卷。服务器正在判分，成绩会自动更新。</p>
      <p v-else-if="!graded">还有题目待教师批改，作业满分 {{ formatScore(model.maxScoreUnits) }} 分。</p>
    </ResultSheet>
  </div>
</template>
