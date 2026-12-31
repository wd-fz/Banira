<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { formatDate, formatScore } from '../../app/format'
import type { HistoryRow, StudentHistory } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import MiuixRecord from '../../ui/engines/miuix/RecordItem.vue'
import AppTable from '../../ui/components/AppTable.vue'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import StatCard from '../../ui/components/StatCard.vue'
import PageHeading from '../../ui/components/PageHeading.vue'

defineProps<{ model: StudentHistory }>()
const { page } = useQuery()
function finalScore(row: HistoryRow) {
  if (row.scoresWithheld) return '截止后公开'
  return row.totalScoreUnits == null ? '待批改' : `${formatScore(row.totalScoreUnits)} / ${formatScore(row.maxScoreUnits)}`
}
const headers = [
  { id: 'title', label: '作业' }, { id: 'date', label: '提交时间' }, { id: 'status', label: '状态' },
  { id: 'objective', label: '客观题' }, { id: 'total', label: '最终成绩' },
]
</script>

<template>
  <div class="page-stack">
    <PageHeading title="成绩记录" />
    <div class="stat-grid"><StatCard v-for="metric in model.metrics" :key="metric.label" :label="metric.label" :value="metric.value" :detail="metric.description" /></div>
    <AppTable class="grades" label="成绩记录" :headers="headers" :rows="model" empty="暂无已提交作业" @page="page">
      <template #record="{ row }">
        <MiuixRecord :title="row.title" :to="{ name: 'student-result', params: { id: row.id } }"
          :summary="[row.classLabel, formatDate(row.submittedAt)].filter(Boolean).join(' · ')">
          <div class="mx-score">
            <strong class="final-score">最终成绩 {{ finalScore(row) }}</strong>
            <span>客观题 {{ formatScore(row.objectiveScoreUnits) }} / {{ formatScore(row.objectiveMaxUnits) }}</span>
            <AssignmentChip :status="row.status" />
          </div>
        </MiuixRecord>
      </template>
      <template #default="{ row }">
        <td><RouterLink :to="{ name: 'student-result', params: { id: row.id } }">{{ row.title }}</RouterLink><p v-if="row.classLabel" class="muted">{{ row.classLabel }}</p></td>
        <td data-label="提交时间">{{ formatDate(row.submittedAt) }}</td>
        <td data-label="状态"><AssignmentChip :status="row.status" /></td>
        <td data-label="客观题">{{ formatScore(row.objectiveScoreUnits) }} / {{ formatScore(row.objectiveMaxUnits) }}</td>
        <td data-label="最终成绩" class="final-score">{{ finalScore(row) }}</td>
      </template>
    </AppTable>
  </div>
</template>

<style scoped>
.final-score { font-weight: 680; }
.mx-score { display: flex; flex-wrap: wrap; align-items: center; gap: .25rem 1rem; color: var(--app-muted); margin-top: .5rem; font-size: .9rem; }
.mx-score strong { font-size: 1rem; font-weight: 590; color: var(--app-on-surface); }
</style>
