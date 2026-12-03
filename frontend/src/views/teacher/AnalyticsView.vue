<script setup lang="ts">
import { vSegmented } from '../../ui/segmented'
import { ArrowLeft, ChevronRight, Download } from '@lucide/vue'
import { computed, defineAsyncComponent } from 'vue'
import { formatDate } from '../../app/format'
import type { Analytics } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AppSelect from '../../ui/components/AppSelect.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import StatCard from '../../ui/components/StatCard.vue'

const props = defineProps<{ model: Analytics }>()
const AnalyticsChart = defineAsyncComponent(() => import('./AnalyticsChart.vue'))
const { field, update } = useQuery()
const mode = field('mode', 'assignment')
const assignment = field('assignment')
const student = field('student')
const group = field('class')
const from = field('from')
const to = field('to')
const overview = computed(() => props.model.overview)
const studentCount = computed(() => new Set(overview.value?.classes.flatMap(group => group.students.map(student => student.id))).size)

function percent(value: number | null) {
  return value == null ? '暂无' : `${value}%`
}
/** Shades a tile by its average, so weak spots stand out in a long list. */
function level(value: number | null) {
  return value == null ? 'none' : value >= 85 ? 'high' : value >= 60 ? 'mid' : 'low'
}
function openStudent(id: string) {
  update({ mode: 'student', student: id, assignment: undefined, class: undefined, from: undefined, to: undefined })
}
function openAssignment(id: string) {
  update({ mode: undefined, assignment: id, student: undefined, class: undefined, from: undefined, to: undefined })
}
function back() {
  update({ mode: undefined, assignment: undefined, student: undefined, class: undefined, from: undefined, to: undefined })
}
</script>

<template>
  <div class="page-stack">
    <PageHeading title="学情分析" :description="overview ? '每个班的学生和每份作业一览，点开查看详情。平均为已批改作业的得分率。' : '按作业、学生和班级查看提交与得分情况。'">
      <template v-if="model.exportUrl" #actions>
        <a class="outline-link" :href="model.exportUrl" download><Download :size="18" aria-hidden="true" /> 导出成绩 CSV</a>
      </template>
    </PageHeading>
    <template v-if="overview">
      <div v-if="!overview.classes.length && !overview.assignments.length" class="surface-card">
        <AppEmpty title="还没有班级和作业" description="建好班级、发布作业后，这里会列出每个班的学生和每份作业的情况。" />
      </div>
      <section v-for="group in overview.classes" :key="group.id" class="surface-card section-stack" :aria-labelledby="`class-${group.id}`">
        <div class="section-heading">
          <h2 :id="`class-${group.id}`">{{ group.name }}</h2>
          <span class="muted">{{ group.students.length }} 名学生 · 平均 {{ percent(group.average) }}</span>
        </div>
        <p v-if="!group.students.length" class="muted">这个班还没有学生。</p>
        <ul v-else class="student-grid">
          <li v-for="student in group.students" :key="student.id">
            <button type="button" class="student-tile" :data-level="level(student.average)" @click="openStudent(student.id)">
              <span class="tile-name">{{ student.name }}</span>
              <span class="tile-score">{{ percent(student.average) }}</span>
              <span class="tile-meta">提交 {{ student.submitted }} / {{ student.assigned }}<template v-if="student.pending"> · 待批改 {{ student.pending }}</template></span>
              <span class="tile-bar" aria-hidden="true"><span :style="{ width: `${student.assigned ? Math.round(student.submitted * 100 / student.assigned) : 0}%` }" /></span>
            </button>
          </li>
        </ul>
      </section>
      <section v-if="overview.assignments.length" class="surface-card section-stack" aria-labelledby="overview-assignments">
        <div class="section-heading">
          <h2 id="overview-assignments">作业</h2>
          <span class="muted">共 {{ overview.assignments.length }} 份 · {{ studentCount }} 名学生</span>
        </div>
        <ul class="assignment-list">
          <li v-for="item in overview.assignments" :key="item.id">
            <button type="button" class="assignment-row" @click="openAssignment(item.id)">
              <span class="row-title"><strong>{{ item.title }}</strong><span class="muted">截止 {{ formatDate(item.deadlineAt) }}</span></span>
              <span class="row-stat"><small>提交</small>{{ item.submitted }} / {{ item.audience }}</span>
              <span class="row-stat"><small>平均</small>{{ percent(item.average) }}</span>
              <span class="row-stat" :class="{ warn: item.pending }"><small>待批改</small>{{ item.pending }}</span>
              <ChevronRight :size="18" aria-hidden="true" class="row-chevron" />
            </button>
          </li>
        </ul>
      </section>
    </template>
    <template v-else>
      <div><button type="button" class="back-link" @click="back()"><ArrowLeft :size="16" aria-hidden="true" /> 返回总览</button></div>
    <section class="surface-card stack">
      <div v-segmented class="filter-row" aria-label="分析维度">
        <button type="button" :aria-pressed="mode === 'assignment'" @click="update({ mode: undefined, student: undefined })">按作业</button>
        <button type="button" :aria-pressed="mode === 'student'" @click="update({ mode: 'student', assignment: undefined })">按学生</button>
      </div>
      <div class="form-grid">
        <AppSelect v-if="mode === 'assignment'" :model-value="assignment" label="作业" placeholder="选择作业" :options="model.assignments"
          @update:model-value="update({ assignment: $event || undefined })" />
        <AppSelect v-else :model-value="student" label="学生" placeholder="选择学生" :options="model.students"
          @update:model-value="update({ student: $event || undefined })" />
        <AppSelect :model-value="group" label="班级" placeholder="全部班级" :options="model.classes"
          @update:model-value="update({ class: $event || undefined })" />
        <AppTextField :model-value="from" label="起始日期" type="date" :max="to || undefined" @change="update({ from: ($event.target as HTMLInputElement).value || undefined })" />
        <AppTextField :model-value="to" label="结束日期" type="date" :min="from || undefined" @change="update({ to: ($event.target as HTMLInputElement).value || undefined })" />
      </div>
    </section>
    <div v-if="model.metrics.length" class="stat-grid">
      <StatCard v-for="(metric, index) in model.metrics" :key="metric.label" :label="metric.label" :value="metric.value"
        :tone="index === 1 ? 'mint' : index === 2 ? 'gold' : 'violet'" :detail="metric.description" />
    </div>
    <section v-if="model.chart" class="surface-card section-stack">
      <h2>{{ model.chart.title }}</h2>
      <AnalyticsChart v-if="model.chart.points.some(point => point.value !== null)" :unit="model.chart.unit" :points="model.chart.points" />
      <AppEmpty v-else title="暂无可绘制的数据" />
      <dl v-if="model.chart.points.length" class="chart-values">
        <div v-for="point in model.chart.points" :key="point.label">
          <dt>{{ point.label }}</dt><dd>{{ point.value == null ? '暂无数据' : `${point.value}${model.chart.unit}` }}</dd>
        </div>
      </dl>
    </section>
    <section v-if="model.breakdown?.length" class="surface-card section-stack">
      <h2>逐题统计</h2>
      <dl class="chart-values">
        <div v-for="item in model.breakdown" :key="item.label">
          <dt>{{ item.label }}<p>{{ item.description }}</p></dt><dd>{{ item.value ?? '暂无数据' }}</dd>
        </div>
      </dl>
    </section>
    <div v-if="!overview && !model.metrics.length" class="surface-card"><AppEmpty :title="mode === 'student' ? '选择学生查看学情' : '选择作业查看学情'" /></div>
    </template>
  </div>
</template>

<style scoped>
.back-link { display: inline-flex; align-items: center; gap: .35rem; min-height: 36px; border: 0; padding: .3rem .7rem .3rem .5rem; border-radius: 999px; background: transparent; color: var(--app-primary); font: inherit; font-size: .92rem; font-weight: 700; cursor: pointer; }
.back-link:hover { background: var(--app-primary-container); }
.student-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 168px), 1fr)); gap: .6rem; margin: 0; padding: 0; list-style: none; }
.student-tile {
  --tile: var(--app-surface-low);
  display: grid; grid-template-columns: 1fr auto; align-items: baseline; gap: .15rem .5rem; width: 100%; min-height: 76px;
  padding: .65rem .75rem .7rem; border: 0; border-radius: 14px; background: var(--tile); color: var(--app-on-surface);
  font: inherit; text-align: left; cursor: pointer; transition: background-color .15s, box-shadow .15s, transform .15s;
}
.student-tile:hover { box-shadow: inset 0 0 0 1.5px var(--app-primary); }
.student-tile:active { transform: scale(.98); }
.student-tile:focus-visible { outline: 2px solid var(--app-primary); outline-offset: 2px; }
.student-tile[data-level="high"] { --tile: color-mix(in srgb, var(--app-mint) 60%, var(--app-surface-low)); }
.student-tile[data-level="low"] { --tile: color-mix(in srgb, var(--app-error-container) 70%, var(--app-surface-low)); }
.tile-name { font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tile-score { font-weight: 760; color: var(--app-primary); font-variant-numeric: tabular-nums; }
.tile-meta { grid-column: 1 / -1; font-size: .8rem; color: var(--app-muted); }
.tile-bar { grid-column: 1 / -1; height: 4px; margin-top: .3rem; border-radius: 999px; background: color-mix(in srgb, var(--app-on-surface) 10%, transparent); overflow: hidden; }
.tile-bar > span { display: block; height: 100%; border-radius: inherit; background: var(--app-primary); }
.assignment-list { display: grid; gap: .45rem; margin: 0; padding: 0; list-style: none; }
.assignment-row {
  display: grid; grid-template-columns: minmax(0, 1fr) repeat(3, 5.2rem) auto; align-items: center; gap: .75rem; width: 100%;
  padding: .65rem .8rem; border: 0; border-radius: 14px; background: var(--app-surface-low); color: var(--app-on-surface);
  font: inherit; text-align: left; cursor: pointer; transition: box-shadow .15s;
}
.assignment-row:hover { box-shadow: inset 0 0 0 1.5px var(--app-primary); }
.assignment-row:focus-visible { outline: 2px solid var(--app-primary); outline-offset: 2px; }
.row-title { display: grid; min-width: 0; }
.row-title strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.row-title .muted { font-size: .82rem; }
.row-stat { display: grid; font-weight: 720; font-variant-numeric: tabular-nums; }
.row-stat small { font-size: .74rem; font-weight: 600; color: var(--app-muted); }
.row-stat.warn { color: var(--app-error); }
.row-chevron { color: var(--app-muted); }
@media (max-width: 640px) {
  .assignment-row { grid-template-columns: repeat(3, 1fr) auto; }
  .row-title { grid-column: 1 / -1; }
}
.outline-link { display: inline-flex; align-items: center; gap: .45rem; min-height: 40px; border: 1px solid var(--app-outline); border-radius: 999px; padding: .4rem .9rem; color: var(--app-primary); font-size: .92rem; font-weight: 720; }
.outline-link:hover { background: var(--app-primary-container); }
.chart-values { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 190px), 1fr)); gap: .55rem; }
.chart-values > div { display: flex; align-items: baseline; justify-content: space-between; gap: .5rem; border-radius: 12px; padding: .5rem .7rem; background: var(--app-surface-low); font-size: .9rem; }
.chart-values dt { overflow-wrap: anywhere; }
.chart-values dt p { font-size: .85rem; color: var(--app-muted); }
.chart-values dd { color: var(--app-primary); font-weight: 740; white-space: nowrap; }
</style>
