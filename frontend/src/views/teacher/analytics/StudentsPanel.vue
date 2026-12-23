<script setup lang="ts">
import { computed, ref } from 'vue'
import { percent } from '../../../app/analytics'
import type { Dashboard, StudentStat } from '../../../app/analytics'
import AppSegmented from '../../../ui/components/AppSegmented.vue'
import type { Palette } from './charts'
import { scatterOption } from './charts'
import EChart from './EChart.vue'
import type { Target } from './target'
import { useSort } from './useSort'

const props = defineProps<{ board: Dashboard }>()
const emit = defineEmits<{ open: [Target] }>()
const layout = ref<'tiles' | 'table'>('tiles')
const layouts = [{ value: 'tiles', label: '按班级' }, { value: 'table', label: '表格' }] as const
const submissionRate = (item: StudentStat) => item.assigned ? Math.round(item.submitted * 1000 / item.assigned) / 10 : null
const rows = computed(() => props.board.students.map(item => ({ ...item, submissionRate: submissionRate(item), weak: item.weakest.map(name => `${name}（${item.evidence.get(name)} 次）`).join('、') })))
const { sorted, sortBy, sortState } = useSort(rows, 'averageRate')
/** Students grouped by class, as on a seating chart; someone in two classes shows in both. */
const groups = computed(() => {
  const { facts, studentClasses } = props.board.prepared
  return facts.classes.map((item, index) => ({
    id: item.id, name: item.name,
    students: props.board.students.filter(student => studentClasses.get(student.index)?.has(index)),
  })).filter(group => group.students.length)
})
const scatter = computed(() => (palette: Palette) => scatterOption(rows.value.map(item => ({ name: item.name, x: item.submissionRate, y: item.averageRate })), palette))
const allColumns = [
  { key: 'name', label: '学生' }, { key: 'classNames', label: '班级' }, { key: 'submissionRate', label: '提交', num: true },
  { key: 'missing', label: '逾期未交', num: true }, { key: 'overdueOpen', label: '长期未交', num: true }, { key: 'averageRate', label: '平均', num: true }, { key: 'best', label: '最高', num: true },
  { key: 'worst', label: '最低', num: true }, { key: 'trend', label: '相对班均趋势', num: true }, { key: 'weak', label: '薄弱知识点' },
] as const
// The weak-points column only means something once questions carry (optional) knowledge points.
const columns = computed(() => props.board.kpis.knowledgePoints ? allColumns : allColumns.filter(column => column.key !== 'weak'))
const trendText = (value: number | null) => value == null ? '—' : value > 0 ? `↑ ${value}` : value < 0 ? `↓ ${Math.abs(value)}` : '持平'
</script>

<template>
  <div class="an">
    <div class="an-grid">
      <section class="surface-card an-card an-span-7" aria-labelledby="st-scatter">
        <header><div><h2 id="st-scatter">提交习惯与成绩</h2><p>每个点是一名学生：横向为提交率，纵向为平均得分率。左下浅红区域既缺交又低分，最需要跟进。</p></div></header>
        <EChart v-if="rows.some(item => item.averageRate != null)" :option="scatter" label="学生提交率与平均得分率散点图" height="320px"
          @select="name => { const hit = rows.find(item => item.name === name); if (hit) emit('open', { student: hit.id }) }" />
        <p v-else class="an-empty">还没有批改完成的作业。</p>
      </section>
      <section class="surface-card an-card an-span-5" aria-labelledby="st-attention">
        <header><div><h2 id="st-attention">需要关注（{{ board.attention.length }}）</h2><p>按跟进优先级、未交数量和提醒条数排序。</p></div></header>
        <ul v-if="board.attention.length" class="an-list" style="max-height: 320px; overflow: auto">
          <li v-for="item in board.attention" :key="item.id">
            <button type="button" class="an-row" :data-level="item.level" @click="emit('open', { student: item.id })">
              <span class="an-row-title"><strong>{{ item.priority }} · {{ item.name }}（{{ item.username }}）</strong><span>{{ item.reasons.join(' · ') }}</span></span>
              <span class="an-rate">{{ percent(item.averageRate) }}</span>
            </button>
          </li>
        </ul>
        <p v-else class="an-empty">没有需要特别关注的学生。</p>
      </section>
    </div>

    <section class="surface-card an-card" aria-labelledby="st-all">
      <header>
        <div><h2 id="st-all">全部学生</h2><p>颜色表示平均得分率所在区间，条形为提交进度。点击查看个人学情。</p></div>
        <AppSegmented v-model="layout" :options="layouts" label="显示方式" />
      </header>
      <p v-if="!board.students.length" class="an-empty">这个范围内还没有学生。</p>
      <template v-else-if="layout === 'tiles'">
        <div v-for="group in groups" :key="group.id" class="section-stack">
          <h3 class="group-title">{{ group.name }} <span class="muted">{{ group.students.length }} 人</span></h3>
          <ul class="an-tiles">
            <li v-for="item in group.students" :key="item.id">
              <button type="button" class="student-tile" :data-level="item.level" @click="emit('open', { student: item.id })">
                <span class="tile-name">{{ item.name }}</span>
                <span class="tile-score">{{ percent(item.averageRate) }}</span>
                <span class="tile-meta">提交 {{ item.submitted }} / {{ item.assigned }}<template v-if="item.missing"> · 缺交 {{ item.missing }}</template><template v-if="item.overdueOpen"> · 长期未交 {{ item.overdueOpen }}</template><template v-if="item.pending"> · 待批改 {{ item.pending }}</template></span>
                <span class="an-meter"><span :style="{ width: `${submissionRate(item) ?? 0}%` }" /></span>
              </button>
            </li>
          </ul>
        </div>
      </template>
      <div v-else class="an-table-wrap">
        <table class="an-table">
          <thead><tr>
            <th v-for="column in columns" :key="column.key" scope="col" :class="{ num: 'num' in column }" :aria-sort="sortState(column.key)">
              <button type="button" @click="sortBy(column.key)">{{ column.label }}<span aria-hidden="true">{{ sortState(column.key) === 'ascending' ? '↑' : sortState(column.key) === 'descending' ? '↓' : '' }}</span></button>
            </th>
          </tr></thead>
          <tbody>
            <tr v-for="item in sorted" :key="item.id" class="clickable" :data-level="item.level" @click="emit('open', { student: item.id })">
              <td><button type="button" class="an-link" @click.stop="emit('open', { student: item.id })">{{ item.name }}</button><span class="sub">{{ item.username }}</span></td>
              <td>{{ item.classNames }}</td>
              <td class="num">{{ item.submitted }}/{{ item.assigned }}</td>
              <td class="num" :style="item.missing ? 'color: var(--an-low); font-weight: 740' : ''">{{ item.missing }}</td>
              <td class="num">{{ item.overdueOpen }}</td>
              <td class="num"><span class="an-rate">{{ percent(item.averageRate) }}</span></td>
              <td class="num">{{ percent(item.best) }}</td>
              <td class="num">{{ percent(item.worst) }}</td>
              <td class="num" :style="{ color: item.trend == null ? '' : item.trend >= 0 ? 'var(--an-high)' : 'var(--an-low)' }">{{ trendText(item.trend) }}</td>
              <td v-if="board.kpis.knowledgePoints">{{ item.weak || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.group-title { font-size: .98rem; display: flex; align-items: baseline; gap: .5rem; }
.group-title .muted { font-size: .82rem; font-weight: 600; }
</style>
