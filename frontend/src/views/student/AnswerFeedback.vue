<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { answerText, blankLabel, formatScore, optionLabel, outcome, verdictLabels } from '../../app/format'
import type { Answer, AnswerReview, GradeReview } from '../../app/models'
import LiteText from '../../lite/LiteText.vue'

const props = defineProps<{
  entry: AnswerReview | GradeReview
  lite?: boolean
  teacher?: boolean
  pendingJudge?: boolean
  programShown?: boolean
}>()
const RichContent = defineAsyncComponent(() => import('../../ui/components/RichContent.vue'))
const question = computed(() => props.entry.question)
const decision = computed(() => outcome(props.entry))
const summary = computed(() => Array.isArray(props.entry.tests) ? undefined : props.entry.tests)
const accepted = computed(() => 'accepted' in props.entry ? props.entry.accepted : undefined)
const matchesBlank = (id: string) => props.entry.blankMatches?.[id]
const part = (answer: Answer | undefined, id: string) =>
  answer && typeof answer === 'object' && !Array.isArray(answer) ? answer[id] : undefined
const includes = (value: Answer | undefined, id: string) => Array.isArray(value) ? value.includes(id) : value === id
const hint = computed(() => {
  const checks = props.entry.verdicts
  if (!checks?.length || !checks.every(verdict => verdict === 'WA')) return ''
  const code = answerText(question.value, props.entry.answer)
  return !('ignoreInputPrompts' in question.value && question.value.ignoreInputPrompts) && /\binput\s*\(\s*[^)\s]/.test(code)
    ? 'input() 里的提示文字也会算作输出，请去掉提示文字。'
    : '请对照公开示例检查结果、换行和格式，输出中不要加额外说明。'
})
</script>

<template>
  <div class="answer-feedback stack">
    <p v-if="entry.withheld">已提交，得分、参考答案和解析将在公开后显示。</p>
    <p v-else-if="!teacher" class="result-status">
      <strong v-if="pendingJudge && question.type === 'programming_full' && entry.scoreUnits == null">判分中</strong>
      <strong v-else><span aria-hidden="true">{{ decision.icon }}</span> {{ decision.text }}</strong>
      <span v-if="entry.scoreUnits != null">，得 {{ formatScore(entry.scoreUnits) }} / {{ formatScore(question.maxScoreUnits) }} 分</span>
    </p>
    <p v-if="entry.firstScoreUnits != null">首次得分 {{ formatScore(entry.firstScoreUnits) }} 分，按最终得分计入成绩。</p>
    <div v-if="question.type === 'single_choice' || question.type === 'multiple_choice'" class="answer-review choices-review">
      <strong>{{ teacher ? '学生作答' : '我的答案' }}{{ entry.solution != null ? '与标准答案' : '' }}</strong>
      <p v-if="entry.answer == null || (Array.isArray(entry.answer) && entry.answer.length === 0)">未作答</p>
      <ul>
        <li v-for="(option, index) in question.options" :key="option.id">
          <b>{{ optionLabel(index) }}.</b>
          <LiteText v-if="lite" :value="option.text" />
          <RichContent v-else :value="option.text" :format="option.textFormat ?? question.contentFormat" inline />
          <strong v-if="includes(entry.answer, option.id)" class="picked">{{ teacher ? '学生选择' : '我选的' }}</strong>
          <strong v-if="includes(entry.solution, option.id)" class="correct">正确选项</strong>
        </li>
      </ul>
    </div>
    <template v-else>
      <div v-if="!programShown || (question.type !== 'programming' && question.type !== 'programming_full')" class="answer-review">
        <strong>{{ teacher ? '学生作答' : '我的答案' }}</strong>
        <p><LiteText :value="answerText(question, entry.answer)" /></p>
      </div>
      <ul v-if="(entry.blankMatches || accepted) && (question.type === 'fill_blank' || question.type === 'programming')" class="blank-results">
        <li v-for="(blank, index) in question.blanks" :key="blank.id">
          <strong>{{ blankLabel(blank.label, index) }}</strong>
          <span v-if="accepted"> · 可接受写法 <code v-for="value in accepted[blank.id]" :key="value">{{ value }}</code></span>
          <template v-else>
            <span v-if="matchesBlank(blank.id) && part(entry.answer, blank.id) !== part(entry.solution, blank.id)"> · 你的写法正确</span>
            <span v-else-if="matchesBlank(blank.id)"> · 正确</span>
            <span v-else> · {{ question.type === 'programming' ? '未匹配参考写法' : '答错' }}</span>
            <span v-if="part(entry.solution, blank.id) != null"> · 参考写法 <code>{{ part(entry.solution, blank.id) }}</code></span>
          </template>
        </li>
      </ul>
      <div v-else-if="entry.solution != null" class="answer-review answer-solution">
        <strong>标准答案：</strong><LiteText :value="answerText(question, entry.solution)" />
      </div>
    </template>
    <div v-if="summary" class="answer-review">
      <strong>测试用例</strong>通过 {{ summary.passed }} / {{ summary.total }} 组
      <ol v-if="entry.verdicts">
        <li v-for="(verdict, i) in entry.verdicts" :key="i">第 {{ i + 1 }} 组 · {{ verdictLabels[verdict] }}</li>
      </ol>
      <p v-if="hint">{{ hint }}</p>
      <p v-if="summary.total > 0 && summary.passed === summary.total && entry.scoreUnits === null">全部用例通过，写法待教师复核。</p>
    </div>
  </div>
</template>
