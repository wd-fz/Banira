<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import type { Answers } from '../../../app/models'
import type { PracticeSet } from '../../../app/practice'
import { useOperation } from '../../../app/useOperation'
import LiteQuestionInput from '../../../lite/LiteQuestionInput.vue'
import EditorButton from '../../teacher/editor/EditorButton.vue'

const props = defineProps<{ model: PracticeSet; lite?: boolean }>()
const RichContent = defineAsyncComponent(() => import('../../../ui/components/RichContent.vue'))
const QuestionInput = defineAsyncComponent(() => import('../QuestionInput.vue'))
const router = useRouter()
const route = useRoute()
const requested = computed(() => {
  const count = Number(route.query.requested)
  return [5, 10, 20].includes(count) && count > props.model.questionCount ? count : null
})
const { run, pending, error } = useOperation()
const index = ref(0)
const item = computed(() => props.model.questions[index.value])
const answers = ref<Answers>({})
const receipt = ref<string>()

async function submit() {
  if (!receipt.value && !window.confirm('提交本次练习并查看结果？')) return
  receipt.value ??= crypto.randomUUID()
  const result = await run({ type: 'practice:submit', id: props.model.id, requestId: receipt.value, answers: answers.value })
  if (result?.practiceResult) await router.push({ name: 'student-practice-result', params: { id: result.practiceResult.id } })
}
</script>
<template>
  <div class="page-stack">
    <header class="page-heading"><div><RouterLink :to="{ name: 'student-review' }">复习</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">{{ model.title }}</h1><h2 v-else>{{ model.title }}</h2>
    </div></header>
    <p v-if="requested" role="status">本次请求 {{ requested }} 题，符合条件且不重复的已公开题目只有 {{ model.questionCount }} 题。</p>
    <p>共 {{ model.questionCount }} 题，练习分数单独记录。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <section v-if="item" class="surface-card stack" :key="item.id">
      <h2>第 {{ index + 1 }} 题</h2>
      <p v-if="lite" id="practice-question">{{ item.content }}</p>
      <RichContent v-else id="practice-question" :value="item.content" :format="item.contentFormat" />
      <LiteQuestionInput v-if="lite" :question="item" label-id="practice-question" :disabled="pending || Boolean(receipt)"
        :model-value="answers[item.id]" @update:model-value="answers[item.id] = $event" />
      <QuestionInput v-else :question="item" label-id="practice-question" :disabled="pending || Boolean(receipt)"
        :value="answers[item.id]" @change="answers[item.id] = $event" />
      <div class="button-row">
        <EditorButton :lite="lite" :disabled="index === 0" @click="index -= 1">上一题</EditorButton>
        <EditorButton :lite="lite" :disabled="index + 1 === model.questionCount" @click="index += 1">下一题</EditorButton>
        <EditorButton :lite="lite" primary :disabled="pending" @click="submit">{{ receipt ? '核对提交' : '提交练习' }}</EditorButton>
      </div>
    </section>
  </div>
</template>
