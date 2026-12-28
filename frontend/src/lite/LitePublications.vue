<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import type { UiAction } from '../app/controller'
import { useUiController } from '../app/controller'
import { formatDeadline, formatDate, localDateTime, timeZoneLabel } from '../app/format'
import DeletedPublications from '../views/teacher/DeletedPublications.vue'
import PublicationActions from '../views/teacher/PublicationActions.vue'
import PublicationClasses from '../views/teacher/PublicationClasses.vue'
import PublicationRules from '../views/teacher/PublicationRules.vue'
import PublicationSummary from '../views/teacher/PublicationSummary.vue'
import type { Publication, Publications, PublicationPreview, SolutionPolicy, TeacherDashboard } from '../app/models'
import { useOperation } from '../app/useOperation'
import { useQuery } from '../app/useQuery'
import TeacherMcp from '../ui/components/TeacherMcp.vue'
import { fields, text } from './form'
import LiteNotice from './LiteNotice.vue'
import LitePagination from './LitePagination.vue'

const props = defineProps<{ model: Publication | Publications | TeacherDashboard }>()
const { demo, viewer, mcp } = useUiController()
const { run, pending, error, notice, issues } = useOperation()
const { field, update } = useQuery()
const deleted = field('deleted')
const trash = computed(() => 'assignments' in props.model && deleted.value === '1' ? props.model.assignments : undefined)
const mcpMode = field('mcp')
const version = field('version')
const publication = computed(() => 'id' in props.model ? props.model : undefined)
const classIds = ref<string[]>([])
const countError = ref('')
const policy = ref<SolutionPolicy>('question')
const retry = ref(false)
const deadlineLocal = ref('')
const snapshot = ref<PublicationPreview>()
const confirm = ref<Extract<UiAction, { type: 'publish:confirm' }>>()

async function preview(event: Event) {
  countError.value = ''
  const data = fields(event)
  if (!classIds.value.length) {
    countError.value = '请选择至少一个班级。'
    return
  }
  const draft = { versionId: text(data, 'version'), classIds: [...classIds.value], deadlineLocal: deadlineLocal.value,
    title: text(data, 'title').trim(), solutionPolicy: policy.value, allowRetry: retry.value }
  const result = await run({ type: 'publish:preview', ...draft })
  if (result?.publicationPreview) {
    snapshot.value = result.publicationPreview
    confirm.value = { type: 'publish:confirm', expectedAudienceCount: snapshot.value.audienceCount, ...draft }
  }
}

async function publish() {
  if (confirm.value && await run(confirm.value)) confirm.value = undefined
}

function deadline(event: Event) {
  if (publication.value) void run({
    type: 'publish:deadline', assignmentId: publication.value.id, deadlineLocal: text(fields(event), 'deadline'),
  })
}
</script>

<template>
  <LiteNotice :error="countError || error" :notice="notice" :issues="issues" />
  <template v-if="'counts' in model">
    <template v-if="viewer?.role === 'teacher' && mcp">
      <button type="button" :aria-expanded="!!mcpMode" :aria-controls="mcpMode ? 'teacher-mcp' : undefined"
        @click="update({ mcp: mcpMode ? undefined : 'pending' })">{{ mcpMode ? '收起 MCP 服务' : 'MCP 服务' }}</button>
      <TeacherMcp v-if="mcpMode" :key="viewer.id + ':' + mcpMode" :client="mcp" />
    </template>
    <ul>
      <li>班级 {{ model.counts.classes }}</li>
      <li>学生 {{ model.counts.students }}</li>
      <li>已发布 {{ model.counts.publications }}</li>
      <li>待批改 {{ model.counts.review }}</li>
    </ul>
    <h2>最近发布</h2>
  </template>
  <DeletedPublications v-if="trash" :rows="trash" lite />
  <template v-else-if="'assignments' in model">
    <p>
      <RouterLink :to="{ name: 'teacher-schedule' }">定时发布</RouterLink>
      <RouterLink :to="{ name: 'teacher-publish', query: { deleted: '1' } }">回收站</RouterLink>
    </p>
    <form :hidden="Boolean(confirm)" @submit.prevent="preview">
      <p><label>作业版本<br>
        <select name="version" required :value="version">
          <option value="">选择版本</option>
          <option v-for="item in model.versions" :key="item.id" :value="item.id">{{ item.text }}</option>
        </select>
      </label></p>
      <p><label>作业显示名称（可留空）<br><input name="title" maxlength="160"></label></p>
      <p><label>截止时间<br><input v-model="deadlineLocal" type="datetime-local" name="deadline"></label><br>留空则无截止时间 · {{ timeZoneLabel() }}</p>
      <PublicationRules v-model:policy="policy" v-model:retry="retry" :deadline="deadlineLocal" :disabled="pending" lite />
      <PublicationClasses v-model="classIds" :classes="model.classes" :disabled="pending" @update:model-value="countError = ''" />
      <p><button :disabled="pending || !model.classes.length || !model.versions.length">预览发布</button></p>
    </form>
    <fieldset v-if="confirm">
      <legend>确认发布作业</legend>
      <PublicationSummary v-if="snapshot" :preview="snapshot" />
      <button type="button" :disabled="pending || !confirm.expectedAudienceCount" @click="publish">确认发布</button>
      <button type="button" :disabled="pending" @click="confirm = undefined">返回修改</button>
    </fieldset>
    <h2>发布记录</h2>
  </template>
  <template v-if="'id' in model">
    <h2>{{ model.title }}</h2>
    <p>{{ model.classLabel }} · {{ formatDate(model.publishedAt) }} 发布</p>
    <p>已提交 {{ model.submittedCount }} / {{ model.audienceCount }} · 待批改 {{ model.reviewCount }}</p>
    <PublicationActions :model="model" lite />
    <form v-if="!model.withdrawnAt && !model.stoppedAt" @submit.prevent="deadline">
      <p><label>设置截止时间<br><input type="datetime-local" name="deadline" :value="localDateTime(model.deadlineAt)" :required="model.solutionPolicy === 'deadline'"></label><br>{{ model.solutionPolicy === 'deadline' ? '必填，到期公开答案' : '留空则无截止时间' }} · {{ timeZoneLabel() }}</p>
      <button :disabled="pending">更新截止时间</button>
    </form>
    <p v-if="!model.withdrawnAt"><RouterLink :to="{ name: 'teacher-submissions', query: { assignment: model.id } }">查看提交</RouterLink>
      <RouterLink v-if="!model.stoppedAt" :to="{ name: 'teacher-supplement', params: { id: model.id } }">补发学生</RouterLink></p>
    <p v-if="!demo && !model.withdrawnAt"><RouterLink :to="{ name: 'teacher-exports', query: { kind: 'grades', assignment: model.id } }">导出成绩 Excel</RouterLink></p>
  </template>
  <template v-else-if="!trash">
    <ul v-if="('recent' in model ? model.recent : model.assignments.items).length">
      <li v-for="item in ('recent' in model ? model.recent : model.assignments.items)" :key="item.id">
        <RouterLink :to="{ name: 'teacher-publication', params: { id: item.id } }">{{ item.title }}</RouterLink>
        <strong v-if="item.withdrawnAt">已撤回</strong><strong v-else-if="item.stoppedAt">已停止收题</strong>
        — {{ item.classLabel }}，已提交 {{ item.submittedCount }} / {{ item.audienceCount }}，{{ formatDeadline(item.deadlineAt) }}
      </li>
    </ul>
    <p v-else>暂无发布记录。</p>
    <LitePagination v-if="'assignments' in model" :rows="model.assignments" />
  </template>
</template>
