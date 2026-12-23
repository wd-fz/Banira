<script setup lang="ts">
import { Upload } from '@lucide/vue'
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import { formatDate } from '../../app/format'
import type { Templates } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppButton from '../../ui/components/AppButton.vue'
import AppChip from '../../ui/components/AppChip.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppTable from '../../ui/components/AppTable.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import TemplateImport from './TemplateImport.vue'
import SpreadsheetImport from './SpreadsheetImport.vue'

defineProps<{ model: Templates }>()
const { page } = useQuery()
const open = ref(false)
const notice = ref('')
const headers = [
  { id: 'title', label: '模板' }, { id: 'format', label: '类型' }, { id: 'versions', label: '历史版本' }, { id: 'date', label: '最近更新' },
]
</script>

<template>
  <div class="page-stack">
    <PageHeading title="作业模板" description="导入题目，预览内容并管理版本。">
      <template #actions>
        <AppButton :to="{ name: 'teacher-bank' }" variant="tonal">私人题库</AppButton>
        <AppButton :to="{ name: 'teacher-drafts' }" variant="tonal">作业草稿</AppButton>
        <AppButton :to="{ name: 'teacher-ai' }" variant="tonal">AI 出题助手</AppButton>
        <AppButton @click="open = true"><Upload :size="18" aria-hidden="true" /> 导入作业</AppButton>
      </template>
    </PageHeading>
    <AppNotice :notice="notice" />
    <SpreadsheetImport kind="homework" />
    <AppTable :rows="model.templates" :headers="headers" label="作业模板列表" empty="尚未导入作业" @page="page">
      <template #default="{ row }">
        <td><RouterLink :to="{ name: 'teacher-template', params: { id: row.id } }">{{ row.title }}</RouterLink></td>
        <td data-label="类型"><AppChip :tone="row.renderer === 'html' ? 'secondary' : 'primary'">{{ row.renderer === 'html' ? 'HTML' : 'JSON' }}</AppChip></td>
        <td data-label="历史版本">{{ row.versionCount }} 个</td><td data-label="最近更新">{{ formatDate(row.updatedAt) }}</td>
      </template>
    </AppTable>
    <TemplateImport :open="open" :sources="model.sources" :source-files="model.sourceFiles" @close="open = false" @imported="notice = $event; open = false" />
  </div>
</template>
