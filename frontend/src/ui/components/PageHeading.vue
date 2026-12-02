<script setup lang="ts">
import { ChevronLeft } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'
import { vGlass } from '../liquid'

defineProps<{ title: string; description?: string; back?: { to: RouteLocationRaw; label: string } }>()
</script>

<template>
  <div class="page-heading">
    <div>
      <RouterLink v-if="back" v-glass="{ interactive: true }" :to="back.to" class="back-link"><ChevronLeft :size="18" aria-hidden="true" /> {{ back.label }}</RouterLink>
      <h1 id="page-title" tabindex="-1">{{ title }}</h1>
      <p v-if="description">{{ description }}</p>
      <slot name="summary" />
    </div>
    <div v-if="$slots.actions" class="button-row"><slot name="actions" /></div>
  </div>
</template>
