<script setup lang="ts">
import { vSegmented } from '../../ui/segmented'
import { Download } from '@lucide/vue'
import { defineAsyncComponent } from 'vue'
import type { Analytics } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AppSelect from '../../ui/components/AppSelect.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import StatCard from '../../ui/components/StatCard.vue'

defineProps<{ model: Analytics }>()
const AnalyticsChart = defineAsyncComponent(() => import('./AnalyticsChart.vue'))
const { field, update } = useQuery()
const mode = field('mode', 'assignment')
const assignment = field('assignment')
const student = field('student')
const group = field('class')
const from = field('from')
const to = field('to')
</script>

<template>
  <div class="page-stack">
    <PageHeading title="学情分析" description="按作业、学生和班级查看提交与得分情况。">
      <template v-if="model.exportUrl" #actions>
        <a class="outline-link" :href="model.exportUrl" download><Download :size="18" aria-hidden="true" /> 导出成绩 CSV</a>
      </template>
    </PageHeading>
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
    <div v-if="!model.metrics.length" class="surface-card"><AppEmpty :title="mode === 'student' ? '选择学生查看学情' : '选择作业查看学情'" /></div>
  </div>
</template>

<style scoped>
.outline-link { display: inline-flex; align-items: center; gap: .45rem; min-height: 40px; border: 1px solid var(--app-outline); border-radius: 999px; padding: .4rem .9rem; color: var(--app-primary); font-size: .92rem; font-weight: 720; }
.outline-link:hover { background: var(--app-primary-container); }
.chart-values { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 190px), 1fr)); gap: .55rem; }
.chart-values > div { display: flex; align-items: baseline; justify-content: space-between; gap: .5rem; border-radius: 12px; padding: .5rem .7rem; background: var(--app-surface-low); font-size: .9rem; }
.chart-values dt { overflow-wrap: anywhere; }
.chart-values dt p { font-size: .85rem; color: var(--app-muted); }
.chart-values dd { color: var(--app-primary); font-weight: 740; white-space: nowrap; }
</style>
