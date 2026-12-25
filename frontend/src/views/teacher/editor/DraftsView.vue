<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useUiController } from '../../../app/controller'
import { formatDate } from '../../../app/format'
import type { ListPage } from '../../../app/models'
import type { TeacherDraftSummary } from '../../../app/homeworkEditor'
import { useOperation } from '../../../app/useOperation'
import { useQuery } from '../../../app/useQuery'
import LitePagination from '../../../lite/LitePagination.vue'
import EditorButton from './EditorButton.vue'

defineProps<{ model: ListPage<TeacherDraftSummary>; lite?: boolean }>()
const Pagination = defineAsyncComponent(() => import('../../../ui/components/AppPagination.vue'))
const { pending, error, run } = useOperation()
const { page } = useQuery()
const router = useRouter()
const controller = useUiController()

function open(id: string) {
  void router.push({ name: 'teacher-editor', params: { id } })
}

async function create() {
  const result = await run({ type: 'editor:create' })
  if (result?.draft) open(result.draft.id)
}

async function importFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  const result = await run({ type: 'editor:import', file })
  input.value = ''
  if (result?.draft) open(result.draft.id)
}

async function archive(draft: TeacherDraftSummary) {
  if (window.confirm('归档这份作业草稿？')) {
    await run({ type: 'editor:archive', id: draft.id, baseRevision: draft.revision })
  }
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div><RouterLink class="back-link" :to="{ name: 'teacher-templates' }">作业模板</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">作业草稿</h1><h2 v-else>作业草稿</h2>
    </div>
    <div class="button-row">
      <EditorButton :lite="lite" :disabled="pending" primary @click="create">新建作业</EditorButton>
      <label v-if="!controller.demo" class="file-button">导入 HWF 草稿 <input type="file" accept=".json,application/json" :disabled="pending" @change="importFile"></label>
    </div></header>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="!model.items.length" class="surface-card empty-note">暂无作业草稿。</p>
    <section v-else class="surface-card">
      <ul class="row-list">
        <li v-for="draft in model.items" :key="draft.id">
          <div class="row-main">
            <RouterLink :to="{ name: 'teacher-editor', params: { id: draft.id } }">{{ draft.title || '未命名作业' }}</RouterLink>
            <span class="row-meta">{{ formatDate(draft.updatedAt) }} 更新</span>
          </div>
          <span class="app-chip ui-chip" :data-tone="draft.versionId ? 'success' : undefined">{{ draft.versionId ? '已生成版本' : '草稿' }}</span>
          <EditorButton :lite="lite" quiet :disabled="pending" @click="archive(draft)">归档</EditorButton>
        </li>
      </ul>
    </section>
    <LitePagination v-if="lite" :rows="model" />
    <Pagination v-else :total="model.total" :page-size="model.pageSize" :page="model.page" @page="page" />
  </div>
</template>
