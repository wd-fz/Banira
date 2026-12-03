<script setup lang="ts">
// One ECharts canvas whose option is built from the theme's colours, so charts follow
// light/dark mode, accent and motion settings like the rest of the page.
import { BarChart, HeatmapChart, LineChart, PieChart, RadarChart, ScatterChart } from 'echarts/charts'
import { GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, RadarComponent, TooltipComponent, VisualMapComponent } from 'echarts/components'
import { init, use } from 'echarts/core'
import type { ECharts, EChartsCoreOption } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useAppearance } from '../../../stores/appearance'
import type { Palette } from './charts'

const props = withDefaults(defineProps<{ option: (palette: Palette) => EChartsCoreOption; label: string; height?: string }>(), { height: '280px' })
const emit = defineEmits<{ select: [name: string, index: number] }>()
const appearance = useAppearance()
const canvas = ref<HTMLElement>()
let chart: ECharts | undefined
let resize: ResizeObserver | undefined
let theme: MutationObserver | undefined

use([BarChart, LineChart, RadarChart, HeatmapChart, PieChart, ScatterChart, GridComponent, TooltipComponent, LegendComponent,
  RadarComponent, VisualMapComponent, MarkLineComponent, MarkAreaComponent, CanvasRenderer])

/** The accent and neutrals come from the theme; status colours are fixed hues tuned for light and dark surfaces. */
function palette(): Palette {
  const style = getComputedStyle(canvas.value!)
  const read = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback
  const text = read('--app-on-surface', '#1c1b1f')
  // Light text means a dark theme; surfaces can be translucent glass, so they are not a reliable probe.
  const dark = luminance(text) > .55
  return {
    primary: read('--app-primary', '#6750a4'),
    mint: dark ? '#4cc59a' : '#1f9a6e',
    gold: dark ? '#f0b94a' : '#d18b00',
    blue: dark ? '#6ea8ff' : '#2f6fdb',
    error: dark ? '#ff7a70' : '#d1453b',
    text,
    muted: read('--app-muted', '#6b6675'),
    border: read('--app-border', '#e3e0e8'),
    surface: read('--app-surface', dark ? '#1c1b1f' : '#ffffff'),
  }
}

function luminance(color: string) {
  const probe = document.createElement('canvas').getContext('2d')
  if (!probe) return 0
  probe.fillStyle = color
  probe.fillRect(0, 0, 1, 1)
  const [r = 0, g = 0, b = 0] = probe.getImageData(0, 0, 1, 1).data
  return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
}

function update() {
  if (!chart || !canvas.value) return
  const option = props.option(palette())
  chart.setOption({ animation: appearance.motionEnabled, animationDuration: 520, textStyle: { fontFamily: 'inherit' }, ...option }, { notMerge: true })
}

onMounted(() => {
  if (!canvas.value) return
  chart = init(canvas.value)
  chart.on('click', params => {
    if (typeof params.name === 'string') emit('select', params.name, params.dataIndex)
  })
  update()
  resize = new ResizeObserver(() => chart?.resize())
  resize.observe(canvas.value)
  const root = canvas.value.closest('[data-ui-engine]')
  if (root) {
    theme = new MutationObserver(update)
    theme.observe(root, { attributes: true, attributeFilter: ['data-ui-engine', 'data-color-mode', 'data-accent', 'data-motion'] })
  }
})
watch(() => props.option, update)
onBeforeUnmount(() => {
  resize?.disconnect()
  theme?.disconnect()
  chart?.dispose()
})
</script>

<template>
  <div ref="canvas" class="echart" role="img" :aria-label="label" :style="{ height }" />
</template>

<style scoped>
.echart { width: 100%; min-width: 0; }
</style>
