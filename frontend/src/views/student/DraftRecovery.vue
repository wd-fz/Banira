<script setup lang="ts">
import { answerText, formatDate } from '../../app/format'
import type { DraftState, Question } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import EditorButton from '../teacher/editor/EditorButton.vue'

const props = defineProps<{ assignmentId: string; draft: Extract<DraftState, { status: 'local-conflict' }>; questions: Question[]; lite?: boolean }>()
const { pending, error, run } = useOperation()

function choose(id: string | null) {
  void run({ type: 'draft:choose-cache', assignmentId: props.assignmentId, id })
}
</script>

<template>
  <section class="surface-card stack" aria-label="选择本机草稿">
    <h2>选择本机草稿</h2>
    <p>不同窗口保存了不同的作答。比较后选择要恢复的一份。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <ol>
      <li v-for="(choice, at) in draft.choices" :key="choice.id">
        <details>
          <summary>本机草稿 {{ at + 1 }} · {{ formatDate(new Date(choice.editedAt).toISOString()) }}</summary>
          <p v-if="choice.submitted">这份草稿有一项待核对的交卷请求。</p>
          <ol>
            <li v-for="question in questions" :key="question.id">{{ answerText(question, choice.answers[question.id]) }}</li>
          </ol>
          <EditorButton :lite="lite" :disabled="pending" @click="choose(choice.id)">恢复本机草稿 {{ at + 1 }}</EditorButton>
        </details>
      </li>
    </ol>
    <div><EditorButton :lite="lite" :disabled="pending" @click="choose(null)">采用服务端草稿并清除上述本机草稿</EditorButton></div>
  </section>
</template>
