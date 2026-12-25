<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useUiController } from '../../app/controller'
import { formatDate, questionTypes } from '../../app/format'
import { quizStateName, type QuizInput, type QuizList } from '../../app/live'
import type { ListPage, Question } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import { usePageRefresh } from '../../app/usePageRefresh'
import LitePagination from '../../lite/LitePagination.vue'
import EditorButton from '../teacher/editor/EditorButton.vue'
import EditorField from '../teacher/editor/EditorField.vue'
import IssueList from '../../ui/components/IssueList.vue'

const props = defineProps<{ model: QuizList; lite?: boolean }>()
const Pagination = defineAsyncComponent(() => import('../../ui/components/AppPagination.vue'))
const route = useRoute()
const router = useRouter()
const teacher = computed(() => route.meta.role === 'teacher')
const { demo } = useUiController()
const { page } = useQuery()
const { run, pending, error, issues } = useOperation()
const { refresh } = usePageRefresh(() => !teacher.value)
const sourceChoices = [{ id: 'version', text: '原生作业版本' }, { id: 'bank', text: '私人题库' }]
const input = ref<QuizInput>()
const q = ref('')
const candidates = ref<ListPage<{ id: string; text: string; kind: string }>>()
const selected = ref<{ id: string; text: string }[]>([])
const selectedIds = computed(() => new Set(selected.value.map(item => item.id)))

const room = (id: string) => ({ name: teacher.value ? 'teacher-live-room' : 'student-live-room', params: { id } })

function begin() {
  input.value = { title: '', classIds: [], source: 'version', questionIds: [], durationSeconds: 30, allowChanges: true }
  candidates.value = undefined
  selected.value = []
  q.value = ''
}

async function find(at = 1) {
  const record = input.value
  if (!record || (record.source === 'version' && !record.sourceId)) return
  const result = await run({ type: 'live:questions', version: record.source === 'version' ? record.sourceId : undefined, q: q.value.trim(), page: at })
  candidates.value = result?.liveQuestions
}

function choose(id: string, text?: string) {
  if (text) selected.value.push({ id, text })
  else selected.value = selected.value.filter(item => item.id !== id)
}

function selectSource(value: string) {
  if (!input.value) return
  input.value.sourceId = value
  candidates.value = undefined
  selected.value = []
  if (value || input.value.source === 'bank') void find()
}

async function create() {
  if (!input.value) return
  const response = await run({ type: 'live:create', input: { ...input.value, questionIds: [...selectedIds.value] } })
  if (response?.quizId) await router.push({ name: 'teacher-live-room', params: { id: response.quizId } })
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading">
      <div>
        <h1 v-if="!lite" id="page-title" tabindex="-1">实时课堂</h1>
        <p v-if="demo">演示课堂使用虚构的学生和题目。</p>
      </div>
      <EditorButton v-if="teacher" :lite="lite" :disabled="pending" primary @click="begin">创建课堂测验</EditorButton>
      <EditorButton v-else :lite="lite" @click="refresh">刷新课堂</EditorButton>
    </header>
    <p v-if="error" role="alert">{{ error }}</p>
    <IssueList :issues="issues" />
    <section v-if="input" class="surface-card stack">
      <h2>新建课堂测验</h2>
      <EditorField v-model="input.title" :lite="lite" label="测验名称" :maxlength="160" :disabled="pending" />
      <fieldset class="check-group" :disabled="pending"><legend>参加班级（名单在开始测验时确定）</legend>
        <p v-if="!model.classes?.length">还没有班级，请先到班级管理中创建。</p>
        <p v-for="item in model.classes" :key="item.id">
          <label><input v-model="input.classIds" type="checkbox" :value="item.id"> {{ item.text }}</label>
        </p>
      </fieldset>
      <div class="form-grid">
        <EditorField :lite="lite" label="默认每题时长（秒）" type="number" :model-value="String(input.durationSeconds)"
          :disabled="pending" @update:model-value="input.durationSeconds = Number($event)" />
        <EditorField :lite="lite" label="题目来源" :options="sourceChoices" :model-value="input.source" :disabled="pending"
          @update:model-value="input.source = $event as QuizInput['source']; selectSource('')" />
        <EditorField v-if="input.source === 'version'" :lite="lite" label="作业版本"
          :options="[{ id: '', text: '选择版本' }, ...(model.versions ?? [])]" :model-value="input.sourceId ?? ''"
          :disabled="pending" @update:model-value="selectSource" />
      </div>
      <label><input v-model="input.allowChanges" type="checkbox" :disabled="pending"> 开放期间允许修改答案</label>
      <div class="controls">
        <EditorField v-model="q" :lite="lite" label="搜索可选题目" @keyup.enter="find(1)" />
        <EditorButton :lite="lite" :disabled="pending || (input.source === 'version' && !input.sourceId)" @click="find()">搜索</EditorButton>
      </div>
      <fieldset v-if="candidates" class="check-list" :disabled="pending"><legend>选择题目，按选中顺序开放</legend>
        <p v-if="!candidates.items.length">没有符合条件的客观题。</p>
        <p v-for="item in candidates.items" :key="item.id">
          <label><input type="checkbox" :checked="selectedIds.has(item.id)"
            :disabled="selected.length === 50 && !selectedIds.has(item.id)"
            @change="choose(item.id, ($event.target as HTMLInputElement).checked ? item.text : undefined)">
            {{ item.text }} · {{ questionTypes[item.kind as Question['type']] }}
          </label>
        </p>
        <div v-if="candidates.total > candidates.pageSize" class="button-row">
          <EditorButton :lite="lite" :disabled="candidates.page <= 1" @click="find(candidates.page - 1)">上一页题目</EditorButton>
          <EditorButton :lite="lite" :disabled="candidates.page * candidates.pageSize >= candidates.total" @click="find(candidates.page + 1)">下一页题目</EditorButton>
        </div>
      </fieldset>
      <details v-if="selected.length"><summary>已选 {{ selected.length }} 题，查看开放顺序</summary>
        <ol class="row-list"><li v-for="(item, index) in selected" :key="item.id">
          <span class="row-main">{{ lite ? '' : `${index + 1}. ` }}{{ item.text }}</span>
          <EditorButton :lite="lite" quiet :disabled="pending" @click="choose(item.id)">移除</EditorButton>
        </li></ol>
      </details>
      <div class="button-row">
        <EditorButton :lite="lite" primary :disabled="pending || !input.title.trim() || !input.classIds.length || !selected.length"
          @click="create">保存课堂测验</EditorButton>
        <EditorButton :lite="lite" quiet :disabled="pending" @click="input = undefined">取消</EditorButton>
      </div>
    </section>
    <p v-if="!model.quizzes.items.length" class="surface-card empty-note">
      {{ teacher ? '还没有课堂测验。' : '暂无课堂测验。教师创建测验后，会出现在这里。' }}
    </p>
    <section v-else class="surface-card">
      <ul class="row-list">
        <li v-for="quiz in model.quizzes.items" :key="quiz.id">
          <div class="row-main">
            <RouterLink :to="room(quiz.id)">{{ quiz.title }}</RouterLink>
            <span class="row-meta">{{ formatDate(quiz.createdAt) }} 创建</span>
          </div>
          <span class="app-chip ui-chip" :data-tone="quiz.state === 'ACTIVE' ? 'primary' : undefined">{{ quizStateName[quiz.state] }}</span>
          <template v-if="!teacher && (quiz.state === 'ACTIVE' || quiz.state === 'LOBBY')">
            <span v-if="lite"> · {{ quiz.state === 'LOBBY' ? '可提前加入候场' : '可以加入' }}</span>
            <EditorButton v-else :primary="quiz.state === 'ACTIVE'" :to="room(quiz.id)">{{ quiz.state === 'LOBBY' ? '提前加入候场' : '进入课堂' }}</EditorButton>
          </template>
        </li>
      </ul>
    </section>
    <LitePagination v-if="lite" :rows="model.quizzes" />
    <Pagination v-else :total="model.quizzes.total" :page="model.quizzes.page" :page-size="model.quizzes.pageSize" @page="page" />
  </div>
</template>
