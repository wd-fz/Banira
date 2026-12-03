<script setup lang="ts">
import { onBeforeUpdate, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useAppearance } from '../../stores/appearance'
import { retireLayer } from './activity'

const props = defineProps<{ tag: 'div' | 'tbody'; name: string; keys: string[] }>()
const appearance = useAppearance()
const path = useRoute().path + '/' + props.name
const first = !visited.has(path)
const list = ref<{ $el: HTMLElement }>()
const boxes = new WeakMap<Element, { top: number; left: number; width: number; cells: number[] }>()
let previous = props.keys
onMounted(() => visited.add(path))
onBeforeUpdate(() => {
  const el = list.value?.$el
  const changed = previous.length !== props.keys.length || previous.some((key, i) => key !== props.keys[i])
  previous = props.keys
  if (!changed || !el || !appearance.motionEnabled) return
  const origin = el.getBoundingClientRect()
  for (const row of el.children) {
    const rect = row.getBoundingClientRect()
    boxes.set(row, { top: rect.top - origin.top, left: rect.left - origin.left, width: rect.width,
      cells: row instanceof HTMLTableRowElement ? Array.from(row.cells, cell => cell.getBoundingClientRect().width) : [] })
  }
})
function leave(element: Element) {
  const row = element as HTMLElement
  retireLayer(row)
  const box = boxes.get(row)
  if (!box) return
  Object.assign(row.style, { position: 'absolute', top: box.top + 'px', left: box.left + 'px', width: box.width + 'px' })
  if (row instanceof HTMLTableRowElement) Array.from(row.cells).forEach((cell, i) => { cell.style.width = box.cells[i] + 'px' })
}
</script>
<script lang="ts">
const visited = new Set<string>()
</script>
<template>
  <TransitionGroup ref="list" name="motion-list" :tag="tag" :appear="first && appearance.motionEnabled" :css="appearance.motionEnabled"
    appear-active-class="motion-list-first" appear-from-class="motion-list-initial" @before-leave="leave">
    <slot />
  </TransitionGroup>
</template>
