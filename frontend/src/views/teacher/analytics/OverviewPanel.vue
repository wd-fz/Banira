<script setup lang="ts">
import { computed } from 'vue'
import { level, levelNames, percent } from '../../../app/analytics'
import type { Dashboard } from '../../../app/analytics'
import type { Palette } from './charts'
import { distributionOption, heatmapOption, radarOption, rankingOption, trendOption } from './charts'
import EChart from './EChart.vue'
import type { Target } from './target'

const props = defineProps<{ board: Dashboard }>()
const emit = defineEmits<{ open: [Target]; tab: [string] }>()
const kpis = computed(() => props.board.kpis)

const trend = computed(() => (palette: Palette) => trendOption(props.board.assignments, palette))
const distribution = computed(() => (palette: Palette) => distributionOption(props.board.distribution, palette))
const scoredKnowledge = computed(() => props.board.knowledge.filter(item => item.rate != null))
const ranking = computed(() => (palette: Palette) => rankingOption(scoredKnowledge.value.slice(0, 10), palette))
/** Classes × knowledge points, the most compact way to see where each class is weak. */
const classes = computed(() => props.board.classes.filter(item => item.submitted))
const heatmap = computed(() => {
  const columns = scoredKnowledge.value.slice(0, 10).map(item => item.name)
  return (palette: Palette) => heatmapOption(classes.value.map(item => item.name), columns,
    classes.value.map(item => columns.map(name => item.knowledge.get(name) ?? null)), palette)
})
const radar = computed(() => {
  const axes = scoredKnowledge.value.slice(0, 8).map(item => item.name)
  return (palette: Palette) => radarOption(axes, [{ name: '全体', values: axes.map(name => scoredKnowledge.value.find(item => item.name === name)!.rate) }], palette)
})
const hardest = computed(() => props.board.questions.filter(item => item.rate != null).slice(0, 6))
const meter = (value: number | null) => ({ width: `${value ?? 0}%` })
</script>

<template>
  <div class="an">
    <div class="an-kpis">
      <div class="an-kpi" data-level="none" style="--an-tone: var(--app-primary)">
        <span class="an-kpi-label">学生 / 作业</span>
        <span class="an-kpi-value">{{ kpis.students }}<small>人</small> · {{ kpis.assignments }}<small>份</small></span>
        <span class="an-kpi-detail">应交 {{ kpis.expected }} 份，已交 {{ kpis.submitted }} 份</span>
      </div>
      <div class="an-kpi" :data-level="level(kpis.submissionRate)">
        <span class="an-kpi-label">提交率</span>
        <span class="an-kpi-value">{{ percent(kpis.submissionRate) }}</span>
        <span class="an-kpi-detail">{{ kpis.expected - kpis.submitted }} 份尚未提交</span>
        <span class="an-meter"><span :style="meter(kpis.submissionRate)" /></span>
      </div>
      <div class="an-kpi" :data-level="level(kpis.averageRate)">
        <span class="an-kpi-label">平均得分率</span>
        <span class="an-kpi-value">{{ percent(kpis.averageRate) }}</span>
        <span class="an-kpi-detail">中位数 {{ percent(kpis.medianRate) }}<template v-if="kpis.deviation != null"> · 标准差 {{ kpis.deviation.toFixed(1) }}</template></span>
        <span class="an-meter"><span :style="meter(kpis.averageRate)" /></span>
      </div>
      <div class="an-kpi" :data-level="level(kpis.passRate)">
        <span class="an-kpi-label">及格率（≥60%）</span>
        <span class="an-kpi-value">{{ percent(kpis.passRate) }}</span>
        <span class="an-kpi-detail">基于 {{ kpis.graded }} 份已批改作业</span>
        <span class="an-meter"><span :style="meter(kpis.passRate)" /></span>
      </div>
      <div class="an-kpi" data-level="high">
        <span class="an-kpi-label">优秀率（≥85%）</span>
        <span class="an-kpi-value">{{ percent(kpis.excellentRate) }}</span>
        <span class="an-kpi-detail">分数段分布见右侧图表</span>
        <span class="an-meter"><span :style="meter(kpis.excellentRate)" /></span>
      </div>
      <div class="an-kpi" :data-level="kpis.pending ? 'mid' : 'high'">
        <span class="an-kpi-label">待批改</span>
        <span class="an-kpi-value">{{ kpis.pending }}<small>份</small></span>
        <span class="an-kpi-detail">{{ kpis.pending ? '批改后计入得分统计' : '全部批改完毕' }}</span>
      </div>
      <button type="button" class="an-kpi an-kpi-button" :data-level="kpis.knowledgePoints ? 'good' : 'none'" @click="emit('tab', 'knowledge')">
        <span class="an-kpi-label">知识点</span>
        <span class="an-kpi-value">{{ kpis.knowledgePoints }}<small>个</small></span>
        <span class="an-kpi-detail">{{ kpis.knowledgePoints ? `${kpis.taggedQuestions} 道题已标注` : '可选，标注后按知识点分析' }}</span>
      </button>
      <button type="button" class="an-kpi an-kpi-button" :data-level="board.attention.length ? 'low' : 'high'" @click="emit('tab', 'students')">
        <span class="an-kpi-label">需要关注</span>
        <span class="an-kpi-value">{{ board.attention.length }}<small>人</small></span>
        <span class="an-kpi-detail">未交、低分或相对班均下降</span>
      </button>
    </div>

    <div class="an-grid">
      <section class="surface-card an-card an-span-8" aria-labelledby="an-trend">
        <header><div><h2 id="an-trend">成绩走势</h2><p>按发布时间排列的每份作业：柱为提交率，线为平均得分率与及格率；虚线为 60% 与 85% 参考线。</p></div></header>
        <EChart v-if="board.assignments.length" :option="trend" label="各次作业提交率、平均得分率与及格率走势" height="300px"
          @select="(_, index) => emit('open', { assignment: board.assignments[index]!.id })" />
        <p v-else class="an-empty">这个范围内没有作业。</p>
      </section>
      <section class="surface-card an-card an-span-4" aria-labelledby="an-bands">
        <header><div><h2 id="an-bands">分数段分布</h2><p>已批改作业按得分率分段的份数。</p></div></header>
        <EChart v-if="kpis.graded" :option="distribution" label="已批改作业的分数段分布" height="300px" />
        <p v-else class="an-empty">还没有批改完成的作业。</p>
      </section>

      <section v-if="kpis.knowledgePoints" class="surface-card an-card an-span-6" aria-labelledby="an-weak">
        <header>
          <div><h2 id="an-weak">知识点掌握排行</h2><p>按标注到题目的知识点汇总得分率，最薄弱的在上方，点击查看同一知识点下各题的对比。</p></div>
          <button type="button" class="an-chip" @click="emit('tab', 'knowledge')">全部知识点</button>
        </header>
        <EChart v-if="scoredKnowledge.length" :option="ranking" label="知识点得分率排行" :height="`${Math.max(220, Math.min(10, scoredKnowledge.length) * 34 + 50)}px`"
          @select="name => emit('open', { knowledge: name })" />
        <p v-else class="an-empty">标注了知识点的题目还没有批改结果。</p>
      </section>
      <section v-if="kpis.knowledgePoints" class="surface-card an-card an-span-6" aria-labelledby="an-heat">
        <header><div><h2 id="an-heat">{{ classes.length > 1 ? '班级 × 知识点' : '知识点雷达' }}</h2>
          <p>{{ classes.length > 1 ? '每个格子是该班在该知识点上的得分率，颜色越红越需要加强。' : '各知识点得分率一览，越靠外掌握越好。' }}</p></div></header>
        <template v-if="scoredKnowledge.length">
          <EChart v-if="classes.length > 1" :option="heatmap" label="各班级在各知识点上的得分率热力图" :height="`${Math.max(240, classes.length * 48 + 110)}px`" />
          <EChart v-else-if="scoredKnowledge.length >= 3" :option="radar" label="知识点得分率雷达图" height="320px" />
          <div v-else class="an-chips">
            <button v-for="item in scoredKnowledge" :key="item.name" type="button" class="an-chip" :data-level="item.level" @click="emit('open', { knowledge: item.name })">
              {{ item.name }} <b>{{ percent(item.rate) }}</b>
            </button>
          </div>
        </template>
        <p v-else class="an-empty">标注知识点并批改后显示。</p>
      </section>

      <section class="surface-card an-card an-span-7" aria-labelledby="an-classes">
        <header><div><h2 id="an-classes">班级对比</h2><p>同一范围内各班的提交、得分和及格情况。</p></div></header>
        <div v-if="board.classes.length" class="an-table-wrap">
          <table class="an-table">
            <thead><tr><th scope="col">班级</th><th scope="col" class="num">学生</th><th scope="col">提交率</th><th scope="col">平均得分率</th><th scope="col" class="num">及格率</th><th scope="col" class="num">优秀率</th></tr></thead>
            <tbody>
              <tr v-for="item in board.classes" :key="item.id">
                <th scope="row" style="font-weight:700;color:var(--app-on-surface);font-size:.9rem">{{ item.name }}<span v-if="item.archived" class="sub">已归档</span></th>
                <td class="num">{{ item.students }}</td>
                <td><span class="an-cell-bar" :data-level="level(item.submissionRate)"><span class="an-rate">{{ percent(item.submissionRate) }}</span><span class="an-meter"><span :style="meter(item.submissionRate)" /></span></span></td>
                <td><span class="an-cell-bar" :data-level="level(item.averageRate)"><span class="an-rate">{{ percent(item.averageRate) }}</span><span class="an-meter"><span :style="meter(item.averageRate)" /></span></span></td>
                <td class="num">{{ percent(item.passRate) }}</td>
                <td class="num">{{ percent(item.excellentRate) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="an-empty">还没有班级。</p>
      </section>
      <section class="surface-card an-card an-span-5" aria-labelledby="an-attention">
        <header><div><h2 id="an-attention">需要关注的学生</h2><p>按跟进优先级列出前 5 人。无截止时间的作业单独统计。</p></div></header>
        <ul v-if="board.attention.length" class="an-list">
          <li v-for="item in board.attention.slice(0, 5)" :key="item.id">
            <button type="button" class="an-row" :data-level="item.level" @click="emit('open', { student: item.id })">
              <span class="an-row-title"><strong>{{ item.priority }} · {{ item.name }}（{{ item.username }}）</strong><span>{{ item.reasons.join(' · ') }}</span></span>
              <span class="an-rate">{{ percent(item.averageRate) }}</span>
            </button>
          </li>
        </ul>
        <p v-else class="an-empty">没有需要特别关注的学生。</p>
        <button v-if="board.attention.length > 5" type="button" class="an-chip" @click="emit('tab', 'students')">查看全部 {{ board.attention.length }} 人</button>
      </section>

      <section class="surface-card an-card an-span-5" aria-labelledby="an-types">
        <header><div><h2 id="an-types">题型表现</h2><p>不同题型的得分率与满分率。</p></div></header>
        <ul v-if="board.types.length" class="an-list">
          <li v-for="item in board.types" :key="item.type" class="an-row" style="cursor:default" :data-level="level(item.rate)">
            <span class="an-row-title"><strong>{{ item.label }}</strong><span>{{ item.questions }} 道题 · {{ item.answers }} 次作答 · 满分率 {{ percent(item.fullRate) }}</span></span>
            <span class="an-rate">{{ percent(item.rate) }}</span>
            <span class="an-meter"><span :style="meter(item.rate)" /></span>
          </li>
        </ul>
        <p v-else class="an-empty">暂无题目数据。</p>
      </section>
      <section class="surface-card an-card an-span-7" aria-labelledby="an-hard">
        <header><div><h2 id="an-hard">得分率最低的题目</h2><p>适合在讲评课上优先讲解。</p></div></header>
        <div v-if="hardest.length" class="an-list">
          <article v-for="item in hardest" :key="`${item.assignment}:${item.question}`" class="an-question" :data-level="level(item.rate)">
            <div class="an-question-head">
              <strong>{{ item.assignmentTitle }} · 第 {{ item.number }} 题</strong><span>{{ item.typeLabel }}</span><span>{{ item.answers }} 人作答</span>
              <span class="an-badge">{{ levelNames[level(item.rate)] }} {{ percent(item.rate) }}</span>
            </div>
            <p>{{ item.content || '（无题干文字）' }}</p>
            <div v-if="item.knowledge.length" class="an-chips">
              <button v-for="name in item.knowledge" :key="name" type="button" class="an-chip" @click="emit('open', { knowledge: name })">{{ name }}</button>
            </div>
          </article>
        </div>
        <p v-else class="an-empty">还没有已批改的题目。</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.an-kpi-button { border: 0; font: inherit; text-align: left; color: inherit; cursor: pointer; transition: box-shadow .15s, transform .15s; }
.an-kpi-button:hover { box-shadow: inset 0 0 0 1.5px var(--app-primary); }
.an-kpi-button:focus-visible { outline: 2px solid var(--app-primary); outline-offset: 2px; }
</style>
