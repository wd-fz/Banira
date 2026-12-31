<script lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { RouterLink, type RouteLocationRaw } from 'vue-router'

export interface Activity {
  id: string
  to: RouteLocationRaw
  title: string
  detail: string
  status?: string
  action?: string
}
// Drafts, AI sessions, classroom quizzes and practice history are also available with CSS turned off.
const StyledActivities = defineAsyncComponent(() => import('./StyledActivities.vue'))
</script>

<script setup lang="ts" generic="T extends { id: string }">
const props = defineProps<{ lite?: boolean; items: T[]; describe: (item: T) => Omit<Activity, 'id'> }>()
const entries = computed(() => props.items.map(item => ({ id: item.id, ...props.describe(item) })))
</script>

<template>
  <ul v-if="lite">
    <li v-for="(entry, index) in entries" :key="entry.id">
      <RouterLink :to="entry.to">{{ entry.title }}</RouterLink>
      {{ [entry.detail, entry.status, entry.action].filter(Boolean).join(' · ') }}
      <slot name="actions" :item="items[index]!" />
    </li>
  </ul>
  <StyledActivities v-else :entries="entries">
    <template v-if="$slots.actions" #actions="{ index }"><slot name="actions" :item="items[index]!" /></template>
  </StyledActivities>
</template>
