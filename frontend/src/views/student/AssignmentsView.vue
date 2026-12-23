<script setup lang="ts">
import { BookOpenText, CalendarClock, ChevronRight, CircleCheck, Clock3, CodeXml, ListTodo, PencilLine } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import { useUiController } from '../../app/controller'
import { formatDeadline } from '../../app/format'
import type { Assignment, StudentAssignments } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import { useAppearance } from '../../stores/appearance'
import { retireLayer } from '../../ui/motion/activity'
import AppButton from '../../ui/components/AppButton.vue'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AppPagination from '../../ui/components/AppPagination.vue'
import AppProgress from '../../ui/components/AppProgress.vue'
import AppSegmented from '../../ui/components/AppSegmented.vue'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import HeroBanner from '../../ui/components/HeroBanner.vue'
import StatCard from '../../ui/components/StatCard.vue'
import AssignmentSearch from './AssignmentSearch.vue'

defineProps<{ model: StudentAssignments }>()
const { viewer } = useUiController()
const appearance = useAppearance()
const { field, update, page } = useQuery()
const filter = field('status')
const search = field('q')
const filters = [
  { value: '', label: '全部' },
  { value: 'todo', label: '待完成' },
  { value: 'PENDING_REVIEW', label: '待批改' },
  { value: 'PENDING_JUDGE', label: '判分中' },
  { value: 'GRADED', label: '已批改' },
  { value: 'EXPIRED', label: '已截止' },
]

function published(value: string) {
  const days = Math.floor((Date.now() - Date.parse(value)) / 86400000)
  return days > 0 ? days + ' 天前发布' : '24 小时内发布'
}

function destination(item: Assignment) {
  const completed = ['PENDING_JUDGE', 'PENDING_REVIEW', 'GRADED'].includes(item.status)
  return { name: completed ? 'student-result' : 'student-attempt', params: { id: item.id } }
}

function actionText(item: Assignment) {
  if (item.status === 'IN_PROGRESS') return '继续作答'
  if (item.status === 'NOT_STARTED') return '开始作答'
  if (item.status === 'EXPIRED') return '查看作业'
  return '查看成绩'
}
</script>

<template>
  <div class="page-stack">
    <HeroBanner
      :title="`你好，${viewer?.displayName ?? '同学'}`"
      :description="model.nextAssignment
        ? `${model.nextAssignment.title} · ${formatDeadline(model.nextAssignment.deadlineAt)}`
        : model.counts.todo ? `还有 ${model.counts.todo} 份作业待完成` : '当前没有待提交的作业。'"
    >
      <AppButton v-if="model.nextAssignment" :to="destination(model.nextAssignment)">
        <PencilLine :size="17" aria-hidden="true" />
        {{ actionText(model.nextAssignment) }}
      </AppButton>
    </HeroBanner>
    <div v-if="model.dueReviewCount">
      <AppButton variant="tonal" :to="{ name: 'student-review', query: { due: '1' } }">
        今天可以复习 {{ model.dueReviewCount }} 题
      </AppButton>
    </div>

    <section class="stat-overview" aria-label="作业概况">
      <div class="stat-grid">
        <StatCard label="待完成" :value="model.counts.todo" :icon="ListTodo" explanation="截止前还可以作答的作业。" />
        <StatCard label="待批改" :value="model.counts.pending" :icon="Clock3" tone="gold" explanation="已交卷，等待老师批改。" />
        <StatCard label="已批改" :value="model.counts.graded" :icon="CircleCheck" tone="mint" explanation="成绩已出，可在成绩记录中查看。" />
      </div>
      <p class="stat-hint">翻转卡片即可查看说明</p>
    </section>

    <section class="section-stack assignment-section" aria-labelledby="assignments-title">
      <div class="section-heading">
        <div class="assignment-heading">
          <h2 id="assignments-title">我的作业 <span class="count">{{ model.assignments.total }}</span></h2>
          <AssignmentSearch :value="search" @search="q => update({ q: q || undefined })" />
        </div>
        <AppSegmented :model-value="filter" :options="filters" label="按作业状态筛选"
          @update:model-value="update({ status: $event || undefined })" />
      </div>
      <TransitionGroup tag="div" name="motion-list" :css="appearance.motionEnabled" class="assignments-list"
        @before-leave="element => retireLayer(element as HTMLElement)">
        <article v-for="item in model.assignments.items" :key="item.id" class="assignment-row">
          <RouterLink :to="destination(item)" class="assignment-icon" data-page-motion="expand" :data-assignment="item.id" data-share="icon"
            :aria-label="`打开${item.title}`" :class="{ 'code-icon': item.renderer === 'html' }">
            <component :is="item.renderer === 'html' ? CodeXml : BookOpenText" :size="25" aria-hidden="true" />
          </RouterLink>
          <div class="assignment-copy">
            <div class="assignment-title">
              <h3><RouterLink :to="destination(item)" data-page-motion="expand" :data-assignment="item.id" data-share="title">{{ item.title }}</RouterLink></h3>
              <AssignmentChip :status="item.status" />
            </div>
            <div class="assignment-meta">
              <span>{{ [item.classLabel, item.renderer === 'html' ? 'HTML 交互作业' : `${item.questionCount} 题`].filter(Boolean).join(' · ') }}</span>
              <time :datetime="item.publishedAt">{{ published(item.publishedAt) }}</time>
              <span><CalendarClock :size="16" aria-hidden="true" />{{ item.stoppedAt ? '已停止收题' : formatDeadline(item.deadlineAt) }}</span>
            </div>
          </div>
          <div v-if="item.answeredCount != null && item.status === 'IN_PROGRESS'" class="assignment-progress">
            <p>{{ item.answeredCount }} / {{ item.questionCount }} 题</p>
            <AppProgress :value="item.answeredCount" :max="item.questionCount" :label="`${item.title}作答进度`" />
          </div>
          <AppButton :to="destination(item)" variant="tonal" class="assignment-action">
            {{ actionText(item) }} <ChevronRight class="assignment-chevron" :size="16" aria-hidden="true" />
          </AppButton>
        </article>
      </TransitionGroup>
      <div v-if="!model.assignments.items.length" class="surface-card"><AppEmpty :title="search ? '没有找到匹配的作业' : '当前筛选下没有作业'" /></div>
      <AppPagination :page="model.assignments.page" :page-size="model.assignments.pageSize" :total="model.assignments.total" @page="page" />
    </section>
  </div>
</template>

<style scoped>
.assignment-heading { display: flex; align-items: center; gap: .6rem; flex-wrap: wrap; min-width: 0; }
.count { display: inline-flex; vertical-align: middle; font-size: .85rem; color: var(--app-muted); background: var(--app-surface-container); border-radius: 999px; padding: .1rem .52rem; margin-left: .34rem; }
/* Keep wide intrinsic children from moving row actions beyond the viewport. */
.assignment-section, .assignments-list { grid-template-columns: minmax(0, 1fr); }
.assignments-list { display: grid; gap: .65rem; }
.assignment-row {
  display: flex; align-items: center; gap: 1rem; min-width: 0;
  padding: 17px 19px; border: 1px solid var(--app-border); border-radius: 22px;
  background: var(--app-paper); box-shadow: var(--app-shadow);
}
.assignment-icon { display: grid; place-items: center; flex: 0 0 51px; height: 51px; border-radius: 16px; background: var(--app-primary-container); color: var(--app-on-primary-container); }
.code-icon { background: var(--app-blue); color: var(--app-on-blue); }
.assignment-copy { flex: 1; min-width: 0; }
.assignment-title { display: flex; align-items: center; flex-wrap: wrap; gap: .27rem .66rem; }
.assignment-title h3 { font-size: 1.05rem; }
.assignment-title a:hover { text-decoration: underline; text-underline-offset: 4px; }
.assignment-meta { display: flex; flex-wrap: wrap; gap: .23rem .85rem; color: var(--app-muted); font-size: .88rem; margin-top: .27rem; }
.assignment-meta > span:last-child { display: flex; align-items: center; gap: .35rem; }
.assignment-progress { width: min(13%, 126px); min-width: 75px; margin-right: .3rem; font-size: .87rem; color: var(--app-muted); }
.assignment-progress p { margin-bottom: .26rem; }
:deep(.assignment-chevron) { display: none; }
@media (max-width: 820px) and (min-width: 721px), (max-width: 530px) {
  .assignment-row { display: grid; grid-template-columns: 43px minmax(0, 1fr) auto; padding: 13px; column-gap: .65rem; row-gap: .55rem; }
  .assignment-icon { width: 43px; height: 43px; flex-basis: 43px; border-radius: 13px; }
  .assignment-icon svg { width: 22px; }
  .assignment-copy { grid-column: 2 / 4; }
  .assignment-progress { grid-column: 2; width: min(100%, 126px); }
  .assignment-action { grid-column: 3; }
}
</style>
