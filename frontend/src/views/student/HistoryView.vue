<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { formatDate, formatScore } from '../../app/format'
import type { StudentHistory } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppTable from '../../ui/components/AppTable.vue'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import StatCard from '../../ui/components/StatCard.vue'
import PageHeading from '../../ui/components/PageHeading.vue'

defineProps<{ model: StudentHistory }>()
const { page } = useQuery()
const headers = [
  { id: 'title', label: '作业' }, { id: 'date', label: '提交时间' }, { id: 'status', label: '状态' },
  { id: 'objective', label: '客观题' }, { id: 'total', label: '最终成绩' },
]
</script>

<template>
  <div class="page-stack">
    <PageHeading title="成绩记录" description="查看已提交的作业、分数和教师反馈。" />
    <div class="stat-grid"><StatCard v-for="metric in model.metrics" :key="metric.label" :label="metric.label" :value="metric.value" :detail="metric.description" /></div>
    <AppTable label="成绩记录" :headers="headers" :rows="model" empty="暂无已提交作业" @page="page">
      <template #default="{ row }">
        <td><RouterLink :to="{ name: 'student-result', params: { id: row.id } }">{{ row.title }}</RouterLink><p v-if="row.classLabel" class="muted">{{ row.classLabel }}</p></td>
        <td>{{ formatDate(row.submittedAt) }}</td>
        <td><AssignmentChip :status="row.status" /></td>
        <td>{{ formatScore(row.objectiveScoreUnits) }} / {{ formatScore(row.objectiveMaxUnits) }}</td>
        <td>{{ row.totalScoreUnits == null ? '待批改' : `${formatScore(row.totalScoreUnits)} / ${formatScore(row.maxScoreUnits)}` }}</td>
      </template>
    </AppTable>
  </div>
</template>
