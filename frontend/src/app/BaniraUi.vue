<script setup lang="ts">
import { computed, onUnmounted, provide, ref, watch, watchEffect, watchPostEffect } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import AppLayout from '../layouts/AppLayout.vue'
import AppButton from '../ui/components/AppButton.vue'
import AppEmpty from '../ui/components/AppEmpty.vue'
import AppNotice from '../ui/components/AppNotice.vue'
import { useAppearance } from '../stores/appearance'
import { engineInfo, useUiEngine } from '../ui/engines'
import { liquid, useLiquidGlass } from '../ui/liquid'
import { uiControllerKey } from './controller'
import type { Pages, UiController } from './controller'
import { useOperation } from './useOperation'
import { usePageNavigation } from './usePageNavigation'
import { usePageMotion } from './usePageMotion'

const props = defineProps<{ controller: UiController }>()
provide(uiControllerKey, props.controller)

const { viewer, pages } = props.controller
const appearance = useAppearance()
const engine = useUiEngine()
const route = useRoute()
const root = ref<HTMLElement>()
const router = useRouter()
const darkPreference = window.matchMedia('(prefers-color-scheme: dark)')
const systemDark = ref(darkPreference.matches)
const mode = computed(() => appearance.active.colorMode === 'system'
  ? (systemDark.value ? 'dark' : 'light')
  : appearance.active.colorMode,
)
const { destination, showProgress } = usePageNavigation(props.controller)
const pageMotion = usePageMotion()

// An engine change cross-fades the whole workbench where the browser can, and
// keeps the route, page instance, session and unsaved drafts as they are.
engine.transition = apply => {
  const start = (document as Document & { startViewTransition?: (update: () => void) => unknown }).startViewTransition
  if (appearance.motionEnabled && start && root.value) start.call(document, apply)
  else apply()
}
watch(() => appearance.active.uiEngine, value => { void engine.use(value) }, { immediate: true })
// Liquid Glass is the iOS engine's optional material; frost is the default.
watch(() => engine.applied === 'konsta' && appearance.active.material === 'liquid', on => { void useLiquidGlass(on) }, { immediate: true })

watchPostEffect(() => {
  if (!root.value) return
  void engine.applied
  const colorMode = mode.value
  const accent = appearance.active.accent
  const animations = appearance.motionEnabled
  const colors = getComputedStyle(root.value)
  props.controller.setTheme?.({ uiEngine: engine.applied, colorMode, accent, animations, tokens: {
    primary: colors.getPropertyValue('--app-primary').trim(),
    surface: colors.getPropertyValue('--app-surface').trim(),
    onSurface: colors.getPropertyValue('--app-on-surface').trim(),
  } })
})

function updateMedia() {
  systemDark.value = darkPreference.matches
}
darkPreference.addEventListener('change', updateMedia)
onUnmounted(() => darkPreference.removeEventListener('change', updateMedia))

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
    @click.capture="pageMotion.capture"
    :data-ui-engine="engine.applied"
    :data-engine-loading="engine.loading ?? undefined"
    :data-material="liquid.ready ? 'liquid' : 'frost'"
    :data-theme="mode"
    :data-color-mode="mode"
    :data-accent="appearance.active.accent"
    :data-motion="appearance.motionEnabled ? 'full' : 'reduced'"
  >
    <AppLayout :viewer="route.meta.bare || !access ? null : viewer" :destination="destination">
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
        <div class="route-stage">
          <Transition :css="false" @enter="pageMotion.enter" @leave="pageMotion.leave">
            <div :key="current.path" class="route-surface"><component :is="Component" :model="page?.data" /></div>
          </Transition>
        </div>
      </RouterView>
    </AppLayout>
    <div v-if="showProgress" class="route-progress" role="status">
      <span class="sr-only">正在打开{{ destination?.meta.title }}…</span>
    </div>
    <div v-if="engine.error" class="engine-toast" role="alert">
      <span>{{ engine.error }}</span>
      <div class="button-row">
        <AppButton v-if="engine.failed" variant="text" @click="engine.use(engine.failed)">重试</AppButton>
        <AppButton variant="text" @click="engine.dismiss()">知道了</AppButton>
      </div>
    </div>
    <div v-else-if="liquid.error && liquid.wanted" class="engine-toast" role="alert">
      <span>{{ liquid.error }}</span>
      <div class="button-row"><AppButton variant="text" @click="useLiquidGlass(true)">重试</AppButton></div>
    </div>
    <div v-else-if="engine.loading" class="engine-toast" role="status">
      正在载入 {{ engineInfo(engine.loading).label }}…
    </div>
  </div>
</template>
