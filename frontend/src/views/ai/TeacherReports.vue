<script setup lang="ts">
import CheckField from '../../ui/components/CheckField.vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { aiStates, type ReportKind, type ReportList, type ReportPreview, type ReportScope, type TeacherReport } from '../../app/ai'
import { useUiController } from '../../app/controller'
import { formatDate, formatScore, questionTypes } from '../../app/format'
import type { SubmissionRow } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import EditorButton from '../teacher/editor/EditorButton.vue'
import EditorField from '../teacher/editor/EditorField.vue'

const props = defineProps<{ kind: ReportKind; lite?: boolean; rows?: SubmissionRow[]; filters?: ReportScope; label?: string }>()
const { demo } = useUiController()
const { error, pending, run, clear } = useOperation()
const title = computed(() => props.kind === 'analytics' ? 'AI 学情分析' : 'AI 批量评语')
const list = ref<ReportList>()
const open = ref(false)
const selected = ref<string[]>([])
const eligible = computed(() => (props.rows ?? []).filter((row): row is SubmissionRow & { id: string } =>
  Boolean(row.id && row.status === 'GRADED' && row.totalScoreUnits != null)))
const plan = computed(() => ({ kind: props.kind, scope: props.kind === 'comments'
  ? { submissionIds: selected.value } : props.filters ?? {} }))
const preview = ref<ReportPreview>()
const consent = ref(false)
const report = ref<TeacherReport>()
const comments = ref<{ submissionId: string; name: string; username: string; title: string; previous: string; comment: string; checked: boolean }[]>([])
const approved = computed(() => comments.value.filter(row => row.checked))
const saved = ref('')
const waiting = computed(() => report.value?.state === 'PENDING')
const scopeKey = computed(() => JSON.stringify([props.filters, props.rows?.map(r => r.id)]))
let timer = 0
let active = true

async function history(page = 1) {
  const result = await run({ type: 'ai:report-list', kind: props.kind, page })
  if (result?.reports) list.value = result.reports
}
onMounted(() => { if (!demo) void history() })
onUnmounted(() => { active = false; clearTimeout(timer) })
watch(scopeKey, () => {
  clearTimeout(timer)
  clear()
  selected.value = []
  report.value = undefined
  comments.value = []
  saved.value = ''
  preview.value = undefined
  consent.value = false
})
watch(selected, () => { preview.value = undefined; consent.value = false }, { deep: true })
function all() {
  selected.value = selected.value.length ? [] : eligible.value.slice(0, 20).map(row => row.id)
}
async function prepare() {
  saved.value = ''
  consent.value = false
  report.value = undefined
  const snapshot = JSON.stringify(plan.value)
  const result = await run({ type: 'ai:report-preview', input: plan.value })
  if (JSON.stringify(plan.value) === snapshot) preview.value = result?.reportPreview
}
function track(item: TeacherReport) {
  clearTimeout(timer)
  report.value = item
  comments.value = (item.comments ?? []).map(row => ({ ...row, comment: row.suggestion, checked: !row.previous }))
  if (active && item.state === 'PENDING') timer = window.setTimeout(() => check(item.id), 2200)
}
async function check(id: string) {
  if (!active) return
  if (pending.value) {
    if (waiting.value) timer = window.setTimeout(() => check(id), 2200)
    return
  }
  const currentScope = scopeKey.value
  saved.value = ''
  consent.value = false
  preview.value = undefined
  const result = await run({ type: 'ai:report-get', id })
  if (!result?.report || currentScope !== scopeKey.value) return
  const wasWaiting = waiting.value
  track(result.report)
  if (wasWaiting && !waiting.value) await history()
}
async function start() {
  if (!consent.value || !preview.value) return
  const currentScope = scopeKey.value
  const input = { ...plan.value, consent: true, previewRevision: preview.value.revision }
  const result = await run({ type: 'ai:report-start', input })
  consent.value = false
  preview.value = undefined
  if (result?.report) {
    if (currentScope === scopeKey.value) track(result.report)
    await history()
  }
}
async function cancel() {
  if (!report.value) return
  const result = await run({ type: 'ai:report-cancel', id: report.value.id })
  if (result?.report) {
    if (result.report.state === 'SUCCEEDED') await check(result.report.id)
    else track(result.report)
    await history()
  }
}
async function publish() {
  if (!report.value || !approved.value.length) return
  const count = approved.value.filter(row => row.previous).length
  if (!window.confirm('发布 ' + approved.value.length + ' 份答卷评语？' + (count ? '将覆盖 ' + count + ' 份已有评语。' : '') +
    '本批未勾选的建议不会发布。')) return
  const result = await run({ type: 'ai:report-publish', id: report.value.id,
    comments: approved.value.map(({ submissionId, comment }) => ({ submissionId, comment: comment.trim() })) })
  if (result) {
    saved.value = result.message ?? ''
    report.value = undefined
    selected.value = []
    await history()
  }
}
function skill(key: string) {
  const topic = preview.value?.labels[key]
  return topic ? key + '（' + topic + '）' : questionTypes[key as keyof typeof questionTypes] ?? key
}
</script>

<template>
  <section v-if="list?.enabled || list?.items.total" class="surface-card stack" :aria-label="title">
    <div class="section-heading">
      <div>
        <h2>{{ title }}</h2>
        <p class="muted">{{ kind === 'analytics' ? '用匿名统计生成讲评建议和下一课的练习思路。' : '按已评分答卷生成总评，确认后发布，不会修改成绩。' }}</p>
      </div>
      <EditorButton :lite="lite" :disabled="pending" @click="open = !open">{{ open ? '收起' : '展开' }}{{ title }}</EditorButton>
    </div>
    <template v-if="open">
      <template v-if="list.enabled && !waiting">
        <template v-if="kind === 'comments'">
          <div class="section-heading">
            <p>本页可选 {{ eligible.length }} 份，已选 {{ selected.length }} 份。一次最多 20 份。</p>
            <EditorButton :lite="lite" :disabled="pending || !eligible.length" @click="all">{{ selected.length ? '清空选择' : eligible.length > 20 ? '选择前 20 份' : '全选本页已评分答卷' }}</EditorButton>
          </div>
          <ul class="row-list">
            <li v-for="row in eligible" :key="row.id">
              <CheckField :lite="lite" v-model="selected" :value="row.id" :disabled="pending || (selected.length >= 20 && !selected.includes(row.id))">
                {{ row.studentName }}（{{ row.username }}） · {{ row.assignmentTitle }} · {{ formatScore(row.totalScoreUnits) }} / {{ formatScore(row.maxScoreUnits) }}
              </CheckField>
            </li>
          </ul>
        </template>
        <p v-else>分析范围 · {{ label || '当前筛选' }}</p>
        <div><EditorButton :lite="lite" :disabled="pending || (kind === 'comments' && !selected.length)" @click="prepare">预览发送内容</EditorButton></div>
        <section v-if="preview" class="stack" aria-label="匿名发送预览">
          <h3>本次将发送</h3>
          <p>模型只收到下列数字、题型和知识点代号。括号内的知识点名称仅在校内显示。空白题不计入知识点样本。</p>
          <template v-if="'papers' in preview.content">
            <div v-for="paper in preview.content.papers" :key="paper.index">
              <strong>答卷 {{ paper.index }} · 得分率 {{ paper.percent }}%</strong>
              <p v-for="row in paper.skills" :key="row.skill">{{ skill(row.skill) }} · {{ row.answers }} 次作答 · {{ row.percent }}%</p>
            </div>
          </template>
          <template v-else>
            <p>应交 {{ preview.content.expected }} · 已交 {{ preview.content.submitted }} · 已评分 {{ preview.content.graded }} · 平均得分率 {{ preview.content.averagePercent }}%</p>
            <ul><li v-for="row in preview.content.skills" :key="row.skill">{{ skill(row.skill) }} · {{ row.answers }} 次作答 · {{ row.percent }}%</li></ul>
          </template>
          <CheckField :lite="lite" v-model="consent" :disabled="pending">我已核对以上数据，同意发送给学校配置的模型</CheckField>
          <div><EditorButton :lite="lite" primary :disabled="pending || !consent" @click="start">{{ kind === 'analytics' ? '生成学情报告' : '生成评语草稿' }}</EditorButton></div>
        </section>
      </template>
      <p v-if="error" role="alert">{{ error }}</p>
      <p v-if="saved" role="status">{{ saved }}</p>
      <article v-if="report" class="stack">
        <h3>{{ formatDate(report.createdAt) }} · {{ report.state === 'ACCEPTED' ? '已发布所选评语' : aiStates[report.state] }}</h3>
        <div v-if="waiting" class="button-row">
          <EditorButton :lite="lite" :disabled="pending" @click="check(report.id)">刷新状态</EditorButton>
          <EditorButton :lite="lite" :disabled="pending" @click="cancel">取消生成</EditorButton>
        </div>
        <p v-if="report.state === 'FAILED'">{{ report.errorCode === 'AI_CONTEXT_DENIED' ? '成绩或范围有变化，请重新预览。' : '未收到有效建议，请检查服务后重试。' }}</p>
        <template v-if="report.text">
          <p><strong>报告范围 · {{ report.scopeLabel }}</strong></p>
          <p class="muted">基于生成时的成绩，数据变化后请重新生成。AI 建议仅供备课参考。</p>
          <p v-for="(line, i) in report.text.split('\n')" :key="i">{{ line }}</p>
        </template>
        <template v-if="report.state === 'SUCCEEDED' && comments.length">
          <p>请逐份核对，已有评语的答卷默认不勾选。每批只能发布一次。</p>
          <div v-for="row in comments" :key="row.submissionId" class="stack">
            <CheckField :lite="lite" v-model="row.checked" :disabled="pending">发布给 {{ row.name }}（{{ row.username }}） · {{ row.title }}</CheckField>
            <p v-if="row.previous">已有总评 · {{ row.previous }}</p>
            <EditorField v-model="row.comment" :lite="lite" :label="row.name + ' 的评语草稿'" :rows="3" :maxlength="600" :disabled="pending" />
          </div>
          <div class="button-row">
            <EditorButton :lite="lite" :disabled="pending" @click="comments.forEach(c => c.checked = !c.previous)">仅勾选尚无总评的答卷</EditorButton>
            <EditorButton :lite="lite" :disabled="pending" @click="comments.forEach(c => c.checked = false)">全部取消勾选</EditorButton>
            <EditorButton :lite="lite" primary :disabled="pending || !approved.length || approved.some(c => !c.comment.trim())" @click="publish">发布所选评语（{{ approved.length }}）</EditorButton>
          </div>
        </template>
        <p class="muted">生成记录保留至 {{ formatDate(report.expiresAt) }}，已发布的总评随答卷保存。</p>
        <div v-if="!waiting"><EditorButton :lite="lite" quiet @click="report = undefined; clear()">关闭结果</EditorButton></div>
      </article>
      <details v-if="list.items.total && !waiting">
        <summary>生成记录（{{ list.items.total }}）</summary>
        <ul class="row-list">
          <li v-for="entry in list.items.items" :key="entry.id">
            <span>{{ formatDate(entry.createdAt) }} · {{ entry.state === 'ACCEPTED' ? '已发布' : aiStates[entry.state] }} <template v-if="entry.count">· {{ entry.count }} 份</template></span>
            <EditorButton :lite="lite" :disabled="pending" @click="check(entry.id)">查看记录</EditorButton>
          </li>
        </ul>
        <div v-if="list.items.total > list.items.pageSize" class="button-row">
          <EditorButton :lite="lite" :disabled="pending || list.items.page === 1" @click="history(list.items.page - 1)">上一页记录</EditorButton>
          <EditorButton :lite="lite" :disabled="pending || list.items.page * list.items.pageSize >= list.items.total" @click="history(list.items.page + 1)">下一页记录</EditorButton>
        </div>
      </details>
    </template>
  </section>
</template>
