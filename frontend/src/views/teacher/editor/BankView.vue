<script setup lang="ts">
import { defineAsyncComponent, computed, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useUiController } from '../../../app/controller'
import { formatScore, questionTypes } from '../../../app/format'
import { authorQuestionTypes, newQuestion, type BankQuestion } from '../../../app/homeworkEditor'
import type { ListPage } from '../../../app/models'
import { useOperation } from '../../../app/useOperation'
import { useQuery } from '../../../app/useQuery'
import LitePagination from '../../../lite/LitePagination.vue'
import AssemblyForm from './AssemblyForm.vue'
import EditorButton from './EditorButton.vue'
import EditorIssues from './EditorIssues.vue'
import EditorField from './EditorField.vue'
import QuestionFields from './QuestionFields.vue'
import SpreadsheetImport from '../SpreadsheetImport.vue'

defineProps<{ model: ListPage<BankQuestion>; lite?: boolean }>()
const Pagination = defineAsyncComponent(() => import('../../../ui/components/AppPagination.vue'))
const controller = useUiController()
const { error, notice, issues, pending, run } = useOperation()
const route = useRoute()
const router = useRouter()
const { update, field, page } = useQuery()
const draftId = computed(() => String(route.query.draft ?? ''))
const baseRevision = computed(() => Number(route.query.revision ?? 0))
const fields = ['q', 'kind', 'chapter', 'knowledge', 'difficulty', 'status'] as const
const filters = ref(Object.fromEntries(fields.map(key => [key, field(key).value])) as Record<typeof fields[number], string>)
const kinds = [{ id: '', text: '全部题型' },
  ...authorQuestionTypes.map(id => ({ id, text: questionTypes[id] })),
]
const states = [{ id: '', text: '有效题目' }, { id: 'archived', text: '已归档' }, { id: 'all', text: '全部状态' }]
const active = ref<ReturnType<typeof newQuestion>>()
const difficulty = ref('3')
const chapter = ref('')
const selected = ref<string[]>([])
const tags = ref('')

function search() {
  const values = Object.fromEntries(Object.entries(filters.value).map(([key, value]) => [key, value || undefined]))
  selected.value = []
  void update(values)
}

async function create() {
  if (!active.value) return
  const result = await run({ type: 'bank:create', question: active.value, difficulty: Number(difficulty.value), chapter: chapter.value })
  if (result) active.value = undefined
}

async function choose(revisionId: string) {
  const result = await run({ type: 'bank:add-to-draft', draftId: draftId.value, baseRevision: baseRevision.value, revisionId })
  if (result?.draft) await router.push({ name: 'teacher-editor', params: { id: result.draft.id } })
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div><RouterLink :to="{ name: 'teacher-templates' }">作业模板</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">私人题库</h1>
    </div></header>
    <p v-if="controller.demo">题库使用当前演示中的虚构数据。</p>
    <div class="button-row">
      <RouterLink v-if="draftId" :to="{ name: 'teacher-editor', params: { id: draftId } }">返回作业草稿</RouterLink>
      <RouterLink v-else-if="!controller.demo" :to="{ name: 'teacher-exports',
        query: { ...route.query, kind: 'bank', questionType: route.query.kind, page: undefined } }">导出当前题库</RouterLink>
      <EditorButton :lite="lite" :disabled="pending" @click="active = newQuestion('single_choice')">新建题目</EditorButton>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <EditorIssues :issues="issues" :lite="lite" :questions="active ? [active] : []" />
    <section v-if="active" class="surface-card stack">
      <h2>新建题库题目</h2>
      <EditorField v-model="chapter" :lite="lite" label="章节" :maxlength="120" />
      <EditorField v-model="difficulty" :lite="lite" label="难度（1 至 5）" type="number" />
      <QuestionFields v-model="active" :lite="lite" :disabled="pending" />
      <div class="button-row">
        <EditorButton :lite="lite" :disabled="pending" @click="active = undefined">取消</EditorButton>
        <EditorButton :lite="lite" :disabled="pending" primary @click="create">收录题库</EditorButton>
      </div>
    </section>
    <AssemblyForm v-if="!draftId && !controller.demo" :lite="lite" />
    <SpreadsheetImport v-if="!draftId" kind="question-bank" :lite="lite" />
    <search class="surface-card stack">
      <div class="form-grid">
        <EditorField v-model="filters.q" :lite="lite" label="题干关键字" @keyup.enter="search" />
        <EditorField v-model="filters.kind" :lite="lite" label="题型" :options="kinds" />
        <EditorField v-model="filters.chapter" :lite="lite" label="章节" />
        <EditorField v-model="filters.difficulty" :lite="lite" label="难度" type="number" />
        <EditorField v-model="filters.knowledge" :lite="lite" label="知识点" />
        <EditorField v-model="filters.status" :lite="lite" label="状态" :options="states" />
      </div>
      <div><EditorButton :lite="lite" @click="search">搜索题库</EditorButton></div>
    </search>
    <p v-if="!model.items.length">没有符合条件的题目。</p>
    <ul v-else class="surface-card stack">
      <li v-for="item in model.items" :key="item.id">
        <label v-if="!item.archivedAt && !draftId && !controller.demo">
          <input v-model="selected" type="checkbox" :value="item.id">选择题目
        </label>
        <RouterLink :to="{ name: 'teacher-bank-item', params: { id: item.id } }">{{ item.question.content }}</RouterLink>
        · {{ questionTypes[item.question.type] }} · {{ formatScore(item.question.maxScoreUnits) }} 分 · 难度 {{ item.difficulty }}
        <span v-if="item.chapter"> · {{ item.chapter }}</span>
        <span v-if="item.question.knowledgePoints?.length"> · {{ item.question.knowledgePoints.join('、') }}</span>
        <EditorButton v-if="draftId && !item.archivedAt" :lite="lite" :disabled="pending"
          @click="choose(item.revisionId)">加入草稿</EditorButton>
      </li>
    </ul>
    <div v-if="selected.length" class="button-row">
      <EditorField v-model="tags" :lite="lite" label="追加知识点（逗号分隔）" />
      <EditorButton :lite="lite" :disabled="pending || !tags.trim()"
        @click="run({ type: 'bank:tag', ids: selected, knowledge: tags.split(/[,，]/).map(value => value.trim()).filter(Boolean) })">
        为所选题目添加知识点
      </EditorButton>
    </div>
    <LitePagination v-if="lite" :rows="model" />
    <Pagination v-else :total="model.total" :page-size="model.pageSize" :page="model.page" @page="page" />
  </div>
</template>
