<script setup lang="ts">
import { MCard, MFab, MIcon, MShape } from '@m3ui-vue/m3ui-vue'
import { ChevronUp, Plug } from '@lucide/vue'
import { onMounted, onUnmounted, ref } from 'vue'
import type { TeacherOverviewProps } from '../../../views/teacher/dashboard'
import AppButton from '../../components/AppButton.vue'
import PageHeading from '../../components/PageHeading.vue'

defineProps<TeacherOverviewProps>()
const emit = defineEmits<{ toggle: [] }>()
const compact = ref(false)
function onScroll() {
  compact.value = window.scrollY > 64 && window.matchMedia('(min-width: 360px) and (max-width: 720px)').matches
}
onMounted(() => {
  onScroll()
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('resize', onScroll)
})
onUnmounted(() => {
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('resize', onScroll)
})
</script>

<template>
  <PageHeading :title="title" :description="counts.classes ? undefined : '先在“班级管理”新建班级并添加学生，再发布作业。'">
    <template #actions>
      <AppButton v-if="mcp" variant="tonal" :aria-expanded="expanded" :aria-controls="expanded ? 'teacher-mcp' : undefined" @click="emit('toggle')">
        <component :is="expanded ? ChevronUp : Plug" :size="18" aria-hidden="true" /> MCP 服务
      </AppButton>
      <MFab class="md-publish-fab" :class="{ floating: !expanded }" icon="add" label="发布作业" :expanded="expanded || !compact" :to="{ name: 'teacher-publish' }" data-page-motion="sheet" />
    </template>
  </PageHeading>
  <p v-if="expanded" class="md-summary" role="status">{{ counts.classes }} 个班级 · {{ counts.students }} 名学生 · 已发布 {{ counts.publications }} 份作业</p>
  <div v-else class="md-dashboard">
    <MCard variant="filled" shape="extra-large-increased" class="md-metric md-load" container-color="primary-container">
      <div class="md-stamp" aria-hidden="true">
        <MShape shape="Cookie6Sided" fill="var(--app-primary)" :animate="false" />
        <MIcon name="assignment_turned_in" :size="32" />
      </div>
      <div>
        <h2><strong>{{ counts.review }}</strong> 份答卷待批改</h2>
        <p v-for="item in review.waiting" :key="item.id">{{ item.title }} · {{ item.reviewCount }} 份</p>
      </div>
      <AppButton :to="review.to">{{ review.label }}</AppButton>
    </MCard>
    <MCard variant="filled" shape="extra-large" class="md-metric" container-color="secondary-container">
      <MIcon name="groups" :size="26" />
      <div>
        <strong>{{ counts.classes }}</strong> 个班级
        <p>{{ counts.students }} 名学生</p>
      </div>
    </MCard>
    <MCard variant="outlined" shape="extra-large" class="md-metric" container-color="tertiary-container">
      <MIcon name="send" :size="26" />
      <div><strong>{{ counts.publications }}</strong> 份作业<p>已发布</p></div>
    </MCard>
  </div>
</template>

<style scoped>
.md-summary { color: var(--app-muted); font-size: .9rem; }
.md-dashboard { display: grid; grid-template-columns: minmax(0, 2.6fr) repeat(2, minmax(0, 1fr)); gap: .75rem; }
.md-metric { display: grid; align-content: space-between; gap: .8rem; padding: clamp(16px, 2vw, 26px); overflow-wrap: anywhere; }
.md-metric strong { font-size: 2rem; font-weight: 720; font-variant-numeric: tabular-nums; line-height: 1.25; }
.md-metric p { font-size: .9rem; }
.md-load { display: flex; align-items: center; gap: 1.1rem; flex-wrap: wrap; }
.md-load > div:nth-child(2) { flex: 1 1 9rem; }
.md-load h2 { font-size: 1.05rem; font-weight: 630; }
.md-stamp { position: relative; display: grid; place-items: center; width: 74px; height: 74px; color: var(--app-on-primary); }
.md-stamp > :first-child { position: absolute; inset: 0; width: 100%; height: 100%; }
.md-stamp > :last-child { position: relative; }
@media (max-width: 980px) {
  .md-dashboard { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .5rem; }
  .md-load { grid-column: 1 / -1; }
}
@media (max-width: 720px) {
  .md-load > .app-button { flex: 1 1 100%; }
  .md-metric strong { font-size: 1.6rem; }
}
</style>
