import { computed, ref } from 'vue'
import type { FieldIssue } from './controller'
import type { Answer, AnswerReview, AssignmentStatus, GradeReview, ProgramCheck, Question, Verdict } from './models'

export const verdictLabels: Record<Verdict, string> = {
  AC: '通过', WA: '输出不符', CE: '语法错误', RE: '运行出错', TLE: '超时', OLE: '输出超限', SKIPPED: '未运行',
}

export function canAdoptAnswer(entry: GradeReview) {
  const checks = entry.detail?.tests
  return entry.question.type === 'programming' && Boolean(checks?.length) && checks?.length === entry.tests?.length
    && checks?.every(test => test.passed) && Object.values(entry.detail?.blanks ?? {}).includes(false)
}

export function optionLabel(index: number): string {
  let label = ''
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) label = String.fromCharCode(65 + (n - 1) % 26) + label
  return label
}

export type OutcomeState = 'correct' | 'partial' | 'wrong' | 'blank' | 'pending' | 'submitted'
export interface Outcome { state: OutcomeState; icon: string; text: string }

/**
 * How an answer did. The styled pages draw `state`, the HTML-only pages print `icon`, and both say `text`.
 * While the server still runs a whole program (`judging`), its missing score is not a teacher's to give.
 */
export function outcome(item: Pick<AnswerReview, 'question' | 'answer' | 'scoreUnits' | 'judgeOnHandIn'>, judging = false): Outcome {
  if (item.judgeOnHandIn) return { state: 'pending', icon: '…', text: '交卷后判分' }
  if (item.scoreUnits === undefined) return { state: 'submitted', icon: '●', text: '已提交' }
  if (item.scoreUnits === null) return { state: 'pending', icon: '…', text: judging && item.question.type === 'programming_full' ? '判分中' : '待批改' }
  if (item.scoreUnits >= item.question.maxScoreUnits) return { state: 'correct', icon: '✓', text: '答对' }
  if (item.scoreUnits > 0) return { state: 'partial', icon: '◐', text: '部分正确' }
  if (!hasAnswer(item.question, item.answer)) return { state: 'blank', icon: '–', text: '未作答' }
  return { state: 'wrong', icon: '×', text: '答错' }
}

/** Every test passed but a blank is spelled another way: a teacher decides before any point is lost, so nothing is wrong yet. */
export function awaitsTeacher({ tests, scoreUnits }: Pick<AnswerReview, 'scoreUnits'> & { tests?: unknown }) {
  const summary = tests as AnswerReview['tests']
  return scoreUnits === null && Boolean(summary?.total) && summary?.passed === summary?.total
}

export function programTestLabel(check?: ProgramCheck['tests'][number]) {
  if (!check) return '未运行'
  if (check.status === 'skipped') return '未运行'
  if (check.verdict) return verdictLabels[check.verdict]
  return { ok: check.passed ? '通过' : '输出不符', error: '运行出错', timeout: '超时',
    output_limit: '输出超限', skipped: '未运行（有空未填）' }[check.status]
}

const defaultZone = 'Asia/Shanghai'
const schoolTimeZone = ref(defaultZone)

export function configureSchoolTimeZone(zone = defaultZone) {
  schoolTimeZone.value = zone
}

export function timeZoneLabel() {
  return schoolTimeZone.value === defaultZone ? '中国标准时间（UTC+8）' : schoolTimeZone.value
}

const dateTime = computed(() => new Intl.DateTimeFormat('zh-CN', {
  timeZone: schoolTimeZone.value,
  month: 'long',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
}))
const dateParts = computed(() => new Intl.DateTimeFormat('en-CA', {
  timeZone: schoolTimeZone.value,
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
}))
const points = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 })

export function deadlineTime(value: string | null) {
  return value ? Date.parse(value) : Infinity
}

export function formatDeadline(value: string | null) {
  return value ? formatDate(value) + ' 截止' : '无截止时间'
}

/** How long is left once a deadline is under two days away, and nothing before that. */
export function timeLeft(value: string | null, now = Date.now()) {
  const minutes = Math.floor((deadlineTime(value) - now) / 60000)
  if (!(minutes >= 0 && minutes < 2880)) return ''
  if (minutes < 60) return `还剩 ${Math.max(1, minutes)} 分钟`
  return minutes < 1440 ? `还剩 ${Math.floor(minutes / 60)} 小时` : '还剩 1 天'
}

export function formatDate(value: string | null) {
  if (value == null) return '无截止时间'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : dateTime.value.format(date)
}

export function localDateTime(value: string | null) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  const parts = Object.fromEntries(dateParts.value.formatToParts(date).map(({ type, value }) => [type, value]))
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`
}

export function formatScore(units: number | null | undefined) {
  return units == null ? '—' : points.format(units / 100)
}

export const assignmentStates: Record<AssignmentStatus, { label: string; tone: string }> = {
  NOT_STARTED: { label: '未开始', tone: 'neutral' },
  IN_PROGRESS: { label: '作答中', tone: 'primary' },
  PENDING_JUDGE: { label: '判分中', tone: 'tertiary' },
  PENDING_REVIEW: { label: '待批改', tone: 'tertiary' },
  GRADED: { label: '已批改', tone: 'success' },
  EXPIRED: { label: '已截止', tone: 'error' },
}

export const questionTypes: Record<Question['type'], string> = {
  single_choice: '单选题',
  multiple_choice: '多选题',
  true_false: '判断题',
  fill_blank: '填空题',
  programming: '编程题',
  programming_full: '完整 Python',
  short_answer: '简答题',
  essay: '论述题',
}

export function hasAnswer(question: Question, answer: Answer | undefined) {
  if (answer == null) return false
  switch (question.type) {
    case 'true_false':
      return typeof answer === 'boolean'
    case 'multiple_choice':
      return Array.isArray(answer) && answer.length > 0
    case 'fill_blank':
    case 'programming':
      return typeof answer === 'object' && !Array.isArray(answer)
        && question.blanks.every(({ id }) => Boolean(answer[id]?.trim()))
    default:
      return typeof answer === 'string' && Boolean(answer.trim())
  }
}

// Form fields as the server names them, in the words of their labels.
const issueFields: Record<string, string> = {
  username: '账号', displayName: '昵称', name: '名称', grade: '年级', title: '名称', reason: '操作理由',
  password: '密码', currentPassword: '当前密码', newPassword: '新密码',
  versionId: '作业版本', classId: '班级', classIds: '班级', studentIds: '学生', questionIds: '题目', assignmentId: '作业',
  releaseAt: '发布时间', deadlineAt: '截止时间', deadlineLocal: '截止时间', fromDate: '开始日期', toDate: '结束日期',
  durationSeconds: '本题时长', topic: '知识点', knowledge: '知识点', scope: '教材范围和要求', chapter: '章节',
  count: '题量', difficulty: '难度', minDifficulty: '最低难度', maxDifficulty: '最高难度', scoreUnits: '分值',
  schoolName: '学校显示名称', classroomLimit: '课堂人数上限', maintenanceLocal: '维护开始时间', maintenanceMinutes: '维护窗口',
}

/** A problem the server found, as a sentence: where it is, in the words on screen, then what is wrong. */
export function issueText({ path, message }: FieldIssue) {
  const student = /^rows\[(\d+)\]/.exec(path)?.[1]
  // A field without a name here would only show the server's own term, so its message stands alone.
  const field = /^[\w$.[\]-]*$/.test(path) ? issueFields[path.split('.').at(-1)!] : path
  const place = [student && `第 ${student} 名学生`, field].filter(Boolean).join(' · ')
  return place ? `${place}：${message}` : message
}

/**
 * What an answer card shows under a question's number: the chosen letters, or how much is filled in.
 * A true/false answer only shows that it is there, since 正确 or 错误 would read as a mark.
 */
export function answerMark(question: Question, answer: Answer | undefined) {
  if (answer == null) return ''
  switch (question.type) {
    case 'single_choice':
    case 'multiple_choice': {
      const chosen = Array.isArray(answer) ? answer : [answer]
      return question.options.map((option, index) => chosen.includes(option.id) ? optionLabel(index) : '').join('')
    }
    case 'fill_blank':
    case 'programming': {
      if (typeof answer !== 'object' || Array.isArray(answer)) return ''
      const filled = question.blanks.filter(({ id }) => answer[id]?.trim()).length
      if (!filled) return ''
      return filled === question.blanks.length ? '已填' : `${filled}/${question.blanks.length}`
    }
    case 'true_false':
      return '已答'
    default:
      return hasAnswer(question, answer) ? '已写' : ''
  }
}

/** One cell of an answer card (AnswerCard.vue). `label` says its number and state in words. */
export interface AnswerCell {
  index: number
  /** The number on the paper, when it is not the place in this list. */
  number?: number
  state: 'empty' | 'started' | 'answered' | 'retry' | OutcomeState
  mark?: string
  label: string
}

/** The answer-card cell of a question that can still be answered. */
export function openCell(question: Question, answer: Answer | undefined, index: number): AnswerCell {
  const mark = answerMark(question, answer)
  const cell = (state: AnswerCell['state'], text: string) => ({ index, mark, state, label: `第 ${index + 1} 题，${text}` })
  if (hasAnswer(question, answer)) return cell('answered', 'options' in question ? `已选 ${mark}` : '已作答')
  return mark ? cell('started', `填了 ${mark} 空`) : cell('empty', '未完成')
}

export function blankLabel(label: string | undefined, index: number) {
  return label?.trim() ? label : `第 ${index + 1} 空`
}

export function answerText(question: Question, answer: Answer | undefined) {
  if (answer == null) return '未作答'
  if (question.type === 'single_choice' || question.type === 'multiple_choice') {
    const chosen = Array.isArray(answer) ? answer : [answer]
    return question.options.flatMap((option, index) => chosen.includes(option.id) ? [optionLabel(index) + '. ' + option.text] : []).join('、') || '未作答'
  }
  if (typeof answer === 'boolean') return answer ? '正确' : '错误'
  if (typeof answer === 'string') return answer.trim() ? answer : '未作答'
  if (question.type === 'programming' && !Array.isArray(answer)) return assemble(question.code, answer)
  if (question.type === 'fill_blank' && !Array.isArray(answer)) {
    return question.blanks.map(({ id, label }, index) =>
      `${blankLabel(label, index)}：${answer[id]?.trim() ? answer[id] : '未填写'}`,
    ).join('\n')
  }
  return '未作答'
}

/** The program a student wrote: the template with each {{blank}} replaced by their answer. */
export function assemble(code: string, answer: Record<string, string> | null | undefined, missing = '') {
  return code.replace(/\{\{([^{}]*)\}\}/g, (_, id: string) => answer?.[id] ?? missing)
}

/** The template split into code and blanks, in order, for showing blanks in place. */
export function programParts(code: string) {
  const parts: ({ text: string } | { blank: string })[] = []
  let last = 0
  for (const match of code.matchAll(/\{\{([^{}]*)\}\}/g)) {
    if (match.index > last) parts.push({ text: code.slice(last, match.index) })
    parts.push({ blank: match[1]! })
    last = match.index + match[0].length
  }
  if (last < code.length) parts.push({ text: code.slice(last) })
  return parts
}

export function disclosureLabel(policy: 'question' | 'submission' | 'deadline' = 'question') {
  return { question: '逐题提交后公开答案', submission: '整份交卷后公开答案', deadline: '截止后公开答案' }[policy]
}

export function retryLabel(enabled?: boolean) {
  return enabled ? '逐题提交时，第一次答错可再试一次，按最终得分计分。直接交卷将放弃重试。' : '已提交的题不能再修改。'
}
