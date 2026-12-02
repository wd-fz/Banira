<script setup lang="ts">
import { BookOpen, ChartNoAxesCombined, ClipboardCheck, ClipboardList, House, LibraryBig, Send, Settings, Users } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import type { Role } from '../app/models'

const props = defineProps<{ role: Role; pendingSection?: string }>()
const route = useRoute()
const student = [
  { name: 'student-assignments', label: '我的作业', icon: BookOpen },
  { name: 'student-grades', label: '成绩记录', icon: ClipboardCheck },
]
const teacher = [
  { name: 'teacher-home', label: '工作台', icon: House },
  { name: 'teacher-classes', label: '班级管理', icon: Users },
  { name: 'teacher-templates', label: '作业模板', icon: LibraryBig },
  { name: 'teacher-publish', label: '发布作业', icon: Send },
  { name: 'teacher-submissions', label: '提交与批改', icon: ClipboardList },
  { name: 'teacher-analytics', label: '学情分析', icon: ChartNoAxesCombined },
]
const items = computed(() => [
  ...(props.role === 'teacher' ? teacher : student),
  { name: 'settings', label: '个人与外观', icon: Settings },
])
const selection = computed(() => props.pendingSection ?? route.meta.section)
const current = computed(() => items.value.findIndex(item => selection.value === item.name))
</script>

<template>
  <nav
    class="side-nav"
    aria-label="主导航"
    :style="{ '--nav-index': Math.max(current, 0), '--nav-count': items.length }"
    :data-has-current="current >= 0 || undefined"
  >
    <span class="nav-indicator" aria-hidden="true" />
    <RouterLink
      v-for="item in items"
      :key="item.name"
      :to="{ name: item.name }"
      :class="{ 'nav-current': selection === item.name }"
      :aria-current="route.meta.section === item.name ? 'page' : undefined"
    >
      <component :is="item.icon" :size="21" :stroke-width="2.1" aria-hidden="true" />
      <span>{{ item.label }}</span>
    </RouterLink>
  </nav>
</template>
