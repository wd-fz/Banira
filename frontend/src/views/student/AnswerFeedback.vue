<script lang="ts">
import { defineAsyncComponent } from 'vue'

// One definition for every answer on the page.
const AppVerdict = defineAsyncComponent(() => import('../../ui/components/AppVerdict.vue'))
const RichContent = defineAsyncComponent(() => import('../../ui/components/RichContent.vue'))
</script>

<script setup lang="ts">
import { computed } from 'vue'
import { answerText, blankLabel, formatScore, hasAnswer, optionLabel, outcome, questionTypes, verdictLabels } from '../../app/format'
import type { Outcome } from '../../app/format'
import type { Answer, AnswerReview, ContentFormat, GradeReview } from '../../app/models'
import LiteText from '../../lite/LiteText.vue'
import { promptHint } from '../../ui/python/trial'

/** How an answer was marked, on the question itself: what was chosen, what was right and what each test found. */
const props = defineProps<{
  entry: AnswerReview | GradeReview
  lite?: boolean
  /** A teacher reads a student's answer, with the score beside it. */
  teacher?: boolean
  pendingJudge?: boolean
  /** The page shows the submitted program itself. */
  programShown?: boolean
  /** On a marked paper this also heads the question, which then goes in the slot. */
  number?: number
}>()

type Mark = Pick<Outcome, 'state' | 'text'>
const question = computed(() => props.entry.question)
const result = computed(() => outcome(props.entry, props.pendingJudge))
/** Whether anything is known about how it did. An answer that was never handed in has no status. */
const settled = computed(() => props.entry.withheld || props.entry.scoreUnits !== undefined || props.entry.judgeOnHandIn)
const owner = computed(() => props.teacher ? '学生作答' : '我的答案')
const unanswered = computed(() => !hasAnswer(question.value, props.entry.answer))
const summary = computed(() => {
  const entry = props.entry
  const checks = 'detail' in entry && entry.detail?.tests
  if (checks && checks.length) return { passed: checks.filter(test => test.passed).length, total: checks.length }
  return Array.isArray(entry.tests) ? undefined : entry.tests
})
const has = (value: Answer | undefined, id: string | boolean) => Array.isArray(value) ? value.includes(String(id)) : value === id
const part = (value: Answer | undefined, id: string) => value && typeof value === 'object' && !Array.isArray(value) ? value[id] : undefined

interface Option { id: string | boolean; text: string; letter: string; format?: ContentFormat }
const choices = computed(() => {
  const item = question.value
  const { answer, solution } = props.entry
  let options: Option[] = []
  if (item.type === 'single_choice' || item.type === 'multiple_choice') {
    options = item.options.map(({ id, text, textFormat }, index) => ({ id, text, letter: optionLabel(index), format: textFormat ?? item.contentFormat }))
  } else if (item.type === 'true_false' && !props.lite) {
    options = [{ id: true, text: '正确', letter: '' }, { id: false, text: '错误', letter: '' }]
  }
  return options.map(option => {
    const mine = has(answer, option.id), right = solution == null ? undefined : has(solution, option.id)
    const missed = right && !mine && item.type === 'multiple_choice' && !unanswered.value
    return { ...option, mine, right, tone: right ? 'correct' : !mine ? undefined : right === false ? 'wrong' : 'mine',
      rightText: item.type === 'true_false' ? '标准答案' : missed ? '正确选项（漏选）' : '正确选项' }
  })
})

const blanks = computed(() => {
  const item = question.value
  if (item.type !== 'fill_blank' && item.type !== 'programming') return []
  const accepted = 'accepted' in props.entry ? props.entry.accepted : undefined
  const { answer, solution } = props.entry
  const blankMatches = item.type === 'programming' && summary.value?.total ? undefined : props.entry.blankMatches
  // The program already shows what was filled in, so its list is there for the marking alone.
  if (item.type === 'programming' && !blankMatches && !accepted) return []
  return item.blanks.map(({ id, label }, index) => {
    const mine = part(answer, id)?.trim() ? part(answer, id)! : '', reference = part(solution, id), matched = blankMatches?.[id]
    let mark: Mark | undefined
    if (mine && matched) mark = { state: 'correct', text: mine === reference ? '答对' : '你的写法正确' }
    else if (mine && blankMatches) mark = { state: 'wrong', text: item.type === 'programming' ? '未匹配参考写法' : '答错' }
    return { id, label: blankLabel(label, index), mine, mark, accepted: accepted?.[id],
      reference: !accepted && reference !== mine ? reference : undefined }
  })
})

const program = computed(() => question.value.type === 'programming' || question.value.type === 'programming_full')
const solved = computed(() => props.entry.solution != null && !choices.value.length && !blanks.value.length)
const testMark = (verdict: NonNullable<AnswerReview['verdicts']>[number], index: number): Mark => ({
  state: verdict === 'AC' ? 'correct' : verdict === 'SKIPPED' ? 'blank' : 'wrong', text: `第 ${index + 1} 组 ${verdictLabels[verdict]}`,
})
const hint = computed(() => {
  const checks = props.entry.verdicts, item = question.value
  if (!checks?.length || !checks.every(verdict => verdict === 'WA')) return ''
  const ignored = 'ignoreInputPrompts' in item && item.ignoreInputPrompts
  return (!ignored && promptHint(answerText(item, props.entry.answer)))
    || '请对照公开示例检查结果、换行和格式，输出中不要加额外说明。'
})
</script>

<template>
  <div class="answer-feedback stack">
    <p v-if="entry.withheld && !number" class="result-status">已提交，得分、参考答案和解析将在公开后显示。</p>
    <p v-else-if="number || (settled && !teacher)" class="result-status">
      <template v-if="number"><strong>第 {{ number }} 题</strong><span>{{ questionTypes[question.type] }}</span></template>
      <strong v-if="settled && lite"><span aria-hidden="true">{{ result.icon }}</span> {{ result.text }}</strong>
      <AppVerdict v-else-if="settled" :result="result" />
      <span v-if="entry.scoreUnits != null" class="result-points"><span class="sr-only">，</span>得 {{ formatScore(entry.scoreUnits) }} / {{ formatScore(question.maxScoreUnits) }} 分</span>
    </p>
    <slot />
    <p v-if="entry.firstScoreUnits != null">首次得分 {{ formatScore(entry.firstScoreUnits) }} 分，按最终得分计入成绩。</p>

    <div v-if="choices.length" class="answer-review choices-review">
      <strong v-if="lite">{{ owner }}{{ entry.solution != null ? '与标准答案' : '' }}</strong>
      <p v-if="unanswered && settled && (teacher || entry.scoreUnits == null)">未作答</p>
      <ul class="choice-list">
        <li v-for="choice in choices" :key="String(choice.id)" class="choice" :data-tone="choice.tone">
          <b class="answer-bubble" :data-multiple="question.type === 'multiple_choice' || undefined"
            :data-filled="choice.mine || undefined">{{ choice.letter }}</b><span v-if="choice.letter" class="sr-only">.</span>{{ ' ' }}
          <LiteText v-if="lite" :value="choice.text" />
          <RichContent v-else class="choice-text" :value="choice.text" :format="choice.format" inline />{{ ' ' }}
          <template v-if="lite">
            <strong v-if="choice.mine" class="picked">{{ teacher ? '学生选择' : '我选的' }}</strong>{{ ' ' }}
            <strong v-if="choice.right" class="correct">{{ choice.rightText }}</strong>
          </template>
          <span v-else-if="choice.mine || choice.right" class="choice-notes">
            <AppVerdict v-if="choice.tone === 'wrong'" class="picked" :result="{ state: 'wrong', text: teacher ? '学生选择' : '我选的' }" />
            <span v-else-if="choice.mine" class="verdict picked">{{ teacher ? '学生选择' : '我选的' }}</span>{{ ' ' }}
            <AppVerdict v-if="choice.right" class="correct" :result="{ state: 'correct', text: choice.rightText }" />
          </span>
        </li>
      </ul>
    </div>
    <template v-else>
      <div v-if="question.type !== 'fill_blank' && !(program && programShown)" class="answer-review written-answer">
        <strong>{{ owner }}</strong>
        <p><LiteText :value="answerText(question, entry.answer)" /></p>
      </div>
      <div v-if="blanks.length" class="answer-review">
        <strong v-if="lite && question.type === 'fill_blank'">{{ owner }}</strong>
        <ul class="blank-results">
          <li v-for="blank in blanks" :key="blank.id">
            <span class="blank-answer"><span class="blank-name">{{ blank.label }}：</span><code v-if="blank.mine">{{ blank.mine }}</code><template v-else>未填写</template></span>
            <template v-if="blank.mark && lite"> · {{ blank.mark.text }}</template>
            <AppVerdict v-else-if="blank.mark" :result="blank.mark" />
            <span v-if="blank.reference != null" class="blank-reference"><template v-if="lite"> · </template>参考写法 <code>{{ blank.reference }}</code></span>
            <span v-if="blank.accepted" class="blank-reference"><template v-if="lite"> · </template>可接受写法 <template v-for="(value, index) in blank.accepted" :key="value">{{ index ? '、' : '' }}<code>{{ value }}</code></template></span>
          </li>
        </ul>
      </div>
      <div v-if="solved" class="answer-review written-answer">
        <strong>标准答案：</strong>
        <pre v-if="program && !lite">{{ answerText(question, entry.solution) }}</pre>
        <LiteText v-else :value="answerText(question, entry.solution)" />
      </div>
    </template>

    <div v-if="summary" class="answer-review test-results">
      <p><strong>测试用例</strong> 通过 {{ summary.passed }} / {{ summary.total }} 组</p>
      <ol v-if="entry.verdicts?.some(verdict => verdict !== 'AC')">
        <li v-for="(verdict, index) in entry.verdicts" :key="index">
          <template v-if="lite">{{ testMark(verdict, index).text }}</template>
          <AppVerdict v-else :result="testMark(verdict, index)" />
        </li>
      </ol>
      <p v-if="hint">{{ hint }}</p>
    </div>
  </div>
</template>
