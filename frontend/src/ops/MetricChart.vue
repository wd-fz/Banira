<script setup lang="ts">
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { init, use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { onBeforeUnmount, onMounted, ref, watchEffect } from 'vue'

use([LineChart, GridComponent, TooltipComponent, CanvasRenderer])

interface Capacity { freeBytes: number; totalBytes: number }
export interface Sample { at: string; cpuPercent: number | null; memory: Capacity | null; disk: Capacity | null }
const props = defineProps<{ samples: Sample[] }>()
const element = ref<HTMLDivElement>()
let chart: ReturnType<typeof init> | undefined
let resize: ResizeObserver | undefined

function percent(capacity: Capacity | null) {
  return capacity?.totalBytes ? Math.round(100 * (1 - capacity.freeBytes / capacity.totalBytes)) : null
}

function render() {
  const samples = props.samples
  chart?.setOption({
    animation: false,
    color: ['#5b4bc4', '#008477', '#976400'],
    tooltip: { trigger: 'axis' },
    grid: { left: 52, right: 23, top: 16, bottom: 34 },
    xAxis: { type: 'category', axisLine: { show: false }, data: samples.map(sample => new Date(sample.at).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })) },
    yAxis: { type: 'value', max: 100, axisLabel: { formatter: '{value}%' }, splitLine: { lineStyle: { color: '#dedbe7' } } },
    series: [
      { name: 'CPU', type: 'line', data: samples.map(sample => sample.cpuPercent === null ? null : Math.round(sample.cpuPercent)), showSymbol: false, lineStyle: { width: 3 } },
      { name: '内存', type: 'line', data: samples.map(sample => percent(sample.memory)), showSymbol: false, lineStyle: { width: 2 } },
      { name: '磁盘', type: 'line', data: samples.map(sample => percent(sample.disk)), showSymbol: false, lineStyle: { width: 2, type: 'dashed' } },
    ],
  })
}

onMounted(() => {
  if (!element.value) return
  chart = init(element.value)
  resize = new ResizeObserver(() => chart?.resize())
  resize.observe(element.value)
  render()
})
watchEffect(render)
onBeforeUnmount(() => { resize?.disconnect(); chart?.dispose() })
</script>

<template>
  <div>
    <div class="ops-chart-legend"><span>CPU</span><span>内存</span><span>磁盘</span></div>
    <div ref="element" role="img" aria-label="宿主机 CPU、内存和磁盘使用率折线图" class="ops-chart" />
  </div>
</template>
