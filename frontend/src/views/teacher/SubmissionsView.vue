<script setup lang="ts">
import TeacherReports from '../ai/TeacherReports.vue'
import { useRoute } from 'vue-router'
import { formatDate, formatScore } from '../../app/format'
import type { SubmissionRow, Submissions } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppButton from '../../ui/components/AppButton.vue'
import AppSelect from '../../ui/components/AppSelect.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import { useUiEngine } from '../../ui/engines'
import MiuixSearch from '../../ui/engines/miuix/SearchBar.vue'
import MiuixRecord from '../../ui/engines/miuix/RecordItem.vue'
import AppTable from '../../ui/components/AppTable.vue'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import PageHeading from '../../ui/components/PageHeading.vue'

defineProps<{ model: Submissions }>()
const engine = useUiEngine()
const { field, draft, update, page } = useQuery()
const assignment = field('assignment')
const status = field('status')
const route = useRoute()
const group = field('class')
const search = draft('q')
const destination = (row: SubmissionRow) => row.id ? { name: 'teacher-grade', params: { id: row.id }, query: route.query } : undefined
const action = (row: SubmissionRow) => row.status === 'PENDING_REVIEW' ? '批改' : '查看答卷'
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
    <MiuixSearch v-if="engine.applied === 'miuix'" v-model="search" label="姓名或账号" placeholder="搜索姓名或账号"
      :maxlength="100" @search="update({ q: $event.trim() || undefined })" />
    <form class="surface-card" :class="engine.applied === 'miuix' ? 'mx-filters mx-submission-filters' : 'controls'"
      @submit.prevent="update({ q: search.trim() || undefined })">
      <AppSelect :model-value="assignment" label="作业" placeholder="全部作业" :options="model.assignments" @update:model-value="update({ assignment: $event || undefined })" />
      <AppSelect :model-value="group" label="班级" placeholder="全部班级" :options="model.classes" @update:model-value="update({ class: $event || undefined })" />
      <AppSelect :model-value="status" label="状态" placeholder="全部状态" :options="options" @update:model-value="update({ status: $event || undefined })" />
      <template v-if="engine.applied === 'md3e'">
        <AppTextField v-model="search" label="姓名或账号" maxlength="100" />
        <AppButton type="submit" variant="tonal">搜索</AppButton>
      </template>
    </form>
    <TeacherReports kind="comments" :rows="model.rows.items" />
    <AppTable label="提交记录" :row-key="row => JSON.stringify([row.studentId, row.assignmentId])" :rows="model.rows" :headers="headers" empty="当前筛选下没有提交记录" @page="page">
      <template #record="{ row }">
        <MiuixRecord :title="row.studentName" :summary="[row.username, row.classLabel].filter(Boolean).join(' · ')"
          :to="destination(row)" :link-label="`${action(row)} · ${row.studentName}（${row.username}）· ${row.assignmentTitle}`">
          <div class="mx-submission">
            <span>{{ row.assignmentTitle }}</span>
            <AssignmentChip :status="row.status" />
            <small v-if="!row.id && row.confirmedCount">已提交 {{ row.confirmedCount }} / {{ row.questionCount }} 题</small>
            <small v-if="row.submittedAt">{{ formatDate(row.submittedAt) }}</small>
            <strong v-if="row.totalScoreUnits != null">{{ formatScore(row.totalScoreUnits) }} / {{ formatScore(row.maxScoreUnits) }}</strong>
          </div>
          <template v-if="row.id" #end><span class="mx-view">{{ action(row) }}</span></template>
        </MiuixRecord>
      </template>
      <template #default="{ row }">
        <td><strong>{{ row.studentName }}</strong><div class="meta-line"><p>{{ row.username }}</p>{{ ' ' }}<span>{{ row.classLabel }}</span></div></td><td>{{ row.assignmentTitle }}</td>
        <td data-label="状态"><div><AssignmentChip :status="row.status" />
          <small v-if="!row.id && row.confirmedCount"> 已提交 {{ row.confirmedCount }} / {{ row.questionCount }} 题</small></div></td>
        <td data-label="提交时间"><template v-if="row.submittedAt">{{ formatDate(row.submittedAt) }}</template><span v-else class="no-action">—</span></td>
        <td data-label="成绩"><template v-if="row.totalScoreUnits != null">{{ formatScore(row.totalScoreUnits) }} / {{ formatScore(row.maxScoreUnits) }}</template><span v-else class="no-action">—</span></td>
        <td>
          <AppButton v-if="row.id" :to="destination(row)" variant="tonal">
            {{ action(row) }}
          </AppButton>
          <span v-else class="no-action">—</span>
        </td>
      </template>
    </AppTable>
  </div>
</template>

<style scoped>
.banira .surface-card.mx-submission-filters { padding: 0; }
.mx-submission-filters :deep(.app-field:last-child) { border: 0; }
.mx-submission { display: flex; align-items: center; flex-wrap: wrap; gap: .32rem .75rem; margin-top: .55rem; }
.mx-submission small { font-size: .86rem; color: var(--app-muted); }
.mx-view { font-size: .91rem; white-space: nowrap; color: var(--app-primary); }
</style>
