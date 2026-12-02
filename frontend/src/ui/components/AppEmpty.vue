<script setup lang="ts">
import { Inbox } from '@lucide/vue'

defineProps<{ title: string; description?: string }>()
</script>

<template>
  <div class="app-empty">
    <span class="empty-icon"><Inbox :size="24" aria-hidden="true" /></span>
    <h2>{{ title }}</h2>
    <p v-if="description">{{ description }}</p>
    <slot />
  </div>
</template>
