import { BookOpen, ChartNoAxesCombined, ClipboardCheck, ClipboardList, House, LibraryBig, Send, Settings, Users } from '@lucide/vue'
import { defineStore } from 'pinia'
import { shallowReactive } from 'vue'
import type { Viewer } from '../app/models'

const settings = { name: 'settings', label: '个人与外观', icon: Settings }
const navigation = {
  admin: [{ name: 'admin-home', label: '管理后台', icon: House }, { name: 'settings', label: '个人与外观', icon: Settings }],
  student: [
    { name: 'student-assignments', label: '我的作业', icon: BookOpen },
    { name: 'student-grades', label: '成绩记录', icon: ClipboardCheck },
    { name: 'student-review', label: '复习', icon: LibraryBig },
    { name: 'student-live', label: '课堂', icon: Users },
    settings,
  ],
  teacher: [
    { name: 'teacher-home', label: '工作台', icon: House },
    { name: 'teacher-classes', label: '班级管理', icon: Users },
    { name: 'teacher-templates', label: '作业模板', icon: LibraryBig },
    { name: 'teacher-publish', label: '发布作业', icon: Send },
    { name: 'teacher-submissions', label: '提交与批改', icon: ClipboardList },
    { name: 'teacher-analytics', label: '学情分析', icon: ChartNoAxesCombined },
    { name: 'teacher-live', label: '实时课堂', icon: Users },
    settings,
  ],
}

const key = (viewer: Viewer) => 'banira.nav-order.' + viewer.role + '.' + viewer.id
function read(key: string): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(key) ?? 'null')
    return Array.isArray(value) ? value.filter((name): name is string => typeof name === 'string') : []
  } catch { return [] }
}

export const useNavigationOrder = defineStore('navigation-order', () => {
  const orders = shallowReactive(new Map<string, string[]>())

  function items(viewer: Viewer) {
    const available = navigation[viewer.role]
    const order = new Set(orders.get(key(viewer)) ?? read(key(viewer)))
    return [...order].flatMap(name => available.filter(item => item.name === name))
      .concat(available.filter(item => !order.has(item.name)))
  }

  function move(viewer: Viewer, name: string, to: number) {
    const names = items(viewer).map(item => item.name)
    const from = names.indexOf(name)
    if (from < 0 || to < 0 || to >= names.length || from === to) return
    names.splice(from, 1)
    names.splice(to, 0, name)
    const storageKey = key(viewer)
    orders.set(storageKey, names)
    try { localStorage.setItem(storageKey, JSON.stringify(names)) } catch { /* Still available for this session. */ }
  }
  return { items, move }
})
