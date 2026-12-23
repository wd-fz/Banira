<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { formatDate } from '../../app/format'
import type { ListPage, Publication } from '../../app/models'
import AppTable from '../../ui/components/AppTable.vue'

defineProps<{ rows: ListPage<Publication> }>()
const emit = defineEmits<{ page: [page: number] }>()
const headers = [
  { id: 'title', label: '作业' }, { id: 'deadline', label: '截止时间' }, { id: 'submitted', label: '已提交' }, { id: 'review', label: '待批改' },
]
</script>

<template>
  <AppTable label="发布记录" :headers="headers" :rows="rows" empty="暂无发布记录" @page="emit('page', $event)">
    <template #default="{ row }">
      <td><RouterLink :to="{ name: 'teacher-publication', params: { id: row.id } }">{{ row.title }}</RouterLink> <strong v-if="row.withdrawnAt">已撤回</strong><strong v-else-if="row.stoppedAt">已停止收题</strong><p class="muted">{{ row.classLabel }}</p></td>
      <td>{{ formatDate(row.deadlineAt) }}</td>
      <td>{{ row.submittedCount }} / {{ row.audienceCount }}</td>
      <td><span v-if="row.withdrawnAt">—</span><RouterLink v-else :to="{ name: 'teacher-submissions', query: { assignment: row.id, status: 'PENDING_REVIEW' } }">{{ row.reviewCount }} 份</RouterLink></td>
    </template>
  </AppTable>
</template>
