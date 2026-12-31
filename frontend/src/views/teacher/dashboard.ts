import type { TeacherDashboard } from '../../app/models'

export function reviewAction({ counts, recent }: TeacherDashboard) {
  const pending = counts.review > 0
  return {
    label: pending ? '查看待批改' : '查看提交',
    to: { name: 'teacher-submissions', query: pending ? { status: 'PENDING_REVIEW' } : {} },
    waiting: recent.filter(row => row.reviewCount).slice(0, 3),
  }
}

export interface TeacherOverviewProps {
  title: string
  counts: TeacherDashboard['counts']
  review: ReturnType<typeof reviewAction>
  mcp: boolean
  expanded: boolean
}
