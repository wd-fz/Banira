<script setup lang="ts">
import { formatDate, formatScore } from '../../app/format'
import type { Submissions } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppButton from '../../ui/components/AppButton.vue'
import AppSelect from '../../ui/components/AppSelect.vue'
import AppTable from '../../ui/components/AppTable.vue'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import PageHeading from '../../ui/components/PageHeading.vue'

defineProps<{ model: Submissions }>()
const { field, update, page } = useQuery()
const assignment = field('assignment')
const status = field('status')
const headers = [
  { id: 'name', label: '学生' }, { id: 'title', label: '作业' }, { id: 'status', label: '状态' },
  { id: 'date', label: '提交时间' }, { id: 'score', label: '成绩' }, { id: 'action', label: '操作' },
]
const options = [
  { id: 'NOT_STARTED', text: '未开始' }, { id: 'IN_PROGRESS', text: '作答中' },
  { id: 'PENDING_JUDGE', text: '判分中' }, { id: 'PENDING_REVIEW', text: '待批改' },
  { id: 'GRADED', text: '已批改' }, { id: 'EXPIRED', text: '已截止' },
]
</script>

<template>
  <div class="page-stack">
    <PageHeading title="提交与批改" description="按作业和状态筛选答卷。" />
    <div class="surface-card controls">
      <AppSelect :model-value="assignment" label="作业" placeholder="全部作业" :options="model.assignments" @update:model-value="update({ assignment: $event || undefined })" />
      <AppSelect :model-value="status" label="状态" placeholder="全部状态" :options="options" @update:model-value="update({ status: $event || undefined })" />
    </div>
    <AppTable label="提交记录" :row-key="row => JSON.stringify([row.studentName, row.assignmentTitle])" :rows="model.rows" :headers="headers" empty="当前筛选下没有提交记录" @page="page">
      <template #default="{ row }">
        <td><strong>{{ row.studentName }}</strong></td><td>{{ row.assignmentTitle }}</td>
        <td><AssignmentChip :status="row.status" />
          <small v-if="!row.id && row.confirmedCount"> 已提交 {{ row.confirmedCount }} / {{ row.questionCount }} 题</small></td><td>{{ row.submittedAt ? formatDate(row.submittedAt) : '—' }}</td>
        <td>{{ row.totalScoreUnits == null ? '—' : `${formatScore(row.totalScoreUnits)} / ${formatScore(row.maxScoreUnits)}` }}</td>
        <td>
          <AppButton v-if="row.id" :to="{ name: 'teacher-grade', params: { id: row.id } }" variant="tonal">
            {{ row.status === 'PENDING_REVIEW' ? '批改' : '查看答卷' }}
          </AppButton>
          <span v-else>—</span>
        </td>
      </template>
    </AppTable>
  </div>
</template>
