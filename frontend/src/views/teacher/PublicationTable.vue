<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { formatDate } from '../../app/format'
import type { ListPage, Publication } from '../../app/models'
import AppChip from '../../ui/components/AppChip.vue'
import AppProgress from '../../ui/components/AppProgress.vue'
import AppTable from '../../ui/components/AppTable.vue'

defineProps<{ rows: ListPage<Publication> }>()
const emit = defineEmits<{ page: [page: number] }>()
const headers = [
  { id: 'title', label: '作业' }, { id: 'submitted', label: '已提交' }, { id: 'review', label: '待批改' }, { id: 'deadline', label: '截止时间' },
]
</script>

<template>
  <AppTable label="发布记录" :headers="headers" :rows="rows" empty="暂无发布记录" @page="emit('page', $event)">
    <template #default="{ row }">
      <td><RouterLink :to="{ name: 'teacher-publication', params: { id: row.id } }">{{ row.title }}</RouterLink>
        <AppChip v-if="row.withdrawnAt">已撤回</AppChip><AppChip v-else-if="row.stoppedAt">已停止收题</AppChip>
        <p class="muted">{{ row.classLabel }}</p></td>
      <td data-label="已提交">
        <div class="handed-in"><span>{{ row.submittedCount }} / {{ row.audienceCount }}</span>
          <AppProgress :value="row.submittedCount" :max="row.audienceCount" :label="`${row.title}已提交人数`" /></div>
      </td>
      <td data-label="待批改">
        <span v-if="row.withdrawnAt" class="muted">—</span>
        <RouterLink v-else-if="row.reviewCount" :to="{ name: 'teacher-submissions', query: { assignment: row.id, status: 'PENDING_REVIEW' } }">{{ row.reviewCount }} 份</RouterLink>
        <span v-else class="muted">0 份</span>
      </td>
      <td data-label="截止时间">{{ formatDate(row.deadlineAt) }}</td>
    </template>
  </AppTable>
</template>

<style scoped>
.handed-in { display: grid; grid-template-columns: 4.5rem minmax(60px, 120px); align-items: center; gap: .5rem; }
@media (max-width: 720px) { .handed-in { grid-template-columns: auto 88px; } }
</style>
