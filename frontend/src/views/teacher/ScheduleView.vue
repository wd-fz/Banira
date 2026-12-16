<script setup lang="ts">
import { defineAsyncComponent, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { formatDeadline, formatDate, localDateTime, timeZoneLabel } from '../../app/format'
import type { Plan, ScheduleInput, SchedulePage } from '../../app/publications'
import { useUiController } from '../../app/controller'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import LitePagination from '../../lite/LitePagination.vue'
import EditorButton from './editor/EditorButton.vue'
import EditorField from './editor/EditorField.vue'

defineProps<{ model: SchedulePage; lite?: boolean }>()
const Pagination = defineAsyncComponent(() => import('../../ui/components/AppPagination.vue'))
const { page } = useQuery()
const { run, error, pending, issues } = useOperation()
const { demo } = useUiController()
const plan = ref<Plan>()
const input = ref<ScheduleInput>()
const state = { SCHEDULED: '等待发布', PUBLISHED: '已发布', CANCELLED: '已取消', FAILED: '待重新安排' }
const reasons: Record<string, string> = {
  NO_RECIPIENTS: '班级没有有效学生', SCHEDULE_DEADLINE_PASSED: '已超过截止时间',
  NOT_FOUND: '班级或作业版本已经失效', TEACHER_UNAVAILABLE: '教师账号已停用',
}

function edit(value?: Plan) {
  plan.value = value
  input.value = {
    title: value?.title ?? '', versionId: value?.versionId ?? '', classIds: [...(value?.classIds ?? [])],
    releaseAt: value?.state === 'SCHEDULED' ? localDateTime(value.releaseAt) : '',
    deadlineAt: value?.state === 'SCHEDULED' ? localDateTime(value.deadlineAt) : '',
  }
}

async function save() {
  if (!input.value) return
  const target = plan.value
  const result = await run(target
    ? { type: target.state === 'FAILED' ? 'schedule:retry' : 'schedule:edit', id: target.id, revision: target.revision, input: input.value }
    : { type: 'schedule:create', input: input.value })
  if (result) input.value = undefined
}

function change(item: Plan, command: 'schedule:publish' | 'schedule:cancel') {
  if (window.confirm(command === 'schedule:publish' ? '按当前班级名单立即发布？' : '取消这项发布计划？')) {
    void run({ type: command, id: item.id, revision: item.revision })
  }
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div><RouterLink :to="{ name: 'teacher-publish' }">发布作业</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">定时发布</h1>
      <p>到达发布时间后，按届时的班级名单发布。时间使用{{ timeZoneLabel() }}。</p>
    </div></header>
    <p v-if="demo">演示中可使用「立即发布」验证计划操作。</p>
    <div><EditorButton :lite="lite" :disabled="pending" primary @click="edit()">新建发布计划</EditorButton></div>
    <p v-if="error" role="alert">{{ error }}</p>
    <ul v-if="issues.length"><li v-for="(issue, index) in issues" :key="index">{{ issue.path }} · {{ issue.message }}</li></ul>
    <section v-if="input" class="surface-card stack">
      <h2>{{ plan ? '编辑发布计划' : '新建发布计划' }}</h2>
      <EditorField v-model="input.title" :lite="lite" label="发布标题（可留空）" :maxlength="160" :disabled="pending" />
      <EditorField v-model="input.versionId" :lite="lite" label="作业版本" :disabled="pending"
        :options="[{ id: '', text: '选择版本' }, ...model.versions]" />
      <fieldset :disabled="pending"><legend>目标班级</legend>
        <p v-for="item in model.classes" :key="item.id">
          <label><input v-model="input.classIds" type="checkbox" :value="item.id"> {{ item.text }}</label>
        </p>
      </fieldset>
      <EditorField v-model="input.releaseAt" :lite="lite" label="发布时间" type="datetime-local" :disabled="pending" />
      <p>截止时间可留空，默认无截止时间。</p>
      <EditorField v-model="input.deadlineAt" :lite="lite" label="截止时间" type="datetime-local" :disabled="pending" />
      <div class="button-row">
        <EditorButton :lite="lite" :disabled="pending" @click="input = undefined">返回</EditorButton>
        <EditorButton :lite="lite" primary :disabled="pending || !input.versionId || !input.classIds.length || !input.releaseAt"
          @click="save">保存计划</EditorButton>
      </div>
    </section>
    <p v-if="!model.plans.items.length">暂无发布计划。</p>
    <article v-for="item in model.plans.items" :key="item.id" class="surface-card stack">
      <h2>{{ item.title }}</h2>
      <p>{{ state[item.state] }} · 计划 {{ formatDate(item.releaseAt) }} · {{ formatDeadline(item.deadlineAt) }}</p>
      <p v-if="item.errorCode">{{ reasons[item.errorCode] ?? '任务暂时无法完成' }}</p>
      <p v-if="item.publishedAt">实际发布于 {{ formatDate(item.publishedAt) }}</p>
      <RouterLink v-if="item.assignmentId" :to="{ name: 'teacher-publication', params: { id: item.assignmentId } }">打开发布详情</RouterLink>
      <div v-else-if="item.state === 'SCHEDULED' || item.state === 'FAILED'" class="button-row">
        <EditorButton :lite="lite" :disabled="pending" @click="edit(item)">{{ item.state === 'FAILED' ? '重新安排' : '编辑' }}</EditorButton>
        <EditorButton v-if="item.state === 'SCHEDULED'" :lite="lite" :disabled="pending" @click="change(item, 'schedule:publish')">立即发布</EditorButton>
        <EditorButton v-if="item.state === 'SCHEDULED'" :lite="lite" :disabled="pending" @click="change(item, 'schedule:cancel')">取消计划</EditorButton>
      </div>
    </article>
    <LitePagination v-if="lite" :rows="model.plans" />
    <Pagination v-else :total="model.plans.total" :page="model.plans.page" :page-size="model.plans.pageSize" @page="page" />
  </div>
</template>
