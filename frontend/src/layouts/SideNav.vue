<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import type { Viewer } from '../app/models'
import { useAppearance } from '../stores/appearance'
import { place, reset, springTo } from '../ui/motion/spring'
import { token } from '../ui/motion/tokens'
import { useNavigationOrder } from './navigationOrder'

const props = defineProps<{ viewer: Viewer; pendingSection?: string }>()
const route = useRoute()
const order = useNavigationOrder()
const appearance = useAppearance()
const items = computed(() => order.items(props.viewer))
const selection = computed(() => props.pendingSection ?? route.meta.section)
const current = computed(() => items.value.findIndex(item => selection.value === item.name))
const held = ref('')
const painted = computed(() => held.value ? items.value.findIndex(item => item.name === held.value) : current.value)
const nav = ref<HTMLElement>()
const indicator = ref<HTMLElement>()

/*
 * One indicator springs to the chosen item (and, on the iOS Liquid Glass tab
 * bar, swells a little while an item is held). A new choice made mid-flight
 * carries on from its current speed. Layout changes place it at once.
 */
function move(instant = false) {
  const link = nav.value?.querySelectorAll<HTMLElement>(':scope > a')[painted.value]
  if (!link || !indicator.value) return
  const pose = { x: link.offsetLeft, y: link.offsetTop, scale: held.value ? 1.06 : 1 }
  if (instant || !appearance.motionEnabled) place(indicator.value, pose)
  else void springTo(indicator.value, pose, { spatial: token(appearance.active.uiEngine, 'spatial', 'fast'), track: false })
}
watch([painted, () => items.value.map(item => item.name).join()], () => { void nextTick(() => move()) })
let sizes: ResizeObserver | undefined
onMounted(() => {
  move(true)
  sizes = new ResizeObserver(() => move(true))
  if (nav.value) sizes.observe(nav.value)
})
onBeforeUnmount(() => { sizes?.disconnect(); if (indicator.value) reset(indicator.value) })

function hold(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0 || !appearance.motionEnabled
    || !nav.value?.closest('.bottom-nav:has(> .liquid-surface)') || !(event.target instanceof Element)) return
  const name = event.target.closest<HTMLAnchorElement>('a')?.dataset.navName
  if (!name) return
  held.value = name
  void nextTick(() => move())
  window.addEventListener('pointerup', release)
  window.addEventListener('pointercancel', release)
  window.addEventListener('blur', release)
}
function release() {
  window.removeEventListener('pointerup', release)
  window.removeEventListener('pointercancel', release)
  window.removeEventListener('blur', release)
  if (!held.value) return
  held.value = ''
  void nextTick(() => move())
}
watch(() => appearance.motionEnabled, on => { if (!on) { release(); move(true) } })
</script>

<template>
  <nav
    ref="nav" class="side-nav" @pointerdown="hold"
    aria-label="主导航"
    :style="{ '--nav-count': items.length }"
    :data-has-current="current >= 0 || undefined"
  >
    <span ref="indicator" class="nav-indicator" aria-hidden="true" />
    <RouterLink
      v-for="item in items"
      :key="item.name" :data-nav-name="item.name"
      :to="{ name: item.name }"
      :class="{ 'nav-current': selection === item.name }"
      :aria-current="route.meta.section === item.name ? 'page' : undefined"
    >
      <component :is="item.icon" :size="21" :stroke-width="2.1" aria-hidden="true" />
      <span>{{ item.label }}</span>
    </RouterLink>
  </nav>
</template>
