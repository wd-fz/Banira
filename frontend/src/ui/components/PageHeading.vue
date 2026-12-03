<script setup lang="ts">
import { BookOpenText, ChevronLeft, CodeXml } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'
import { vGlass } from '../liquid'

defineProps<{ title: string; assignment?: { id: string; renderer?: string }; description?: string; back?: { to: RouteLocationRaw; label: string } }>()
</script>

<template>
  <div class="page-heading">
    <div>
      <RouterLink v-if="back" v-glass="{ interactive: true }" :to="back.to" class="back-link"><ChevronLeft :size="18" aria-hidden="true" /> {{ back.label }}</RouterLink>
      <div class="heading-title">
        <span v-if="assignment" class="heading-symbol" :data-assignment="assignment.id" data-share="icon" aria-hidden="true">
          <component :is="assignment.renderer === 'html' ? CodeXml : BookOpenText" :size="24" />
        </span>
        <h1 id="page-title" tabindex="-1"><span :data-assignment="assignment?.id" :data-share="assignment ? 'title' : undefined">{{ title }}</span></h1>
      </div>
      <p v-if="description">{{ description }}</p>
      <slot name="summary" />
    </div>
    <div v-if="$slots.actions" class="button-row"><slot name="actions" /></div>
  </div>
</template>
