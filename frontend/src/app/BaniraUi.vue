<script setup lang="ts">
import { computed, nextTick, onUnmounted, provide, ref, shallowRef, watch, watchEffect, watchPostEffect } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import AppLayout from '../layouts/AppLayout.vue'
import AppButton from '../ui/components/AppButton.vue'
import AppEmpty from '../ui/components/AppEmpty.vue'
import AppNotice from '../ui/components/AppNotice.vue'
import { colorModeKey, engineKey, engineOptions, loadEngine, md3eKit } from '../ui/engines/registry'
import type { EngineKit } from '../ui/engines/registry'
import { useAppearance } from '../stores/appearance'
import { startThemeTransition } from '../ui/motion/themeTransition'
import type { UiEngine } from './models'
import { uiControllerKey } from './controller'
import type { Pages, UiController } from './controller'
import { useOperation } from './useOperation'

const props = defineProps<{ controller: UiController }>()
provide(uiControllerKey, props.controller)

const { viewer, pages } = props.controller
const appearance = useAppearance()
const route = useRoute()
const root = ref<HTMLElement>()
const router = useRouter()
const darkPreference = window.matchMedia('(prefers-color-scheme: dark)')
const reducePreference = window.matchMedia('(prefers-reduced-motion: reduce)')
const systemDark = ref(darkPreference.matches)
const systemReduce = ref(reducePreference.matches)
const mode = computed(() => appearance.active.colorMode === 'system'
  ? (systemDark.value ? 'dark' : 'light')
  : appearance.active.colorMode,
)
const motion = computed(() => appearance.active.animations && !systemReduce.value ? 'full' : 'reduced')
const engine = shallowRef<EngineKit>(md3eKit)
const engineFailure = ref<UiEngine | null>(null)
provide(engineKey, engine)
provide(colorModeKey, mode)

// The interface changes engine only once the target's script and styles have loaded, so a
// failed load leaves the current interface, its route, page state and drafts as they were.
async function applyEngine(target: UiEngine) {
  if (engine.value.id === target) {
    engineFailure.value = null
    return
  }
  let kit: EngineKit
  try {
    kit = await loadEngine(target)
  } catch {
    if (appearance.active.uiEngine === target) engineFailure.value = target
    return
  }
  if (appearance.active.uiEngine !== target) return
  engineFailure.value = null
  // The first engine is applied while the page is still loading: there's nothing to morph from.
  const animate = motion.value === 'full' && Boolean(root.value)
  await startThemeTransition(animate, async () => {
    engine.value = kit
    await nextTick()
  })
}
watch(() => appearance.active.uiEngine, target => { void applyEngine(target) }, { immediate: true })
const failedEngine = computed(() => engineOptions.find(option => option.value === engineFailure.value)?.label)

watchPostEffect(() => {
  if (!root.value) return
  const colorMode = mode.value
  const accent = appearance.active.accent
  const animations = motion.value === 'full'
  const colors = getComputedStyle(root.value)
  props.controller.setTheme?.({ uiEngine: engine.value.id, colorMode, accent, animations, tokens: {
    primary: colors.getPropertyValue('--app-primary').trim(),
    surface: colors.getPropertyValue('--app-surface').trim(),
    onSurface: colors.getPropertyValue('--app-on-surface').trim(),
  } })
})

function updateMedia() {
  systemDark.value = darkPreference.matches
  systemReduce.value = reducePreference.matches
}
darkPreference.addEventListener('change', updateMedia)
reducePreference.addEventListener('change', updateMedia)
onUnmounted(() => {
  darkPreference.removeEventListener('change', updateMedia)
  reducePreference.removeEventListener('change', updateMedia)
})

watch([() => viewer.value?.id, () => viewer.value?.appearance], ([, preference]) => {
  appearance.setAccount(preference ?? null)
}, { immediate: true })

watchEffect(() => {
  if (!route.name) return
  document.title = route.meta.title ? `${route.meta.title} · Banira` : 'Banira · 信息技术作业'
  if (viewer.value?.mustChangePassword && route.name !== 'change-password' && route.name !== 'appearance') {
    void router.replace({ name: 'change-password' })
  } else if (viewer.value && !viewer.value.mustChangePassword && ['login', 'change-password'].includes(String(route.name))) {
    void router.replace({ name: viewer.value.role === 'student' ? 'student-assignments' : 'teacher-home' })
  } else if (!viewer.value && route.name === 'change-password') {
    void router.replace({ name: 'login' })
  }
})

const access = computed(() => {
  if (route.meta.bare) return true
  return Boolean(viewer.value && !viewer.value.mustChangePassword
    && (!route.meta.role || viewer.value.role === route.meta.role))
})
const page = computed(() => access.value ? pages?.[route.name as keyof Pages]?.(route) : undefined)
const { pending, error, run } = useOperation(props.controller)

function retry() {
  void run({ type: 'page:reload', path: route.fullPath })
}
</script>

<template>
  <div
    ref="root"
    class="banira"
    :data-ui-engine="engine.id"
    :data-color-mode="mode"
    :data-accent="appearance.active.accent"
    :data-motion="motion"
  >
    <div v-if="failedEngine" class="engine-failure" role="alert">
      <span>无法加载「{{ failedEngine }}」界面资源，已保留当前界面。</span>
      <AppButton size="xs" variant="tonal" @click="engineFailure && applyEngine(engineFailure)">重试</AppButton>
    </div>
    <AppLayout :viewer="route.meta.bare || !access ? null : viewer">
      <template v-if="$slots.toolbar" #toolbar><slot name="toolbar" /></template>
      <AppEmpty v-if="!access" :title="viewer ? '此页面需要相应的角色' : '请先登录'">
        <AppButton :to="{ name: viewer?.role === 'teacher' ? 'teacher-home' : viewer ? 'student-assignments' : 'login' }">
          {{ viewer ? '返回工作台' : '去登录' }}
        </AppButton>
      </AppEmpty>
      <div v-else-if="page?.status === 'loading'" class="page-loading" role="status" aria-busy="true">
        <span class="skeleton" /><span class="skeleton" /><span class="sr-only">正在加载页面</span>
      </div>
      <div v-else-if="page?.status === 'error'" class="stack">
        <AppNotice :error="error || page.message" />
        <div><AppButton :loading="pending" @click="retry">重新加载</AppButton></div>
      </div>
      <AppEmpty
        v-else-if="route.meta.role && !page"
        title="数据服务尚未接入"
        description="连接账号和作业服务后，此处会显示当前账号的数据。"
      />
      <RouterView v-else v-slot="{ Component, route: current }">
        <component :is="Component" :key="current.path" :model="page?.data" />
      </RouterView>
    </AppLayout>
  </div>
</template>
