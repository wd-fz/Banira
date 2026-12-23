<script setup lang="ts">
import { Save } from '@lucide/vue'
import { nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { canAdoptAnswer, formatDate, formatScore, programTestLabel, questionTypes } from '../../app/format'
import type { Grade } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppChip from '../../ui/components/AppChip.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppSwitch from '../../ui/components/AppSwitch.vue'
import AdoptedDraft from './AdoptedDraft.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import RichContent from '../../ui/components/RichContent.vue'
import ScoreSummary from '../../ui/components/ScoreSummary.vue'
import AnswerFeedback from '../student/AnswerFeedback.vue'
import ProgramInput from '../student/ProgramInput.vue'

const props = defineProps<{ model: Grade }>()
const route = useRoute()
const router = useRouter()
function gradeLink(id: string) {
  return { name: 'teacher-grade', params: { id }, query: route.query }
}
const revision = ref(0)
const entries = ref<Record<string, { score: string; feedback: string; adopt: boolean }>>({})
const { pending, error, issues, notice, code, run } = useOperation()

function loadEditor() {
  revision.value = props.model.revision
  entries.value = Object.fromEntries(props.model.answers.filter(entry => entry.editable).map(entry => [
    entry.question.id,
    { adopt: false, score: entry.scoreUnits == null ? '' : String(entry.scoreUnits / 100), feedback: entry.feedback ?? '' },
  ]))
}
watch(() => props.model.id, loadEditor, { immediate: true })

async function save(event: Event) {
  const next = (event as SubmitEvent).submitter?.getAttribute('value') === 'next' ? props.model.nextId : null
  const grades = Object.entries(entries.value).map(([questionId, value]) => ({
    questionId,
    acceptEquivalent: value.adopt,
    scoreUnits: value.adopt || value.score === '' ? null : Math.round(Number(value.score) * 100),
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
    <PageHeading :title="`批改 · ${model.studentName}`" :description="`${model.assignmentTitle} · ${formatDate(model.submittedAt)} 提交`"
      :back="{ to: { name: 'teacher-submissions', query: { ...route.query, assignment: model.assignmentId } }, label: '提交与批改' }">
      <template #summary><p>账号 {{ model.username }} · {{ model.classLabel }}</p></template>
      <template #actions>
        <AppButton v-if="model.previousId" :to="gradeLink(model.previousId)" variant="outlined" :disabled="pending">上一份</AppButton>
        <AppButton v-if="model.nextId" :to="gradeLink(model.nextId)" variant="outlined" :disabled="pending">下一份</AppButton>
        <AppButton v-if="model.answers.some(entry => entry.question.type === 'programming_full')" variant="outlined" :loading="pending" @click="rejudge">重新判分</AppButton>
      </template>
    </PageHeading>
    <ScoreSummary :score="model.score" />
    <form class="section-stack" @submit.prevent="save">
      <article v-for="(entry, index) in model.answers" :key="entry.question.id" class="surface-card stack">
        <div class="section-heading">
          <AppChip tone="primary">第 {{ index + 1 }} 题 · {{ questionTypes[entry.question.type] }}</AppChip>
          <span class="muted">{{ entry.editable && entry.question.type !== 'programming' ? '满分 ' + formatScore(entry.question.maxScoreUnits) : formatScore(entry.scoreUnits) + ' / ' + formatScore(entry.question.maxScoreUnits) }} 分</span>
        </div>
        <RichContent v-if="entry.question.contentFormat === 'markdown'" :value="entry.question.content" format="markdown" role="heading" aria-level="2" />
        <h2 v-else>{{ entry.question.content }}</h2>
        <template v-if="entry.question.type === 'programming' || entry.question.type === 'programming_full'">
          <ProgramInput v-if="entry.question.type === 'programming'" :code="entry.question.code" :blanks="entry.question.blanks" :samples="entry.question.samples" :ignore-input-prompts="entry.question.ignoreInputPrompts"
            :value="entry.answer" :checks="entry.detail?.blanks" disabled />
          <pre v-else>{{ entry.answer || '未作答' }}</pre>
          <p v-if="entry.detail?.equivalent" role="status">用例全部通过。标出的空没有匹配预设写法，请复核是否等价。按原规则为 {{ formatScore(entry.detail.suggestedUnits) }} 分。</p>
          <p v-if="entry.detail?.unavailable" class="review-answer">判分无法完成，请人工评分或在检查运行环境后重判。</p>
          <div v-else-if="entry.tests?.length" class="table-scroll">
            <table class="app-table program-tests">
              <caption class="sr-only">第 {{ index + 1 }} 题测试用例</caption>
              <thead><tr><th>输入</th><th>期望输出</th><th>实际输出与错误信息</th><th>结果</th><th>分值</th></tr></thead>
              <tbody>
                <tr v-for="(test, at) in entry.tests" :key="at">
                  <td><pre>{{ test.input || '（无）' }}</pre></td>
                  <td><pre>{{ test.output }}</pre></td>
                  <td>
                    <pre>{{ entry.detail?.tests[at]?.stdout == null ? '未记录' : entry.detail.tests[at]?.stdout || '（无输出）' }}</pre>
                    <pre v-if="entry.detail?.tests[at]?.stderr">{{ entry.detail.tests[at]?.stderr }}</pre>
                    <span v-if="entry.detail?.tests[at]?.truncated">输出已截断</span>
                  </td>
                  <td><AppChip :tone="entry.detail?.tests[at]?.passed ? 'success' : 'error'">{{ programTestLabel(entry.detail?.tests[at]) }}</AppChip></td>
                  <td>{{ formatScore(test.scoreUnits) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
        <AnswerFeedback :entry="entry" program-shown teacher />
        <div v-if="entry.editable && entries[entry.question.id]" class="grading-fields">
          <div v-if="canAdoptAnswer(entry)" class="stack">
            <AppSwitch v-model="entries[entry.question.id]!.adopt" label="采纳本题的等价写法并重判" :disabled="pending" />
            <p>请核对所有未匹配的空。保存时按已通过的测试重算为 {{ formatScore(entry.question.maxScoreUnits) }} 分，仅影响这份答卷。</p>
          </div>
          <p v-if="entry.detail?.adoptedBlanks?.length">已采纳本答卷的等价写法。</p>
          <AppTextField v-if="!entries[entry.question.id]!.adopt" v-model="entries[entry.question.id]!.score" :label="`第 ${index + 1} 题得分`" type="number" min="0"
            :max="entry.question.maxScoreUnits / 100" step="0.01" :disabled="pending"
            :hint="entry.question.type === 'programming' ? '已自动判分，可在此复核修改' : '留空表示待批改'" />
          <AppTextField v-model="entries[entry.question.id]!.feedback" :label="`第 ${index + 1} 题评语`"
            multiline maxlength="4000" :disabled="pending" />
        </div>
      </article>
      <AppNotice :error="error" :issues="issues" :notice="notice" />
      <div v-if="Object.keys(entries).length" class="button-row">
        <AppButton v-if="code === 'GRADE_CONFLICT'" variant="outlined" :loading="pending" @click="reload">加载最新评分并放弃本次修改</AppButton>
        <AppButton v-else type="submit" :loading="pending"><Save :size="18" aria-hidden="true" /> 保存评分</AppButton>
        <AppButton v-if="model.nextId && code !== 'GRADE_CONFLICT'" type="submit" value="next" :loading="pending">保存并批改下一份</AppButton>
      </div>
    </form>
    <AdoptedDraft v-if="model.draftVersionId" :key="model.id + ':' + model.revision" :version-id="model.draftVersionId" :submission-id="model.id" />
  </div>
</template>

<style scoped>
.program-tests pre { margin: 0; white-space: pre-wrap; font: .85rem/1.5 ui-monospace, Menlo, Consolas, monospace; }
.review-answer { padding: .75rem .85rem; border-radius: 14px; background: var(--app-surface-low); }
.review-answer p { color: var(--app-muted); white-space: pre-wrap; overflow-wrap: anywhere; }
.grading-fields { display: grid; grid-template-columns: minmax(145px, 1fr) minmax(0, 3fr); gap: .9rem; }
@media (max-width: 650px) { .grading-fields { grid-template-columns: 1fr; } }
</style>
