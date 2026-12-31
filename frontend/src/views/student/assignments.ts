import { computed } from 'vue'
import { assignmentStates, formatDeadline, timeLeft } from '../../app/format'
import type { Assignment, StudentAssignments } from '../../app/models'
import { useNow } from '../../app/useNow'

const filters = [
  { value: '', label: '全部' },
  { value: 'todo', label: '待完成' },
  { value: 'PENDING_REVIEW', label: '待批改' },
  { value: 'PENDING_JUDGE', label: '判分中' },
  { value: 'GRADED', label: '已批改' },
  { value: 'EXPIRED', label: '已截止' },
]

function destination(item: Assignment) {
  const completed = ['PENDING_JUDGE', 'PENDING_REVIEW', 'GRADED'].includes(item.status)
  return { name: completed ? 'student-result' : 'student-attempt', params: { id: item.id } }
}

function actionText(item: Assignment) {
  if (item.status === 'IN_PROGRESS') return '继续作答'
  if (item.status === 'NOT_STARTED') return '开始作答'
  if (item.status === 'EXPIRED') return '查看作业'
  return '查看成绩'
}

export function useAssignmentBoard(source: () => StudentAssignments) {
  const now = useNow()
  function card(item: Assignment) {
    const open = item.status === 'NOT_STARTED' || item.status === 'IN_PROGRESS'
    const days = Math.floor((now.value - Date.parse(item.publishedAt)) / 86400000)
    return {
      ...item, open, action: actionText(item), to: destination(item), state: assignmentStates[item.status].label,
      subject: [item.classLabel, item.renderer === 'html' ? 'HTML 交互作业' : `${item.questionCount} 题`].filter(Boolean).join(' · '),
      published: days > 0 ? days + ' 天前发布' : '24 小时内发布',
      due: item.stoppedAt ? '已停止收题' : formatDeadline(item.deadlineAt),
      left: open ? timeLeft(item.deadlineAt, now.value) : '',
      progress: item.answeredCount != null && item.status === 'IN_PROGRESS' && item.questionCount > 0,
    }
  }
  return computed(() => {
    const { assignments, nextAssignment, counts, dueReviewCount } = source()
    return {
      filters, counts, dueReviewCount, next: nextAssignment && card(nextAssignment),
      entries: assignments.items.map(card),
      pagination: { page: assignments.page, pageSize: assignments.pageSize, total: assignments.total },
    }
  })
}

export interface AssignmentBoardProps {
  board: ReturnType<typeof useAssignmentBoard>['value']
  title: string
  status: string
  searching: boolean
}

export interface AssignmentEvents {
  filter: [status: string]
  search: [text: string]
  page: [page: number]
}
