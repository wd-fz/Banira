<script setup lang="ts">
import PublicationActions from './PublicationActions.vue'
import { ClipboardList } from '@lucide/vue'
import { ref, watch } from 'vue'
import { useUiController } from '../../app/controller'
import { formatDate, localDateTime, timeZoneLabel } from '../../app/format'
import type { Publication } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import StatCard from '../../ui/components/StatCard.vue'

const props = defineProps<{ model: Publication }>()
const { demo } = useUiController()
const deadlineLocal = ref('')
const { pending, error, notice, issues, run } = useOperation()
watch(() => props.model.deadlineAt, value => { deadlineLocal.value = localDateTime(value) }, { immediate: true })
</script>

<template>
  <div class="page-stack">
    <PageHeading :title="model.title" :description="`${model.classLabel} · 发布于 ${formatDate(model.publishedAt)}`"
      :back="{ to: { name: 'teacher-publish' }, label: '发布记录' }">
      <template v-if="!model.withdrawnAt" #actions>
        <AppButton v-if="!model.stoppedAt" :to="{ name: 'teacher-supplement', params: { id: model.id } }" variant="outlined">补发学生</AppButton>
        <AppButton v-if="!demo" :to="{ name: 'teacher-exports', query: { kind: 'grades', assignment: model.id } }" variant="outlined">导出成绩 Excel</AppButton>
        <AppButton :to="{ name: 'teacher-submissions', query: { assignment: model.id } }"><ClipboardList :size="18" aria-hidden="true" /> 查看提交</AppButton>
      </template>
    </PageHeading>
    <div class="stat-grid">
      <StatCard label="发布人数" :value="model.audienceCount" />
      <StatCard label="已提交" :value="model.submittedCount" tone="mint" />
      <StatCard label="待批改" :value="model.reviewCount" tone="gold" />
    </div>
    <PublicationActions :model="model" />
    <section v-if="!model.withdrawnAt && !model.stoppedAt" class="surface-card stack">
      <h2>设置截止时间</h2>
      <p class="muted">{{ model.deadlineAt ? formatDate(model.deadlineAt) + " 截止" : "无截止时间" }} · {{ timeZoneLabel() }}。{{ model.solutionPolicy === 'deadline' ? '公开答案前仅可延长截止时间。' : '留空可取消截止时间。' }}</p>
      <form class="controls" @submit.prevent="run({ type: 'publish:deadline', assignmentId: model.id, deadlineLocal })">
        <AppTextField v-model="deadlineLocal" label="新截止时间" :required="model.solutionPolicy === 'deadline'" type="datetime-local" :min="localDateTime(model.deadlineAt)" :disabled="pending" />
        <AppButton type="submit" :loading="pending">保存截止时间</AppButton>
      </form>
      <AppNotice :error="error" :notice="notice" :issues="issues" />
    </section>
  </div>
</template>
