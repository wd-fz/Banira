<script setup lang="ts">
import { ChevronUp, Plug } from '@lucide/vue'
import { computed } from 'vue'
import { useUiController } from '../../app/controller'
import type { TeacherDashboard } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppButton from '../../ui/components/AppButton.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import TeacherMcp from '../../ui/components/TeacherMcp.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import PublicationTable from './PublicationTable.vue'

const props = defineProps<{ model: TeacherDashboard }>()
const { viewer, mcp } = useUiController()
const { field, update } = useQuery()
const mcpMode = field('mcp')
const summary = computed(() => {
  const { classes, students, publications } = props.model.counts
  return classes ? `${classes} 个班级，${students} 名学生，已发布 ${publications} 份作业。` : '先在“班级管理”新建班级并添加学生，再发布作业。'
})
const waiting = computed(() => props.model.recent.filter(item => item.reviewCount).slice(0, 3))
</script>

<template>
  <div class="page-stack">
    <PageHeading :title="`你好，${viewer?.displayName ?? '老师'}`" :description="summary">
      <template #actions>
        <AppButton v-if="viewer?.role === 'teacher' && mcp" variant="tonal" :aria-expanded="!!mcpMode"
          :aria-controls="mcpMode ? 'teacher-mcp' : undefined" @click="update({ mcp: mcpMode ? undefined : 'pending' })">
          <component :is="mcpMode ? ChevronUp : Plug" :size="18" aria-hidden="true" /> MCP 服务
        </AppButton>
        <AppButton :variant="model.counts.review ? 'outlined' : 'filled'" :to="{ name: 'teacher-publish' }" data-page-motion="sheet">发布作业</AppButton>
      </template>
    </PageHeading>
    <TeacherMcp v-if="mcpMode && viewer?.role === 'teacher' && mcp" :key="viewer.id + ':' + mcpMode"
      :client="mcp" :button="AppButton" :field="AppTextField" />
    <section v-if="model.counts.review" class="surface-card lead-card" aria-labelledby="review-title">
      <div class="lead-copy">
        <h2 id="review-title">{{ model.counts.review }} 份答卷待批改</h2>
        <p v-if="waiting.length" class="lead-meta"><span v-for="item in waiting" :key="item.id">{{ item.title }} {{ item.reviewCount }} 份</span></p>
      </div>
      <AppButton size="md" :to="{ name: 'teacher-submissions', query: { status: 'PENDING_REVIEW' } }">查看待批改</AppButton>
    </section>
    <section class="section-stack">
      <div class="section-heading"><h2>近期发布</h2><AppButton variant="text" :to="{ name: 'teacher-publish' }">全部发布记录</AppButton></div>
      <PublicationTable :rows="{ items: model.recent, page: 1, pageSize: Math.max(1, model.recent.length), total: model.recent.length }" />
    </section>
  </div>
</template>

<style>
.teacher-mcp { overflow-wrap: anywhere; }
.teacher-mcp :is(summary, label) { cursor: pointer; }
.teacher-mcp summary { padding-block: .55rem; font-weight: 600; }
.teacher-mcp .actions { display: flex; gap: .65rem; align-items: center; flex-wrap: wrap; }
.teacher-mcp .mcp-tools { display: grid; gap: .8rem; padding-block: .7rem; grid-template-columns: repeat(auto-fit, minmax(min(100%, 19rem), 1fr)); }
.teacher-mcp :is(textarea, pre) { width: 100%; max-height: 20rem; overflow: auto; white-space: pre-wrap; }
.teacher-mcp :is(label > :is(select, input:not([type="checkbox"])), textarea) {
  width: 100%; border: 1px solid var(--app-outline); border-radius: var(--app-radius-row); padding: .55rem .8rem; color: inherit; background: var(--app-paper);
}
.teacher-mcp label > :is(select, input:not([type="checkbox"])) { min-height: 44px; }
.teacher-mcp label:has(> :is(select, input:not([type="checkbox"]))) { display: grid; gap: .35rem; max-width: 24rem; font-size: .9rem; font-weight: 600; }
.teacher-mcp article { padding-block: .8rem; }
</style>
