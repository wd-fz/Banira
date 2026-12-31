<script setup lang="ts">
import StudentSessionNotice from '../ui/components/StudentSessionNotice.vue'
import { provideMotionConfig } from 'motion-v'
import { computed, nextTick, onUnmounted, provide, ref, watch, watchEffect } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import AppLayout from '../layouts/AppLayout.vue'
import AppButton from '../ui/components/AppButton.vue'
import AppEmpty from '../ui/components/AppEmpty.vue'
import AppNotice from '../ui/components/AppNotice.vue'
import AttemptLoader from '../ui/components/AttemptLoader.vue'
import OfflineStatus from '../ui/components/OfflineStatus.vue'
import { useAppearance } from '../stores/appearance'
import { engineInfo, useUiEngine } from '../ui/engines'
import { uiControllerKey } from './controller'
import type { Pages, UiController } from './controller'
import { switchInterface } from './interfaceMode'
import { roleHome } from './models'
import { accountRedirect } from './router'
import { useOperation } from './useOperation'
import { usePageNavigation } from './usePageNavigation'
import { themeTokens } from '../ui/materialColors'
import { beginMotion } from '../ui/motion/activity'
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
const mode = computed(() => appearance.colorMode)
const { destination, showProgress, preparing } = usePageNavigation(props.controller)
const stage = ref<HTMLElement>()
const pageMotion = usePageMotion(stage, () => viewer.value?.role, finishTheme)

const paintedMode = ref(mode.value)
const paintedAccent = computed(() => engine.applied === 'miuix' && !appearance.active.miuixMonet ? 'blue' : appearance.active.accent)
const palette = computed(() => themeTokens(appearance.active, paintedMode.value === 'dark', engine.applied))
const originalSize = document.documentElement.style.fontSize
watch(() => appearance.active.fontScale, scale => {
  document.documentElement.style.fontSize = scale === 100 ? originalSize : scale + '%'
}, { immediate: true })
onUnmounted(() => { document.documentElement.style.fontSize = originalSize })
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
  if (on) delete document.documentElement.dataset.m3Motion
  else document.documentElement.dataset.m3Motion = 'reduce'
  if (on) delete document.documentElement.dataset.m3Ripple
  else { document.documentElement.dataset.m3Ripple = 'off'; themeTransition?.skipTransition() }
}, { immediate: true, flush: 'sync' })
onUnmounted(() => { themeTransition?.skipTransition(); delete document.documentElement.dataset.motionEngine; delete document.documentElement.dataset.m3Motion; delete document.documentElement.dataset.m3Ripple })
watch(() => appearance.active.uiEngine, value => {
  if (value !== 'html') void engine.use(value)
}, { immediate: true })
watch([root, palette, paintedMode, paintedAccent, () => engine.applied, () => appearance.motionEnabled], () => {
  if (!root.value) return
  const colorMode = paintedMode.value
  const accent = paintedAccent.value
  const animations = appearance.motionEnabled
  const colors = getComputedStyle(root.value)
  const surface = colors.getPropertyValue('--app-surface').trim()
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', surface)
  props.controller.setTheme?.({ uiEngine: engine.applied, colorMode, accent, animations, tokens: {
    primary: colors.getPropertyValue('--app-primary').trim(),
    surface,
    onSurface: colors.getPropertyValue('--app-on-surface').trim(),
  } })
}, { flush: 'post' })

watch([() => viewer.value?.id, () => viewer.value?.appearance, () => route.name === 'appearance'], ([, preference, deviceOnly]) => {
  appearance.setAccount(deviceOnly ? null : preference ?? null)
}, { immediate: true })

watch(() => viewer.value?.id, () => {
  if (appearance.active.uiEngine === 'html') switchInterface(props.controller, route.fullPath, 'html')
})

watchEffect(() => {
  if (!route.name) return
  document.title = route.meta.title ? `${route.meta.title} · Banira` : 'Banira · 信息技术作业'
  const redirect = accountRedirect(route, viewer.value)
  if (redirect) void router.replace(redirect)
})

const access = computed(() => {
  // The account can resolve before Router's first lazy import. Exposing
  // navigation on the temporary / route lets that first commit close a
  // just-opened sheet (or show the workbench on a bare login page).
  if (!route.name) return false
  if (route.meta.bare) return true
  return Boolean(viewer.value && !viewer.value.mustChangePassword
    && (!route.meta.role || viewer.value.role === route.meta.role))
})
const page = computed(() => {
  if (!route.name) return { status: 'loading' } as const
  return access.value ? pages?.[route.name as keyof Pages]?.(route) : undefined
})
const { pending, error, run } = useOperation(props.controller)

function retry() {
  void run({ type: 'page:reload', path: route.fullPath })
}
</script>

<template>
  <div
    ref="root"
    class="banira"
    :style="palette"
    :class="engine.applied === 'miuix' ? `m-theme-${paintedMode}` : undefined"
    @click.capture="pageMotion.capture"
    :data-ui-engine="engine.applied"
    :data-engine-loading="engine.loading ?? undefined"
    :data-theme="paintedMode"
    :data-color-mode="paintedMode"
    :data-accent="paintedAccent"
    :data-motion="appearance.motionEnabled ? 'full' : 'reduced'"
  >
    <StudentSessionNotice v-if="controller.studentSession" :button="AppButton" />
    <AppLayout :viewer="route.meta.bare || !access || route.name === 'teacher-live-projection' || route.name === 'teacher-discussion' ? null : viewer" :destination="destination">
      <template v-if="$slots.toolbar" #toolbar><slot name="toolbar" /></template>
      <RouterView v-slot="{ Component, route: current }">
        <OfflineStatus v-if="current.name !== 'login' && current.name !== 'change-password'" />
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
    <div v-else-if="engine.loading" class="engine-toast" role="status">
      正在载入 {{ engineInfo(engine.loading).label }}…
    </div>
  </div>
</template>
