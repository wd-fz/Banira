<script setup lang="ts">
import { X } from '@lucide/vue'
import { nextTick, ref, useId, watch } from 'vue'

const props = defineProps<{ open: boolean; title: string; busy?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
const id = useId()
let trigger: HTMLElement | null = null

watch([() => props.open, dialog], async ([open, element]) => {
  if (!element) return
  if (open && !element.open) {
    trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
    element.showModal()
  } else if (!open && element.open) {
    element.close()
    const restore = trigger
    trigger = null
    await nextTick()
    if (restore?.isConnected) restore.focus({ preventScroll: true })
  }
}, { flush: 'post' })

function cancel() {
  if (!props.busy) emit('close')
}
</script>

<template>
  <dialog ref="dialog" class="app-dialog" :aria-labelledby="id" @cancel.prevent="cancel">
    <div v-if="open" class="dialog-content">
      <div class="dialog-heading">
        <h2 :id="id">{{ title }}</h2>
        <button
          type="button"
          class="app-icon-button"
          aria-label="关闭对话框"
          :disabled="busy"
          autofocus
          @click="cancel"
        ><X :size="21" aria-hidden="true" /></button>
      </div>
      <slot />
    </div>
  </dialog>
</template>
