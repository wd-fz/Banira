<script setup lang="ts">
import { computed } from 'vue'
import { useUiController } from '../../app/controller'
import type { TeacherDashboard } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import AppButton from '../../ui/components/AppButton.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import TeacherMcp from '../../ui/components/TeacherMcp.vue'
import { useUiEngine } from '../../ui/engines'
import MaterialOverview from '../../ui/engines/md3e/TeacherOverview.vue'
import MiuixOverview from '../../ui/engines/miuix/TeacherOverview.vue'
import { reviewAction } from './dashboard'
import PublicationTable from './PublicationTable.vue'

const props = defineProps<{ model: TeacherDashboard }>()
const { viewer, mcp } = useUiController()
const { field, update } = useQuery()
const mcpMode = field('mcp')
const engine = useUiEngine()
const review = computed(() => reviewAction(props.model))
</script>

<template>
  <div class="page-stack">
    <component :is="engine.applied === 'miuix' ? MiuixOverview : MaterialOverview"
      :title="`你好，${viewer?.displayName ?? '老师'}`" :counts="model.counts" :review="review"
      :mcp="viewer?.role === 'teacher' && !!mcp" :expanded="!!mcpMode" @toggle="update({ mcp: mcpMode ? undefined : 'pending' })" />
    <!-- Keep credentials in the same live component when switching interface. -->
    <TeacherMcp v-if="mcpMode && viewer?.role === 'teacher' && mcp" :key="viewer.id + ':' + mcpMode"
      :client="mcp" :button="AppButton" :field="AppTextField" />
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
