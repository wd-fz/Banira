<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import type { Viewer } from '../app/models'
import { useNavigationOrder } from './navigationOrder'

const props = defineProps<{ viewer: Viewer; pendingSection?: string }>()
const route = useRoute()
const order = useNavigationOrder()
const items = computed(() => order.items(props.viewer))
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
