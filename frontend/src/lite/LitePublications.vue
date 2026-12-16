<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import type { UiAction } from '../app/controller'
import { useUiController } from '../app/controller'
import { formatDeadline, formatDate, localDateTime, timeZoneLabel } from '../app/format'
import type { Publication, Publications, TeacherDashboard } from '../app/models'
import { useOperation } from '../app/useOperation'
import { useQuery } from '../app/useQuery'
import { fields, text } from './form'
import LiteNotice from './LiteNotice.vue'
import LitePagination from './LitePagination.vue'

const props = defineProps<{ model: Publication | Publications | TeacherDashboard }>()
const { demo } = useUiController()
const { run, pending, error, notice, issues } = useOperation()
const { field } = useQuery()
const version = field('version')
const publication = computed(() => 'id' in props.model ? props.model : undefined)
const countError = ref('')
const confirm = ref<Extract<UiAction, { type: 'publish:confirm' }>>()

async function preview(event: Event) {
  countError.value = ''
  const data = fields(event)
  const classIds = data.getAll('class').map(String)
  if (!classIds.length) {
    countError.value = '请选择至少一个班级。'
    return
  }
  const draft = { versionId: text(data, 'version'), classIds, deadlineLocal: text(data, 'deadline') }
  const result = await run({ type: 'publish:preview', ...draft })
  if (result?.audienceCount != null) confirm.value = { type: 'publish:confirm', expectedAudienceCount: result.audienceCount, ...draft }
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
    <ul>
      <li>班级 {{ model.counts.classes }}</li>
      <li>学生 {{ model.counts.students }}</li>
      <li>已发布 {{ model.counts.publications }}</li>
      <li>待批改 {{ model.counts.review }}</li>
    </ul>
    <h2>最近发布</h2>
  </template>
  <template v-if="'assignments' in model">
    <p><RouterLink :to="{ name: 'teacher-schedule' }">定时发布</RouterLink></p>
    <form :hidden="Boolean(confirm)" @submit.prevent="preview">
      <p><label>作业版本<br>
        <select name="version" required :value="version">
          <option value="">选择版本</option>
          <option v-for="item in model.versions" :key="item.id" :value="item.id">{{ item.text }}</option>
        </select>
      </label></p>
      <p><label>截止时间<br><input type="datetime-local" name="deadline"></label><br>留空则无截止时间 · {{ timeZoneLabel() }}</p>
      <fieldset>
        <legend>目标班级</legend>
        <p v-for="item in model.classes" :key="item.id">
          <label><input type="checkbox" name="class" :value="item.id"> {{ item.text }}</label>
        </p>
      </fieldset>
      <p><button :disabled="pending || !model.classes.length || !model.versions.length">预览发布</button></p>
    </form>
    <fieldset v-if="confirm">
      <legend>确认发布作业</legend>
      <p>作业将发布给 {{ confirm.expectedAudienceCount }} 名学生。</p>
      <button type="button" :disabled="pending || !confirm.expectedAudienceCount" @click="publish">确认发布</button>
      <button type="button" :disabled="pending" @click="confirm = undefined">返回修改</button>
    </fieldset>
    <h2>发布记录</h2>
  </template>
  <template v-if="'id' in model">
    <h2>{{ model.title }}</h2>
    <p>{{ model.classLabel }} · {{ formatDate(model.publishedAt) }} 发布</p>
    <p>已提交 {{ model.submittedCount }} / {{ model.audienceCount }} · 待批改 {{ model.reviewCount }}</p>
    <form @submit.prevent="deadline">
      <p><label>设置截止时间<br><input type="datetime-local" name="deadline" :value="localDateTime(model.deadlineAt)"></label><br>留空则无截止时间 · {{ timeZoneLabel() }}</p>
      <button :disabled="pending">更新截止时间</button>
    </form>
    <p><RouterLink :to="{ name: 'teacher-submissions', query: { assignment: model.id } }">查看提交</RouterLink>
      · <RouterLink :to="{ name: 'teacher-supplement', params: { id: model.id } }">补发学生</RouterLink></p>
    <p v-if="!demo"><RouterLink :to="{ name: 'teacher-exports', query: { kind: 'grades', assignment: model.id } }">导出成绩 Excel</RouterLink></p>
  </template>
  <template v-else>
    <ul v-if="('recent' in model ? model.recent : model.assignments.items).length">
      <li v-for="item in ('recent' in model ? model.recent : model.assignments.items)" :key="item.id">
        <RouterLink :to="{ name: 'teacher-publication', params: { id: item.id } }">{{ item.title }}</RouterLink>
        — {{ item.classLabel }}，已提交 {{ item.submittedCount }} / {{ item.audienceCount }}，{{ formatDeadline(item.deadlineAt) }}
      </li>
    </ul>
    <p v-else>暂无发布记录。</p>
    <LitePagination v-if="'assignments' in model" :rows="model.assignments" />
  </template>
</template>
