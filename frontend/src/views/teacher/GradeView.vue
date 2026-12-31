<script setup lang="ts">
import SubmissionComment from './SubmissionComment.vue'
import { Save } from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { canAdjustProgram, formatDate, formatScore, outcome, programScoreNote, programTestLabel, questionTypes } from '../../app/format'
import type { Grade, GradeReview } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppChip from '../../ui/components/AppChip.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import AppVerdict from '../../ui/components/AppVerdict.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import RichContent from '../../ui/components/RichContent.vue'
import ScoreSummary from '../../ui/components/ScoreSummary.vue'
import AnswerFeedback from '../student/AnswerFeedback.vue'
import ProgramInput from '../student/ProgramInput.vue'
import AdoptedDraft from './AdoptedDraft.vue'

const props = defineProps<{ model: Grade }>()
const route = useRoute()
const router = useRouter()
function gradeLink(id: string) {
  return { name: 'teacher-grade', params: { id }, query: route.query }
}
const paper = ref<HTMLFormElement>()
const results = computed(() => props.model.answers.map((entry, index) => ({
  number: index + 1, result: outcome(entry, entry.question.type === 'programming_full' && !entry.editable),
})))
function jump(index: number) {
  const answer = paper.value?.querySelector<HTMLElement>(`[data-grade-question="${index}"]`)
  answer?.focus({ preventScroll: true })
  answer?.scrollIntoView({ block: 'start' })
}

const revision = ref(0)
const entries = ref<Record<string, { score: string; feedback: string }>>({})
const { pending, error, issues, notice, code, run } = useOperation()
const problems = computed(() => issues.value.map(issue => {
  const index = props.model.answers.findIndex(entry => issue.path.startsWith(`grades.${entry.question.id}.`))
  return index < 0 ? issue : { path: `第 ${index + 1} 题`, message: issue.message }
}))

function currentGrade(entry: GradeReview) {
  return { score: entry.scoreUnits == null ? '' : String(entry.scoreUnits / 100), feedback: entry.feedback ?? '' }
}

function toggleAdjustment(entry: GradeReview) {
  const key = entry.question.id
  if (Object.hasOwn(entries.value, key)) delete entries.value[key]
  else entries.value[key] = currentGrade(entry)
}

function loadEditor() {
  revision.value = props.model.revision
  entries.value = Object.fromEntries(props.model.answers
    .filter(entry => entry.editable && !canAdjustProgram(entry))
    .map(entry => [entry.question.id, currentGrade(entry)]))
}
watch(() => props.model.id, loadEditor, { immediate: true })

async function save(event: Event) {
  const next = (event as SubmitEvent).submitter?.getAttribute('value') === 'next' ? props.model.nextId : null
  const grades = Object.entries(entries.value).map(([questionId, value]) => ({
    questionId,
    scoreUnits: value.score === '' ? null : Math.round(Number(value.score) * 100),
    feedback: value.feedback,
  }))
  if (await run({ type: 'grade:save', submissionId: props.model.id, revision: revision.value, grades })) {
    await nextTick()
    loadEditor()
    if (next) await router.push(gradeLink(next))
  }
}

async function reload() {
  if (await run({ type: 'page:reload', path: route.fullPath })) {
    await nextTick()
    loadEditor()
  }
}

async function rejudge() {
  if (await run({ type: 'grade:rejudge', submissionId: props.model.id })) loadEditor()
}
</script>

<template>
  <div class="page-stack">
    <PageHeading :title="`答卷 · ${model.studentName}`" :description="`${model.assignmentTitle} · ${formatDate(model.submittedAt)} 提交`"
      :back="{ to: { name: 'teacher-submissions', query: { ...route.query, assignment: model.assignmentId } }, label: '提交与批改' }">
      <template #summary><p>账号 {{ model.username }} · {{ model.classLabel }}</p></template>
      <template #actions>
        <AppButton v-if="model.previousId" :to="gradeLink(model.previousId)" variant="outlined" :disabled="pending">上一份</AppButton>
        <AppButton v-if="model.nextId" :to="gradeLink(model.nextId)" variant="outlined" :disabled="pending">下一份</AppButton>
        <AppButton v-if="model.answers.some(entry => entry.question.type === 'programming_full' && !entry.manuallyGraded)" variant="outlined" :loading="pending" @click="rejudge">重新判分</AppButton>
      </template>
    </PageHeading>
    <ScoreSummary label="最终成绩" :results="results" :maximum="formatScore(model.score.maxScoreUnits)"
      :score="model.score.totalScoreUnits == null ? undefined : formatScore(model.score.totalScoreUnits)" @select="jump">
      <p v-if="model.score.totalScoreUnits == null"><strong>待批改</strong> · 作业满分 {{ formatScore(model.score.maxScoreUnits) }} 分</p>
      <p>客观题得分 {{ formatScore(model.score.objectiveScoreUnits) }} / {{ formatScore(model.score.objectiveMaxUnits) }}</p>
    </ScoreSummary>
    <SubmissionComment :model="model" @saved="revision = model.revision" />
    <form ref="paper" class="section-stack" @submit.prevent="save">
      <article v-for="(entry, index) in model.answers" :key="entry.question.id" class="surface-card stack"
        :data-grade-question="index" :aria-label="`第 ${index + 1} 题`" tabindex="-1">
        <div class="question-head">
          <strong>第 {{ index + 1 }} 题</strong><span>{{ questionTypes[entry.question.type] }}</span>
          <AppVerdict :result="results[index]!.result" />
          <span class="question-points">{{ entry.scoreUnits == null ? '满分' : formatScore(entry.scoreUnits) + ' /' }} {{ formatScore(entry.question.maxScoreUnits) }} 分</span>
        </div>
        <RichContent class="question-text" :value="entry.question.content" :format="entry.question.contentFormat" role="heading" aria-level="2" />
        <template v-if="entry.question.type === 'programming' || entry.question.type === 'programming_full'">
          <ProgramInput v-if="entry.question.type === 'programming'" :code="entry.question.code" :blanks="entry.question.blanks" :samples="entry.question.samples" :ignore-input-prompts="entry.question.ignoreInputPrompts"
            :value="entry.answer" :checks="entry.tests?.length ? undefined : entry.detail?.blanks" disabled />
          <pre v-else class="student-code">{{ entry.answer || '未作答' }}</pre>
          <p v-if="entry.detail?.unavailable && entry.scoreUnits == null" class="grade-warning">判题服务未能完成测试，本题暂未自动给分。请检查运行环境或人工评分。</p>
          <div v-else-if="entry.tests?.length" class="table-scroll">
            <table class="app-table program-tests">
              <caption>隐藏用例<span class="sr-only">（第 {{ index + 1 }} 题）</span></caption>
              <thead><tr><th>输入</th><th>期望输出</th><th>实际输出与错误信息</th><th>结果</th></tr></thead>
              <tbody>
                <tr v-for="(test, at) in entry.tests" :key="at">
                  <td><pre>{{ test.input || '（无）' }}</pre></td>
                  <td><pre>{{ test.output }}</pre></td>
                  <td>
                    <pre>{{ entry.detail?.tests[at]?.stdout == null ? '未记录' : entry.detail.tests[at]?.stdout || '（无输出）' }}</pre>
                    <pre v-if="entry.detail?.tests[at]?.stderr" class="run-stderr">{{ entry.detail.tests[at]?.stderr }}</pre>
                    <span v-if="entry.detail?.tests[at]?.truncated">输出已截断</span>
                  </td>
                  <td><AppChip :tone="entry.detail?.tests[at]?.passed ? 'success' : 'error'">{{ programTestLabel(entry.detail?.tests[at]) }}</AppChip></td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
        <AnswerFeedback :entry="entry" program-shown teacher />
        <template v-if="canAdjustProgram(entry)">
          <div class="button-row">
            <span class="muted">{{ programScoreNote(entry) }}</span>
            <AppButton :disabled="pending" variant="tonal" :aria-expanded="!!entries[entry.question.id]" @click="toggleAdjustment(entry)">
              {{ entries[entry.question.id] ? '取消调整' : '调整分数' }}
            </AppButton>
          </div>
          <p v-if="entry.feedback && !entries[entry.question.id]">评语　{{ entry.feedback }}</p>
        </template>
        <div v-if="entry.editable && entries[entry.question.id]" class="form-grid grading-fields">
          <AppTextField v-model="entries[entry.question.id]!.score" :label="`第 ${index + 1} 题得分`" type="number" min="0"
            :max="entry.question.maxScoreUnits / 100" step="0.01" :disabled="pending"
            :required="canAdjustProgram(entry)" :hint="canAdjustProgram(entry) ? '保存后以新分数计入总分' : '留空表示待批改'" />
          <AppTextField v-model="entries[entry.question.id]!.feedback" :label="`第 ${index + 1} 题评语`"
            multiline maxlength="4000" :disabled="pending" />
        </div>
      </article>
      <AppNotice :error="error" :issues="problems" :notice="notice" />
      <div v-if="Object.keys(entries).length" class="button-row">
        <AppButton v-if="code === 'GRADE_CONFLICT'" variant="outlined" :loading="pending" @click="reload">加载最新评分并放弃本次修改</AppButton>
        <AppButton v-else type="submit" :variant="model.nextId ? 'outlined' : 'filled'" :loading="pending"><Save :size="18" aria-hidden="true" /> 保存评分</AppButton>
        <AppButton v-if="model.nextId && code !== 'GRADE_CONFLICT'" type="submit" value="next" :loading="pending">保存并批改下一份</AppButton>
      </div>
    </form>
    <AdoptedDraft v-if="model.draftVersionId" :key="model.id + ':' + model.revision" :version-id="model.draftVersionId" :submission-id="model.id" />
  </div>
</template>

<style scoped>
.program-tests caption { padding: 0 0 .5rem; font-size: 1rem; font-weight: 680; text-align: start; }
.program-tests pre { margin: 0; white-space: pre-wrap; font: .85rem/1.5 ui-monospace, Menlo, Consolas, monospace; }
.run-stderr { color: var(--app-error); }
.student-code { margin: 0; padding: .85rem 1rem; overflow-x: auto; border: 1px solid var(--app-border); border-radius: var(--app-radius-row); background: var(--app-surface-low); font: .92rem/1.6 ui-monospace, "SF Mono", Menlo, Consolas, monospace; }
.grade-warning { padding: .72rem .9rem; border-radius: var(--app-radius-row); background: var(--app-gold); color: var(--app-on-gold); }
[data-grade-question] { scroll-margin-top: 76px; }
.grading-fields { padding-top: 1rem; border-top: 1px solid var(--app-border); }
</style>
