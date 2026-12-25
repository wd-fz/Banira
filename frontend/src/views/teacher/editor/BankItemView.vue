<script setup lang="ts">
import { defineAsyncComponent, ref, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { formatDate } from '../../../app/format'
import type { AuthorQuestion, BankQuestion, BankRevision } from '../../../app/homeworkEditor'
import type { ListPage } from '../../../app/models'
import { useOperation } from '../../../app/useOperation'
import { useQuery } from '../../../app/useQuery'
import LitePagination from '../../../lite/LitePagination.vue'
import EditorButton from './EditorButton.vue'
import EditorField from './EditorField.vue'
import EditorIssues from './EditorIssues.vue'
import QuestionFields from './QuestionFields.vue'

const Pagination = defineAsyncComponent(() => import('../../../ui/components/AppPagination.vue'))
const props = defineProps<{ model: { item: BankQuestion; revisions: ListPage<BankRevision> }; lite?: boolean }>()
const router = useRouter()
const { pending, error, notice, issues, run } = useOperation()
const { page } = useQuery()
const question = ref<AuthorQuestion>(JSON.parse(JSON.stringify(props.model.item.question)))
const chapter = ref(props.model.item.chapter)
const difficulty = ref(String(props.model.item.difficulty))
watch(() => props.model.item.revisionId, () => {
  question.value = JSON.parse(JSON.stringify(props.model.item.question))
  chapter.value = props.model.item.chapter
  difficulty.value = String(props.model.item.difficulty)
})

async function save() {
  await run({ type: 'bank:revise', id: props.model.item.id, revision: props.model.item.revision,
    question: question.value, difficulty: Number(difficulty.value), chapter: chapter.value })
}

async function copy() {
  const result = await run({ type: 'bank:create', question: question.value, difficulty: Number(difficulty.value), chapter: chapter.value })
  if (result?.bankItem) await router.push({ name: 'teacher-bank-item', params: { id: result.bankItem.id } })
}

function archive() {
  if (window.confirm('归档此题？已有作业仍使用已保存的题目。')) void run({ type: 'bank:archive', id: props.model.item.id })
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div><RouterLink class="back-link" :to="{ name: 'teacher-bank' }">私人题库</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">题库题目</h1>
      <p>版本 {{ model.item.revision }}<template v-if="model.item.archivedAt"> · 已归档</template></p>
    </div></header>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <EditorIssues :issues="issues" :lite="lite" :questions="[question]" />
    <section class="surface-card stack">
      <div class="form-grid">
        <EditorField v-model="chapter" :lite="lite" label="章节" :disabled="pending || Boolean(model.item.archivedAt)" />
        <EditorField v-model="difficulty" :lite="lite" label="难度（1 至 5）" type="number" :disabled="pending || Boolean(model.item.archivedAt)" />
      </div>
      <QuestionFields v-model="question" :lite="lite" :disabled="pending || Boolean(model.item.archivedAt)" />
      <div class="button-row">
        <EditorButton v-if="!model.item.archivedAt" :lite="lite" :disabled="pending" primary @click="save">保存新版本</EditorButton>
        <EditorButton :lite="lite" :disabled="pending" @click="copy">复制题目</EditorButton>
        <RouterLink v-if="!model.item.archivedAt"
          :to="{ name: 'teacher-ai', query: { reference: model.item.revisionId } }">以已保存版本为参考出题</RouterLink>
        <EditorButton v-if="!model.item.archivedAt" :lite="lite" quiet :disabled="pending" @click="archive">归档</EditorButton>
      </div>
    </section>
    <section class="surface-card stack">
      <h2>版本记录</h2>
      <details v-for="item in model.revisions.items" :key="item.revisionId">
        <summary>版本 {{ item.revision }} · {{ formatDate(item.createdAt) }}</summary>
        <QuestionFields :model-value="item.question" :lite="lite" disabled />
        <p v-if="!model.item.archivedAt" class="revision-link">
          <RouterLink :to="{ name: 'teacher-ai', query: { reference: item.revisionId } }">以此版本为参考出题</RouterLink>
        </p>
      </details>
      <LitePagination v-if="lite" :rows="model.revisions" />
      <Pagination v-else :total="model.revisions.total" :page-size="model.revisions.pageSize" :page="model.revisions.page" @page="page" />
    </section>
  </div>
</template>
