<script setup lang="ts">
import { ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useUiController } from '../app/controller'
import { answerText, assignmentStates, formatDate, formatScore } from '../app/format'
import type { Analytics, Grade, ProgramCheck, Submissions } from '../app/models'
import { useOperation } from '../app/useOperation'
import { useQuery } from '../app/useQuery'
import { fields, text } from './form'
import LiteNotice from './LiteNotice.vue'
import LitePagination from './LitePagination.vue'
import LiteProgram from './LiteProgram.vue'
import LiteText from './LiteText.vue'

defineProps<{ model: Analytics | Grade | Submissions }>()
const route = useRoute()
const { demo } = useUiController()
const { field, update } = useQuery()
const assignment = field('assignment')
const status = field('status')
const queryMode = field('mode', 'assignment')
const mode = ref(queryMode.value)
watch(queryMode, value => { mode.value = value })
const student = field('student')
const group = field('class')
const from = field('from')
const to = field('to')
const { run, pending, notice, error, issues, code } = useOperation()
const editor = ref(0)

function percent(value: number | null) {
  return value == null ? '暂无' : `${value}%`
}

function testLabel(check?: ProgramCheck['tests'][number]) {
  if (!check) return '未运行'
  return { ok: check.passed ? '通过' : '输出不符', error: '运行出错', timeout: '超时', skipped: '未运行（有空未填）' }[check.status]
}

function filter(event: Event) {
  const data = fields(event)
  void update({ assignment: text(data, 'assignment') || undefined, status: text(data, 'status') || undefined })
}

function analyze(event: Event) {
  const data = fields(event)
  void update({
    mode: mode.value,
    assignment: text(data, 'assignment') || undefined,
    student: text(data, 'student') || undefined,
    class: text(data, 'class') || undefined,
    from: text(data, 'from') || undefined,
    to: text(data, 'to') || undefined,
  })
}

function grade(event: Event, model: Grade) {
  const data = fields(event)
  const grades = model.answers.filter(entry => entry.editable).map(({ question }) => {
    const score = text(data, 'score-' + question.id)
    return {
      questionId: question.id,
      scoreUnits: score === '' ? null : Math.round(Number(score) * 100),
      feedback: text(data, 'feedback-' + question.id),
    }
  })
  void run({ type: 'grade:save', submissionId: model.id, revision: model.revision, grades })
}

async function reload() {
  if (await run({ type: 'page:reload', path: route.fullPath })) editor.value += 1
}
</script>

<template>
  <LiteNotice :notice="notice" :error="error" :issues="issues" />
  <p v-if="route.name === 'teacher-analytics' && !demo">
    <RouterLink :to="{ name: 'teacher-exports', query: { kind: 'analytics', class: group || undefined, from: from || undefined, to: to || undefined } }">生成 Excel 工作簿</RouterLink>
  </p>
  <template v-if="'rows' in model">
    <form @submit.prevent="filter">
      <p><label>作业<br>
        <select name="assignment" :value="assignment">
          <option value="">全部</option>
          <option v-for="item in model.assignments" :key="item.id" :value="item.id">{{ item.text }}</option>
        </select>
      </label></p>
      <p><label>状态<br>
        <select name="status" :value="status">
          <option value="">全部</option>
          <option v-for="(state, id) in assignmentStates" :key="id" :value="id">{{ state.label }}</option>
        </select>
      </label></p>
      <button>筛选答卷</button>
    </form>
    <ul v-if="model.rows.items.length">
      <li v-for="(item, index) in model.rows.items" :key="item.id ?? index">
        {{ item.assignmentTitle }} · {{ item.studentName }} · {{ assignmentStates[item.status].label }}
        <template v-if="item.id">
          · {{ formatScore(item.totalScoreUnits) }} / {{ formatScore(item.maxScoreUnits) }} 分
          <RouterLink :to="{ name: 'teacher-grade', params: { id: item.id } }">查看答卷</RouterLink>
        </template>
      </li>
    </ul>
    <p v-else>没有符合条件的答卷。</p>
    <LitePagination :rows="model.rows" />
  </template>
  <template v-else-if="'answers' in model">
    <h2>{{ model.studentName }} · {{ model.assignmentTitle }}</h2>
    <p>{{ formatDate(model.submittedAt) }} 提交</p>
    <p>客观题 {{ formatScore(model.score.objectiveScoreUnits) }} / {{ formatScore(model.score.objectiveMaxUnits) }} 分</p>
    <p>总分 {{ formatScore(model.score.totalScoreUnits) }} / {{ formatScore(model.score.maxScoreUnits) }} 分</p>
    <form :key="editor + ':' + model.revision" @submit.prevent="grade($event, model)">
      <ol>
        <li v-for="(entry, index) in model.answers" :key="entry.question.id">
          <p><strong><LiteText :value="entry.question.content" /></strong></p>
          <template v-if="entry.question.type === 'programming' || entry.question.type === 'programming_full'">
            <LiteProgram v-if="entry.question.type === 'programming'" :question="entry.question" :value="entry.answer" :checks="entry.detail?.blanks" />
            <pre v-else>{{ entry.answer || '未作答' }}</pre>
            <p v-if="entry.detail?.unavailable">服务器未安装 Python 沙箱，测试用例没有运行，请人工评分。</p>
            <details v-else-if="entry.tests?.length">
              <summary>测试用例</summary>
              <ol>
                <li v-for="(test, number) in entry.tests" :key="number">
                  {{ testLabel(entry.detail?.tests[number]) }} · {{ formatScore(test.scoreUnits) }} 分
                  <p>输入：<LiteText :value="test.input || '（无）'" /></p>
                  <p>期望输出：<LiteText :value="test.output" /></p>
                </li>
              </ol>
            </details>
          </template>
          <p v-else>学生作答：<LiteText :value="answerText(entry.question, entry.answer)" /></p>
          <template v-if="entry.editable">
            <p><label>第 {{ index + 1 }} 题得分<br>
              <input type="number" min="0" :max="entry.question.maxScoreUnits / 100" step="0.01"
                :name="'score-' + entry.question.id" :value="entry.scoreUnits == null ? '' : entry.scoreUnits / 100">
            </label> / {{ formatScore(entry.question.maxScoreUnits) }} 分（留空表示待批改）</p>
            <p><label>第 {{ index + 1 }} 题评语<br>
              <textarea :name="'feedback-' + entry.question.id" :value="entry.feedback ?? ''" cols="25" rows="3" maxlength="4000"></textarea>
            </label></p>
          </template>
          <p v-else>得分：{{ formatScore(entry.scoreUnits) }} / {{ formatScore(entry.question.maxScoreUnits) }}</p>
        </li>
      </ol>
      <button v-if="code === 'GRADE_CONFLICT'" type="button" :disabled="pending" @click="reload">加载最新评分</button>
      <button v-else-if="model.answers.some(entry => entry.editable)" :disabled="pending">保存评分</button>
    </form>
  </template>
  <template v-else-if="model.overview">
    <h2>班级总览</h2>
    <p v-if="!model.overview.classes.length">暂无班级。</p>
    <details v-for="classInfo in model.overview.classes" :key="classInfo.id">
      <summary>{{ classInfo.name }} · {{ classInfo.students.length }} 名学生 · 平均 {{ percent(classInfo.average) }}</summary>
      <ul v-if="classInfo.students.length">
        <li v-for="learner in classInfo.students" :key="learner.id">
          <RouterLink :to="{ query: { mode: 'student', student: learner.id } }">{{ learner.name }}</RouterLink>
          · 提交 {{ learner.submitted }} / {{ learner.assigned }} · 待批改 {{ learner.pending }} · 平均 {{ percent(learner.average) }}
        </li>
      </ul>
      <p v-else>班级暂无学生。</p>
    </details>
    <h2>作业总览</h2>
    <ul v-if="model.overview.assignments.length">
      <li v-for="item in model.overview.assignments" :key="item.id">
        <RouterLink :to="{ query: { assignment: item.id } }">{{ item.title }}</RouterLink>
        · 提交 {{ item.submitted }} / {{ item.audience }} · 待批改 {{ item.pending }} · 平均 {{ percent(item.average) }}
      </li>
    </ul>
    <p v-else>暂无作业。</p>
  </template>
  <template v-else>
    <p><RouterLink :to="{ name: 'teacher-analytics' }">返回总览</RouterLink></p>
    <form @submit.prevent="analyze">
      <p><label>分析维度<br>
        <select v-model="mode">
          <option value="assignment">按作业</option>
          <option value="student">按学生</option>
        </select>
      </label></p>
      <p v-if="mode === 'student'"><label>学生<br>
        <select name="student" :value="student" required>
          <option value="">选择学生</option>
          <option v-for="item in model.students" :key="item.id" :value="item.id">{{ item.text }}</option>
        </select>
      </label></p>
      <p v-else><label>作业<br>
        <select name="assignment" :value="assignment" required>
          <option value="">选择作业</option>
          <option v-for="item in model.assignments" :key="item.id" :value="item.id">{{ item.text }}</option>
        </select>
      </label></p>
      <p><label>班级<br>
        <select name="class" :value="group">
          <option value="">全部班级</option>
          <option v-for="item in model.classes" :key="item.id" :value="item.id">{{ item.text }}</option>
        </select>
      </label></p>
      <p><label>起始日期<br><input type="date" name="from" :value="from" :max="to || undefined"></label></p>
      <p><label>结束日期<br><input type="date" name="to" :value="to" :min="from || undefined"></label></p>
      <button>查看统计</button>
    </form>
    <p v-if="model.exportUrl"><a :href="model.exportUrl" download>导出成绩 CSV</a></p>
    <dl v-if="model.metrics.length">
      <template v-for="item in model.metrics" :key="item.label">
        <dt>{{ item.label }}</dt><dd>{{ item.value ?? '暂无数据' }} {{ item.description }}</dd>
      </template>
    </dl>
    <p v-else>请选择作业或学生查看学情。</p>
    <template v-if="model.chart">
      <h2>{{ model.chart.title }}</h2>
      <ul>
        <li v-for="point in model.chart.points" :key="point.label">{{ point.label }}：{{ point.value == null ? '暂无数据' : point.value + model.chart.unit }}</li>
      </ul>
    </template>
    <template v-if="model.breakdown?.length">
      <h2>逐题统计</h2>
      <dl>
        <template v-for="item in model.breakdown" :key="item.label">
          <dt>{{ item.label }}</dt><dd>{{ item.value ?? '暂无数据' }} {{ item.description }}</dd>
        </template>
      </dl>
    </template>
  </template>
</template>
