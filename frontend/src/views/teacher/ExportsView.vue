<script setup lang="ts">
import CheckField from '../../ui/components/CheckField.vue'
import { computed, defineAsyncComponent, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useUiController } from '../../app/controller'
import { downloadBlob } from '../../app/download'
import { formatDate, questionTypes } from '../../app/format'
import { authorQuestionTypes } from '../../app/homeworkEditor'
import type { ExportKind, ExportsPage, SpreadsheetExport } from '../../app/publications'
import { useOperation } from '../../app/useOperation'
import { usePageRefresh } from '../../app/usePageRefresh'
import { useQuery } from '../../app/useQuery'
import LitePagination from '../../lite/LitePagination.vue'
import EditorButton from './editor/EditorButton.vue'
import EditorField from './editor/EditorField.vue'
import IssueList from '../../ui/components/IssueList.vue'

const props = defineProps<{ model: ExportsPage; lite?: boolean }>()
const Pagination = defineAsyncComponent(() => import('../../ui/components/AppPagination.vue'))
const { demo, operations } = useUiController()
const { run, pending, error, issues } = useOperation()
const { page, field } = useQuery()
const names: Record<ExportKind, string> = {
  class: '班级名单', grades: '作业成绩', knowledge: '知识点统计', analytics: '学情数据', bank: '私人题库',
}
const states = { QUEUED: '等待生成', RUNNING: '正在生成', SUCCEEDED: '可下载', FAILED: '生成失败', CANCELLED: '已取消' }
const tones = { QUEUED: 'secondary', RUNNING: 'secondary', SUCCEEDED: 'success', FAILED: 'error', CANCELLED: undefined }
const initial = field('kind').value
const kind = ref(Object.hasOwn(names, initial) ? initial : 'analytics')
const classId = ref(field('class').value)
const assignmentId = ref(field('assignment').value)
const fromDate = ref(field('from').value)
const toDate = ref(field('to').value)
const search = ref(field('q').value)
const chosenType = ref(field('questionType').value)
const chapter = ref(field('chapter').value)
const knowledge = ref(field('knowledge').value)
const difficulty = ref(field('difficulty').value)
const status = ref(field('status', 'active').value || 'active')
const details = ref(true)
const selected = ref<SpreadsheetExport>()
const password = ref('')
const dates = computed(() => kind.value !== 'class' && kind.value !== 'bank')
const { refresh } = usePageRefresh(() => props.model.items.items.some(item => ['QUEUED', 'RUNNING'].includes(item.state)))

async function create() {
  const bank = kind.value === 'bank'
  if (await run({ type: 'excel:export', input: {
    kind: kind.value as ExportKind, requestId: crypto.randomUUID(), details: details.value,
    classId: bank ? undefined : classId.value || undefined,
    assignmentId: kind.value === 'grades' ? assignmentId.value : undefined,
    fromDate: dates.value ? fromDate.value || undefined : undefined,
    toDate: dates.value ? toDate.value || undefined : undefined,
    q: bank ? search.value : undefined, questionType: bank ? chosenType.value || undefined : undefined,
    chapter: bank ? chapter.value : undefined, knowledge: bank ? knowledge.value : undefined,
    difficulty: bank && difficulty.value ? Number(difficulty.value) : undefined, status: bank ? status.value : undefined,
  } }) && props.model.items.page > 1) await page(1)
}

function open(item?: SpreadsheetExport) {
  selected.value = item
  password.value = ''
}

async function download() {
  if (!selected.value || (!operations && !password.value)) return
  const { id, kind } = selected.value
  const result = await run({ type: 'excel:download', id, password: password.value })
  password.value = ''
  if (result?.workbook) {
    downloadBlob(`banira-${kind}.xlsx`, result.workbook)
    open()
  }
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div>
      <RouterLink class="back-link" :to="{ name: 'teacher-analytics' }">学情分析</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">Excel 导出</h1>
    </div></header>
    <p v-if="demo">前端演示不生成工作簿。</p>
    <template v-else>
      <p v-if="error" role="alert">{{ error }}</p>
      <IssueList :issues="issues" />
      <section class="surface-card stack">
        <h2>新建导出</h2>
        <div class="form-grid">
          <EditorField v-model="kind" :lite="lite" label="导出内容" :options="Object.entries(names).map(([id, text]) => ({ id, text }))" />
          <EditorField v-if="kind !== 'bank'" v-model="classId" :lite="lite" label="班级"
            :options="[{ id: '', text: kind === 'class' ? '选择班级' : '全部班级' }, ...model.classes]" />
          <EditorField v-if="kind === 'grades'" v-model="assignmentId" :lite="lite" label="作业"
            :options="[{ id: '', text: '选择作业' }, ...model.assignments]" />
          <template v-if="dates">
            <EditorField v-model="fromDate" :lite="lite" type="date" :label="kind === 'grades' ? '提交日期从' : '发布日期从'" />
            <EditorField v-model="toDate" :lite="lite" type="date" label="截止日期" />
          </template>
          <template v-if="kind === 'bank'">
            <EditorField v-model="search" :lite="lite" label="题干关键字" :maxlength="160" />
            <EditorField v-model="chosenType" :lite="lite" label="题型"
              :options="[{ id: '', text: '全部题型' }, ...authorQuestionTypes.map(id => ({ id, text: questionTypes[id] }))]" />
            <EditorField v-model="chapter" :lite="lite" label="章节" :maxlength="120" />
            <EditorField v-model="knowledge" :lite="lite" label="知识点" :maxlength="40" />
            <EditorField v-model="difficulty" :lite="lite" label="难度（1 至 5）" type="number" />
            <EditorField v-model="status" :lite="lite" label="题库状态"
              :options="[{ id: 'active', text: '有效题目' }, { id: 'archived', text: '已归档' }, { id: 'all', text: '全部' }]" />
          </template>
        </div>
        <CheckField v-if="kind !== 'class' && kind !== 'knowledge'" :lite="lite" v-model="details">
          {{ kind === 'bank' ? '包括完整题目文档和判分规则' : '包括逐题明细' }}
        </CheckField>
        <div><EditorButton :lite="lite" primary :disabled="pending || (kind === 'class' && !classId) || (kind === 'grades' && !assignmentId)"
          @click="create">生成工作簿</EditorButton></div>
      </section>
      <section class="surface-card stack">
        <h2>我的导出</h2>
        <p class="muted">文件保留 24 小时，下载时需重新输入当前密码。</p>
        <p v-if="!model.items.items.length" class="empty-note">暂无导出记录。</p>
        <ul v-else class="row-list"><li v-for="item in model.items.items" :key="item.id">
          <div class="row-main">
            <strong>{{ names[item.kind] }}</strong> <span class="row-meta">{{ formatDate(item.createdAt) }} 创建</span>
            <span v-if="item.state === 'FAILED'">{{ item.errorCode === 'EXPORT_LIMIT' ? '请缩小筛选范围后重试。' : '请重新生成。' }}</span>
          </div>
          <span class="app-chip ui-chip" :data-tone="tones[item.state]">{{ states[item.state] }}</span>
          <EditorButton v-if="item.state === 'SUCCEEDED' && selected?.id !== item.id" :lite="lite" :disabled="pending" @click="open(item)">下载工作簿</EditorButton>
          <form v-if="selected?.id === item.id" class="controls" @submit.prevent="download">
            <EditorField v-if="!operations" v-model="password" :lite="lite" label="当前密码" type="password" :disabled="pending" />
            <EditorButton :lite="lite" primary :disabled="pending || (!operations && !password)" @click="download">确认下载</EditorButton>
            <EditorButton :lite="lite" quiet :disabled="pending" @click="open()">取消</EditorButton>
          </form>
        </li></ul>
        <div><EditorButton v-if="model.items.items.some(item => item.state === 'QUEUED' || item.state === 'RUNNING')"
          :lite="lite" @click="refresh">刷新状态</EditorButton></div>
        <LitePagination v-if="lite" :rows="model.items" />
        <Pagination v-else :total="model.items.total" :page="model.items.page" :page-size="model.items.pageSize" @page="page" />
      </section>
    </template>
  </div>
</template>
