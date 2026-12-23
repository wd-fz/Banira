<script setup lang="ts">
import { ArrowLeft, ChevronDown, Download, FileText, RotateCcw } from '@lucide/vue'
import { computed, defineAsyncComponent, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { assignmentDetail, dashboard, defaultRules, knowledgeDetail, studentDetail } from '../../app/analytics'
import { useUiController } from '../../app/controller'
import { formatDate } from '../../app/format'
import type { Analytics } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AppSegmented from '../../ui/components/AppSegmented.vue'
import AppSelect from '../../ui/components/AppSelect.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import './analytics/analytics.css'
import { buildCsv, buildReport, csvNames, download } from './analytics/report'
import type { CsvKind } from './analytics/report'
import type { Target } from './analytics/target'

const props = defineProps<{ model: Analytics }>()
const { demo } = useUiController()
// The panels pull in ECharts; loading them on demand keeps it out of every other page.
const OverviewPanel = defineAsyncComponent(() => import('./analytics/OverviewPanel.vue'))
const KnowledgePanel = defineAsyncComponent(() => import('./analytics/KnowledgePanel.vue'))
const AssignmentsPanel = defineAsyncComponent(() => import('./analytics/AssignmentsPanel.vue'))
const StudentsPanel = defineAsyncComponent(() => import('./analytics/StudentsPanel.vue'))
const KnowledgeDetailView = defineAsyncComponent(() => import('./analytics/KnowledgeDetail.vue'))
const AssignmentDetailView = defineAsyncComponent(() => import('./analytics/AssignmentDetail.vue'))
const StudentDetailView = defineAsyncComponent(() => import('./analytics/StudentDetail.vue'))

const { field, update } = useQuery()
const tab = field('tab', 'overview')
const group = field('class')
const from = field('from')
const to = field('to')
const knowledge = field('knowledge')
const assignment = field('assignment')
const student = field('student')
const tabs = [
  { value: 'overview', label: '总览' }, { value: 'knowledge', label: '知识点' },
  { value: 'assignments', label: '作业' }, { value: 'students', label: '学生' },
] as const

const facts = computed(() => props.model.facts)
const classOptions = computed(() => (facts.value?.classes ?? []).map(item => ({ id: item.id, text: item.archived ? `${item.name}（已归档）` : item.name })))
const thresholds = [
  { key: 'samples', label: '知识点最少作答次数', options: [3, 4, 5, 8] },
  { key: 'lowRate', label: '低分提醒线（%）', options: [40, 50, 60, 70] },
  { key: 'decline', label: '相对班均下降（百分点）', options: [5, 10, 15, 20] },
  { key: 'openDays', label: '无截止作业提醒天数', options: [3, 7, 14, 30] },
] as const
const settings = thresholds.map(item => ({ ...item, value: field(item.key) }))
const rules = computed(() => {
  const result = { ...defaultRules }
  for (const item of settings) {
    const value = Number(item.value.value)
    if (item.options.some(option => option === value)) result[item.key] = value
  }
  return result
})
const board = computed(() => facts.value && dashboard(facts.value, {
  classId: group.value || undefined, from: from.value || undefined, to: to.value || undefined,
}, rules.value))
const knowledgeView = computed(() => board.value && knowledge.value ? knowledgeDetail(board.value, knowledge.value) : null)
const assignmentView = computed(() => board.value && assignment.value ? assignmentDetail(board.value, assignment.value) : null)
const studentView = computed(() => board.value && student.value ? studentDetail(board.value, student.value) : null)
const detailOpen = computed(() => Boolean(knowledge.value || assignment.value || student.value))
const filtered = computed(() => Boolean(group.value || from.value || to.value))
const scopeText = computed(() => {
  const parts = [classOptions.value.find(item => item.id === group.value)?.text ?? '全部班级']
  parts.push(from.value || to.value ? `${from.value || '最早'} 至 ${to.value || '今天'} 发布的作业` : '全部作业')
  return parts.join(' · ')
})

const closed = { knowledge: undefined, assignment: undefined, student: undefined, mode: undefined }
function open(target: Target) {
  update({ ...closed, ...target })
}
function back() {
  update(closed)
}

/** The server's grade sheet for the assignment on screen, limited to the chosen class. */
const gradesUrl = computed(() => {
  if (!assignmentView.value || !props.model.exportPath) return props.model.exportUrl
  const base = props.model.exportPath.replace('{id}', encodeURIComponent(assignmentView.value.stat.id))
  return group.value ? `${base}?class=${encodeURIComponent(group.value)}` : base
})
const exportMenu = ref<HTMLDetailsElement>()
function exportReport() {
  if (!board.value) return
  const day = new Date().toISOString().slice(0, 10)
  download(`banira-analytics-report-${day}.html`, buildReport(board.value, { title: '学情分析报告', scope: scopeText.value }), 'text/html;charset=utf-8')
}
function exportCsv(kind: CsvKind) {
  if (!board.value) return
  if (exportMenu.value) exportMenu.value.open = false
  download(`banira-${kind}-${new Date().toISOString().slice(0, 10)}.csv`, buildCsv(board.value, kind), 'text/csv;charset=utf-8')
}
</script>

<template>
  <div class="page-stack an-page">
    <PageHeading title="学情分析" description="提交、成绩与知识点掌握情况的全面分析。可按班级和日期筛选，点击任意知识点、作业或学生查看详情。">
      <template #actions>
        <div class="an-actions">
          <button type="button" class="an-primary" :disabled="!board" @click="exportReport()"><FileText :size="18" aria-hidden="true" /> 导出分析报告</button>
          <details ref="exportMenu" class="an-menu">
            <summary class="outline-link"><Download :size="18" aria-hidden="true" /> 导出数据 <ChevronDown :size="16" aria-hidden="true" /></summary>
            <div class="an-menu-panel" role="group" aria-label="导出数据">
              <button v-for="kind in (['students', 'knowledge', 'questions'] as const)" :key="kind" type="button" :disabled="!board" @click="exportCsv(kind)">{{ csvNames[kind] }} CSV</button>
              <a v-if="gradesUrl" :href="gradesUrl" download>导出成绩 CSV</a>
              <RouterLink v-if="!demo" :to="{ name: 'teacher-exports', query: { kind: 'analytics', class: group || undefined, from: from || undefined, to: to || undefined } }">生成 Excel 工作簿</RouterLink>
            </div>
          </details>
        </div>
      </template>
    </PageHeading>

    <div v-if="!board" class="surface-card"><AppEmpty title="暂无分析数据" description="建好班级、发布作业后，这里会显示学情分析。" /></div>
    <template v-else>
      <section class="surface-card an-filters" aria-label="筛选">
        <AppSelect :model-value="group" label="班级" placeholder="全部班级" :options="classOptions" @update:model-value="update({ class: $event || undefined })" />
        <AppTextField :model-value="from" label="发布日期从" type="date" :max="to || undefined" @change="update({ from: ($event.target as HTMLInputElement).value || undefined })" />
        <AppTextField :model-value="to" label="到" type="date" :min="from || undefined" @change="update({ to: ($event.target as HTMLInputElement).value || undefined })" />
        <div class="an-filter-meta">
          <span class="muted">{{ scopeText }}<br>数据更新于 {{ formatDate(board.prepared.facts.generatedAt) }}</span>
          <button v-if="filtered" type="button" class="back-link" @click="update({ class: undefined, from: undefined, to: undefined })"><RotateCcw :size="15" aria-hidden="true" /> 清除筛选</button>
        </div>
      </section>

      <details class="surface-card stack">
        <summary>关注提醒设置</summary>
        <p>至少 2 份已批改作业才提醒平均低分。每份成绩先减去同次班级平均，再比较前后两段的平均差值。班级以发布时名单为准，同一次作业至少有 2 人出分。完全空白的作答不计入知识点样本。</p>
        <div class="form-grid">
          <AppSelect v-for="item in thresholds" :key="item.key" :label="item.label" :model-value="String(rules[item.key])"
            :options="item.options.map(value => ({ id: String(value), text: String(value) }))"
            @update:model-value="update({ [item.key]: $event })" />
        </div>
        <p>设置随当前页面地址保留，只影响本次分析与报告。无截止时间的作业仍可提交，单独列为长期未交。</p>
        <button type="button" class="back-link" @click="update({ samples: undefined, lowRate: undefined, decline: undefined, openDays: undefined })">恢复默认提醒</button>
      </details>

      <template v-if="detailOpen">
        <div><button type="button" class="back-link" @click="back()"><ArrowLeft :size="16" aria-hidden="true" /> 返回总览</button></div>
        <KnowledgeDetailView v-if="knowledgeView" :board="board" :detail="knowledgeView" @open="open" />
        <AssignmentDetailView v-else-if="assignmentView" :detail="assignmentView" @open="open" />
        <StudentDetailView v-else-if="studentView" :detail="studentView" @open="open" />
        <div v-else class="surface-card"><AppEmpty title="当前筛选范围内没有这项数据" description="试试清除筛选，或返回总览重新选择。" /></div>
      </template>
      <template v-else>
        <AppSegmented :model-value="tab" :options="tabs" label="分析视角"
          @update:model-value="update({ tab: $event === 'overview' ? undefined : $event })" />
        <KnowledgePanel v-if="tab === 'knowledge'" :board="board" @open="open" />
        <AssignmentsPanel v-else-if="tab === 'assignments'" class="an" :board="board" @open="open" />
        <StudentsPanel v-else-if="tab === 'students'" :board="board" @open="open" />
        <OverviewPanel v-else :board="board" @open="open" @tab="update({ tab: $event })" />
      </template>
    </template>
  </div>
</template>

<style scoped>
.an-actions { display: flex; flex-wrap: wrap; gap: .55rem; align-items: center; }
.an-primary {
  display: inline-flex; align-items: center; gap: .45rem; min-height: 40px; padding: .4rem 1rem; border: 0; border-radius: 999px;
  background: var(--app-primary); color: var(--app-on-primary); font: inherit; font-size: .92rem; font-weight: 720; cursor: pointer;
  box-shadow: 0 6px 18px color-mix(in srgb, var(--app-primary) 28%, transparent);
}
.an-primary:hover { filter: brightness(1.06); }
.an-primary:focus-visible { outline: 2px solid var(--app-primary); outline-offset: 3px; }
.an-primary:disabled { opacity: .5; cursor: default; }
.an-menu { position: relative; }
.an-menu summary { list-style: none; cursor: pointer; }
.an-menu summary::-webkit-details-marker { display: none; }
.an-menu-panel {
  position: absolute; right: 0; top: calc(100% + .4rem); z-index: 20; display: grid; min-width: 190px; padding: .35rem; border-radius: 16px;
  background: var(--app-surface); box-shadow: 0 14px 40px rgb(0 0 0 / .16), inset 0 0 0 1px var(--app-border);
}
.an-menu-panel button, .an-menu-panel a {
  display: block; padding: .55rem .75rem; border: 0; border-radius: 10px; background: none; color: var(--app-on-surface);
  font: inherit; font-size: .9rem; text-align: left; cursor: pointer; text-decoration: none;
}
.an-menu-panel button:hover, .an-menu-panel a:hover { background: var(--app-primary-container); }
.outline-link { display: inline-flex; align-items: center; gap: .45rem; min-height: 40px; border: 1px solid var(--app-outline); border-radius: 999px; padding: .4rem .9rem; color: var(--app-primary); font-size: .92rem; font-weight: 720; }
.outline-link:hover { background: var(--app-primary-container); }
.an-filters { display: grid; grid-template-columns: minmax(180px, 1.2fr) repeat(2, minmax(150px, 1fr)) minmax(180px, 1.3fr); gap: .9rem; align-items: end; }
.an-filter-meta { display: flex; align-items: center; justify-content: space-between; gap: .6rem; font-size: .8rem; line-height: 1.45; min-height: 44px; }
@media (max-width: 1100px) { .an-filters { grid-template-columns: repeat(2, minmax(0, 1fr)); } .an-filters > :first-child, .an-filter-meta { grid-column: 1 / -1; } }
@media (max-width: 540px) { .an-filters { grid-template-columns: minmax(0, 1fr); } }
.an-tabs { justify-self: start; }
.back-link { display: inline-flex; align-items: center; gap: .35rem; min-height: 36px; border: 0; padding: .3rem .7rem .3rem .5rem; border-radius: 999px; background: transparent; color: var(--app-primary); font: inherit; font-size: .92rem; font-weight: 700; cursor: pointer; white-space: nowrap; }
.back-link:hover { background: var(--app-primary-container); }
</style>
