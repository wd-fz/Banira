<script setup lang="ts">
import { Search, X } from '@lucide/vue'
import { nextTick, ref, useId, watch } from 'vue'

const props = defineProps<{ value: string }>()
const emit = defineEmits<{ search: [query: string] }>()
const open = ref(Boolean(props.value))
const text = ref(props.value)
const input = ref<HTMLInputElement>()
const trigger = ref<HTMLButtonElement>()
const id = useId()

watch(() => props.value, value => {
  text.value = value
  if (value) open.value = true
})

async function submit() {
  if (open.value) { emit('search', text.value.trim()); return }
  open.value = true
  await nextTick()
  input.value?.focus()
}

function close() {
  text.value = ''
  open.value = false
  emit('search', '')
  trigger.value?.focus()
}
</script>

<template>
  <form class="assignment-search" role="search" aria-label="作业搜索" :data-open="open || undefined"
    @submit.prevent="submit" @keydown.esc.prevent="close">
    <button ref="trigger" class="search-trigger" type="submit" :aria-controls="id" :aria-expanded="open"
      :aria-label="open ? '搜索作业' : '展开作业搜索'"><Search :size="19" aria-hidden="true" /></button>
    <div :id="id" class="search-field" :inert="!open">
      <input ref="input" v-model="text" type="search" aria-label="作业名称" placeholder="按作业名称搜索" />
      <button type="button" aria-label="关闭搜索并清除条件" @click="close"><X :size="16" aria-hidden="true" /></button>
    </div>
  </form>
</template>

<style scoped>
/* One capsule: the magnifier, and a field that opens beside it in flow. The
   field's column grows from 0fr to 1fr, so nothing overlaps the heading; the
   focus ring is drawn around the whole capsule, never inside it. */
.assignment-search {
  display: inline-grid; grid-template-columns: 40px 0fr; align-items: center; min-width: 0; max-width: 100%;
  border-radius: 999px; background: var(--app-surface-container);
}
.assignment-search[data-open] { grid-template-columns: 40px 1fr; }
.assignment-search:focus-within { box-shadow: 0 0 0 2px var(--app-primary); }
.assignment-search button {
  display: grid; place-items: center; flex: none; width: 40px; height: 40px; padding: 0;
  border: 0; border-radius: 50%; background: transparent; color: var(--app-primary);
}
.assignment-search button:focus-visible, .search-field input:focus-visible { outline: none; }
.assignment-search button:focus-visible { background: color-mix(in srgb, var(--app-primary) 14%, transparent); }
.search-field { display: flex; align-items: center; min-width: 0; overflow: hidden; opacity: 0; }
.assignment-search[data-open] .search-field { opacity: 1; }
.search-field input {
  appearance: none; width: min(12rem, 46vw); min-width: 0; height: 40px; padding: 0 2px; margin: 0;
  border: 0; border-radius: 0; outline: none; box-shadow: none; background: transparent;
  color: var(--app-on-surface); font: inherit; font-size: .92rem;
}
.search-field input::placeholder { color: var(--app-muted); }
.search-field input::-webkit-search-cancel-button { display: none; }
.search-field button { width: 36px; height: 36px; margin-right: 2px; color: var(--app-muted); }
.banira[data-motion="full"] .assignment-search {
  transition: grid-template-columns var(--spatial-default-component) var(--spatial-default), box-shadow var(--effects-fast-micro) var(--effects-fast);
}
.banira[data-motion="full"] .search-field { transition: opacity var(--effects-fast-component) var(--effects-fast); }
</style>
