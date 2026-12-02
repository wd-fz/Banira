<script setup lang="ts">
import { BookOpen, ChartNoAxesCombined, ClipboardCheck, ClipboardList, House, LibraryBig, Send, Settings, Users } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import type { Role } from '../app/models'

const props = defineProps<{ role: Role }>()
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

// One pill marks the current destination and slides to the next one, as a tab bar's selection
// does on iOS and M3's navigation indicator does. It's measured from the current link, so it
// follows any engine's layout, vertical or horizontal. Until it's measured, the link keeps its
// own highlight.
const nav = ref<HTMLElement>()
const indicator = ref<HTMLElement>()
const ready = ref(false)
let resize: ResizeObserver | undefined

function place() {
  const current = nav.value?.querySelector<HTMLElement>('a.nav-current')
  const pill = indicator.value
  if (!nav.value || !pill || !current || !current.offsetWidth) {
    ready.value = false
    return
  }
  const style = nav.value.style
  style.setProperty('--nav-x', `${current.offsetLeft}px`)
  style.setProperty('--nav-y', `${current.offsetTop}px`)
  style.setProperty('--nav-w', `${current.offsetWidth}px`)
  style.setProperty('--nav-h', `${current.offsetHeight}px`)
  if (!ready.value) {
    // Shown in place the first time; it only animates once it's there.
    ready.value = true
    requestAnimationFrame(() => requestAnimationFrame(() => pill.setAttribute('data-animate', '')))
  }
}

onMounted(() => {
  place()
  resize = new ResizeObserver(() => place())
  if (nav.value) resize.observe(nav.value)
})
onBeforeUnmount(() => resize?.disconnect())
watch(() => route.meta.section, () => nextTick(place), { flush: 'post' })
</script>

<template>
  <nav ref="nav" class="side-nav" aria-label="主导航" :data-indicator="ready ? 'ready' : undefined">
    <span ref="indicator" class="nav-indicator" aria-hidden="true" />
    <RouterLink
      v-for="item in items"
      :key="item.name"
      :to="{ name: item.name }"
      :class="{ 'nav-current': route.meta.section === item.name }"
      :aria-current="route.meta.section === item.name ? 'page' : undefined"
    >
      <component :is="item.icon" :size="21" :stroke-width="2.1" aria-hidden="true" />
      <span>{{ item.label }}</span>
    </RouterLink>
  </nav>
</template>
