<script setup lang="ts">
import { Provider as KonstaProvider } from 'konsta/vue'
import { provideMotionConfig } from 'motion-v'
import { computed, nextTick, onMounted, onUnmounted, provide, ref, watch, watchEffect, watchPostEffect } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import AppLayout from '../layouts/AppLayout.vue'
import AppButton from '../ui/components/AppButton.vue'
import AppEmpty from '../ui/components/AppEmpty.vue'
import AppNotice from '../ui/components/AppNotice.vue'
import AttemptLoader from '../ui/components/AttemptLoader.vue'
import OfflineStatus from '../ui/components/OfflineStatus.vue'
import { useAppearance } from '../stores/appearance'
import { engineInfo, useUiEngine } from '../ui/engines'
import { liquid, useLiquidGlass } from '../ui/liquid'
import { uiControllerKey } from './controller'
import type { Pages, UiController } from './controller'
import { switchInterface } from './interfaceMode'
import { roleHome } from './models'
import { useOperation } from './useOperation'
import { usePageNavigation } from './usePageNavigation'
import { beginMotion, trackScroll } from '../ui/motion/activity'
import { usePageMotion } from './usePageMotion'

const props = defineProps<{ controller: UiController }>()
provide(uiControllerKey, props.controller)

const { viewer, pages } = props.controller
const appearance = useAppearance()
provideMotionConfig(computed(() => ({ reducedMotion: appearance.motionEnabled ? 'never' : 'always' })))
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
const { destination, showProgress, preparing } = usePageNavigation(props.controller)
const stage = ref<HTMLElement>()
const pageMotion = usePageMotion(stage, () => viewer.value?.role, finishTheme)

const paintedMode = ref(mode.value)
const paintedAccent = computed(() => engine.applied === 'miuix' ? 'blue' : appearance.active.accent)
let themeTransition: ViewTransition | undefined
function finishTheme() {
  themeTransition?.skipTransition()
  themeTransition = undefined
  delete document.documentElement.dataset.themeCrossfade
}
function changeTheme(apply: () => void) {
  finishTheme()
  if (!root.value || !appearance.motionEnabled || !document.startViewTransition || document.querySelector('[data-route-motion]')) {
    apply()
    return
  }
  const release = beginMotion(root.value)
  document.documentElement.setAttribute('data-theme-crossfade', '')
  const change = document.startViewTransition(async () => { apply(); await nextTick() })
  themeTransition = change
  void change.ready.catch(() => {})
  void change.finished.finally(() => { release(); if (themeTransition === change) { themeTransition = undefined; delete document.documentElement.dataset.themeCrossfade } })
}
engine.transition = changeTheme
watch(mode, value => changeTheme(() => { paintedMode.value = value }))
watch(() => engine.applied, value => { document.documentElement.dataset.motionEngine = value }, { immediate: true })
watch(() => appearance.motionEnabled, on => {
  if (on) delete document.documentElement.dataset.m3Ripple
  else { document.documentElement.dataset.m3Ripple = 'off'; themeTransition?.skipTransition() }
}, { immediate: true, flush: 'sync' })
let stopScroll: (() => void) | undefined
onMounted(() => { if (root.value) stopScroll = trackScroll(root.value) })
onUnmounted(() => { stopScroll?.(); themeTransition?.skipTransition(); delete document.documentElement.dataset.motionEngine })
watch(() => appearance.active.uiEngine, value => {
  if (value !== 'html') void engine.use(value)
}, { immediate: true })
// Liquid Glass is the iOS engine's optional material; frost is the default.
watch(() => engine.applied === 'konsta' && appearance.active.material === 'liquid', on => { void useLiquidGlass(on) }, { immediate: true })

watchPostEffect(() => {
  if (!root.value) return
  const colorMode = paintedMode.value
  const accent = paintedAccent.value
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

watch(() => viewer.value?.id, () => {
  if (appearance.active.uiEngine === 'html') switchInterface(props.controller, route.fullPath, 'html')
})

watchEffect(() => {
  if (!route.name) return
  document.title = route.meta.title ? `${route.meta.title} · Banira` : 'Banira · 信息技术作业'
  if (viewer.value?.mustChangePassword && route.name !== 'change-password' && route.name !== 'appearance') {
    void router.replace({ name: 'change-password' })
  } else if (viewer.value && !viewer.value.mustChangePassword && ['login', 'change-password'].includes(String(route.name))) {
    void router.replace({ name: roleHome[viewer.value.role] })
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
  <KonstaProvider theme="ios" :dark="paintedMode === 'dark'" :auto-theme-detection="false">
    <div
      ref="root"
      class="banira"
      :class="engine.applied === 'miuix' ? `m-theme-${paintedMode}`
        : engine.applied === 'konsta' ? ['k-ios', `k-color-brand-${paintedAccent}`, { dark: paintedMode === 'dark' }] : undefined"
      @click.capture="pageMotion.capture"
      :data-ui-engine="engine.applied"
      :data-engine-loading="engine.loading ?? undefined"
      :data-material="liquid.glass ? 'liquid' : 'frost'"
      :data-theme="paintedMode"
      :data-color-mode="paintedMode"
      :data-accent="paintedAccent"
      :data-motion="appearance.motionEnabled ? 'full' : 'reduced'"
    >
      <AppLayout :viewer="route.meta.bare || !access || route.name === 'teacher-live-projection' ? null : viewer" :destination="destination">
        <template v-if="$slots.toolbar" #toolbar><slot name="toolbar" /></template>
        <RouterView v-slot="{ Component, route: current }">
          <OfflineStatus />
          <div ref="stage" class="route-stage">
            <Transition name="loading">
              <div v-if="page?.status === 'loading'" class="page-loading" role="status" aria-busy="true">
                <span class="skeleton" /><span class="skeleton" /><span class="sr-only">正在加载页面</span>
              </div>
            </Transition>
            <Transition :css="false" @enter="pageMotion.enter" @leave="pageMotion.leave">
              <div v-if="page?.status !== 'loading'" :key="current.path" class="route-surface">
                <AppEmpty v-if="!access" :title="viewer ? '此页面需要相应的角色' : '请先登录'">
                  <AppButton :to="{ name: viewer ? roleHome[viewer.role] : 'login' }">
                    {{ viewer ? '返回工作台' : '去登录' }}
                  </AppButton>
                </AppEmpty>
                <div v-else-if="page?.status === 'error'" class="stack">
                  <h1 id="page-title" tabindex="-1">{{ current.meta.title }}</h1>
                  <AppNotice :error="error || page.message" />
                  <div><AppButton :loading="pending" @click="retry">重新加载</AppButton></div>
                </div>
                <AppEmpty
                  v-else-if="route.meta.role && !page"
                  title="数据服务尚未接入"
                  description="连接账号和作业服务后，此处会显示当前账号的数据。"
                />
                <component :is="Component" v-else :model="page?.data" />
              </div>
            </Transition>
          </div>
        </RouterView>
      </AppLayout>
      <Transition name="attempt-loader">
        <AttemptLoader v-if="preparing" :title="preparing.title" />
      </Transition>
      <div v-if="showProgress && !preparing" class="route-progress" role="status">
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
  </KonstaProvider>
</template>
