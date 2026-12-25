<script setup lang="ts">
import { defineAsyncComponent, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { aiStates, type GenerationInput, type GenerationList } from '../../app/ai'
import { formatDate, questionTypes } from '../../app/format'
import { authorQuestionTypes } from '../../app/homeworkEditor'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import LitePagination from '../../lite/LitePagination.vue'
import EditorButton from '../teacher/editor/EditorButton.vue'
import EditorField from '../teacher/editor/EditorField.vue'
import IssueList from '../../ui/components/IssueList.vue'

defineProps<{ model: GenerationList; lite?: boolean }>()
const Pagination = defineAsyncComponent(() => import('../../ui/components/AppPagination.vue'))
const router = useRouter()
const { page, field } = useQuery()
const revision = field('reference')
const { run, pending, error, issues } = useOperation()
const topic = ref('')
const scope = ref('')
const kind = ref('single_choice')
const count = ref('3')
const difficulty = ref('3')
const score = ref('1')
const language = ref('zh-CN')
const includeReference = ref(false)
const consent = ref(false)
const kinds = authorQuestionTypes.map(id => ({ id, text: questionTypes[id] }))

async function generate() {
  const result = await run({ type: 'ai:generate', input: {
    topic: topic.value.trim(), scope: scope.value.trim(), language: language.value as GenerationInput['language'],
    questionType: kind.value as GenerationInput['questionType'], count: Number(count.value),
    difficulty: Number(difficulty.value), scoreUnits: Math.round(Number(score.value) * 100),
    materialIds: includeReference.value && revision.value ? [revision.value] : [], consent: consent.value,
  } })
  if (result?.generationId) await router.push({ name: 'teacher-ai-generation', params: { id: result.generationId } })
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div>
      <RouterLink class="back-link" :to="{ name: 'teacher-templates' }">作业模板</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">AI 出题助手</h1>
    </div></header>
    <p v-if="!model.enabled" class="surface-card empty-note">学校暂未启用 AI 出题。<RouterLink :to="{ name: 'teacher-drafts' }">手工编辑作业</RouterLink></p>
    <p v-if="error" role="alert">{{ error }}</p>
    <IssueList :issues="issues" />
    <section v-if="model.enabled" class="surface-card stack" aria-label="出题要求">
      <div class="form-grid">
        <EditorField v-model="topic" :lite="lite" label="知识点" :maxlength="120" :disabled="pending" />
        <EditorField v-model="kind" :lite="lite" label="题型" :options="kinds" :disabled="pending" />
        <EditorField v-model="count" :lite="lite" label="题量（1 至 10）" type="number" :disabled="pending" />
        <EditorField v-model="difficulty" :lite="lite" label="难度（1 至 5）" :options="['1', '2', '3', '4', '5'].map(id => ({ id, text: id }))" :disabled="pending" />
        <EditorField v-model="score" :lite="lite" label="每题分值（分）" :disabled="pending" />
        <EditorField v-model="language" :lite="lite" label="出题语言" :options="[{ id: 'zh-CN', text: '简体中文' }, { id: 'en', text: 'English' }]" :disabled="pending" />
      </div>
      <EditorField v-model="scope" :lite="lite" label="教材范围和要求（可选）" :rows="3" :maxlength="600" :disabled="pending" />
      <label v-if="revision"><input v-model="includeReference" type="checkbox" :disabled="pending"> 允许把所选题库版本的题干发给模型</label>
      <p v-else><RouterLink :to="{ name: 'teacher-bank' }">从私人题库选择参考题干</RouterLink></p>
      <label><input v-model="consent" type="checkbox" :disabled="pending"> 确认发送教学要求，其中没有学生资料或凭据</label>
      <div><EditorButton :lite="lite" primary :disabled="pending || !consent || !topic.trim()" @click="generate">生成候选题</EditorButton></div>
    </section>
    <section v-if="model.items.items.length" class="surface-card stack">
      <h2>生成记录</h2>
      <ul class="row-list"><li v-for="item in model.items.items" :key="item.id">
        <span class="row-main">
          <RouterLink :to="{ name: 'teacher-ai-generation', params: { id: item.id } }">{{ item.topic || '候选题' }}</RouterLink>
          <span class="row-meta">{{ formatDate(item.createdAt) }}</span>
        </span>
        <span class="row-meta">{{ aiStates[item.state] }}</span>
      </li></ul>
      <LitePagination v-if="lite" :rows="model.items" />
      <Pagination v-else :total="model.items.total" :page="model.items.page" :page-size="model.items.pageSize" @page="page" />
    </section>
  </div>
</template>
