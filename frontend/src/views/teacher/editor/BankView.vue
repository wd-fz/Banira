<script setup lang="ts">
import CheckField from '../../../ui/components/CheckField.vue'
import { computed, defineAsyncComponent, reactive, ref, type Ref } from 'vue'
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
import EditorField from './EditorField.vue'
import EditorIssues from './EditorIssues.vue'
import QuestionFields from './QuestionFields.vue'
import SpreadsheetImport from '../SpreadsheetImport.vue'

defineProps<{ model: ListPage<BankQuestion>; lite?: boolean }>()
const Pagination = defineAsyncComponent(() => import('../../../ui/components/AppPagination.vue'))
const controller = useUiController()
const { error, notice, issues, pending, run } = useOperation()
const route = useRoute()
const router = useRouter()
const { update, draft, page } = useQuery()
const draftId = computed(() => String(route.query.draft ?? ''))
const baseRevision = computed(() => Number(route.query.revision ?? 0))
const fields = ['q', 'kind', 'chapter', 'knowledge', 'difficulty', 'status'] as const
const filters = reactive(Object.fromEntries(fields.map(key => [key, draft(key)])) as Record<typeof fields[number], Ref<string>>)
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
  const values = Object.fromEntries(Object.entries(filters).map(([key, value]) => [key, value || undefined]))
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
    <header class="page-heading"><div>
      <RouterLink v-if="draftId" class="back-link" :to="{ name: 'teacher-editor', params: { id: draftId } }">返回作业草稿</RouterLink>
      <RouterLink v-else class="back-link" :to="{ name: 'teacher-templates' }">作业模板</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">私人题库</h1>
      <p v-if="controller.demo">题库使用当前演示中的虚构数据。</p>
    </div>
    <div class="button-row">
      <EditorButton v-if="!draftId && !controller.demo" :lite="lite" quiet :to="{ name: 'teacher-exports',
        query: { ...route.query, kind: 'bank', questionType: route.query.kind, page: undefined } }">导出当前题库</EditorButton>
      <EditorButton :lite="lite" primary :disabled="pending" @click="active = newQuestion('single_choice')">新建题目</EditorButton>
    </div></header>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <EditorIssues :issues="issues" :lite="lite" :questions="active ? [active] : []" />
    <section v-if="active" class="surface-card stack">
      <h2>新建题库题目</h2>
      <div class="form-grid">
        <EditorField v-model="chapter" :lite="lite" label="章节" :maxlength="120" />
        <EditorField v-model="difficulty" :lite="lite" label="难度（1 至 5）" type="number" />
      </div>
      <QuestionFields v-model="active" :lite="lite" :disabled="pending" />
      <div class="button-row">
        <EditorButton :lite="lite" :disabled="pending" primary @click="create">收录题库</EditorButton>
        <EditorButton :lite="lite" quiet :disabled="pending" @click="active = undefined">取消</EditorButton>
      </div>
    </section>
    <!-- Not a <search> element: Vue would take that for the search function above and render nothing. -->
    <form role="search" class="surface-card stack" @submit.prevent="search">
      <div class="form-grid">
        <EditorField v-model="filters.q" :lite="lite" label="题干关键字" />
        <EditorField v-model="filters.kind" :lite="lite" label="题型" :options="kinds" />
        <EditorField v-model="filters.chapter" :lite="lite" label="章节" />
        <EditorField v-model="filters.difficulty" :lite="lite" label="难度" type="number" />
        <EditorField v-model="filters.knowledge" :lite="lite" label="知识点" />
        <EditorField v-model="filters.status" :lite="lite" label="状态" :options="states" />
      </div>
      <div><EditorButton :lite="lite" submit>搜索题库</EditorButton></div>
    </form>
    <p v-if="!model.items.length" class="surface-card empty-note">没有符合条件的题目。</p>
    <section v-else class="surface-card">
      <ul class="row-list">
        <li v-for="item in model.items" :key="item.id">
          <CheckField v-if="!item.archivedAt && !draftId && !controller.demo" :lite="lite" v-model="selected" :value="item.id" :aria-label="'选择题目：' + item.question.content.slice(0, 40)" />
          <div class="row-main">
            <RouterLink :to="{ name: 'teacher-bank-item', params: { id: item.id } }">{{ item.question.content }}</RouterLink>
            <span class="row-meta">{{ [questionTypes[item.question.type], formatScore(item.question.maxScoreUnits) + ' 分', '难度 ' + item.difficulty,
              item.chapter, item.question.knowledgePoints?.join('、')].filter(Boolean).join(' · ') }}</span>
          </div>
          <span v-if="item.archivedAt" class="app-chip ui-chip">已归档</span>
          <EditorButton v-else-if="draftId" :lite="lite" :disabled="pending" @click="choose(item.revisionId)">加入草稿</EditorButton>
        </li>
      </ul>
    </section>
    <section v-if="selected.length" class="surface-card controls">
      <EditorField v-model="tags" :lite="lite" label="追加知识点（逗号分隔）" />
      <EditorButton :lite="lite" :disabled="pending || !tags.trim()"
        @click="run({ type: 'bank:tag', ids: selected, knowledge: tags.split(/[,，]/).map(value => value.trim()).filter(Boolean) })">
        为所选 {{ selected.length }} 题添加知识点
      </EditorButton>
    </section>
    <LitePagination v-if="lite" :rows="model" />
    <Pagination v-else :total="model.total" :page-size="model.pageSize" :page="model.page" @page="page" />
    <AssemblyForm v-if="!draftId && !controller.demo" :lite="lite" />
    <SpreadsheetImport v-if="!draftId" kind="question-bank" :lite="lite" />
  </div>
</template>
