<script setup lang="ts">
import { computed } from 'vue'
import { evidenceLevel, knowledgeInsights, level, levelNames, percent } from '../../../app/analytics'
import type { Dashboard, KnowledgeDetail } from '../../../app/analytics'
import type { Palette } from './charts'
import { compareOption, rankingOption, versusOption } from './charts'
import EChart from './EChart.vue'
import type { Target } from './target'

const props = defineProps<{ board: Dashboard; detail: KnowledgeDetail }>()
const emit = defineEmits<{ open: [Target] }>()
const stat = computed(() => props.detail.stat)
const label = (item: KnowledgeDetail['questions'][number]) => `${item.assignmentTitle} · 第${item.number}题`
const compare = computed(() => (palette: Palette) => compareOption(props.detail.questions.map(item => ({ label: label(item), rate: item.rate, fullRate: item.fullRate })), stat.value.rate, palette))
const scoredQuestions = computed(() => props.detail.questions.filter(item => item.rate != null))
const spread = computed(() => {
  const rates = scoredQuestions.value.map(item => item.rate!)
  return rates.length >= 2 ? Math.round((Math.max(...rates) - Math.min(...rates)) * 10) / 10 : null
})
const overall = computed(() => new Map(props.board.assignments.map(item => [item.id, item.averageRate])))
const trend = computed(() => (palette: Palette) => versusOption(props.detail.byAssignment.map(item => item.title),
  { name: `「${stat.value.name}」得分率`, values: props.detail.byAssignment.map(item => item.rate) },
  { name: '该次作业整体', values: props.detail.byAssignment.map(item => overall.value.get(item.id) ?? null) }, palette))
const classes = computed(() => (palette: Palette) => rankingOption(props.detail.byClass.map(item => ({ name: item.name, rate: item.rate })), palette))
const bands = computed(() => {
  const counts = { low: 0, mid: 0, good: 0, high: 0 }
  for (const student of props.detail.students) {
    const band = evidenceLevel(student.rate, student.answers, props.detail.minimum)
    if (band !== 'none' && band !== 'limited') counts[band] += 1
  }
  return counts
})
const meter = (value: number | null) => ({ width: `${value ?? 0}%` })
const insights = computed(() => knowledgeInsights(props.detail))
</script>

<template>
  <div class="an">
    <section class="an-hero" :data-level="stat.level" aria-labelledby="kd-title">
      <div>
        <span class="an-badge">知识点 · {{ levelNames[stat.level] }}</span>
        <h2 id="kd-title" style="margin-top:.45rem">{{ stat.name }}</h2>
        <p>{{ stat.questions }} 道题 · {{ stat.assignments }} 份作业 · {{ stat.students }} 名学生 · {{ stat.answers }} 次作答</p>
      </div>
      <div class="an-hero-score"><strong>{{ percent(stat.rate) }}</strong><span>得分率 · 满分率 {{ percent(stat.fullRate) }}</span></div>
    </section>

    <div class="an-kpis five">
      <div v-for="band in (['low', 'mid', 'good', 'high'] as const)" :key="band" class="an-kpi" :data-level="band">
        <span class="an-kpi-label">{{ levelNames[band] }}</span>
        <span class="an-kpi-value">{{ bands[band] }}<small>人</small></span>
        <span class="an-meter"><span :style="meter(detail.students.length ? bands[band] * 100 / detail.students.length : 0)" /></span>
      </div>
      <div class="an-kpi" :data-level="spread != null && spread >= 20 ? 'mid' : 'good'">
        <span class="an-kpi-label">题目间差距</span>
        <span class="an-kpi-value">{{ spread ?? '—' }}<small v-if="spread != null">个百分点</small></span>
        <span class="an-kpi-detail">最高与最低得分率之差</span>
      </div>
    </div>

    <section v-if="insights.length" class="surface-card an-card" aria-labelledby="kd-insights">
      <header><div><h2 id="kd-insights">分析结论</h2></div></header>
      <ul class="an-insights"><li v-for="line in insights" :key="line">{{ line }}</li></ul>
    </section>

    <section class="surface-card an-card" aria-labelledby="kd-compare">
      <header><div><h2 id="kd-compare">同知识点题目对比</h2><p>标注了「{{ stat.name }}」的每道题的得分率与满分率，虚线为该知识点的整体得分率。</p></div></header>
      <EChart v-if="scoredQuestions.length" :option="compare" label="同一知识点下各题得分率对比" height="320px" />
      <div class="an-list">
        <article v-for="item in detail.questions" :key="`${item.assignment}:${item.question}`" class="an-question" :data-level="level(item.rate)">
          <div class="an-question-head">
            <strong>{{ label(item) }}</strong><span>{{ item.typeLabel }}</span><span>{{ item.answers }} 次作答</span><span>满分率 {{ percent(item.fullRate) }}</span>
            <span class="an-badge">{{ percent(item.rate) }}</span>
            <span v-if="item.rate != null && stat.rate != null" :style="{ color: item.rate >= stat.rate ? 'var(--an-high)' : 'var(--an-low)', fontWeight: 700 }">
              {{ item.rate >= stat.rate ? '高于' : '低于' }}该知识点 {{ Math.abs(Math.round((item.rate - stat.rate) * 10) / 10) }} 个百分点
            </span>
          </div>
          <p>{{ item.content || '（无题干文字）' }}</p>
          <span class="an-meter"><span :style="meter(item.rate)" /></span>
          <div v-if="item.knowledge.length > 1" class="an-chips">
            <button v-for="name in item.knowledge.filter(name => name !== stat.name)" :key="name" type="button" class="an-chip" @click="emit('open', { knowledge: name })">{{ name }}</button>
          </div>
        </article>
      </div>
    </section>

    <div class="an-grid">
      <section class="surface-card an-card an-span-7" aria-labelledby="kd-trend">
        <header><div><h2 id="kd-trend">历次作业中的表现</h2><p>该知识点在每份作业中的得分率，与该次作业的整体平均对比。</p></div></header>
        <EChart v-if="detail.byAssignment.some(item => item.rate != null)" :option="trend" label="该知识点在历次作业中的得分率" height="290px"
          @select="(_, index) => emit('open', { assignment: detail.byAssignment[index]!.id })" />
        <p v-else class="an-empty">暂无已批改的作答。</p>
      </section>
      <section class="surface-card an-card an-span-5" aria-labelledby="kd-classes">
        <header><div><h2 id="kd-classes">各班掌握情况</h2></div></header>
        <EChart v-if="detail.byClass.length" :option="classes" label="各班在该知识点上的得分率" :height="`${Math.max(180, detail.byClass.length * 44 + 50)}px`" />
        <p v-else class="an-empty">暂无数据。</p>
        <template v-if="detail.related.length">
          <h3 style="font-size:.95rem">常一起考查的知识点</h3>
          <div class="an-chips">
            <button v-for="item in detail.related" :key="item.name" type="button" class="an-chip" :data-level="level(item.rate)" @click="emit('open', { knowledge: item.name })">
              {{ item.name }} <b>{{ percent(item.rate) }}</b><span class="muted">· 共 {{ item.shared }} 题</span>
            </button>
          </div>
        </template>
      </section>
    </div>

    <section class="surface-card an-card" aria-labelledby="kd-students">
      <header><div><h2 id="kd-students">学生掌握情况</h2><p>按得分率排列。少于 {{ detail.minimum }} 次作答时显示样本较少，不计入各掌握等级。</p></div></header>
      <div v-if="detail.students.length" class="an-table-wrap">
        <table class="an-table">
          <thead><tr><th scope="col">学生</th><th scope="col">班级</th><th scope="col" class="num">作答</th><th scope="col" class="num">满分题</th><th scope="col">得分率</th><th scope="col">水平</th></tr></thead>
          <tbody>
            <tr v-for="item in detail.students" :key="item.id" class="clickable" :data-level="evidenceLevel(item.rate, item.answers, detail.minimum)" @click="emit('open', { student: item.id })">
              <td><button type="button" class="an-link" @click.stop="emit('open', { student: item.id })">{{ item.name }}</button></td>
              <td>{{ item.classNames }}</td>
              <td class="num">{{ item.answers }}</td>
              <td class="num">{{ item.full }}</td>
              <td><span class="an-cell-bar"><span class="an-rate">{{ percent(item.rate) }}</span><span class="an-meter"><span :style="meter(item.rate)" /></span></span></td>
              <td><span class="an-badge">{{ levelNames[evidenceLevel(item.rate, item.answers, detail.minimum)] }}</span></td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="an-empty">还没有学生作答过这个知识点的题目。</p>
    </section>
  </div>
</template>
