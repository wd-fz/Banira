<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import { formatDate } from '../../app/format'
import type { Templates } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppChip from '../../ui/components/AppChip.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import MiuixRecord from '../../ui/engines/miuix/RecordItem.vue'
import AppTable from '../../ui/components/AppTable.vue'
import TemplateHeader from '../../ui/components/TemplateHeader.vue'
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
    <TemplateHeader @upload="open = true" />
    <AppNotice :notice="notice" />
    <SpreadsheetImport kind="homework" />
    <AppTable :rows="model.templates" :headers="headers" label="作业模板列表" empty="尚未导入作业" @page="page">
      <template #record="{ row }">
        <MiuixRecord :title="row.title" :to="{ name: 'teacher-template', params: { id: row.id } }"
          :summary="`${row.renderer === 'html' ? 'HTML' : 'JSON'} · ${row.versionCount} 个历史版本 · ${formatDate(row.updatedAt)} 更新`" />
      </template>
      <template #default="{ row }">
        <td><RouterLink :to="{ name: 'teacher-template', params: { id: row.id } }">{{ row.title }}</RouterLink></td>
        <td data-label="类型"><AppChip :tone="row.renderer === 'html' ? 'secondary' : 'primary'">{{ row.renderer === 'html' ? 'HTML' : 'JSON' }}</AppChip></td>
        <td data-label="历史版本">{{ row.versionCount }} 个</td><td data-label="最近更新">{{ formatDate(row.updatedAt) }}</td>
      </template>
    </AppTable>
    <TemplateImport :open="open" :sources="model.sources" :source-files="model.sourceFiles" @close="open = false" @imported="notice = $event; open = false" />
  </div>
</template>
