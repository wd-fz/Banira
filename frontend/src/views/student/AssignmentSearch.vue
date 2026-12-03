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
.assignment-search { position: relative; display: inline-flex; align-items: center; min-width: 0; border-radius: 24px; background: var(--app-surface-container); }
.assignment-search button { display: grid; place-items: center; flex: none; width: 40px; height: 40px; border-radius: 50%; color: var(--app-primary); }
.search-field { display: flex; align-items: center; position: absolute; z-index: 2; left: 36px; width: min(13rem, 40vw); min-height: 40px; padding-inline: 6px; border-radius: 0 22px 22px 0; background: var(--app-surface-container); clip-path: inset(0 100% 0 0); opacity: 0; overflow: hidden; }
.assignment-search[data-open] .search-field { clip-path: inset(0); opacity: 1; }
.search-field input { min-width: 0; width: 100%; background: transparent; color: var(--app-on-surface); font: inherit; font-size: .9rem; }
.search-field input::-webkit-search-cancel-button { display: none; }
.search-field button { width: 32px; color: var(--app-muted); }
.assignment-search:focus-within { outline: 2px solid var(--app-primary); outline-offset: 2px; }
.banira[data-motion="full"] .search-field { transition: clip-path var(--spatial-default-component) var(--spatial-default), opacity var(--effects-fast-micro) var(--effects-fast); }
</style>
