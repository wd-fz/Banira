<script setup lang="ts">
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { init, use } from 'echarts/core'
import type { ECharts } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { onBeforeUnmount, onMounted, ref, watchEffect } from 'vue'
import type { AnalyticsPoint } from '../../app/models'
import { useAppearance } from '../../stores/appearance'

const props = defineProps<{ unit: '%' | '分'; points: AnalyticsPoint[] }>()
const appearance = useAppearance()
const canvas = ref<HTMLElement>()
let chart: ECharts | undefined
let resize: ResizeObserver | undefined
let theme: MutationObserver | undefined

use([BarChart, LineChart, GridComponent, TooltipComponent, CanvasRenderer])

function update() {
  if (!chart || !canvas.value) return
  const style = getComputedStyle(canvas.value)
  const color = style.getPropertyValue('--app-primary').trim()
  const text = style.getPropertyValue('--app-muted').trim()
  const border = style.getPropertyValue('--app-border').trim()
  const percent = props.unit === '%'
  chart.setOption({
    animation: appearance.active.animations && !matchMedia('(prefers-reduced-motion: reduce)').matches,
    grid: { top: 16, left: 38, right: 18, bottom: 52 },
    tooltip: { trigger: 'axis', renderMode: 'richText', valueFormatter: (value: unknown) => typeof value === 'number' ? `${value} ${props.unit}` : '暂无数据' },
    xAxis: { type: 'category', data: props.points.map(point => point.label), axisLabel: { color: text, overflow: 'truncate', width: 115 } },
    yAxis: { type: 'value', min: 0, max: percent ? 100 : undefined, axisLabel: { color: text, formatter: percent ? '{value}%' : '{value}' }, splitLine: { lineStyle: { color: border } } },
    series: [{
      type: percent ? 'bar' : 'line',
      data: props.points.map(point => point.value),
      itemStyle: { color, borderRadius: [7, 7, 0, 0] },
      barMaxWidth: 46,
    }],
  }, { notMerge: true })
}

onMounted(() => {
  if (!canvas.value) return
  chart = init(canvas.value)
  update()
  resize = new ResizeObserver(() => chart?.resize())
  resize.observe(canvas.value)
  const root = canvas.value.closest('[data-ui-engine]')
  if (root) {
    theme = new MutationObserver(update)
    theme.observe(root, { attributes: true, attributeFilter: ['data-ui-engine', 'data-color-mode', 'data-accent', 'data-motion'] })
  }
})

watchEffect(() => {
  void props.points
  void props.unit
  update()
})
onBeforeUnmount(() => {
  resize?.disconnect()
  theme?.disconnect()
  chart?.dispose()
})
</script>

<template>
  <div ref="canvas" class="analytics-canvas" aria-hidden="true" />
</template>

<style scoped>
.analytics-canvas { width: 100%; height: 270px; min-width: 0; }
</style>
