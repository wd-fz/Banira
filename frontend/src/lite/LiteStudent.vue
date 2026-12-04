<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { answerText, assignmentStates, formatDate, formatScore } from '../app/format'
import type { Assignment, StudentAssignments, StudentHistory, StudentResult } from '../app/models'
import { useQuery } from '../app/useQuery'
import { useResultPoll } from '../app/useResultPoll'
import { fields, text } from './form'
import LitePagination from './LitePagination.vue'
import LiteProgram from './LiteProgram.vue'
import LiteText from './LiteText.vue'

const props = defineProps<{ model: StudentAssignments | StudentHistory | StudentResult }>()
useResultPoll(() => 'assignment' in props.model ? props.model.assignment.status : undefined)
const { field, update } = useQuery()
const search = field('q')
const status = field('status')

function filter(event: Event) {
  const data = fields(event)
  void update({ q: text(data, 'q').trim() || undefined, status: text(data, 'status') || undefined })
}

function assignmentLink(item: Assignment) {
  return {
    name: ['GRADED', 'PENDING_REVIEW', 'PENDING_JUDGE'].includes(item.status) ? 'student-result' : 'student-attempt',
    params: { id: item.id },
  }
}
</script>

<template>
  <template v-if="'assignments' in model">
    <p>待完成 {{ model.counts.todo }} · 待批改 {{ model.counts.pending }} · 已批改 {{ model.counts.graded }}</p>
    <form @submit.prevent="filter">
      <p><label>作业名称<br><input type="search" name="q" :value="search" maxlength="100"></label></p>
      <p><label>状态<br>
        <select name="status" :value="status">
          <option value="">全部</option>
          <option value="todo">待完成</option>
          <option value="PENDING_REVIEW">待批改</option>
          <option value="PENDING_JUDGE">判分中</option>
          <option value="GRADED">已批改</option>
          <option value="EXPIRED">已截止</option>
        </select>
      </label></p>
      <button>筛选作业</button>
    </form>
    <ul v-if="model.assignments.items.length">
      <li v-for="item in model.assignments.items" :key="item.id">
        <RouterLink :to="assignmentLink(item)">{{ item.title }}</RouterLink>
        — {{ assignmentStates[item.status].label }}，{{ formatDate(item.deadlineAt) }} 截止
        <span v-if="item.answeredCount != null && item.status === 'IN_PROGRESS'">，已答 {{ item.answeredCount }}/{{ item.questionCount }} 题</span>
      </li>
    </ul>
    <p v-else>没有符合条件的作业。</p>
    <LitePagination :rows="model.assignments" />
  </template>
  <template v-else-if="'items' in model">
    <dl>
      <template v-for="metric in model.metrics" :key="metric.label">
        <dt>{{ metric.label }}</dt><dd>{{ metric.value ?? '—' }}</dd>
      </template>
    </dl>
    <ul v-if="model.items.length">
      <li v-for="item in model.items" :key="item.id">
        <RouterLink :to="{ name: 'student-result', params: { id: item.id } }">{{ item.title }}</RouterLink>
        — {{ assignmentStates[item.status].label }}，{{ formatScore(item.totalScoreUnits) }} / {{ formatScore(item.maxScoreUnits) }} 分
      </li>
    </ul>
    <p v-else>暂无成绩记录。</p>
    <LitePagination :rows="model" />
  </template>
  <template v-else>
    <h2>{{ model.assignment.title }}</h2>
    <p>{{ formatDate(model.submittedAt) }} 提交 · {{ assignmentStates[model.assignment.status].label }}</p>
    <p v-if="model.assignment.status === 'PENDING_JUDGE'" role="status">已交卷。服务器正在判分。</p>
    <dl>
      <dt>客观题</dt><dd>{{ formatScore(model.objectiveScoreUnits) }} / {{ formatScore(model.objectiveMaxUnits) }} 分</dd>
      <dt>总分</dt><dd>{{ formatScore(model.totalScoreUnits) }} / {{ formatScore(model.maxScoreUnits) }} 分</dd>
    </dl>
    <h2>我的答卷</h2>
    <p v-if="Date.parse(model.assignment.deadlineAt) > Date.now() && model.answers.length">截止后可查看每题的标准答案和解析。</p>
    <ol>
      <li v-for="entry in model.answers" :key="entry.question.id">
        <p><strong><LiteText :value="entry.question.content" /></strong></p>
        <LiteProgram v-if="entry.question.type === 'programming'" :question="entry.question" :value="entry.answer" />
        <p v-else>作答：<LiteText :value="answerText(entry.question, entry.answer)" /></p>
        <p v-if="entry.tests">测试用例：通过 {{ entry.tests.passed }} / {{ entry.tests.total }} 组</p>
        <p v-if="entry.scoreUnits != null">得分：{{ formatScore(entry.scoreUnits) }} / {{ formatScore(entry.question.maxScoreUnits) }}</p>
        <p v-if="entry.solution != null">标准答案：<LiteText :value="answerText(entry.question, entry.solution)" /></p>
        <p v-if="entry.explanation">解析：<LiteText :value="entry.explanation" /></p>
        <p v-if="entry.feedback">教师评语：<LiteText :value="entry.feedback" /></p>
      </li>
    </ol>
  </template>
</template>
