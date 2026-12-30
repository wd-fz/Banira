<script setup lang="ts">
import TeacherReports from '../views/ai/TeacherReports.vue'
import SubmissionComment from '../views/teacher/SubmissionComment.vue'
import AdoptedDraft from '../views/teacher/AdoptedDraft.vue'
import AnswerFeedback from '../views/student/AnswerFeedback.vue'
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useUiController } from '../app/controller'
import { assignmentStates, canAdjustProgram, formatDate, formatScore, programScoreNote, programTestLabel } from '../app/format'
import type { Analytics, Grade, GradeReview, Submissions } from '../app/models'
import { useOperation } from '../app/useOperation'
import { useQuery } from '../app/useQuery'
import { fields, text } from './form'
import LiteNotice from './LiteNotice.vue'
import LitePagination from './LitePagination.vue'
import LiteProgram from './LiteProgram.vue'
import LiteText from './LiteText.vue'

const props = defineProps<{ model: Analytics | Grade | Submissions }>()
const route = useRoute()
const router = useRouter()
function gradeLink(id: string) { return { name: 'teacher-grade', params: { id }, query: route.query } }
const { demo } = useUiController()
const { field, update } = useQuery()
const assignment = field('assignment')
const status = field('status')
const term = field('q')
const queryMode = field('mode', 'assignment')
const mode = ref(queryMode.value)
watch(queryMode, value => { mode.value = value })
const student = field('student')
const group = field('class')
const warningGroup = computed(() => 'facts' in props.model
  ? props.model.facts?.classes.find(item => item.id === group.value && !item.archived && !item.deleted)?.id
  : undefined)
const from = field('from')
const to = field('to')
const { run, pending, notice, error, issues, code } = useOperation()
const editor = ref(0)
const adjusting = ref(new Set<string>())
watch(() => props.model, () => adjusting.value.clear())

function editing(entry: GradeReview) {
  return entry.editable && (!canAdjustProgram(entry) || adjusting.value.has(entry.question.id))
}

function toggleAdjustment(id: string) {
  if (adjusting.value.has(id)) adjusting.value.delete(id)
  else adjusting.value.add(id)
}

function percent(value: number | null) {
  return value == null ? '暂无' : `${value}%`
}

function filter(event: Event) {
  const data = fields(event)
  void update({ assignment: text(data, 'assignment') || undefined, status: text(data, 'status') || undefined,
    class: text(data, 'class') || undefined, q: text(data, 'q').trim() || undefined })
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

async function grade(event: Event, model: Grade) {
  const next = (event as SubmitEvent).submitter?.getAttribute('value') === 'next' ? model.nextId : null
  const data = fields(event)
  const grades = model.answers.filter(editing).map(({ question }) => {
    const score = text(data, 'score-' + question.id)
    return {
      questionId: question.id,
      scoreUnits: score === '' ? null : Math.round(Number(score) * 100),
      feedback: text(data, 'feedback-' + question.id),
    }
  })
  if (await run({ type: 'grade:save', submissionId: model.id, revision: model.revision, grades })) {
    adjusting.value.clear()
    if (next) await router.push(gradeLink(next))
  }
}

async function reload() {
  if (await run({ type: 'page:reload', path: route.fullPath })) editor.value += 1
}
</script>

<template>
  <LiteNotice :notice="notice" :error="error" :issues="issues" />
  <p v-if="route.name === 'teacher-analytics'">
    <RouterLink :to="{ name: 'teacher-warnings', query: { class: warningGroup, from: from || undefined, to: to || undefined } }">学情预警</RouterLink>
  </p>
  <p v-if="route.name === 'teacher-analytics' && !demo">
    <RouterLink :to="{ name: 'teacher-exports', query: { kind: 'analytics', class: group || undefined, from: from || undefined, to: to || undefined } }">生成 Excel 工作簿</RouterLink>
  </p>
  <TeacherReports v-if="route.name === 'teacher-analytics' && !student" lite kind="analytics"
    :label="assignment ? '当前作业' : group || from || to ? '当前班级和发布日期筛选' : '全部班级和作业'"
    :filters="{ classId: group || undefined, assignmentId: assignment || undefined, fromDate: from || undefined, toDate: to || undefined }" />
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
      <p><label>班级 <select name="class" :value="group"><option value="">全部</option>
        <option v-for="item in model.classes" :key="item.id" :value="item.id">{{ item.text }}</option>
      </select></label></p>
      <p><label>姓名或账号 <input type="search" name="q" :value="term" maxlength="100"></label></p>
      <button>筛选答卷</button>
    </form>
    <TeacherReports lite kind="comments" :rows="model.rows.items" />
    <ul v-if="model.rows.items.length">
      <li v-for="item in model.rows.items" :key="item.assignmentId + ':' + item.studentId">
        {{ item.assignmentTitle }} · {{ item.studentName }}（{{ item.username }} · {{ item.classLabel }}） · {{ assignmentStates[item.status].label }}
        <span v-if="!item.id && item.confirmedCount">已提交 {{ item.confirmedCount }} / {{ item.questionCount }} 题</span>
        <template v-if="item.id">
          · {{ formatScore(item.totalScoreUnits) }} / {{ formatScore(item.maxScoreUnits) }} 分
          <RouterLink :to="gradeLink(item.id)">查看答卷</RouterLink>
        </template>
      </li>
    </ul>
    <p v-else>没有符合条件的答卷。</p>
    <LitePagination :rows="model.rows" />
  </template>
  <template v-else-if="'answers' in model">
    <h2>{{ model.studentName }} · {{ model.assignmentTitle }}</h2>
    <p>{{ model.username }} · {{ model.classLabel }} · {{ formatDate(model.submittedAt) }} 提交</p>
    <RouterLink v-if="model.previousId" :to="gradeLink(model.previousId)">上一份</RouterLink>
    <RouterLink v-if="model.nextId" :to="gradeLink(model.nextId)">下一份</RouterLink>
    <SubmissionComment lite :model="model" />
    <p>客观题 {{ formatScore(model.score.objectiveScoreUnits) }} / {{ formatScore(model.score.objectiveMaxUnits) }} 分</p>
    <p>总分 {{ formatScore(model.score.totalScoreUnits) }} / {{ formatScore(model.score.maxScoreUnits) }} 分</p>
    <form :key="model.id + ':' + editor + ':' + model.revision" @submit.prevent="grade($event, model)">
      <ol>
        <li v-for="(entry, index) in model.answers" :key="entry.question.id">
          <p><strong><LiteText :value="entry.question.content" /></strong></p>
          <template v-if="entry.question.type === 'programming' || entry.question.type === 'programming_full'">
            <LiteProgram v-if="entry.question.type === 'programming'" :question="entry.question" :value="entry.answer" :checks="entry.tests?.length ? undefined : entry.detail?.blanks" />
            <pre v-else>{{ entry.answer || '未作答' }}</pre>
            <p v-if="entry.detail?.unavailable && entry.scoreUnits == null">判题服务未能完成测试，本题暂未自动给分。请检查运行环境或人工评分。</p>
            <details v-if="entry.tests?.length">
              <summary>测试用例</summary>
              <ol>
                <li v-for="(test, number) in entry.tests" :key="number">
                  {{ programTestLabel(entry.detail?.tests[number]) }}
                  <p>输入：<LiteText :value="test.input || '（无）'" /></p>
                  <p>期望输出：<LiteText :value="test.output" /></p>
                  <p>实际输出：<LiteText :value="entry.detail?.tests[number]?.stdout ?? '未记录'" /></p>
                  <p v-if="entry.detail?.tests[number]?.stderr"><LiteText :value="entry.detail.tests[number]!.stderr!" /></p>
                  <p v-if="entry.detail?.tests[number]?.truncated">输出已截断</p>
                </li>
              </ol>
            </details>
          </template>
          <AnswerFeedback :entry="entry" lite teacher program-shown />
          <template v-if="canAdjustProgram(entry)">
            <p>{{ programScoreNote(entry) }}
              <button type="button" :disabled="pending" :aria-expanded="editing(entry)" @click="toggleAdjustment(entry.question.id)">
                {{ editing(entry) ? '取消调整' : '调整分数' }}
              </button>
            </p>
            <p v-if="entry.feedback && !editing(entry)">评语　{{ entry.feedback }}</p>
          </template>
          <template v-if="editing(entry)">
            <p><label>第 {{ index + 1 }} 题得分<br>
              <input type="number" min="0" :required="canAdjustProgram(entry)" :max="entry.question.maxScoreUnits / 100" step="0.01"
                :name="'score-' + entry.question.id" :value="entry.scoreUnits == null ? '' : entry.scoreUnits / 100">
            </label> / {{ formatScore(entry.question.maxScoreUnits) }} 分<span v-if="!canAdjustProgram(entry)">（留空表示待批改）</span></p>
            <p><label>第 {{ index + 1 }} 题评语<br>
              <textarea :name="'feedback-' + entry.question.id" :value="entry.feedback ?? ''" cols="25" rows="3" maxlength="4000"></textarea>
            </label></p>
          </template>
          <p v-else>得分：{{ formatScore(entry.scoreUnits) }} / {{ formatScore(entry.question.maxScoreUnits) }}</p>
        </li>
      </ol>
      <button v-if="code === 'GRADE_CONFLICT'" type="button" :disabled="pending" @click="reload">加载最新评分</button>
      <button v-else-if="model.answers.some(editing)" :disabled="pending">保存评分</button>
      <button v-if="model.nextId && code !== 'GRADE_CONFLICT' && model.answers.some(editing)" value="next" :disabled="pending">保存并批改下一份</button>
    </form>
    <AdoptedDraft v-if="model.draftVersionId" :key="model.id + ':' + model.revision" :version-id="model.draftVersionId" :submission-id="model.id" lite />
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
    <p v-if="queryMode === 'assignment' && assignment">
      <RouterLink :to="{ name: 'teacher-discussion', params: { id: assignment },
        query: { class: group || undefined, from: from || undefined, to: to || undefined, basis: 'submitted' } }"
        :target="demo ? undefined : '_blank'" rel="noopener">打开匿名讲评与作答分布</RouterLink>
    </p>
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
