<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useUiController } from '../../../app/controller'
import { assignmentInsights, level, levelNames, percent } from '../../../app/analytics'
import type { AssignmentDetail } from '../../../app/analytics'
import { formatDeadline, formatDate } from '../../../app/format'
import type { Palette } from './charts'
import { compareOption, distributionOption, rankingOption, statusNames, statusOption } from './charts'
import EChart from './EChart.vue'
import type { Target } from './target'

const props = defineProps<{ detail: AssignmentDetail }>()
const emit = defineEmits<{ open: [Target] }>()
const stat = computed(() => props.detail.stat)
const route = useRoute()
const { demo } = useUiController()
function discussion(number?: number) {
  const { from, to, class: group } = route.query
  return { name: 'teacher-discussion', params: { id: stat.value.id }, query: { from, to, class: group, question: number } }
}
const status = computed(() => (palette: Palette) => statusOption(props.detail.students, palette))
const distribution = computed(() => (palette: Palette) => distributionOption(props.detail.distribution, palette))
const questions = computed(() => (palette: Palette) => compareOption(props.detail.questions.map(item => ({ label: `第${item.number}题 ${item.typeLabel}`, rate: item.rate, fullRate: item.fullRate })), stat.value.averageRate, palette))
const knowledge = computed(() => (palette: Palette) => rankingOption(props.detail.knowledge.filter(item => item.rate != null), palette))
const insights = computed(() => assignmentInsights(props.detail))
const statusLevel = { GRADED: 'high', PENDING_JUDGE: 'mid', PENDING_REVIEW: 'mid', MISSING: 'low', OPEN: 'none' } as const
const meter = (value: number | null) => ({ width: `${value ?? 0}%` })
</script>

<template>
  <div class="an">
    <section class="an-hero" :data-level="level(stat.averageRate)" aria-labelledby="ad-title">
      <div>
        <span class="an-badge">作业 · {{ stat.questions }} 道题</span>
        <h2 id="ad-title" style="margin-top:.45rem">{{ stat.title }}</h2>
        <p>发布 {{ formatDate(stat.publishedAt) }} · {{ formatDeadline(stat.deadlineAt) }}</p>
        <RouterLink :to="discussion()" :target="demo ? undefined : '_blank'" rel="noopener" class="an-link">
          打开匿名讲评与作答分布
        </RouterLink>
      </div>
      <div class="an-hero-score"><strong>{{ percent(stat.averageRate) }}</strong><span>平均得分率 · 提交 {{ stat.submitted }}/{{ stat.expected }}</span></div>
    </section>

    <div class="an-kpis">
      <div class="an-kpi" :data-level="level(stat.submissionRate)"><span class="an-kpi-label">提交率</span><span class="an-kpi-value">{{ percent(stat.submissionRate) }}</span><span class="an-meter"><span :style="meter(stat.submissionRate)" /></span></div>
      <div class="an-kpi" :data-level="level(stat.medianRate)"><span class="an-kpi-label">中位数</span><span class="an-kpi-value">{{ percent(stat.medianRate) }}</span><span class="an-kpi-detail">最高 {{ percent(stat.best) }} · 最低 {{ percent(stat.worst) }}</span></div>
      <div class="an-kpi" :data-level="level(stat.passRate)"><span class="an-kpi-label">及格率</span><span class="an-kpi-value">{{ percent(stat.passRate) }}</span><span class="an-meter"><span :style="meter(stat.passRate)" /></span></div>
      <div class="an-kpi" :data-level="stat.pending ? 'mid' : 'high'"><span class="an-kpi-label">待批改</span><span class="an-kpi-value">{{ stat.pending }}<small>份</small></span></div>
    </div>

    <section class="surface-card an-card" aria-labelledby="ad-insights">
      <header><div><h2 id="ad-insights">分析结论</h2></div></header>
      <ul class="an-insights"><li v-for="line in insights" :key="line">{{ line }}</li></ul>
    </section>

    <div class="an-grid">
      <section class="surface-card an-card an-span-4" aria-labelledby="ad-status">
        <header><div><h2 id="ad-status">完成状态</h2></div></header>
        <EChart :option="status" label="提交与批改状态占比" height="260px" />
      </section>
      <section class="surface-card an-card an-span-8" aria-labelledby="ad-bands">
        <header><div><h2 id="ad-bands">分数段分布</h2></div></header>
        <EChart v-if="stat.graded" :option="distribution" label="本次作业分数段分布" height="260px" />
        <p v-else class="an-empty">还没有批改完成的提交。</p>
      </section>

      <section class="surface-card an-card" :class="detail.knowledge.length || detail.byClass.length > 1 ? 'an-span-7' : 'an-span-12'" aria-labelledby="ad-questions">
        <header><div><h2 id="ad-questions">逐题得分率</h2><p>虚线为本次作业的平均得分率。</p></div></header>
        <EChart v-if="detail.questions.some(item => item.rate != null)" :option="questions" label="本次作业逐题得分率" height="300px" />
        <div class="an-list">
          <article v-for="item in detail.questions" :key="item.question" class="an-question" :data-level="level(item.rate)">
            <div class="an-question-head"><strong>第 {{ item.number }} 题</strong><span>{{ item.typeLabel }}</span><span>{{ item.answers }} 人作答</span><span>满分率 {{ percent(item.fullRate) }}</span><span class="an-badge">{{ percent(item.rate) }}</span></div>
            <p>{{ item.content || '（无题干文字）' }}</p>
            <RouterLink :to="discussion(item.number)" :target="demo ? undefined : '_blank'" rel="noopener" class="an-link">
              查看第 {{ item.number }} 题作答分布
            </RouterLink>
            <div v-if="item.knowledge.length" class="an-chips">
              <button v-for="name in item.knowledge" :key="name" type="button" class="an-chip" @click="emit('open', { knowledge: name })">{{ name }}</button>
            </div>
          </article>
        </div>
      </section>
      <section v-if="detail.knowledge.length || detail.byClass.length > 1" class="surface-card an-card an-span-5" aria-labelledby="ad-knowledge">
        <header><div><h2 id="ad-knowledge">{{ detail.knowledge.length ? '本次涉及的知识点' : '各班情况' }}</h2></div></header>
        <EChart v-if="detail.knowledge.some(item => item.rate != null)" :option="knowledge" label="本次作业各知识点得分率" :height="`${Math.max(200, detail.knowledge.length * 40 + 50)}px`"
          @select="name => emit('open', { knowledge: name })" />
        <p v-else-if="detail.knowledge.length" class="an-empty">标注了知识点的题目还没有批改结果。</p>
        <template v-if="detail.byClass.length > 1">
          <h3 v-if="detail.knowledge.length" style="font-size:.95rem">各班情况</h3>
          <ul class="an-list">
            <li v-for="item in detail.byClass" :key="item.id" class="an-row" style="cursor:default" :data-level="level(item.averageRate)">
              <span class="an-row-title"><strong>{{ item.name }}</strong><span>提交 {{ item.submitted }}/{{ item.expected }}</span></span>
              <span class="an-rate">{{ percent(item.averageRate) }}</span>
              <span class="an-meter"><span :style="meter(item.averageRate)" /></span>
            </li>
          </ul>
        </template>
      </section>
    </div>

    <section class="surface-card an-card" aria-labelledby="ad-students">
      <header><div><h2 id="ad-students">学生完成情况</h2><p>按得分从高到低。</p></div></header>
      <div class="an-table-wrap">
        <table class="an-table">
          <thead><tr><th scope="col" class="num">#</th><th scope="col">学生</th><th scope="col">班级</th><th scope="col">状态</th><th scope="col">提交时间</th><th scope="col">得分率</th></tr></thead>
          <tbody>
            <tr v-for="(item, index) in detail.students" :key="item.id" class="clickable" :data-level="level(item.rate)" @click="emit('open', { student: item.id })">
              <td class="num muted">{{ item.rate == null ? '' : index + 1 }}</td>
              <td><button type="button" class="an-link" @click.stop="emit('open', { student: item.id })">{{ item.name }}</button></td>
              <td>{{ item.classNames }}</td>
              <td><span class="an-badge" :data-level="statusLevel[item.status]">{{ statusNames[item.status] }}</span></td>
              <td class="muted">{{ item.submittedAt ? formatDate(item.submittedAt) : '—' }}</td>
              <td><span class="an-cell-bar"><span class="an-rate">{{ percent(item.rate) }}</span><span class="an-meter"><span :style="meter(item.rate)" /></span></span></td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="an-note">{{ levelNames.high }} ≥85%，{{ levelNames.good }} 75–84%，{{ levelNames.mid }} 60–74%，{{ levelNames.low }} &lt;60%。</p>
    </section>
  </div>
</template>
