<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { useLearningWarnings, warningKinds, warningRules, type LearningWarnings } from '../app/learningWarnings'
import { fields, text } from './form'
import LitePagination from './LitePagination.vue'

const props = defineProps<{ model: LearningWarnings }>()
const { group, kind, from, to, filtered, overview, missing, empty, rows, update, reset } = useLearningWarnings(() => props.model)

function filter(event: Event) {
  const data = fields(event)
  void update({
    class: text(data, 'class') || undefined, kind: text(data, 'kind') || undefined,
    from: text(data, 'from') || undefined, to: text(data, 'to') || undefined,
  })
}
</script>

<template>
  <p><RouterLink :to="overview">返回学情分析</RouterLink></p>
  <p>先按年级排名，再筛选班级。点击学生姓名查看个人学情。</p>
  <form @submit.prevent="filter">
    <label>班级
      <select name="class" :value="group">
        <option value="">全部班级</option>
        <option v-for="item in model.classes" :key="item.id" :value="item.id">{{ item.text }}</option>
      </select>
    </label>
    <label>预警类型
      <select name="kind" :value="kind">
        <option value="">全部预警</option>
        <option v-for="item in warningKinds" :key="item.id" :value="item.id">{{ item.text }}</option>
      </select>
    </label>
    <p>
      <label>发布日期从 <input name="from" type="date" :value="from"></label>
      <label>到 <input name="to" type="date" :value="to"></label>
    </p>
    <button>筛选</button>
    <button v-if="filtered" type="button" @click="reset">清除筛选</button>
  </form>
  <p>预警学生 {{ model.counts.total }} 人，均分低（年级后 10%）{{ model.counts.average }} 人，完成度低（年级后 20%）{{ model.counts.completion }} 人，两项同时预警 {{ model.counts.both }} 人。</p>
  <template v-if="missing.length">
    <p>以下班级尚未填写年级，暂不参与预警</p>
    <ul>
      <li v-for="room in missing" :key="room.id"><RouterLink :to="{ name: 'teacher-class', params: { id: room.id } }">{{ room.text }} · 去填写</RouterLink></li>
    </ul>
  </template>
  <details>
    <summary>计算规则和年级人数</summary>
    <ul>
      <li v-for="rule in warningRules" :key="rule">{{ rule }}</li>
    </ul>
    <p v-for="item in model.cohorts" :key="item.grade">{{ item.grade }} · 在班 {{ item.students }} 人，均分排名 {{ item.averageCount }} 人，完成度排名 {{ item.completionCount }} 人</p>
  </details>
  <h2>预警名单 {{ rows.total }} 人</h2>
  <p v-if="!rows.items.length">{{ empty }}</p>
  <ol v-else :start="(rows.page - 1) * rows.pageSize + 1">
    <li v-for="row in rows.items" :key="row.id">
      <RouterLink :to="row.detail">{{ row.displayName }}</RouterLink>（{{ row.username }}） · {{ row.classes }}
      <strong v-if="row.lowAverage">均分低 </strong><strong v-if="row.lowCompletion">完成度低</strong><br>
      <template v-if="row.average == null">暂无有效成绩</template>
      <template v-else>已出分作业均分 {{ row.average }} 分 · {{ row.graded }} 份 {{ row.averageLabel }}</template><br>
      作业完成度 {{ row.completion }}% · {{ row.submitted }}/{{ row.assigned }} 份 {{ row.completionLabel }}
    </li>
  </ol>
  <LitePagination :rows="rows" />
</template>
