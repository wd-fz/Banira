import { reactive } from 'vue'
import type { Outcome, UiAction } from '../app/controller'
import { answerText } from '../app/format'
import type { LiveQuizState, LiveReceipt, QuizInput, QuizSummary } from '../app/live'
import type { Answer, Option, Question } from '../app/models'
import { exampleAnswers, questions, sampleTitle, sampleExplanations, personas, studentId } from './fixtures'

interface DemoQuiz extends QuizSummary {
  input: QuizInput
  position: number
  started: number
  closed: boolean
  revealed: boolean
  joined: boolean
  projectionMode?: 'hidden' | 'answer' | 'explanation'
  receipt?: LiveReceipt
  completed?: Record<number, { revealed: boolean; receipt?: LiveReceipt }>
}

const timestamp = () => new Date().toISOString()
const supported = (question: Question) => !['programming', 'programming_full', 'short_answer', 'essay'].includes(question.type)

export function demoLive(classOptions: () => Option[], previous?: DemoQuiz[]) {
  const quizzes = reactive<DemoQuiz[]>(previous ?? [])
  const objective = questions.filter(supported)
  const options = objective.map(question => ({ id: question.id, text: question.content, kind: question.type }))
  const summary = ({ id, title, state, revision, createdAt, startedAt, endedAt }: DemoQuiz): QuizSummary =>
    ({ id, title, state, revision, createdAt, startedAt, endedAt })
  const find = (id: unknown) => quizzes.find(item => item.id === id)
  const missing: Outcome = { ok: false, message: '这个演示课堂不存在或已经结束。' }

  function list(teacher: boolean) {
    const items = quizzes.filter(item => teacher || item.state !== 'CANCELLED' || item.joined).map(summary)
    return {
      quizzes: { items, page: 1, pageSize: Math.max(1, items.length), total: items.length },
      ...(teacher ? { classes: classOptions(), versions: [{ id: 'python-v1', text: sampleTitle }] } : {}),
    }
  }

  function room(id: unknown, teacher: boolean, projection = false): LiveQuizState | undefined {
    const item = find(id)
    if (!item) return
    const question = objective.find(question => question.id === item.input.questionIds[item.position])
    const end = item.started + item.input.durationSeconds * 1000
    const answer = question && exampleAnswers[question.id]
    const final = Object.entries(item.completed ?? {})
    return {
      ...summary(item), serverNow: timestamp(), audienceCount: 1,
      joinedCount: Number(item.joined), roundCount: item.input.questionIds.length, joined: item.joined,
      unrevealedCount: item.state === 'ENDED' ? final.filter(([, value]) => !value.revealed).length : 0,
      allowChanges: item.input.allowChanges,
      round: question && (teacher || item.joined) ? {
        id: question.id, number: item.position + 1, question, closesAt: new Date(end).toISOString(),
        state: item.revealed ? 'REVEALED' : item.closed || Date.now() >= end ? 'CLOSED' : 'OPEN',
        responseCount: Number(Boolean(item.receipt)),
        ...(item.revealed ? { distribution: null } : {}),
        ...(item.revealed && teacher && !projection ? { projectionMode: item.projectionMode ?? 'hidden' } : {}),
        ...(item.revealed && (!projection || item.projectionMode === 'answer' || item.projectionMode === 'explanation')
          ? { solution: answer } : {}),
        ...(item.revealed && (!projection || item.projectionMode === 'explanation')
          ? { explanation: sampleExplanations[question.id] } : {}),
        ...(!teacher ? { receipt: item.receipt } : {}),
        ...(item.revealed && !teacher && item.receipt
          ? { scoreUnits: answerText(question, item.receipt.answer) === answerText(question, answer) ? question.maxScoreUnits : 0 } : {}),
      } : null,
      ...(item.state === 'ENDED' && !teacher && item.joined ? { results: final.flatMap(([index, value]) => {
        const question = objective.find(question => question.id === item.input.questionIds[Number(index)])
        if (!value.revealed || !question) return []
        const solution = exampleAnswers[question.id] ?? null
        const answer = value.receipt?.answer ?? null
        return [{ number: Number(index) + 1, question, answer, solution, explanation: sampleExplanations[question.id],
          scoreUnits: value.receipt && answerText(question, answer) === answerText(question, solution) ? question.maxScoreUnits : 0 }]
      }) } : {}),
    }
  }

  function execute(action: Extract<UiAction, { type: `live:${string}` }>): Outcome {
    if (action.type === 'live:questions') {
      const items = options.filter(item => !action.q || item.text.includes(action.q))
      return { ok: true, liveQuestions: { items, total: items.length, page: 1, pageSize: Math.max(items.length, 1) } }
    }
    if (action.type === 'live:create') {
      const input = JSON.parse(JSON.stringify(action.input)) as QuizInput
      if (!input.title.trim() || !input.classIds.length || !input.questionIds.length || input.durationSeconds < 5) {
        return { ok: false, message: '请检查课堂名称、班级、题目和作答时长。' }
      }
      const id = crypto.randomUUID()
      quizzes.unshift({ id, title: input.title, input, state: 'LOBBY', revision: 0, createdAt: timestamp(),
        startedAt: null, endedAt: null, position: -1, started: 0, closed: true, revealed: false, joined: false })
      return { ok: true, quizId: id }
    }
    const item = find(action.id)
    if (!item) return missing
    if (action.type === 'live:report') {
      if (item.state !== 'ENDED') return missing
      const rounds = item.input.questionIds.flatMap((id, index) => {
        const question = objective.find(q => q.id === id)
        if (!question) return []
        const entry = item.completed?.[index]
        const response = entry?.receipt?.answer
        const correct = response != null && answerText(question, response) === answerText(question, exampleAnswers[id])
        const selected = (value: string | boolean) => Array.isArray(response) && typeof value === 'string'
          ? response.includes(value) : response === value
        const distribution = question.type === 'true_false'
          ? [true, false].map(key => ({ id: String(key), label: key ? '正确' : '错误', count: Number(selected(key)) }))
          : 'options' in question ? question.options.map(choice => ({ id: choice.id, label: choice.text, count: Number(selected(choice.id)) }))
          : [{ id: 'full', label: '全对', count: Number(correct) }, { id: 'other', label: '其余作答', count: Number(response != null && !correct) }]
        return [{ number: index + 1, question, opened: Boolean(entry), responseCount: Number(response != null),
          correctCount: Number(correct), correctRate: response == null ? null : Number(correct) * 100, distribution: entry ? distribution : [],
          missing: item.joined && entry && response == null ? [studentId] : [] }]
      })
      const { username, displayName } = personas.student
      return { ok: true, quizReport: { members: [{ id: studentId, username, displayName, joined: item.joined }], rounds } }
    }
    if (action.type === 'live:join') {
      if (item.state !== 'ACTIVE' && item.state !== 'LOBBY') return missing
      item.joined = true
      return { ok: true }
    }
    if (action.type === 'live:answer') {
      const round = room(item.id, false)?.round
      if (!item.joined || round?.state !== 'OPEN' || round.id !== action.roundId) return missing
      if (item.receipt && !item.input.allowChanges) return { ok: false, message: '本题只能回答一次。' }
      item.receipt = { answer: action.answer as Answer, revision: (item.receipt?.revision ?? 0) + 1, receivedAt: timestamp() }
      return { ok: true, liveReceipt: item.receipt }
    }
    if (item.revision !== action.revision) return missing
    const closed = item.closed || Date.now() >= item.started + item.input.durationSeconds * 1000
    const completeRound = (quiz: DemoQuiz) => {
      quiz.completed = { ...quiz.completed, [quiz.position]: { revealed: quiz.revealed, receipt: quiz.receipt } }
    }
    switch (action.action) {
      case 'start':
        if (item.state !== 'LOBBY') return missing
        item.state = 'ACTIVE'
        item.startedAt = timestamp()
        item.position = 0
        item.started = Date.now()
        item.closed = false
        break
      case 'end':
        if (item.state !== 'ACTIVE') return missing
        completeRound(item)
        item.state = 'ENDED'
        item.endedAt = timestamp()
        item.closed = true
        break
      case 'cancel':
        if (item.state !== 'LOBBY') return missing
        item.state = 'CANCELLED'
        item.endedAt = timestamp()
        break
      case 'close':
        item.closed = true
        break
      case 'reveal':
        if (item.state !== 'ACTIVE' || !closed || item.revealed) return missing
        item.closed = item.revealed = true
        break
      case 'project-answer':
      case 'project-explanation':
      case 'hide-answer':
        if (!item.revealed) return missing
        item.projectionMode = action.action === 'project-answer' ? 'answer' : action.action === 'project-explanation' ? 'explanation' : 'hidden'
        break
      case 'reveal-all': {
        const remaining = Object.values(item.completed ?? {}).filter(round => !round.revealed)
        if (item.state !== 'ENDED' || !remaining.length) return missing
        for (const round of remaining) round.revealed = true
        item.revealed = true
        break
      }
      case 'next':
        if (item.state !== 'ACTIVE' || !closed || item.position + 1 >= item.input.questionIds.length) return missing
        completeRound(item)
        item.position += 1
        item.projectionMode = 'hidden'
        item.started = Date.now()
        item.closed = item.revealed = false
        item.receipt = undefined
        break
    }
    if (action.durationSeconds) item.input.durationSeconds = action.durationSeconds
    item.revision += 1
    return { ok: true }
  }
  return { quizzes, list, room, execute }
}
