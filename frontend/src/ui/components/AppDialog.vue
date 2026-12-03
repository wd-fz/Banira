<script setup lang="ts">
import { X } from '@lucide/vue'
import { nextTick, onScopeDispose, ref, useId, watch } from 'vue'
import { beginMotion } from '../motion/activity'
import { vGlass } from '../liquid'

const props = defineProps<{ open: boolean; title: string; busy?: boolean; presentation?: 'sheet' | 'confirm' }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
const presented = ref(false)
const closing = ref(false)
const presentation = ref(props.presentation)
const id = useId()
let trigger: HTMLElement | null = null
let closeTicket = 0

watch(() => [props.open, props.presentation] as const, ([open, kind]) => {
  if (!open) return
  presentation.value = kind
  if (kind === 'confirm' && dialog.value?.open) dialog.value.querySelector<HTMLElement>('[autofocus]')?.focus()
}, { flush: 'post' })

let release: (() => void) | undefined
onScopeDispose(() => release?.())

function moving(element: HTMLDialogElement) {
  const previous = release
  const finish = beginMotion(element)
  release = finish
  previous?.()
  return finish
}
async function settle(element: HTMLDialogElement, finish = moving(element)) {
  await nextTick()
  await Promise.allSettled(element.getAnimations().map(animation => animation.finished))
  finish()
  if (release === finish) release = undefined
}

watch([() => props.open, dialog], async ([open, element]) => {
  if (!element) return
  const ticket = ++closeTicket
  if (open && !element.open) {
    closing.value = false
    trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const finish = element.closest('[data-motion="full"]') ? moving(element) : undefined
    element.showModal()
    presented.value = true
    if (finish) await settle(element, finish)
  } else if (open && closing.value) {
    closing.value = false
    await settle(element)
  } else if (!open && element.open) {
    // Without animation the dialog leaves the top layer in this same flush,
    // so the page behind it is interactive again at once.
    if (element.closest('[data-motion="full"]')) {
      closing.value = true
      await settle(element)
      if (ticket !== closeTicket) return
    }
    closing.value = false
    element.close()
    presented.value = false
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
  <dialog v-if="open || presented" ref="dialog" v-glass="presented ? {} : false" class="app-dialog" :aria-labelledby="id"
    :data-presentation="presentation" :data-closing="closing || undefined" @cancel.prevent="cancel">
    <div class="dialog-content">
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
