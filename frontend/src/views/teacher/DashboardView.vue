<script setup lang="ts">
import { computed } from 'vue'
import { useUiController } from '../../app/controller'
import type { TeacherDashboard } from '../../app/models'
import AppButton from '../../ui/components/AppButton.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import PublicationTable from './PublicationTable.vue'

const props = defineProps<{ model: TeacherDashboard }>()
const { viewer } = useUiController()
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
        <AppButton :variant="model.counts.review ? 'outlined' : 'filled'" :to="{ name: 'teacher-publish' }" data-page-motion="sheet">发布作业</AppButton>
      </template>
    </PageHeading>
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
