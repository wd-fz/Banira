import { computed, ref } from 'vue'
import type { Answer, AssignmentStatus, Question } from './models'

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

export function formatDate(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : dateTime.value.format(date)
}

export function localDateTime(value: string) {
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
  PENDING_REVIEW: { label: '待批改', tone: 'tertiary' },
  GRADED: { label: '已批改', tone: 'success' },
  EXPIRED: { label: '已截止', tone: 'error' },
}

export const questionTypes: Record<Question['type'], string> = {
  single_choice: '单选题',
  multiple_choice: '多选题',
  true_false: '判断题',
  fill_blank: '填空题',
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
      return typeof answer === 'object' && !Array.isArray(answer)
        && question.blanks.every(({ id }) => Boolean(answer[id]?.trim()))
    default:
      return typeof answer === 'string' && Boolean(answer.trim())
  }
}

export function answerText(question: Question, answer: Answer | undefined) {
  if (answer == null) return '未作答'
  if (question.type === 'single_choice' || question.type === 'multiple_choice') {
    const chosen = Array.isArray(answer) ? answer : [answer]
    return question.options.filter(option => chosen.includes(option.id)).map(option => option.text).join('、') || '未作答'
  }
  if (typeof answer === 'boolean') return answer ? '正确' : '错误'
  if (typeof answer === 'string') return answer.trim() ? answer : '未作答'
  if (question.type === 'fill_blank' && !Array.isArray(answer)) {
    return question.blanks.map(({ id, label }, index) =>
      `${label ?? `第 ${index + 1} 空`}：${answer[id]?.trim() ? answer[id] : '未填写'}`,
    ).join('\n')
  }
  return '未作答'
}
