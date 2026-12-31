<script setup lang="ts">
import { ClipboardCheck, Plug, Send } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import type { TeacherOverviewProps } from '../../../views/teacher/dashboard'
import PageHeading from '../../components/PageHeading.vue'
import { useMiuix } from '..'

defineProps<TeacherOverviewProps>()
const emit = defineEmits<{ toggle: [] }>()
const { IconArrowRight, MiuixBasicComponent, MiuixCard, MiuixArrowPreference } = useMiuix()
</script>

<template>
  <PageHeading :title="title" />
  <MiuixCard class="mx-dashboard">
    <div v-if="!expanded" class="mx-totals">
      <RouterLink :to="{ name: 'teacher-classes' }"><strong>{{ counts.classes }}</strong>班级</RouterLink>
      <RouterLink :to="{ name: 'teacher-analytics' }" :aria-label="`${counts.students} 名学生`"><strong>{{ counts.students }}</strong>学生</RouterLink>
      <RouterLink :to="{ name: 'teacher-publish' }"><strong>{{ counts.publications }}</strong>已发布</RouterLink>
    </div>
    <p v-if="!counts.classes && !expanded" class="mx-start">先在“班级管理”新建班级并添加学生，再发布作业。</p>
    <RouterLink v-if="!expanded" class="mx-shortcut" :to="{ name: 'teacher-publish' }" data-page-motion="sheet">
      <MiuixBasicComponent title="发布作业">
        <template #start><span class="mx-icon"><Send :size="18" aria-hidden="true" /></span></template>
        <template #end><IconArrowRight aria-hidden="true" /></template>
      </MiuixBasicComponent>
    </RouterLink>
    <RouterLink v-if="!expanded" class="mx-shortcut" :to="review.to">
      <MiuixBasicComponent :title="review.label" :summary="review.waiting.map(row => row.title + ' ' + row.reviewCount + ' 份').join('、') || undefined">
        <template #start><span class="mx-icon mx-review-icon"><ClipboardCheck :size="19" aria-hidden="true" /></span></template>
        <template #end><span v-if="counts.review">{{ counts.review }} 份</span><IconArrowRight aria-hidden="true" /></template>
      </MiuixBasicComponent>
    </RouterLink>
    <MiuixArrowPreference v-if="mcp" class="mx-mcp" title="MCP 服务" aria-label="MCP 服务" :aria-expanded="expanded" :aria-controls="expanded ? 'teacher-mcp' : undefined"
      :summary="expanded ? `${counts.classes} 个班级 · ${counts.students} 名学生` : undefined"
      :hold-down="expanded" @click="emit('toggle')">
      <template #start><span class="mx-icon mx-plug"><Plug :size="19" aria-hidden="true" /></span></template>
    </MiuixArrowPreference>
  </MiuixCard>
</template>

<style scoped>
.mx-dashboard { --m-radius-md: 20px; }
.mx-totals { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); padding: 20px 4px; }
.mx-totals a { color: var(--app-muted); text-decoration: none; text-align: center; font-size: .87rem; }
.mx-totals a + a { border-left: 1px solid var(--app-border); }
.mx-totals strong { display: block; color: var(--app-on-surface); line-height: 1.35; font-weight: 540; font-size: 1.87rem; }
.mx-totals a:hover strong { color: var(--app-primary); }
.mx-start { padding: 0 20px .85rem; color: var(--app-muted); }
.mx-dashboard .mx-shortcut { display: block; color: var(--app-on-surface); text-decoration: none; }
.mx-shortcut:hover { background: var(--app-surface-low); }
.mx-shortcut:focus-visible { outline-offset: -3px; }
.mx-shortcut, .mx-mcp { position: relative; }
.mx-shortcut::before, .mx-mcp:not(:first-child)::before { content: ''; position: absolute; inset: 0 20px auto 68px; height: 1px; background: var(--app-border); }
.mx-totals + .mx-shortcut::before, .mx-start + .mx-shortcut::before { left: 20px; }
.mx-icon { display: grid; place-items: center; width: 36px; height: 36px; border-radius: 12px; color: var(--app-on-primary); background: var(--app-primary); }
.mx-review-icon { color: var(--app-on-mint); background: var(--app-mint); }
.mx-plug { color: var(--app-on-secondary-container); background: var(--app-secondary-container); }
.mx-shortcut :deep(.m-basic-component__end) { gap: 8px; color: var(--app-muted); }
.mx-mcp[aria-expanded=true] :deep(.m-arrow-preference__chevron) { transform: rotate(90deg); }
</style>
