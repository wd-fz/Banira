<script setup lang="ts">
import { defineAsyncComponent, ref } from 'vue'
import { RouterLink } from 'vue-router'
import LiteClasses from '../../lite/LitePublicationClasses.vue'
import PublicationRules from './PublicationRules.vue'
import PublicationSummary from './PublicationSummary.vue'
import type { PublicationPreview } from '../../app/models'
import { disclosureLabel, formatDeadline, formatDate, localDateTime, timeZoneLabel } from '../../app/format'
import type { Plan, ScheduleInput, SchedulePage } from '../../app/publications'
import { useUiController } from '../../app/controller'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import LitePagination from '../../lite/LitePagination.vue'
import EditorButton from './editor/EditorButton.vue'
import EditorField from './editor/EditorField.vue'
import IssueList from '../../ui/components/IssueList.vue'

defineProps<{ model: SchedulePage; lite?: boolean }>()
const StyledClasses = defineAsyncComponent(() => import('../../ui/components/PublicationClasses.vue'))
const Pagination = defineAsyncComponent(() => import('../../ui/components/AppPagination.vue'))
const { page } = useQuery()
const { run, error, pending, issues } = useOperation()
const { demo } = useUiController()
const plan = ref<Plan>()
const preview = ref<PublicationPreview>()
const immediate = ref<Plan>()
const input = ref<ScheduleInput>()
const state = { SCHEDULED: '等待发布', PUBLISHED: '已发布', CANCELLED: '已取消', FAILED: '待重新安排' }
const tones = { SCHEDULED: 'primary', PUBLISHED: 'success', CANCELLED: undefined, FAILED: 'error' }
const reasons: Record<string, string> = {
  NO_RECIPIENTS: '班级没有有效学生', SCHEDULE_DEADLINE_PASSED: '已超过截止时间',
  NOT_FOUND: '班级或作业版本已经失效', TEACHER_UNAVAILABLE: '教师账号已停用',
}

function edit(value?: Plan) {
  preview.value = undefined
  immediate.value = undefined
  plan.value = value
  input.value = {
    solutionPolicy: value?.solutionPolicy ?? 'question', allowRetry: value?.allowRetry ?? false,
    title: value?.title ?? '', versionId: value?.versionId ?? '', classIds: [...(value?.classIds ?? [])],
    releaseAt: value?.state === 'SCHEDULED' ? localDateTime(value.releaseAt) : '',
    deadlineAt: value?.deadlineAt ? localDateTime(value.deadlineAt) : '',
  }
}

async function check(item?: Plan) {
  const data = item ?? input.value
  if (!data) return
  const { title, versionId, classIds, solutionPolicy, allowRetry } = data
  const result = await run({ type: 'publish:preview', title, versionId, classIds, solutionPolicy, allowRetry,
    deadlineLocal: item ? localDateTime(item.deadlineAt) : input.value!.deadlineAt })
  if (result?.publicationPreview) {
    immediate.value = item
    preview.value = result.publicationPreview
  }
}

async function save() {
  if (immediate.value) {
    if (await run({ type: 'schedule:publish', id: immediate.value.id, revision: immediate.value.revision })) {
      immediate.value = undefined
      preview.value = undefined
    }
    return
  }
  if (!input.value) return
  const target = plan.value
  const result = await run(target
    ? { type: target.state === 'FAILED' ? 'schedule:retry' : 'schedule:edit', id: target.id, revision: target.revision, input: input.value }
    : { type: 'schedule:create', input: input.value })
  if (result) input.value = preview.value = undefined
}

function cancel(item: Plan) {
  if (window.confirm('取消发布计划“' + item.title + '”？')) {
    void run({ type: 'schedule:cancel', id: item.id, revision: item.revision })
  }
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading">
      <div>
        <RouterLink class="back-link" :to="{ name: 'teacher-publish' }">发布作业</RouterLink>
        <h1 v-if="!lite" id="page-title" tabindex="-1">定时发布</h1>
        <p>到达发布时间后，按届时的班级名单发布。时间使用{{ timeZoneLabel() }}。</p>
        <p v-if="demo">演示中可使用「立即发布」验证计划操作。</p>
      </div>
      <EditorButton :lite="lite" :disabled="pending" primary @click="edit()">新建发布计划</EditorButton>
    </header>
    <p v-if="error" role="alert">{{ error }}</p>
    <IssueList :issues="issues" />
    <section v-if="preview" class="surface-card stack" aria-label="核对发布计划">
      <h2>{{ immediate ? '确认立即发布' : '确认保存计划' }}</h2>
      <p v-if="input && !immediate">计划于 {{ input.releaseAt.replace('T', ' ') }} 发布</p>
      <PublicationSummary :preview="preview" :scheduled="!immediate" />
      <div class="button-row">
        <EditorButton :lite="lite" primary :disabled="pending || Boolean(immediate && !preview.audienceCount)" @click="save">{{ immediate ? '确认发布' : '确认保存' }}</EditorButton>
        <EditorButton :lite="lite" quiet :disabled="pending" @click="preview = undefined; immediate = undefined">返回</EditorButton>
      </div>
    </section>
    <section v-else-if="input" class="surface-card stack">
      <h2>{{ plan ? '编辑发布计划' : '新建发布计划' }}</h2>
      <div class="form-grid">
        <EditorField v-model="input.versionId" :lite="lite" label="作业版本" :disabled="pending"
          :options="[{ id: '', text: '选择版本' }, ...model.versions]" />
        <EditorField v-model="input.title" :lite="lite" label="发布标题（可留空）" :maxlength="160" :disabled="pending" />
      </div>
      <component :is="lite ? LiteClasses : StyledClasses" v-model="input.classIds" :classes="model.classes" :disabled="pending" />
      <div class="form-grid">
        <EditorField v-model="input.releaseAt" :lite="lite" label="发布时间" type="datetime-local" :disabled="pending" />
        <EditorField v-model="input.deadlineAt" :lite="lite" label="截止时间（可留空）" type="datetime-local" :disabled="pending" />
      </div>
      <PublicationRules v-model:policy="input.solutionPolicy" v-model:retry="input.allowRetry" :deadline="input.deadlineAt" :disabled="pending" :lite="lite" />
      <div class="button-row">
        <EditorButton :lite="lite" primary :disabled="pending || !input.versionId || !input.classIds.length || !input.releaseAt"
          @click="check()">保存计划</EditorButton>
        <EditorButton :lite="lite" quiet :disabled="pending" @click="input = undefined">返回</EditorButton>
      </div>
    </section>
    <p v-if="!model.plans.items.length" class="surface-card empty-note">暂无发布计划。</p>
    <section v-else class="surface-card">
      <ul class="row-list">
        <li v-for="item in model.plans.items" :key="item.id">
          <div class="row-main">
            <strong>{{ item.title }}</strong>{{ ' ' }}
            <span class="row-meta">计划 {{ formatDate(item.releaseAt) }} · {{ formatDeadline(item.deadlineAt) }}
              <template v-if="item.publishedAt"> · 实际发布于 {{ formatDate(item.publishedAt) }}</template></span>{{ ' ' }}
            <span class="row-meta">{{ disclosureLabel(item.solutionPolicy) }}{{ item.allowRetry ? ' · 允许再试一次' : '' }}</span>{{ ' ' }}
            <span v-if="item.errorCode">{{ reasons[item.errorCode] ?? '任务暂时无法完成' }}</span>
          </div>
          <span class="app-chip ui-chip" :data-tone="tones[item.state]">{{ state[item.state] }}</span>
          <RouterLink v-if="item.assignmentId" :to="{ name: 'teacher-publication', params: { id: item.assignmentId } }">打开发布详情</RouterLink>
          <div v-else-if="item.state === 'SCHEDULED' || item.state === 'FAILED'" class="row-actions">
            <EditorButton :lite="lite" :disabled="pending" @click="edit(item)">{{ item.state === 'FAILED' ? '重新安排' : '编辑' }}</EditorButton>
            <EditorButton v-if="item.state === 'SCHEDULED'" :lite="lite" :disabled="pending" @click="check(item)">立即发布</EditorButton>
            <EditorButton v-if="item.state === 'SCHEDULED'" :lite="lite" quiet :disabled="pending" @click="cancel(item)">取消计划</EditorButton>
          </div>
        </li>
      </ul>
    </section>
    <LitePagination v-if="lite" :rows="model.plans" />
    <Pagination v-else :total="model.plans.total" :page="model.plans.page" :page-size="model.plans.pageSize" @page="page" />
  </div>
</template>
