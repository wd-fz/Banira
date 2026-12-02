<script setup lang="ts">
import { ClipboardCheck, Files, Send, UserRound, Users } from '@lucide/vue'
import { useUiController } from '../../app/controller'
import type { TeacherDashboard } from '../../app/models'
import AppButton from '../../ui/components/AppButton.vue'
import HeroBanner from '../../ui/components/HeroBanner.vue'
import StatCard from '../../ui/components/StatCard.vue'
import PublicationTable from './PublicationTable.vue'

defineProps<{ model: TeacherDashboard }>()
const { viewer } = useUiController()
</script>

<template>
  <div class="page-stack">
    <HeroBanner :title="`你好，${viewer?.displayName ?? '老师'}`"
      :description="model.counts.review ? `还有 ${model.counts.review} 份答卷待批改` : '当前没有待批改的答卷。'">
      <div class="button-row">
        <AppButton :to="{ name: 'teacher-publish' }" data-page-motion="sheet"><Send :size="18" aria-hidden="true" /> 发布作业</AppButton>
        <AppButton v-if="model.counts.review" variant="tonal" :to="{ name: 'teacher-submissions', query: { status: 'PENDING_REVIEW' } }">查看待批改</AppButton>
      </div>
    </HeroBanner>
    <section class="stat-overview" aria-label="教学概况">
      <div class="stat-grid four">
        <StatCard label="班级" :value="model.counts.classes" :icon="Users" explanation="你管理的使用中班级数。" />
        <StatCard label="学生" :value="model.counts.students" :icon="UserRound" tone="blue" explanation="使用中班级内已启用的学生人数，跨班只计一次。" />
        <StatCard label="发布作业" :value="model.counts.publications" :icon="Files" tone="mint" explanation="你已向班级发布的作业数。" />
        <StatCard label="待批改答卷" :value="model.counts.review" :icon="ClipboardCheck" tone="gold" explanation="已交卷，仍需你批改的答卷。" />
      </div>
      <p class="stat-hint">翻转卡片即可查看说明</p>
    </section>
    <section class="section-stack">
      <div class="section-heading"><h2>近期发布</h2><AppButton variant="text" :to="{ name: 'teacher-publish' }">全部发布记录</AppButton></div>
      <PublicationTable :rows="{ items: model.recent, page: 1, pageSize: Math.max(1, model.recent.length), total: model.recent.length }" />
    </section>
  </div>
</template>
