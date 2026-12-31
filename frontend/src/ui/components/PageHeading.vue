<script setup lang="ts">
import { MIcon } from '@m3ui-vue/m3ui-vue'
import { useUiEngine } from '../engines'
import { BookOpenText, ChevronLeft, CodeXml } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'
import type { ContentFormat } from '../../app/models'
import RichContent from './RichContent.vue'

const engine = useUiEngine()

defineProps<{ title: string; assignment?: { id: string; renderer?: string }; description?: string; descriptionFormat?: ContentFormat; back?: { to: RouteLocationRaw; label: string } }>()
</script>

<template>
  <header v-if="engine.applied === 'miuix'" class="page-heading mx-heading">
    <RouterLink v-if="back" :to="back.to" class="back-link"><ChevronLeft :size="22" aria-hidden="true" />{{ back.label }}</RouterLink>
    <div class="heading-title">
      <span v-if="assignment" class="heading-symbol" :data-assignment="assignment.id" data-share="icon" aria-hidden="true">
        <component :is="assignment.renderer === 'html' ? CodeXml : BookOpenText" :size="23" />
      </span>
      <h1 id="page-title" tabindex="-1"><span :data-assignment="assignment?.id" :data-share="assignment ? 'title' : undefined">{{ title }}</span></h1>
    </div>
    <RichContent v-if="description && descriptionFormat === 'markdown'" :value="description" format="markdown" />
    <p v-else-if="description">{{ description }}</p>
    <slot name="summary" />
    <div v-if="$slots.actions" class="mx-actions"><slot name="actions" /></div>
  </header>
  <header v-else class="page-heading md-heading">
    <div>
      <RouterLink v-if="back" :to="back.to" class="back-link"><MIcon name="arrow_back" :size="18" /> {{ back.label }}</RouterLink>
      <div class="heading-title">
        <span v-if="assignment" class="heading-symbol" :data-assignment="assignment.id" data-share="icon" aria-hidden="true">
          <MIcon :name="assignment.renderer === 'html' ? 'code' : 'assignment'" :size="24" />
        </span>
        <h1 id="page-title" tabindex="-1"><span :data-assignment="assignment?.id" :data-share="assignment ? 'title' : undefined">{{ title }}</span></h1>
      </div>
      <RichContent v-if="description && descriptionFormat === 'markdown'" :value="description" format="markdown" />
      <p v-else-if="description">{{ description }}</p>
      <slot name="summary" />
    </div>
    <div v-if="$slots.actions" class="button-row"><slot name="actions" /></div>
  </header>
</template>
