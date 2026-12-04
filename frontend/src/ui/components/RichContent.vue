<script setup lang="ts">
import { ref, watch } from 'vue'
import type { ContentFormat } from '../../app/models'

const props = defineProps<{ value: string; format?: ContentFormat; inline?: boolean; noLinks?: boolean }>()
const html = ref<string>()

watch(() => [props.value, props.format, props.inline, props.noLinks] as const, async ([value, format, inline, noLinks], _, onCleanup) => {
  html.value = undefined
  if (!value || format !== 'markdown') return
  let current = true
  onCleanup(() => { current = false })
  try {
    const { renderMarkdown } = await import('../richContent')
    if (current) html.value = renderMarkdown(value, Boolean(inline), !noLinks)
  } catch {
    // Leave the original source readable if the optional render chunk is unavailable.
  }
}, { immediate: true })
</script>

<template>
  <component :is="inline ? 'span' : 'div'" v-if="html != null" class="rich-content" v-html="html" />
  <component :is="inline ? 'span' : 'div'" v-else class="rich-content rich-source">{{ value }}</component>
</template>

<style scoped>
.rich-content { min-width: 0; max-width: 100%; overflow-wrap: anywhere; }
.rich-source { white-space: pre-wrap; }
div.rich-content { overflow-x: auto; }
.rich-content :deep(p + p), .rich-content :deep(pre), .rich-content :deep(table) { margin-block: .5rem; }
.rich-content :deep(pre) { overflow: auto; padding: .6rem; background: var(--app-surface-low); }
.rich-content :deep(ol), .rich-content :deep(ul) { list-style: revert; padding-inline-start: 1.5em; }
.rich-content :deep(td), .rich-content :deep(th) { border: 1px solid var(--app-border); padding: .25em .5em; }
.rich-content :deep(a) { color: var(--app-primary); text-decoration: underline; }
.rich-content :deep(.katex-block) { text-align: center; }
</style>
