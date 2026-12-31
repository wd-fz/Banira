<script setup lang="ts">
import CheckField from '../../ui/components/CheckField.vue'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useUiController } from '../../app/controller'
import { issueText } from '../../app/format'
import type { SpreadsheetPreview } from '../../app/publications'
import { useOperation } from '../../app/useOperation'
import BusinessDownload from '../../ui/components/BusinessDownload.vue'
import EditorButton from './editor/EditorButton.vue'

defineProps<{ lite?: boolean }>()
const controller = useUiController()
const { run, clear, pending, error, issues, code } = useOperation(controller)
const panel = ref<HTMLDetailsElement>()
const input = ref<HTMLInputElement>()
const file = ref<File>()
const report = ref<SpreadsheetPreview>()
const school = computed(() => report.value?.school)
const running = computed(() => school.value?.state === 'RUNNING')
const partial = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
let disposed = false

function choose() {
  clear()
  file.value = input.value?.files?.[0]
  report.value = undefined
  partial.value = false
}

async function preview() {
  if (!file.value) return
  partial.value = false
  report.value = (await run({ type: 'excel:preview', file: file.value, kind: 'school-students' }))?.spreadsheet
}

function schedule() {
  clearTimeout(timer)
  if (!disposed && running.value) timer = setTimeout(() => void progress(report.value?.id), 3000)
}

async function progress(id?: string) {
  const result = await run({ type: 'excel:school-status', id })
  if (!result) {
    if (code.value === 'NOT_FOUND') report.value = undefined
    return
  }
  report.value = result.spreadsheet
  if (panel.value && !id && running.value) panel.value.open = true
  schedule()
}

async function commit() {
  if (!report.value || school.value?.state !== 'PREVIEW') return
  const result = await run({ type: 'excel:commit', id: report.value.id, validRowsOnly: partial.value })
  if (!result?.spreadsheet) return
  report.value = result.spreadsheet
  if (input.value) input.value.value = ''
  file.value = undefined
  schedule()
}

onMounted(() => { if (!controller.demo) void progress() })
onUnmounted(() => {
  disposed = true
  clearTimeout(timer)
})
</script>

<template>
  <details v-if="!controller.demo" ref="panel" class="surface-card school-import">
    <summary>
      全校学生导入<span v-if="running"> · 正在导入 {{ school?.processed }} / {{ report?.validCount }}</span>
      <span v-else-if="school?.state === 'COMPLETED'"> · 已导入 {{ report?.validCount }} 人</span>
      <span v-else-if="school?.state === 'FAILED'"> · 导入失败，展开查看原因</span>
    </summary>
    <div class="stack">
      <p>按 <strong>年级、班级、姓名、学号</strong> 四列填写。按年级和班级匹配当前教师的班级，缺少的班级会自动创建。已有账号不会被覆盖。</p>
      <p>学生用学号和初始密码 <strong>123456</strong> 登录，无需强制改密。初始密码相同，建议提醒学生尽快自行修改。</p>
      <div><BusinessDownload path="/teacher/import-templates/school-students">下载全校学生 Excel 模板</BusinessDownload></div>
      <template v-if="!running">
        <label class="app-field">全校学生名单
          <input ref="input" type="file" accept=".xlsx,.csv" :disabled="pending" @change="choose">
        </label>
        <p class="muted">支持单表 Excel（.xlsx）和 UTF-8 CSV，单次最多 10,000 人、4 MiB。请将学号列设为文本，保留开头的零。</p>
        <div><EditorButton :lite="lite" :disabled="!file || pending" @click="preview">预览全校名单</EditorButton></div>
      </template>
      <div v-if="error" role="alert">
        <p>{{ error }}</p>
        <p v-for="issue in issues" :key="issue.path">{{ issueText(issue) }}</p>
        <EditorButton v-if="running" :lite="lite" :disabled="pending" @click="progress(report?.id)">重新查询进度</EditorButton>
      </div>
      <template v-if="report && school">
        <div v-if="running" role="status">
          <progress :value="school.processed" :max="report.validCount" aria-label="账号准备进度" />
          <p>正在准备账号，已处理 {{ school.processed }} / {{ report.validCount }} 人。全部准备好后统一导入，可离开页面，稍后回班级管理查看。</p>
        </div>
        <p v-else-if="school.state === 'FAILED'" role="alert">{{ school.error }}</p>
        <p v-else-if="school.state === 'COMPLETED'" role="status">
          已导入 {{ report.validCount }} 名学生，涉及 {{ school.classCount }} 个班级，其中新建 {{ school.newClassCount }} 个。
        </p>
        <p v-else role="status">
          有效 {{ report.validCount }} 人，涉及 {{ school.classCount }} 个班级，将新建 {{ school.newClassCount }} 个班级。
        </p>
        <div v-if="report.errorCount">
          <p>发现 {{ report.errorCount }} 条错误。<BusinessDownload :path="'/teacher/imports/' + report.id + '/errors'">下载错误报告</BusinessDownload></p>
          <ul v-if="school.state === 'PREVIEW'">
            <li v-for="issue in report.issues" :key="issue.path">{{ issueText(issue) }}</li>
          </ul>
        </div>
        <template v-if="school.state === 'PREVIEW' && report.validCount">
          <CheckField v-if="report.errorCount" :lite="lite" v-model="partial">仅导入有效行</CheckField>
          <div><EditorButton primary :lite="lite" :disabled="pending || Boolean(report.errorCount && !partial)" @click="commit">确认导入全校学生</EditorButton></div>
        </template>
      </template>
    </div>
  </details>
</template>
