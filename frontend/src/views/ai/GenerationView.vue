<script setup lang="ts">
import CheckField from '../../ui/components/CheckField.vue'
import { ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { aiStates, type Generation } from '../../app/ai'
import { formatDate } from '../../app/format'
import { useOperation } from '../../app/useOperation'
import { usePageRefresh } from '../../app/usePageRefresh'
import EditorButton from '../teacher/editor/EditorButton.vue'
import QuestionFields from '../teacher/editor/QuestionFields.vue'

const props = defineProps<{ model: Generation; lite?: boolean }>()
const router = useRouter()
const { run, pending, error } = useOperation()
const { disconnected, refresh } = usePageRefresh(() => props.model.state === 'PENDING')
const accepted = ref<string[]>([])

async function accept() {
  const result = await run({ type: 'ai:accept', id: props.model.id, questionIds: accepted.value })
  if (result?.draftId) await router.push({ name: 'teacher-editor', params: { id: result.draftId } })
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div>
      <RouterLink class="back-link" :to="{ name: 'teacher-ai' }">AI 出题助手</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">{{ model.topic || '审核候选题' }}</h1>
      <p role="status">{{ aiStates[model.state] }} · 记录保留至 {{ formatDate(model.expiresAt) }}</p>
    </div></header>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="disconnected" role="status">结果暂时无法刷新。</p>
    <div v-if="model.state === 'PENDING'" class="button-row">
      <EditorButton :lite="lite" @click="refresh">刷新状态</EditorButton>
      <EditorButton :lite="lite" :disabled="pending" @click="run({ type: 'ai:cancel-generation', id: model.id })">取消生成</EditorButton>
    </div>
    <p v-if="model.state === 'FAILED'">生成或校验失败（{{ model.errorCode }}）。可返回出题助手重试。</p>
    <p v-if="model.draftId"><RouterLink :to="{ name: 'teacher-editor', params: { id: model.draftId } }">继续编辑已保存的作业草稿</RouterLink></p>
    <section v-if="model.document && model.state === 'SUCCEEDED'" class="stack">
      <h2>{{ model.document.questions.length }} 道候选题</h2>
      <p>请逐题核对题干、答案、分值和编程用例。AI 可能出错，勾选的题目会保存到可编辑的作业草稿。</p>
      <article v-for="(question, index) in model.document.questions" :key="question.id" class="surface-card stack">
        <details>
          <summary>查看第 {{ index + 1 }} 题</summary>
          <QuestionFields :model-value="question" :lite="lite" disabled />
        </details>
        <CheckField :lite="lite" v-model="accepted" :value="question.id" :disabled="pending">确认第 {{ index + 1 }} 题</CheckField>
      </article>
      <div><EditorButton :lite="lite" primary :disabled="pending || !accepted.length" @click="accept">将所选题目保存为草稿</EditorButton></div>
    </section>
  </div>
</template>
