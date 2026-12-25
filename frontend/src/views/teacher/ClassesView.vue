<script setup lang="ts">
import { Plus } from '@lucide/vue'
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import type { ClassSummary, ListPage } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppButton from '../../ui/components/AppButton.vue'
import AppChip from '../../ui/components/AppChip.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppTable from '../../ui/components/AppTable.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import ClassDialog from './ClassDialog.vue'
import SchoolImport from './SchoolImport.vue'

defineProps<{ model: ListPage<ClassSummary> }>()
const { page } = useQuery()
const open = ref(false)
const notice = ref('')
const headers = [
  { id: 'name', label: '班级' }, { id: 'grade', label: '年级' }, { id: 'members', label: '学生' }, { id: 'status', label: '状态' },
]
</script>

<template>
  <div class="page-stack">
    <PageHeading title="班级管理" description="维护班级和学生名单。">
      <template #actions><AppButton @click="open = true; notice = ''"><Plus :size="19" aria-hidden="true" /> 新建班级</AppButton></template>
    </PageHeading>
    <AppNotice :notice="notice" />
    <SchoolImport />
    <AppTable label="班级列表" :headers="headers" :rows="model" empty="尚未创建班级" @page="page">
      <template #default="{ row }">
        <td><RouterLink :to="{ name: 'teacher-class', params: { id: row.id } }">{{ row.name }}</RouterLink></td>
        <td data-label="年级">{{ row.grade || '—' }}</td><td data-label="学生">{{ row.memberCount }} 人</td>
        <td data-label="状态"><AppChip :tone="row.archivedAt ? 'neutral' : 'success'">{{ row.archivedAt ? '已归档' : '使用中' }}</AppChip></td>
      </template>
    </AppTable>
    <ClassDialog :open="open" @close="open = false" @saved="open = false; notice = $event ?? '班级已创建。'" />
  </div>
</template>
