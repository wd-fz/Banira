<script setup lang="ts">
import { ArrowDown, ArrowUp, GripVertical } from '@lucide/vue'
import { computed, onBeforeUnmount, ref } from 'vue'
import type { Viewer } from '../../app/models'
import { useNavigationOrder } from '../../layouts/navigationOrder'

const props = defineProps<{ viewer: Viewer }>()
const order = useNavigationOrder()
const items = computed(() => order.items(props.viewer))
const list = ref<HTMLElement>()
const grabbed = ref('')
const target = ref(-1)
const message = ref('')
const grabbedIndex = computed(() => items.value.findIndex(item => item.name === grabbed.value))
const preview = computed(() => {
  const from = grabbedIndex.value
  if (from < 0 || target.value < 0 || target.value === from) return items.value
  const rows = items.value.slice()
  rows.splice(target.value, 0, rows.splice(from, 1)[0]!)
  return rows
})
let press: { id: number; x: number; y: number; bounds: number[]; timer: number } | undefined

function reset() {
  const current = press
  press = undefined
  if (current) {
    clearTimeout(current.timer)
    if (list.value?.hasPointerCapture(current.id)) list.value.releasePointerCapture(current.id)
  }
  grabbed.value = ''
  target.value = -1
}

function start(event: PointerEvent, name: string, index: number) {
  if (!event.isPrimary || event.button !== 0 || !list.value) return
  reset()
  const bounds = [...list.value.querySelectorAll('li')].map(row => row.getBoundingClientRect().bottom + scrollY)
  list.value.setPointerCapture(event.pointerId)
  press = { id: event.pointerId, x: event.clientX, y: event.clientY, bounds, timer: window.setTimeout(() => {
    grabbed.value = name
    target.value = index
  }, 320) }
}

function track(event: PointerEvent) {
  if (!press || press.id !== event.pointerId || !list.value) return
  if (!grabbed.value) {
    if (Math.hypot(event.clientX - press.x, event.clientY - press.y) > 8) reset()
    return
  }
  const index = press.bounds.findIndex(bottom => event.clientY + scrollY < bottom)
  target.value = index < 0 ? press.bounds.length - 1 : index
}

function move(name: string, index: number) {
  const item = items.value.find(item => item.name === name)
  if (!item || index < 0 || index >= items.value.length) return
  order.move(props.viewer, name, index)
  message.value = `${item.label}已移至第 ${index + 1} 位`
}

function drop(event: PointerEvent) {
  if (!press || event.pointerId !== press.id) return
  if (grabbed.value) { track(event); move(grabbed.value, target.value) }
  reset()
}
function lostCapture(event: PointerEvent) {
  if (event.target === list.value && event.pointerId === press?.id) reset()
}
onBeforeUnmount(reset)
</script>

<template>
  <section class="surface-card stack">
    <h2>导航顺序</h2>
    <p class="muted">长按手柄后拖动，或使用上下按钮调整顺序。顺序保存在此设备。</p>
    <div ref="list" @pointermove="track" @pointerup="drop" @pointercancel="reset" @lostpointercapture="lostCapture" @keydown.esc="reset">
      <TransitionGroup name="nav-order" tag="ol" class="order-list" aria-label="导航顺序">
        <li v-for="(item, index) in preview" :key="item.name" :data-grabbed="grabbed === item.name || undefined"
          :data-target="grabbed && grabbed !== item.name && target === index ? (index < grabbedIndex ? 'before' : 'after') : undefined">
          <button type="button" class="order-grip" :aria-label="'调整' + item.label + '的位置'"
            @pointerdown="start($event, item.name, index)" @contextmenu.prevent
            @keydown.up.prevent="move(item.name, index - 1)" @keydown.down.prevent="move(item.name, index + 1)">
            <GripVertical :size="18" aria-hidden="true" />
          </button>
          <span>{{ item.label }}</span>
          <button type="button" :disabled="index === 0" :aria-label="'上移' + item.label" @click="move(item.name, index - 1)"><ArrowUp :size="16" aria-hidden="true" /></button>
          <button type="button" :disabled="index === items.length - 1" :aria-label="'下移' + item.label" @click="move(item.name, index + 1)"><ArrowDown :size="16" aria-hidden="true" /></button>
        </li>
      </TransitionGroup>
    </div>
    <span class="sr-only" aria-live="polite">{{ message }}</span>
  </section>
</template>

<style scoped>
.order-list { display: grid; gap: 4px; padding: 0; list-style: none; }
.order-list li { position: relative; display: flex; align-items: center; gap: .24rem; min-height: 44px; padding: 0 .25rem; border-radius: 12px; background: var(--app-surface-low); }
.order-list li > span { flex: 1; min-width: 0; }
.order-list button { display: grid; place-items: center; width: 38px; height: 40px; border-radius: 10px; color: var(--app-primary); }
.order-list button:disabled { opacity: .32; }
.order-grip { cursor: grab; touch-action: none; user-select: none; }
.order-list [data-grabbed] { background: var(--app-primary-container); cursor: grabbing; }
.order-list [data-target]::after { content: ''; position: absolute; inset-inline: 8px; height: 3px; border-radius: 3px; background: var(--app-primary); }
[data-target="before"]::after { top: -3px; }
[data-target="after"]::after { bottom: -3px; }
.banira[data-motion="full"] .nav-order-move { transition: transform var(--spatial-default-component) var(--spatial-default); }
</style>
