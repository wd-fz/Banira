<script setup lang="ts">
import { Plus, Trash2 } from '@lucide/vue'
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import { classChangeText, useClassManagement } from '../../app/classManagement'
import type { ClassSummary, ListPage } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppChip from '../../ui/components/AppChip.vue'
import AppDialog from '../../ui/components/AppDialog.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import MiuixRecord from '../../ui/engines/miuix/RecordItem.vue'
import AppTable from '../../ui/components/AppTable.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import ClassDialog from './ClassDialog.vue'
import SchoolImport from './SchoolImport.vue'

const props = defineProps<{ model: ListPage<ClassSummary> }>()
const { page, recycled } = useClassManagement(() => props.model)
const { run, pending, error, notice, clear } = useOperation()
const open = ref(false)
const selected = ref<ClassSummary>()
const headers = [
  { id: 'name', label: '班级' }, { id: 'grade', label: '年级' }, { id: 'members', label: '学生' },
  { id: 'status', label: '状态' }, { id: 'actions', label: '操作' },
]

async function changeClass() {
  const group = selected.value
  if (group && await run({ type: group.deletedAt ? 'class:recover' : 'class:delete', classId: group.id })) {
    selected.value = undefined
  }
}
</script>

<template>
  <div class="page-stack">
    <PageHeading :title="recycled ? '已删除班级' : '班级管理'"
      :description="recycled ? '恢复班级时将一并恢复原有学生名单。' : '进入班级管理学生名单，支持单人或批量调班。'"
      :back="recycled ? { to: { name: 'teacher-classes' }, label: '班级管理' } : undefined">
      <template v-if="!recycled" #actions>
        <AppButton variant="text" :to="{ name: 'teacher-classes', query: { deleted: '1' } }"><Trash2 :size="17" aria-hidden="true" /> 已删除班级</AppButton>
        <AppButton @click="open = true; clear()"><Plus :size="19" aria-hidden="true" /> 新建班级</AppButton>
      </template>
    </PageHeading>
    <AppNotice :notice="notice" />
    <SchoolImport v-if="!recycled" />
    <AppTable label="班级列表" :headers="headers" :rows="model" :empty="recycled ? '暂无已删除班级' : '尚未创建班级'" @page="page">
      <template #record="{ row }">
        <MiuixRecord :title="row.name" :to="row.deletedAt ? undefined : { name: 'teacher-class', params: { id: row.id } }"
          :summary="[row.grade, `${row.memberCount} 名学生`, row.deletedAt ? '已删除' : row.archivedAt ? '已归档' : '使用中'].filter(Boolean).join(' · ')">
          <template #actions>
            <AppButton variant="text" :color="recycled ? 'primary' : 'error'" @click="clear(); selected = row">{{ recycled ? '恢复班级' : '删除班级' }}</AppButton>
          </template>
        </MiuixRecord>
      </template>
      <template #default="{ row }">
        <td>
          <strong v-if="row.deletedAt">{{ row.name }}</strong>
          <RouterLink v-else :to="{ name: 'teacher-class', params: { id: row.id } }">{{ row.name }}</RouterLink>
        </td>
        <td data-label="年级">{{ row.grade || '—' }}</td><td data-label="学生">{{ row.memberCount }} 人</td>
        <td data-label="状态">
          <AppChip v-if="row.deletedAt">已删除</AppChip>
          <AppChip v-else :tone="row.archivedAt ? 'neutral' : 'success'">{{ row.archivedAt ? '已归档' : '使用中' }}</AppChip>
        </td>
        <td><AppButton variant="text" :color="recycled ? 'primary' : 'error'" @click="clear(); selected = row">{{ recycled ? '恢复班级' : '删除班级' }}</AppButton></td>
      </template>
    </AppTable>
    <ClassDialog :open="open" @close="open = false" @saved="open = false; notice = $event ?? '班级已创建。'" />
    <AppDialog :open="!!selected" :title="recycled ? '恢复班级？' : '删除班级？'" presentation="confirm" :busy="pending" @close="selected = undefined">
      <p v-if="selected">{{ classChangeText(selected) }}</p>
      <AppNotice :error="error" />
      <div class="dialog-actions">
        <AppButton variant="text" :disabled="pending" @click="selected = undefined">取消</AppButton>
        <AppButton :color="recycled ? 'primary' : 'error'" :loading="pending" @click="changeClass">{{ recycled ? '确认恢复' : '确认删除' }}</AppButton>
      </div>
    </AppDialog>
  </div>
</template>
