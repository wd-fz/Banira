<script setup lang="ts">
import { BookOpenText, ChevronLeft, CodeXml } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'
import type { ContentFormat } from '../../app/models'
import LiquidGlass from '../liquid/LiquidGlass.vue'
import RichContent from './RichContent.vue'

defineProps<{ title: string; assignment?: { id: string; renderer?: string }; description?: string; descriptionFormat?: ContentFormat; back?: { to: RouteLocationRaw; label: string } }>()
</script>

<template>
  <div class="page-heading">
    <div>
      <LiquidGlass v-if="back" control>
        <RouterLink :to="back.to" class="back-link"><ChevronLeft :size="18" aria-hidden="true" /> {{ back.label }}</RouterLink>
      </LiquidGlass>
      <div class="heading-title">
        <span v-if="assignment" class="heading-symbol" :data-assignment="assignment.id" data-share="icon" aria-hidden="true">
          <component :is="assignment.renderer === 'html' ? CodeXml : BookOpenText" :size="24" />
        </span>
        <h1 id="page-title" tabindex="-1"><span :data-assignment="assignment?.id" :data-share="assignment ? 'title' : undefined">{{ title }}</span></h1>
      </div>
      <RichContent v-if="description && descriptionFormat === 'markdown'" :value="description" format="markdown" />
      <p v-else-if="description">{{ description }}</p>
      <slot name="summary" />
    </div>
    <div v-if="$slots.actions" class="button-row"><slot name="actions" /></div>
  </div>
</template>
