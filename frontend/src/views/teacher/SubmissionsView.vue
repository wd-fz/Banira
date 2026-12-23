<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { formatDate, formatScore } from '../../app/format'
import type { Submissions } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppButton from '../../ui/components/AppButton.vue'
import AppSelect from '../../ui/components/AppSelect.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import AppTable from '../../ui/components/AppTable.vue'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import PageHeading from '../../ui/components/PageHeading.vue'

defineProps<{ model: Submissions }>()
const { field, update, page } = useQuery()
const assignment = field('assignment')
const status = field('status')
const route = useRoute()
const group = field('class')
const term = field('q')
const search = ref(term.value)
watch(term, value => { search.value = value })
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
    <PageHeading title="提交与批改" description="按作业、班级和状态筛选答卷，或搜索姓名和账号。" />
    <form class="surface-card controls" @submit.prevent="update({ q: search.trim() || undefined })">
      <AppSelect :model-value="assignment" label="作业" placeholder="全部作业" :options="model.assignments" @update:model-value="update({ assignment: $event || undefined })" />
      <AppSelect :model-value="group" label="班级" placeholder="全部班级" :options="model.classes" @update:model-value="update({ class: $event || undefined })" />
      <AppSelect :model-value="status" label="状态" placeholder="全部状态" :options="options" @update:model-value="update({ status: $event || undefined })" />
      <AppTextField v-model="search" label="姓名或账号" maxlength="100" />
      <AppButton type="submit">搜索</AppButton>
    </form>
    <AppTable label="提交记录" :row-key="row => JSON.stringify([row.studentId, row.assignmentId])" :rows="model.rows" :headers="headers" empty="当前筛选下没有提交记录" @page="page">
      <template #default="{ row }">
        <td><strong>{{ row.studentName }}</strong><p>{{ row.username }}</p><small>{{ row.classLabel }}</small></td><td>{{ row.assignmentTitle }}</td>
        <td><AssignmentChip :status="row.status" />
          <p v-if="row.equivalentReview">用例全通过，填空写法待复核</p>
          <small v-if="!row.id && row.confirmedCount"> 已提交 {{ row.confirmedCount }} / {{ row.questionCount }} 题</small></td><td>{{ row.submittedAt ? formatDate(row.submittedAt) : '—' }}</td>
        <td>{{ row.totalScoreUnits == null ? '—' : `${formatScore(row.totalScoreUnits)} / ${formatScore(row.maxScoreUnits)}` }}</td>
        <td>
          <AppButton v-if="row.id" :to="{ name: 'teacher-grade', params: { id: row.id }, query: route.query }" variant="tonal">
            {{ row.status === 'PENDING_REVIEW' ? '批改' : '查看答卷' }}
          </AppButton>
          <span v-else>—</span>
        </td>
      </template>
    </AppTable>
  </div>
</template>
