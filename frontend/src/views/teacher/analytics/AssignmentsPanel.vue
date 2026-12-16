<script setup lang="ts">
import { computed } from 'vue'
import { level, percent } from '../../../app/analytics'
import type { Dashboard } from '../../../app/analytics'
import { formatDeadline } from '../../../app/format'
import type { Target } from './target'
import { useSort } from './useSort'

const props = defineProps<{ board: Dashboard }>()
const emit = defineEmits<{ open: [Target] }>()
const items = computed(() => props.board.assignments)
const { sorted, sortBy, sortState } = useSort(items, 'publishedAt', 'descending')
const columns = [
  { key: 'title', label: '作业' }, { key: 'publishedAt', label: '发布' }, { key: 'submissionRate', label: '提交', num: true },
  { key: 'averageRate', label: '平均', num: true }, { key: 'medianRate', label: '中位数', num: true }, { key: 'passRate', label: '及格率', num: true },
  { key: 'best', label: '最高', num: true }, { key: 'worst', label: '最低', num: true }, { key: 'pending', label: '待批改', num: true },
] as const
/** Knowledge points each assignment covers, for the chips under the title. */
const knowledge = computed(() => new Map(items.value.map(item => [item.id, [...new Set(
  props.board.prepared.facts.assignments[item.index]!.questions.flatMap(question => props.board.prepared.facts.questions[question]!.knowledge),
)]])))
</script>

<template>
  <section class="surface-card an-card" aria-labelledby="as-table">
    <header><div><h2 id="as-table">作业一览</h2><p>点击作业查看逐题得分、知识点、班级对比和每位学生的完成情况。</p></div></header>
    <div v-if="items.length" class="an-table-wrap">
      <table class="an-table">
        <thead><tr>
          <th v-for="column in columns" :key="column.key" scope="col" :class="{ num: 'num' in column }" :aria-sort="sortState(column.key)">
            <button type="button" @click="sortBy(column.key)">{{ column.label }}<span aria-hidden="true">{{ sortState(column.key) === 'ascending' ? '↑' : sortState(column.key) === 'descending' ? '↓' : '' }}</span></button>
          </th>
        </tr></thead>
        <tbody>
          <tr v-for="item in sorted" :key="item.id" class="clickable" @click="emit('open', { assignment: item.id })">
            <td style="min-width: 220px">
              <button type="button" class="an-link" @click.stop="emit('open', { assignment: item.id })">{{ item.title }}</button>
              <span class="sub">{{ item.questions }} 道题 · {{ formatDeadline(item.deadlineAt) }}</span>
              <span v-if="knowledge.get(item.id)?.length" class="an-chips" style="margin-top:.3rem">
                <span v-for="name in knowledge.get(item.id)!.slice(0, 4)" :key="name" class="an-badge">{{ name }}</span>
                <span v-if="knowledge.get(item.id)!.length > 4" class="an-badge">+{{ knowledge.get(item.id)!.length - 4 }}</span>
              </span>
            </td>
            <td style="white-space:nowrap">{{ item.date }}</td>
            <td class="num" :data-level="level(item.submissionRate)"><span class="an-rate">{{ item.submitted }}/{{ item.expected }}</span><span class="sub">{{ percent(item.submissionRate) }}</span></td>
            <td class="num" :data-level="level(item.averageRate)"><span class="an-rate">{{ percent(item.averageRate) }}</span></td>
            <td class="num">{{ percent(item.medianRate) }}</td>
            <td class="num">{{ percent(item.passRate) }}</td>
            <td class="num">{{ percent(item.best) }}</td>
            <td class="num">{{ percent(item.worst) }}</td>
            <td class="num" :style="item.pending ? 'color: var(--an-mid); font-weight: 740' : ''">{{ item.pending }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="an-empty">这个范围内没有作业。</p>
  </section>
</template>
