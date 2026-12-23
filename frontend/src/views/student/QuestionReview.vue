<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { awaitsTeacher } from '../../app/format'
import type { AnswerReview } from '../../app/models'
import RichContent from '../../ui/components/RichContent.vue'
import AnswerFeedback from './AnswerFeedback.vue'
import ProgramInput from './ProgramInput.vue'
import ProgramTrial from './ProgramTrial.vue'

/** An answer that can no longer change: how it was marked, the reference program, and why. */
const props = defineProps<{
  entry: AnswerReview
  /** On a marked paper: heads the question with this number. The question itself goes in the slot. */
  number?: number
  judging?: boolean
}>()
const checks = computed(() => {
  const matches = props.entry.blankMatches
  return matches && awaitsTeacher(props.entry) ? Object.fromEntries(Object.entries(matches).map(([id, match]) => [id, match || null])) : matches
})
const CodeEditor = defineAsyncComponent(() => import('../../ui/components/AppCodeEditor.vue'))
</script>

<template>
  <div class="question-review">
    <AnswerFeedback :entry="entry" :number="number" :pending-judge="judging" program-shown>
      <slot />
      <ProgramInput v-if="entry.question.type === 'programming'" :code="entry.question.code" :blanks="entry.question.blanks"
        :samples="entry.question.samples" :ignore-input-prompts="entry.question.ignoreInputPrompts" :value="entry.answer" :checks="checks" disabled />
      <template v-else-if="entry.question.type === 'programming_full'">
        <template v-if="typeof entry.answer === 'string' && entry.answer.trim()">
          <CodeEditor label="已提交的 Python 代码" :model-value="entry.answer" readonly />
          <ProgramTrial :code="entry.answer" :samples="entry.question.samples" :ignore-input-prompts="entry.question.ignoreInputPrompts" readonly />
        </template>
        <p v-else-if="entry.scoreUnits == null">未作答</p>
      </template>
    </AnswerFeedback>
    <section v-if="entry.solution != null && entry.question.type === 'programming'" class="review-note">
      <h3>参考程序</h3>
      <ProgramInput :code="entry.question.code" :blanks="entry.question.blanks" :value="entry.solution" disabled code-only />
    </section>
    <section v-if="entry.explanation" class="review-note">
      <h3>解析</h3><RichContent :value="entry.explanation" :format="entry.explanationFormat" />
    </section>
    <section v-if="entry.feedback" class="review-note">
      <h3>教师评语</h3><p>{{ entry.feedback }}</p>
    </section>
  </div>
</template>

<style scoped>
.question-review { display: grid; grid-template-columns: minmax(0, 1fr); gap: .8rem; }
.review-note { display: grid; grid-template-columns: minmax(0, 1fr); gap: .3rem; padding: .8rem .95rem; border-radius: var(--app-radius-row); background: var(--app-surface-low); }
.review-note h3 { font-size: .9rem; font-weight: 680; }
.review-note p { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
