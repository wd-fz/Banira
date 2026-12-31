<script setup lang="ts">
import { MIconButton } from '@m3ui-vue/m3ui-vue'
import { useUiEngine } from '../engines'
import { X } from '@lucide/vue'
import { nextTick, onScopeDispose, ref, useId, watch } from 'vue'
import { useAppearance } from '../../stores/appearance'
import { place, reset, sample, springTo, type Values } from '../motion/spring'
import { token } from '../motion/tokens'

const props = defineProps<{ open: boolean; title: string; busy?: boolean; presentation?: 'sheet' | 'confirm' | 'drawer' }>()
const emit = defineEmits<{ close: []; closed: [] }>()
const dialog = ref<HTMLDialogElement>()
const presented = ref(false)
const closing = ref(false)
const presentation = ref(props.presentation)
const id = useId()
const appearance = useAppearance()
const engine = useUiEngine()
let trigger: HTMLElement | null = null
let closeTicket = 0
// Speed a drag released with, handed to the closing spring.
let flung: Values | undefined

watch(() => [props.open, props.presentation] as const, ([open, kind]) => {
  if (!open) return
  presentation.value = kind
  if (kind === 'confirm' && dialog.value?.open) dialog.value.querySelector<HTMLElement>('[autofocus]')?.focus()
}, { flush: 'post' })

/*
 * A sheet rises from below and sinks back; any other dialog grows from 96%
 * as it fades in. Opening and closing are the same spring run either way, so
 * a dialog closed and reopened mid-motion turns around from where it is.
 * Narrow engines draw plain dialogs as bottom sheets too: those move as sheets.
 */
function sheetLike(element: HTMLDialogElement) {
  if (presentation.value === 'drawer') return false
  if (presentation.value === 'sheet') return true
  const rect = element.getBoundingClientRect()
  return rect.bottom >= innerHeight - 24 && rect.width >= innerWidth * .9
}
function away(element: HTMLDialogElement): Values {
  if (presentation.value === 'drawer') return { x: -element.offsetWidth }
  return sheetLike(element) ? { y: element.offsetHeight + 24 } : { scale: .96, opacity: 0 }
}
function springs(element: HTMLDialogElement) {
  const engine = appearance.active.uiEngine
  return {
    spatial: token(engine, 'spatial', sheetLike(element) ? 'slow' : 'default'),
    effects: token(engine, 'effects', 'default'),
  }
}

watch([() => props.open, dialog], async ([open, element]) => {
  if (!element) return
  const ticket = ++closeTicket
  const motion = appearance.motionEnabled
  if (open && !element.open) {
    closing.value = false
    trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
    element.showModal()
    presented.value = true
    if (!motion) return
    place(element, away(element))
    await springTo(element, { x: 0, y: 0, scale: 1, opacity: 1 }, { ...springs(element), id: 'banira-dialog-in' })
  } else if (open && closing.value) {
    closing.value = false
    if (motion) await springTo(element, { x: 0, y: 0, scale: 1, opacity: 1 }, { ...springs(element), id: 'banira-dialog-in' })
  } else if (!open && element.open) {
    if (motion) {
      // The backdrop fades with the panel (see motion.css); the dialog leaves
      // the top layer once the panel has gone.
      closing.value = true
      const velocity = flung
      flung = undefined
      const done = await springTo(element, away(element), { ...springs(element), velocity, id: 'banira-dialog-out' })
      if (!done || ticket !== closeTicket) return
    }
    closing.value = false
    element.close()
    reset(element)
    presented.value = false
    const restore = trigger
    trigger = null
    await nextTick()
    // A theme change can replace the trigger while this dialog is open.
    const target = restore?.isConnected ? restore : restore?.id ? document.getElementById(restore.id) : null
    target?.focus({ preventScroll: true })
    emit('closed')
  }
}, { flush: 'post' })

// A deferred engine download can finish after the user opens a different
// dialog. Replacing its focused library button must not leave focus on body
// or implicitly choose a destructive action.
watch(() => engine.applied, async () => {
  const panel = dialog.value
  if (!panel?.open || !panel.contains(document.activeElement)) return
  await nextTick()
  if (panel.open && document.activeElement === document.body) {
    panel.querySelector<HTMLElement>('[autofocus]:not(:disabled)')?.focus({ preventScroll: true })
  }
})

function cancel() {
  if (!props.busy) emit('close')
}

/*
 * A sheet follows a finger (or pen, or mouse) dragged down from its heading,
 * with resistance upward. Let go past a third of its height or with a flick,
 * and it closes at the speed it was thrown; otherwise it springs back.
 */
let drag: { id: number; start: number; last: number; at: number; speed: number } | undefined
function grab(event: PointerEvent) {
  const element = dialog.value
  if (!element || !appearance.motionEnabled || event.button !== 0 || !sheetLike(element)) return
  if (event.target instanceof Element && event.target.closest('button, a, input, select, textarea')) return
  const offset = sample(element).value.y
  drag = { id: event.pointerId, start: event.clientY - offset, last: event.clientY, at: event.timeStamp, speed: 0 }
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}
function pull(event: PointerEvent) {
  const element = dialog.value
  if (!drag || !element || event.pointerId !== drag.id) return
  const dt = Math.max(1, event.timeStamp - drag.at)
  drag.speed = drag.speed * .3 + (event.clientY - drag.last) / dt * 1000 * .7
  drag.last = event.clientY
  drag.at = event.timeStamp
  const dy = event.clientY - drag.start
  place(element, { y: dy >= 0 ? dy : -Math.sqrt(-dy) * 2 })
}
function letGo(event: PointerEvent) {
  const element = dialog.value
  if (!drag || !element || event.pointerId !== drag.id) return
  const { speed } = drag
  drag = undefined
  const dy = sample(element).value.y
  if (!props.busy && (dy > element.offsetHeight / 3 || speed > 900)) {
    flung = { y: Math.max(speed, 0) }
    emit('close')
  } else {
    void springTo(element, { y: 0 }, { ...springs(element), velocity: { y: speed } })
  }
}

onScopeDispose(() => { if (dialog.value) reset(dialog.value) })
</script>

<template>
  <dialog v-if="open || presented" ref="dialog" class="app-dialog" :aria-labelledby="id"
    :data-presentation="presentation" :data-closing="closing || undefined" @cancel.prevent="cancel">
    <div class="dialog-content">
      <div class="dialog-heading" @pointerdown="grab" @pointermove="pull" @pointerup="letGo" @pointercancel="letGo">
        <h2 :id="id">{{ title }}</h2>
        <MIconButton v-if="engine.applied === 'md3e'" icon="close" label="关闭对话框" :disabled="busy" autofocus @click="cancel" />
        <component :is="engine.miuix.MiuixIconButton" v-else-if="engine.miuix" class="app-icon-button"
          aria-label="关闭对话框" :disabled="busy" autofocus @click="cancel">
          <X :size="21" aria-hidden="true" />
        </component>
      </div>
      <slot />
    </div>
  </dialog>
</template>
