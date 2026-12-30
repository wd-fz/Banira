import { computed } from 'vue'
import type { ListPage, Option } from './models'
import { useQuery } from './useQuery'

export interface WarningStudent {
  id: string
  displayName: string
  username: string
  grade: string
  classIds: string[]
  assigned: number
  submitted: number
  graded: number
  average: number | null
  completion: number
  averageRank: number | null
  completionRank: number
  lowAverage: boolean
  lowCompletion: boolean
}

export interface LearningWarnings {
  classes: (Option & { grade: string | null })[]
  cohorts: { grade: string; students: number; averageCount: number; completionCount: number }[]
  counts: { total: number; average: number; completion: number; both: number }
  rows: ListPage<WarningStudent>
}

export const warningKinds = [
  { id: 'average', text: '均分低' },
  { id: 'completion', text: '完成度低' },
  { id: 'both', text: '两项同时预警' },
]

export const warningRules = [
  '均分取年级后 10%。每份作业先换算成百分制再求平均，只计实际作答且已出分的作业。答错得零分也计入，未交、空白卷和待批作业不计入。',
  '完成度取年级后 20%。用已交份数除以实际收到的作业份数，已交待批也算完成。草稿不算提交，已撤回和已删除的作业不参与统计。',
  '按你任教的同年级在班学生分别排名，再筛选班级。只统计启用的学生账号。同年级调班保留原班任务，同一份作业只计一次。',
  '两项分别排除没有有效成绩或没有任务的学生。名次从低到高，名额向上取整，临界并列全部列出。某项全员相同或个人该项满分时，不触发该项预警。',
]

export function useLearningWarnings(model: () => LearningWarnings) {
  const { field, update, page } = useQuery()
  const group = field('class')
  const kind = field('kind')
  const from = field('from')
  const to = field('to')
  const filtered = computed(() => Boolean(group.value || kind.value || from.value || to.value))
  const overview = computed(() => ({
    name: 'teacher-analytics',
    query: { class: group.value || undefined, from: from.value || undefined, to: to.value || undefined },
  }))
  const missing = computed(() => model().classes.filter(room => !room.grade && (!group.value || room.id === group.value)))
  const empty = computed(() => {
    const { classes, cohorts, counts } = model()
    if (!classes.length) return '请先新建或启用班级'
    if (!cohorts.length) return '请先为班级填写年级'
    if (!cohorts.some(item => item.completionCount)) return '所选范围内暂无可统计的作业'
    if (counts.total && kind.value) return '没有符合此预警类型的学生'
    return '所选范围内暂无预警学生'
  })
  const rows = computed(() => {
    const { classes, cohorts, rows } = model()
    const titles = new Map(classes.map(room => [room.id, room.text]))
    const grades = new Map(cohorts.map(grade => [grade.grade, grade]))
    return {
      ...rows,
      items: rows.items.map(row => {
        const cohort = grades.get(row.grade)!
        return {
          ...row,
          id: JSON.stringify([row.grade, row.id]),
          classes: row.classIds.map(id => titles.get(id)).join('、'),
          averageLabel: row.lowAverage ? `年级倒数第 ${row.averageRank} 名（共 ${cohort.averageCount} 人）` : '',
          completionLabel: row.lowCompletion ? `年级倒数第 ${row.completionRank} 名（共 ${cohort.completionCount} 人）` : '',
          detail: {
            name: 'teacher-analytics',
            query: { tab: 'students', mode: 'student', student: row.id, from: from.value || undefined, to: to.value || undefined },
          },
        }
      }),
    }
  })
  function reset() {
    return update({ class: undefined, kind: undefined, from: undefined, to: undefined })
  }
  return { group, kind, from, to, filtered, overview, missing, empty, rows, update, page, reset }
}
