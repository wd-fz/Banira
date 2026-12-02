<script setup lang="ts">
import { Save } from '@lucide/vue'
import { nextTick, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { answerText, formatDate, formatScore, questionTypes } from '../../app/format'
import type { Grade } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppChip from '../../ui/components/AppChip.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import ScoreSummary from '../../ui/components/ScoreSummary.vue'

const props = defineProps<{ model: Grade }>()
const route = useRoute()
const revision = ref(0)
const entries = ref<Record<string, { score: string; feedback: string }>>({})
const { pending, error, issues, notice, code, run } = useOperation()

function loadEditor() {
  revision.value = props.model.revision
  entries.value = Object.fromEntries(props.model.answers.filter(entry => entry.editable).map(entry => [
    entry.question.id,
    { score: entry.scoreUnits == null ? '' : String(entry.scoreUnits / 100), feedback: entry.feedback ?? '' },
  ]))
}
watch(() => props.model.id, loadEditor, { immediate: true })

async function save() {
  const grades = Object.entries(entries.value).map(([questionId, value]) => ({
    questionId,
    scoreUnits: value.score === '' ? null : Math.round(Number(value.score) * 100),
    feedback: value.feedback,
  }))
  if (await run({ type: 'grade:save', submissionId: props.model.id, revision: revision.value, grades })) {
    await nextTick()
    loadEditor()
  }
}

async function reload() {
  if (await run({ type: 'page:reload', path: route.fullPath })) {
    await nextTick()
    loadEditor()
  }
}
</script>

<template>
  <div class="page-stack">
    <PageHeading :title="`批改 · ${model.studentName}`" :description="`${model.assignmentTitle} · ${formatDate(model.submittedAt)} 提交`"
      :back="{ to: { name: 'teacher-submissions', query: { assignment: model.assignmentId } }, label: '提交与批改' }" />
    <ScoreSummary :score="model.score" />
    <form class="section-stack" @submit.prevent="save">
      <article v-for="(entry, index) in model.answers" :key="entry.question.id" class="surface-card stack">
        <div class="section-heading">
          <AppChip tone="primary">第 {{ index + 1 }} 题 · {{ questionTypes[entry.question.type] }}</AppChip>
          <span class="muted">{{ entry.editable ? '满分 ' + formatScore(entry.question.maxScoreUnits) : formatScore(entry.scoreUnits) + ' / ' + formatScore(entry.question.maxScoreUnits) }} 分</span>
        </div>
        <h2>{{ entry.question.content }}</h2>
        <div class="review-answer"><strong>学生作答</strong><p>{{ answerText(entry.question, entry.answer) }}</p></div>
        <div v-if="entry.editable && entries[entry.question.id]" class="grading-fields">
          <AppTextField v-model="entries[entry.question.id]!.score" :label="`第 ${index + 1} 题得分`" type="number" min="0"
            :max="entry.question.maxScoreUnits / 100" step="0.01" hint="留空表示待批改" :disabled="pending" />
          <AppTextField v-model="entries[entry.question.id]!.feedback" :label="`第 ${index + 1} 题评语`"
            multiline maxlength="4000" :disabled="pending" />
        </div>
      </article>
      <AppNotice :error="error" :issues="issues" :notice="notice" />
      <div v-if="Object.keys(entries).length" class="button-row">
        <AppButton v-if="code === 'GRADE_CONFLICT'" variant="outlined" :loading="pending" @click="reload">加载最新评分并放弃本次修改</AppButton>
        <AppButton v-else type="submit" :loading="pending"><Save :size="18" aria-hidden="true" /> 保存评分</AppButton>
      </div>
    </form>
  </div>
</template>

<style scoped>
.review-answer { padding: .75rem .85rem; border-radius: 14px; background: var(--app-surface-low); }
.review-answer p { color: var(--app-muted); white-space: pre-wrap; overflow-wrap: anywhere; }
.grading-fields { display: grid; grid-template-columns: minmax(145px, 1fr) minmax(0, 3fr); gap: .9rem; }
@media (max-width: 650px) { .grading-fields { grid-template-columns: 1fr; } }
</style>
