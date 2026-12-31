<script setup lang="ts">
import { onMounted, ref } from 'vue'
import type { AnswerList } from '../../answering'
import { useMiuix } from '..'

defineProps<AnswerList>()
const emit = defineEmits<{ select: [index: number] }>()
const { IconArrowRight, MiuixBasicComponent } = useMiuix()
const list = ref<HTMLElement>()
onMounted(() => {
  const row = list.value?.querySelector<HTMLElement>('[aria-current]')
  if (list.value && row) list.value.scrollTop = row.offsetTop - (list.value.clientHeight - row.offsetHeight) / 2
})
</script>

<template>
  <nav ref="list" class="mx-question-list" :aria-label="label">
    <MiuixBasicComponent v-for="cell in cells" :key="cell.index" clickable :disabled="disabled"
      :data-state="cell.state" :aria-label="cell.label" :aria-current="cell.index === current ? 'step' : undefined"
      :title="cell.label" @click="emit('select', cell.index)">
      <template #end>
        <strong v-if="cell.index === current">当前题</strong>
        <IconArrowRight v-else aria-hidden="true" />
      </template>
    </MiuixBasicComponent>
  </nav>
</template>

<style scoped>
.mx-question-list { position: relative; max-height: min(50dvh, 28rem); overflow-y: auto; overscroll-behavior: contain; }
.mx-question-list > * + * { border-top: 1px solid var(--app-border); }
.mx-question-list > [aria-current] { color: var(--app-primary); background: var(--app-surface-container); border-radius: 12px; }
.mx-question-list strong { font-size: .85rem; white-space: nowrap; }
</style>
