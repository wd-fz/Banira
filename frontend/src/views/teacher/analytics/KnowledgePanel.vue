<script setup lang="ts">
import { computed } from 'vue'
import { levelNames, percent } from '../../../app/analytics'
import type { Dashboard } from '../../../app/analytics'
import type { Palette } from './charts'
import { radarOption, rankingOption } from './charts'
import EChart from './EChart.vue'
import type { Target } from './target'
import { useSort } from './useSort'

const props = defineProps<{ board: Dashboard }>()
const emit = defineEmits<{ open: [Target] }>()
const items = computed(() => props.board.knowledge)
const scored = computed(() => items.value.filter(item => item.rate != null))
const { sorted, sortBy, sortState } = useSort(items, 'rate')
const ranking = computed(() => (palette: Palette) => rankingOption(scored.value, palette))
const classes = computed(() => props.board.classes.filter(item => item.submitted))
const radar = computed(() => {
  const axes = scored.value.slice(0, 10).map(item => item.name)
  const series = classes.value.length > 1
    ? classes.value.slice(0, 5).map(item => ({ name: item.name, values: axes.map(name => item.knowledge.get(name) ?? null) }))
    : [{ name: '全体', values: axes.map(name => scored.value.find(item => item.name === name)!.rate) }]
  return (palette: Palette) => radarOption(axes, series, palette)
})
const columns = [
  { key: 'name', label: '知识点' }, { key: 'questions', label: '题数', num: true }, { key: 'assignments', label: '作业', num: true },
  { key: 'answers', label: '作答', num: true }, { key: 'students', label: '学生', num: true }, { key: 'rate', label: '得分率', num: true },
  { key: 'fullRate', label: '满分率', num: true },
] as const
</script>

<template>
  <div class="an">
    <p v-if="board.kpis.knowledgePoints && board.kpis.untaggedQuestions" class="an-note surface-card">
      有 {{ board.kpis.untaggedQuestions }} 道题还没有标注知识点，不会计入下面的统计。可在「作业模板」的版本详情或「布置作业」时为题目补充知识点，已有的成绩会立即按新标注重新统计。
    </p>
    <section class="surface-card an-card" aria-labelledby="kn-cards">
      <header><div><h2 id="kn-cards">全部知识点</h2><p>按得分率从低到高排列。点开一个知识点，可以比较标注了它的所有题目、各班和每位学生的掌握情况。</p></div>
        <div class="an-legend">
          <span data-level="limited"><i />不足 {{ board.prepared.rules.samples }} 次不定级</span><span data-level="low"><i />薄弱 &lt;60%</span><span data-level="mid"><i />待巩固 60–74%</span><span data-level="good"><i />良好 75–84%</span><span data-level="high"><i />优秀 ≥85%</span>
        </div>
      </header>
      <div v-if="items.length" class="an-cards">
        <button v-for="item in items" :key="item.name" type="button" class="an-kcard" :data-level="item.level" @click="emit('open', { knowledge: item.name })">
          <span class="an-kcard-head"><strong>{{ item.name }}</strong><span class="an-badge">{{ levelNames[item.level] }}</span></span>
          <span class="an-kcard-rate">{{ percent(item.rate) }}</span>
          <span class="an-meter"><span :style="{ width: `${item.rate ?? 0}%` }" /></span>
          <span class="an-kcard-meta"><span>{{ item.questions }} 道题</span><span>{{ item.assignments }} 份作业</span><span>{{ item.students }} 名学生</span><span>满分率 {{ percent(item.fullRate) }}</span></span>
        </button>
      </div>
      <p v-else class="an-empty">知识点标注是可选功能，目前还没有题目标注知识点，其他分析不受影响。需要时可在作业模板详情或发布作业页面点「标注知识点（可选）」，或在作业文件的题目里写 knowledgePoints。</p>
    </section>

    <div v-if="scored.length" class="an-grid">
      <section class="surface-card an-card an-span-7" aria-labelledby="kn-rank">
        <header><div><h2 id="kn-rank">得分率与满分率</h2><p>灰色细条为满分率：得分率高但满分率低，说明多数人只拿到部分分。</p></div></header>
        <EChart :option="ranking" label="各知识点得分率与满分率" :height="`${Math.max(240, scored.length * 40 + 50)}px`" @select="name => emit('open', { knowledge: name })" />
      </section>
      <section class="surface-card an-card an-span-5" aria-labelledby="kn-radar">
        <header><div><h2 id="kn-radar">{{ classes.length > 1 ? '各班知识点雷达' : '知识点雷达' }}</h2><p>{{ classes.length > 1 ? '多边形越大掌握越好，可对比各班的长短板。' : '越靠外掌握越好。' }}</p></div></header>
        <EChart v-if="scored.length >= 3" :option="radar" label="知识点雷达图" height="360px" />
        <p v-else class="an-empty">至少三个知识点有成绩后显示雷达图。</p>
      </section>
    </div>

    <section v-if="items.length" class="surface-card an-card" aria-labelledby="kn-table">
      <header><div><h2 id="kn-table">知识点明细</h2><p>点击表头排序。</p></div></header>
      <div class="an-table-wrap">
        <table class="an-table">
          <thead><tr>
            <th v-for="column in columns" :key="column.key" scope="col" :class="{ num: 'num' in column }" :aria-sort="sortState(column.key)">
              <button type="button" @click="sortBy(column.key)">{{ column.label }}<span aria-hidden="true">{{ sortState(column.key) === 'ascending' ? '↑' : sortState(column.key) === 'descending' ? '↓' : '' }}</span></button>
            </th>
          </tr></thead>
          <tbody>
            <tr v-for="item in sorted" :key="item.name" class="clickable" :data-level="item.level" @click="emit('open', { knowledge: item.name })">
              <td><button type="button" class="an-link" @click.stop="emit('open', { knowledge: item.name })">{{ item.name }}</button></td>
              <td class="num">{{ item.questions }}</td><td class="num">{{ item.assignments }}</td><td class="num">{{ item.answers }}</td><td class="num">{{ item.students }}</td>
              <td class="num"><span class="an-rate">{{ percent(item.rate) }}</span></td><td class="num">{{ percent(item.fullRate) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
