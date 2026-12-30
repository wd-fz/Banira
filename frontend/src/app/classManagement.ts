import { computed, ref, watch } from 'vue'
import type { ClassDetail, ClassSummary, ListPage } from './models'
import { useQuery } from './useQuery'

export function classChangeText(group: ClassSummary) {
  const name = [group.grade, group.name].filter(Boolean).join(' · ')
  return group.deletedAt
    ? `恢复「${name}」及原有的 ${group.memberCount} 名学生。${group.archivedAt ? '恢复后仍为归档状态。' : ''}`
    : `删除「${name}」后，该班将退出日常管理和新作业发布。${group.memberCount} 名学生的账号、已发布作业和成绩都会保留，可在“已删除班级”恢复。`
}

export const transferNote = '只调整当前班级名单，保留账号、已发布作业和成绩。新作业按调班后的名单发布。'

export function useClassManagement(model: () => ClassDetail | ListPage<ClassSummary>) {
  const { page, field, draft, update } = useQuery()
  const deleted = field('deleted')
  const recycled = computed(() => deleted.value === '1')
  const search = draft('q')
  const applied = field('q')
  const checked = ref<string[]>([])
  const target = ref('')
  const rows = computed(() => {
    const current = model()
    return 'classInfo' in current ? current.students : current
  })
  const all = computed(() => !!rows.value.items.length && rows.value.items.length === checked.value.length)
  function selectPage() {
    checked.value = all.value ? [] : rows.value.items.map(item => item.id)
  }
  function find(value = search.value) {
    return update({ q: value.trim() || undefined })
  }
  watch(rows, value => {
    checked.value = []
    target.value = ''
    const last = Math.max(1, Math.ceil(value.total / value.pageSize))
    if (value.page > last) void page(last)
  }, { immediate: true })
  return { page, recycled, search, applied, find, checked, target, all, selectPage }
}
