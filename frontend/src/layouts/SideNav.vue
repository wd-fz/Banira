<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import type { Viewer } from '../app/models'
import { createSpring } from '../ui/liquid/core/spring'
import { token } from '../ui/motion/tokens'
import { useAppearance } from '../stores/appearance'
import { useNavigationOrder } from './navigationOrder'

const props = defineProps<{ viewer: Viewer; pendingSection?: string }>()
const route = useRoute()
const order = useNavigationOrder()
const items = computed(() => order.items(props.viewer))
const selection = computed(() => props.pendingSection ?? route.meta.section)
const current = computed(() => items.value.findIndex(item => selection.value === item.name))
const held = ref('')
const paintedIndex = computed(() => held.value ? items.value.findIndex(item => item.name === held.value) : current.value)
const indicator = ref<HTMLElement>()
const appearance = useAppearance()
const feel = token('konsta', 'spatial', 'fast')
const press = createSpring(1, feel.stiffness, feel.damping, value => {
  if (indicator.value) indicator.value.style.scale = value === 1 ? '' : String(value)
})
function hold(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0 || !appearance.motionEnabled
    || !indicator.value?.closest('.bottom-nav.lg-glass') || !(event.target instanceof Element) || !event.target.closest('a')) return
  held.value = event.target.closest<HTMLAnchorElement>('a')?.dataset.navName ?? ''
  press.set(1.055)
  window.addEventListener('pointerup', release)
  window.addEventListener('pointercancel', release)
  window.addEventListener('blur', release)
}
function release() {
  held.value = ''
  window.removeEventListener('pointerup', release)
  window.removeEventListener('pointercancel', release)
  window.removeEventListener('blur', release)
  press.set(1, !appearance.motionEnabled)
}
watch(() => appearance.motionEnabled, on => { if (!on) release() })
onScopeDispose(() => { release(); press.stop() })
</script>

<template>
  <nav
    class="side-nav" @pointerdown="hold"
    aria-label="主导航"
    :style="{ '--nav-index': Math.max(paintedIndex, 0), '--nav-count': items.length }"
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
