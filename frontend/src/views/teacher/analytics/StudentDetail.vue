<script setup lang="ts">
import { computed } from 'vue'
import { evidenceLevel, level, levelNames, percent, studentInsights } from '../../../app/analytics'
import type { StudentDetail } from '../../../app/analytics'
import { formatDate } from '../../../app/format'
import type { Palette } from './charts'
import { radarOption, versusOption } from './charts'
import EChart from './EChart.vue'
import type { Target } from './target'

const props = defineProps<{ detail: StudentDetail }>()
const emit = defineEmits<{ open: [Target] }>()
const stat = computed(() => props.detail.stat)
const history = computed(() => (palette: Palette) => versusOption(props.detail.timeline.map(item => item.title),
  { name: stat.value.name, values: props.detail.timeline.map(item => item.rate) },
  { name: '班级平均', values: props.detail.timeline.map(item => item.classAverage) }, palette))
const scoredKnowledge = computed(() => props.detail.knowledge.filter(item => item.rate != null))
const radar = computed(() => {
  const axes = scoredKnowledge.value.slice(0, 10)
  return (palette: Palette) => radarOption(axes.map(item => item.name), [
    { name: stat.value.name, values: axes.map(item => item.rate) },
    { name: '整体', values: axes.map(item => item.classRate) },
  ], palette)
})
const insights = computed(() => studentInsights(props.detail))
const statusNames = { GRADED: '已批改', PENDING_JUDGE: '判分中', PENDING_REVIEW: '待批改', MISSING: '逾期未交', OPEN: '未提交' } as const
const statusLevel = { GRADED: 'high', PENDING_JUDGE: 'mid', PENDING_REVIEW: 'mid', MISSING: 'low', OPEN: 'none' } as const
const meter = (value: number | null) => ({ width: `${value ?? 0}%` })
const gap = (own: number | null, cohort: number | null) => own == null || cohort == null ? null : Math.round((own - cohort) * 10) / 10
</script>

<template>
  <div class="an">
    <section class="an-hero" :data-level="stat.level" aria-labelledby="sd-title">
      <div>
        <span class="an-badge">学生 · {{ levelNames[stat.level] }}</span>
        <h2 id="sd-title" style="margin-top:.45rem">{{ stat.name }}</h2>
        <p>{{ stat.username }}<template v-if="stat.classNames"> · {{ stat.classNames }}</template></p>
      </div>
      <div class="an-hero-score"><strong>{{ percent(stat.averageRate) }}</strong><span>平均得分率<template v-if="detail.rank"> · 第 {{ detail.rank }}/{{ detail.ranked }} 名</template></span></div>
    </section>

    <div class="an-kpis">
      <div class="an-kpi" :data-level="level(stat.assigned ? stat.submitted * 100 / stat.assigned : null)"><span class="an-kpi-label">提交</span><span class="an-kpi-value">{{ stat.submitted }}<small>/ {{ stat.assigned }}</small></span><span class="an-kpi-detail">逾期未交 {{ stat.missing }} 份 · 长期未交 {{ stat.overdueOpen }} 份</span></div>
      <div class="an-kpi" :data-level="level(stat.best)"><span class="an-kpi-label">最高 / 最低</span><span class="an-kpi-value">{{ percent(stat.best) }}<small>/ {{ percent(stat.worst) }}</small></span></div>
      <div class="an-kpi" :data-level="stat.trend == null ? 'none' : stat.trend >= 0 ? 'high' : 'low'"><span class="an-kpi-label">相对班均趋势</span>
        <span class="an-kpi-value">{{ stat.trend == null ? '—' : `${stat.trend > 0 ? '+' : ''}${stat.trend}` }}<small v-if="stat.trend != null">个百分点</small></span><span class="an-kpi-detail">{{ stat.comparisons }} 份可比作业，后半段减前半段</span></div>
      <div v-if="detail.knowledge.length" class="an-kpi" :data-level="stat.weakest.length ? 'low' : 'high'"><span class="an-kpi-label">薄弱知识点</span><span class="an-kpi-value">{{ stat.weakest.length }}<small>个</small></span><span class="an-kpi-detail">{{ stat.weakest.slice(0, 3).map(name => `${name}（${stat.evidence.get(name)} 次）`).join('、') || '无' }}</span></div>
    </div>

    <section class="surface-card an-card" aria-labelledby="sd-insights">
      <header><div><h2 id="sd-insights">分析结论</h2></div></header>
      <ul class="an-insights"><li v-for="line in insights" :key="line">{{ line }}</li></ul>
    </section>

    <div class="an-grid">
      <section class="surface-card an-card" :class="detail.knowledge.length ? 'an-span-7' : 'an-span-12'" aria-labelledby="sd-history">
        <header><div><h2 id="sd-history">历次成绩（百分制）</h2><p>与发布时所在班级的平均得分率对比。</p></div></header>
        <EChart v-if="detail.timeline.some(item => item.rate != null)" :option="history" label="该学生历次作业得分率与班级平均" height="290px"
          @select="(_, index) => emit('open', { assignment: detail.timeline[index]!.id })" />
        <p v-else class="an-empty">还没有批改完成的作业。</p>
      </section>
      <section v-if="detail.knowledge.length" class="surface-card an-card an-span-5" aria-labelledby="sd-radar">
        <header><div><h2 id="sd-radar">知识点画像</h2><p>作答少于 {{ detail.minimum }} 次时仅供参考。</p></div></header>
        <EChart v-if="scoredKnowledge.length >= 3" :option="radar" label="该学生各知识点得分率与整体对比雷达图" height="300px" />
        <p v-else-if="!scoredKnowledge.length" class="an-empty">还没有带知识点的已批改题目。</p>
        <div v-else class="an-chips">
          <button v-for="item in scoredKnowledge" :key="item.name" type="button" class="an-chip" :data-level="evidenceLevel(item.rate, item.answers, detail.minimum)" @click="emit('open', { knowledge: item.name })">{{ item.name }} <b>{{ percent(item.rate) }}</b></button>
        </div>
      </section>
    </div>

    <div class="an-grid">
      <section v-if="detail.knowledge.length" class="surface-card an-card an-span-6" aria-labelledby="sd-knowledge">
        <header><div><h2 id="sd-knowledge">知识点对比</h2><p>个人得分率与整体得分率之差。</p></div></header>
        <div v-if="detail.knowledge.length" class="an-table-wrap">
          <table class="an-table">
            <thead><tr><th scope="col">知识点</th><th scope="col">个人</th><th scope="col" class="num">整体</th><th scope="col" class="num">差值</th></tr></thead>
            <tbody>
              <tr v-for="item in detail.knowledge" :key="item.name" class="clickable" :data-level="evidenceLevel(item.rate, item.answers, detail.minimum)" @click="emit('open', { knowledge: item.name })">
                <td><button type="button" class="an-link" @click.stop="emit('open', { knowledge: item.name })">{{ item.name }}</button><span class="sub">{{ item.answers }} 次作答{{ item.answers < detail.minimum ? ' · 样本较少' : '' }}</span></td>
                <td><span class="an-cell-bar"><span class="an-rate">{{ percent(item.rate) }}</span><span class="an-meter"><span :style="meter(item.rate)" /></span></span></td>
                <td class="num">{{ percent(item.classRate) }}</td>
                <td class="num" :style="{ color: (gap(item.rate, item.classRate) ?? 0) >= 0 ? 'var(--an-high)' : 'var(--an-low)', fontWeight: 720 }">
                  {{ gap(item.rate, item.classRate) == null ? '—' : `${gap(item.rate, item.classRate)! > 0 ? '+' : ''}${gap(item.rate, item.classRate)}` }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="an-empty">暂无数据。</p>
      </section>
      <section class="surface-card an-card" :class="detail.knowledge.length ? 'an-span-6' : 'an-span-12'" aria-labelledby="sd-timeline">
        <header><div><h2 id="sd-timeline">作业记录</h2></div></header>
        <ul class="an-list">
          <li v-for="item in [...detail.timeline].reverse()" :key="item.id">
            <button type="button" class="an-row" :data-level="level(item.rate)" @click="emit('open', { assignment: item.id })">
              <span class="an-row-title"><strong>{{ item.title }}</strong><span>{{ item.submittedAt ? `提交于 ${formatDate(item.submittedAt)}` : `发布于 ${item.date}` }} · 整体平均 {{ percent(item.classAverage) }}</span></span>
              <span class="an-row-figures"><span class="an-badge" :data-level="statusLevel[item.status]">{{ statusNames[item.status] }}</span><span class="an-rate">{{ percent(item.rate) }}</span></span>
            </button>
          </li>
        </ul>
      </section>
    </div>

    <section v-if="detail.questions.length" class="surface-card an-card" aria-labelledby="sd-lost">
      <header><div><h2 id="sd-lost">失分题目</h2><p>未拿满分的题目，按个人得分率从低到高；同时显示这道题的整体得分率，帮助区分个人问题和普遍难点。</p></div></header>
      <div class="an-list">
        <article v-for="item in detail.questions.slice(0, 12)" :key="`${item.assignment}:${item.question}`" class="an-question" :data-level="level(item.ownRate)">
          <div class="an-question-head">
            <strong>{{ item.assignmentTitle }} · 第 {{ item.number }} 题</strong><span>{{ item.typeLabel }}</span>
            <span class="an-badge">个人 {{ percent(item.ownRate) }}</span><span>整体 {{ percent(item.rate) }}</span>
          </div>
          <p>{{ item.content || '（无题干文字）' }}</p>
          <div v-if="item.knowledge.length" class="an-chips">
            <button v-for="name in item.knowledge" :key="name" type="button" class="an-chip" @click="emit('open', { knowledge: name })">{{ name }}</button>
          </div>
        </article>
      </div>
    </section>
  </div>
</template>
