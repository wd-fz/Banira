// ECharts options for the analytics dashboard. Each builder takes the theme palette last,
// so a view passes `palette => builder(data, palette)` to <EChart>.
import type { EChartsCoreOption } from 'echarts/core'
import { level, percent } from '../../../app/analytics'
import type { AssignmentDetail, AssignmentStat, Level } from '../../../app/analytics'

export interface Palette { primary: string; mint: string; gold: string; blue: string; error: string; text: string; muted: string; border: string; surface: string }

export function levelColor(value: Level, palette: Palette) {
  return { none: palette.border, limited: palette.muted, low: palette.error, mid: palette.gold, good: palette.blue, high: palette.mint }[value]
}

const pct = (value: unknown) => typeof value === 'number' ? percent(value) : '暂无数据'
const tooltip = (palette: Palette, extra: object = {}) => ({
  trigger: 'axis', renderMode: 'richText', confine: true, valueFormatter: pct,
  backgroundColor: palette.surface, borderColor: palette.border, textStyle: { color: palette.text }, ...extra,
})
const axisLabel = (palette: Palette, extra: object = {}) => ({ color: palette.muted, ...extra })
const percentAxis = (palette: Palette, extra: object = {}) => ({
  type: 'value', min: 0, max: 100, axisLabel: axisLabel(palette, { formatter: '{value}%' }), splitLine: { lineStyle: { color: palette.border, type: 'dashed' } }, ...extra,
})
const guides = (palette: Palette) => ({
  silent: true, symbol: 'none', label: { color: palette.muted, formatter: '{c}%', position: 'insideEndTop' },
  data: [{ yAxis: 60, lineStyle: { color: palette.error, type: 'dashed', opacity: .55 } }, { yAxis: 85, lineStyle: { color: palette.mint, type: 'dashed', opacity: .55 } }],
})
const shorten = (text: string, length = 10) => text.length > length ? `${text.slice(0, length)}…` : text

/** Score and hand-in rates over time, one point per assignment. */
export function trendOption(items: AssignmentStat[], palette: Palette): EChartsCoreOption {
  return {
    grid: { top: 40, left: 46, right: 18, bottom: 56 },
    legend: { top: 0, textStyle: { color: palette.muted }, itemGap: 18 },
    tooltip: tooltip(palette),
    xAxis: { type: 'category', data: items.map(item => item.title), axisLabel: axisLabel(palette, { formatter: (value: string) => shorten(value, 8), interval: 0, rotate: items.length > 6 ? 30 : 0 }), axisTick: { show: false } },
    yAxis: percentAxis(palette),
    series: [
      { name: '提交率', type: 'bar', data: items.map(item => item.submissionRate), barMaxWidth: 30, itemStyle: { color: palette.blue, opacity: .28, borderRadius: [6, 6, 0, 0] } },
      { name: '平均得分率', type: 'line', smooth: true, symbolSize: 8, data: items.map(item => item.averageRate), lineStyle: { width: 3, color: palette.primary }, itemStyle: { color: palette.primary },
        areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: palette.primary }, { offset: 1, color: palette.surface }] }, opacity: .22 }, markLine: guides(palette), connectNulls: true },
      { name: '及格率', type: 'line', smooth: true, symbol: 'diamond', symbolSize: 7, data: items.map(item => item.passRate), lineStyle: { width: 2, color: palette.mint, type: 'dashed' }, itemStyle: { color: palette.mint }, connectNulls: true },
    ],
  }
}

/** How many submissions fall in each score band. */
export function distributionOption(items: { label: string; count: number }[], palette: Palette): EChartsCoreOption {
  const colors = [palette.error, palette.gold, palette.blue, palette.primary, palette.mint]
  return {
    grid: { top: 16, left: 36, right: 12, bottom: 30 },
    tooltip: tooltip(palette, { valueFormatter: (value: unknown) => `${value} 份` }),
    xAxis: { type: 'category', data: items.map(item => item.label), axisLabel: axisLabel(palette), axisTick: { show: false } },
    yAxis: { type: 'value', minInterval: 1, axisLabel: axisLabel(palette), splitLine: { lineStyle: { color: palette.border, type: 'dashed' } } },
    series: [{
      name: '份数', type: 'bar', barMaxWidth: 46, label: { show: true, position: 'top', color: palette.muted },
      data: items.map((item, index) => ({ value: item.count, itemStyle: { color: colors[index], borderRadius: [8, 8, 0, 0] } })),
    }],
  }
}

/** Horizontal bars, weakest at the top, coloured by mastery band. */
export function rankingOption(items: { name: string; rate: number | null; fullRate?: number | null }[], palette: Palette): EChartsCoreOption {
  const rows = [...items].reverse()
  return {
    grid: { top: 30, left: 8, right: 44, bottom: 8, containLabel: true },
    legend: { top: 0, textStyle: { color: palette.muted }, data: ['得分率', '满分率'] },
    tooltip: tooltip(palette),
    xAxis: { ...percentAxis(palette), position: 'top', axisLabel: { show: false } },
    yAxis: { type: 'category', data: rows.map(item => item.name), axisLabel: axisLabel(palette, { formatter: (value: string) => shorten(value, 9) }), axisTick: { show: false } },
    series: [
      { name: '得分率', type: 'bar', barMaxWidth: 16, label: { show: true, position: 'right', color: palette.text, formatter: ({ value }: { value: number | null }) => pct(value) },
        data: rows.map(item => ({ value: item.rate, itemStyle: { color: levelColor(level(item.rate), palette), borderRadius: [0, 8, 8, 0] } })),
        markLine: { silent: true, symbol: 'none', label: { show: false }, data: [{ xAxis: 60, lineStyle: { color: palette.error, type: 'dashed', opacity: .5 } }] } },
      ...(items.some(item => item.fullRate !== undefined) ? [{ name: '满分率', type: 'bar', barMaxWidth: 6, barGap: '20%',
        data: rows.map(item => item.fullRate ?? null), itemStyle: { color: palette.muted, opacity: .45, borderRadius: [0, 4, 4, 0] } }] : []),
    ],
  }
}

/** Knowledge points as radar axes, one polygon per series (a class, a student, the cohort). */
export function radarOption(axes: string[], series: { name: string; values: (number | null)[] }[], palette: Palette): EChartsCoreOption {
  const colors = [palette.primary, palette.mint, palette.gold, palette.blue, palette.error]
  return {
    legend: { bottom: 0, textStyle: { color: palette.muted }, type: 'scroll' },
    tooltip: { trigger: 'item', confine: true, backgroundColor: palette.surface, borderColor: palette.border, textStyle: { color: palette.text } },
    radar: {
      radius: '64%', center: ['50%', '48%'], splitNumber: 4,
      indicator: axes.map(name => ({ name: shorten(name, 7), max: 100 })),
      axisName: { color: palette.muted, fontSize: 12 },
      splitLine: { lineStyle: { color: palette.border } }, splitArea: { show: false }, axisLine: { lineStyle: { color: palette.border } },
    },
    series: [{
      type: 'radar', symbolSize: 5,
      data: series.map((item, index) => ({
        name: item.name, value: item.values.map(value => value ?? 0),
        lineStyle: { width: 2, color: colors[index % colors.length] }, itemStyle: { color: colors[index % colors.length] },
        areaStyle: { color: colors[index % colors.length], opacity: index === 0 ? .2 : .08 },
      })),
    }],
  }
}

/** Rows × columns of score rates (classes × knowledge points). */
export function heatmapOption(rows: string[], columns: string[], cells: (number | null)[][], palette: Palette): EChartsCoreOption {
  const data = cells.flatMap((row, y) => row.flatMap((value, x) => value == null ? [] : [[x, y, value]]))
  return {
    grid: { top: 8, left: 8, right: 8, bottom: 56, containLabel: true },
    tooltip: { position: 'top', confine: true, backgroundColor: palette.surface, borderColor: palette.border, textStyle: { color: palette.text },
      formatter: ({ value }: { value: [number, number, number | string] }) => `${rows[value[1]]} · ${columns[value[0]]}：${pct(value[2])}` },
    xAxis: { type: 'category', data: columns, axisLabel: axisLabel(palette, { interval: 0, rotate: columns.length > 5 ? 30 : 0, formatter: (value: string) => shorten(value, 7) }), splitArea: { show: false }, axisTick: { show: false } },
    yAxis: { type: 'category', data: rows, axisLabel: axisLabel(palette, { formatter: (value: string) => shorten(value, 8) }), splitArea: { show: false }, axisTick: { show: false } },
    visualMap: { min: 0, max: 100, calculable: false, orient: 'horizontal', left: 'center', bottom: 0, itemHeight: 140, textStyle: { color: palette.muted },
      inRange: { color: [palette.error, palette.gold, palette.blue, palette.mint] }, text: ['100%', '0%'] },
    series: [{ type: 'heatmap', data, label: { show: true, color: '#fff', fontWeight: 700, formatter: ({ value }: { value: [number, number, number | string] }) => typeof value[2] === 'number' ? Math.round(value[2]) : '' },
      itemStyle: { borderColor: palette.surface, borderWidth: 3, borderRadius: 8 } }],
  }
}

/** Questions side by side: score rate and full-mark rate. Used to compare questions sharing a knowledge point. */
export function compareOption(items: { label: string; rate: number | null; fullRate: number | null }[], reference: number | null, palette: Palette): EChartsCoreOption {
  return {
    grid: { top: 40, left: 46, right: 18, bottom: 64 },
    legend: { top: 0, textStyle: { color: palette.muted } },
    tooltip: tooltip(palette),
    xAxis: { type: 'category', data: items.map(item => item.label), axisLabel: axisLabel(palette, { interval: 0, rotate: items.length > 5 ? 30 : 0, formatter: (value: string) => shorten(value, 10) }), axisTick: { show: false } },
    yAxis: percentAxis(palette),
    series: [
      { name: '得分率', type: 'bar', barMaxWidth: 28, data: items.map(item => ({ value: item.rate, itemStyle: { color: levelColor(level(item.rate), palette), borderRadius: [7, 7, 0, 0] } })),
        markLine: reference == null ? undefined : { silent: true, symbol: 'none', label: { color: palette.muted, formatter: () => `该知识点 ${percent(reference)}`, position: 'insideEndTop' }, data: [{ yAxis: reference, lineStyle: { color: palette.primary, type: 'dashed' } }] } },
      { name: '满分率', type: 'bar', barMaxWidth: 28, data: items.map(item => item.fullRate), itemStyle: { color: palette.muted, opacity: .35, borderRadius: [7, 7, 0, 0] } },
    ],
  }
}

/** A student's (or knowledge point's) line against the cohort over the assignments. */
export function versusOption(labels: string[], own: { name: string; values: (number | null)[] }, cohort: { name: string; values: (number | null)[] }, palette: Palette): EChartsCoreOption {
  return {
    grid: { top: 40, left: 46, right: 18, bottom: 56 },
    legend: { top: 0, textStyle: { color: palette.muted } },
    tooltip: tooltip(palette),
    xAxis: { type: 'category', data: labels, axisLabel: axisLabel(palette, { interval: 0, rotate: labels.length > 6 ? 30 : 0, formatter: (value: string) => shorten(value, 8) }), axisTick: { show: false } },
    yAxis: percentAxis(palette),
    series: [
      { name: own.name, type: 'line', smooth: true, symbolSize: 9, connectNulls: true, data: own.values, lineStyle: { width: 3, color: palette.primary }, itemStyle: { color: palette.primary }, markLine: guides(palette) },
      { name: cohort.name, type: 'line', smooth: true, symbol: 'circle', symbolSize: 6, connectNulls: true, data: cohort.values, lineStyle: { width: 2, color: palette.muted, type: 'dashed' }, itemStyle: { color: palette.muted } },
    ],
  }
}

/** Each student as a point: hand-in rate across, average score up, so the quadrants read as habits vs results. */
export function scatterOption(points: { name: string; x: number | null; y: number | null }[], palette: Palette): EChartsCoreOption {
  const data = points.filter(point => point.x != null && point.y != null).map(point => ({
    name: point.name, value: [point.x, point.y], itemStyle: { color: levelColor(level(point.y), palette), opacity: .85 },
  }))
  return {
    grid: { top: 18, left: 50, right: 24, bottom: 46 },
    tooltip: { trigger: 'item', confine: true, backgroundColor: palette.surface, borderColor: palette.border, textStyle: { color: palette.text },
      formatter: ({ name, value }: { name: string; value: [number, number] }) => `${name}\n提交率 ${percent(value[0])} · 平均 ${percent(value[1])}` },
    xAxis: { ...percentAxis(palette), name: '提交率', nameLocation: 'middle', nameGap: 28, nameTextStyle: { color: palette.muted } },
    yAxis: { ...percentAxis(palette), name: '平均得分率', nameLocation: 'middle', nameGap: 38, nameTextStyle: { color: palette.muted } },
    series: [{
      type: 'scatter', symbolSize: 14, data,
      markLine: { silent: true, symbol: 'none', label: { show: false }, lineStyle: { color: palette.border, type: 'solid' }, data: [{ xAxis: 80 }, { yAxis: 60 }] },
      markArea: { silent: true, data: [[{ xAxis: 0, yAxis: 0, itemStyle: { color: palette.error, opacity: .05 } }, { xAxis: 80, yAxis: 60 }]] },
    }],
  }
}

/** Share of the audience in each hand-in state. */
type Completion = AssignmentDetail['students'][number]['status']
export const statusNames = {
  GRADED: '已批改', PENDING_JUDGE: '判分中', PENDING_REVIEW: '待批改', MISSING: '逾期未交', OPEN: '未提交（未截止）',
} satisfies Record<Completion, string>
const tones = {
  GRADED: 'mint', PENDING_JUDGE: 'blue', PENDING_REVIEW: 'gold', MISSING: 'error', OPEN: 'border',
} satisfies Record<Completion, keyof Palette>

export function statusOption(students: AssignmentDetail['students'], palette: Palette): EChartsCoreOption {
  const counts = new Map<Completion, number>()
  for (const { status } of students) counts.set(status, (counts.get(status) ?? 0) + 1)
  const items = (Object.keys(statusNames) as Completion[]).map(key => ({
    name: statusNames[key], value: counts.get(key) ?? 0, itemStyle: { color: palette[tones[key]] },
  }))
  return {
    tooltip: { trigger: 'item', confine: true, backgroundColor: palette.surface, borderColor: palette.border, textStyle: { color: palette.text }, formatter: '{b}：{c} 人（{d}%）' },
    legend: { bottom: 0, textStyle: { color: palette.muted } },
    series: [{
      type: 'pie', radius: ['52%', '76%'], center: ['50%', '44%'], padAngle: 2, itemStyle: { borderRadius: 8 },
      label: { show: true, position: 'center', formatter: () => `${students.length} 人`, color: palette.text, fontSize: 20, fontWeight: 760 },
      labelLine: { show: false },
      data: items.filter(item => item.value),
    }],
  }
}
