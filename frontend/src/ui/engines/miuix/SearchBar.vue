<script setup lang="ts">
import { ref } from 'vue'
import { useMiuix } from '..'

const props = defineProps<{ label: string; placeholder: string; maxlength?: number }>()
const emit = defineEmits<{ search: [query: string] }>()
const query = defineModel<string>({ required: true })
const { MiuixSearchBar } = useMiuix()
const expanded = ref(!!query.value)
const search = ref<HTMLElement>()

// The vendor removes its placeholder on focus, and has no props for input constraints or the clear button's name.
function labelSearch(root: HTMLElement) {
  const input = root.querySelector('input')
  if (input) {
    input.setAttribute('aria-label', props.label)
    if (props.maxlength !== undefined) input.maxLength = props.maxlength
  }
  root.querySelector('.m-search-bar__clear')?.setAttribute('aria-label', '清除搜索内容')
}
const vSearchLabels = { mounted: labelSearch, updated: labelSearch }
function changeQuery(value: string) {
  const clear = !value && !!query.value
  query.value = value
  if (clear) emit('search', '')
}
function cancel() {
  changeQuery('')
  expanded.value = false
  search.value?.querySelector('input')?.blur()
}
</script>

<template>
  <div ref="search" v-search-labels class="mx-search" role="search" @keydown.esc.prevent="cancel">
    <MiuixSearchBar :model-value="query" @update:model-value="changeQuery" v-model:expanded="expanded" :label="placeholder" cancel-text="取消"
      @search="emit('search', $event)" />
  </div>
</template>

<style scoped>
.mx-search { min-width: 0; }
.mx-search :deep(.m-search-bar__row) { padding: 0; }
.mx-search :deep(.m-search-bar__label), .mx-search :deep(.m-search-bar__leading) { color: var(--app-muted); font-size: 1rem; font-weight: 450; }
.mx-search :deep(.m-search-bar__field) { min-width: 0; background: var(--app-paper); }
.mx-search :deep(.m-search-bar__input) { min-width: 0; color: var(--app-on-surface); }
.mx-search :deep(.m-search-bar__field:focus-within) { outline: 2px solid var(--app-primary); }
</style>
