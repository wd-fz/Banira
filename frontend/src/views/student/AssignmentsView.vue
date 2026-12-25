<script setup lang="ts">
import { BookOpenText, CalendarClock, ChevronRight, Clock3, CodeXml } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { useUiController } from '../../app/controller'
import { formatDeadline, timeLeft } from '../../app/format'
import type { Assignment, StudentAssignments } from '../../app/models'
import { useNow } from '../../app/useNow'
import { useQuery } from '../../app/useQuery'
import { useAppearance } from '../../stores/appearance'
import { retireLayer } from '../../ui/motion/activity'
import AppButton from '../../ui/components/AppButton.vue'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AppPagination from '../../ui/components/AppPagination.vue'
import AppProgress from '../../ui/components/AppProgress.vue'
import AppSegmented from '../../ui/components/AppSegmented.vue'
import AssignmentChip from '../../ui/components/AssignmentChip.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import AssignmentSearch from './AssignmentSearch.vue'

const props = defineProps<{ model: StudentAssignments }>()
const { viewer } = useUiController()
const appearance = useAppearance()
const { field, update, page } = useQuery()
const now = useNow()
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
const next = computed(() => props.model.nextAssignment)
const summary = computed(() => {
  const { todo, pending, graded } = props.model.counts
  return [todo ? `${todo} 份待完成` : '没有待完成的作业', pending && `${pending} 份待批改`, graded && `${graded} 份已批改`]
    .filter(Boolean).join('，') + '。'
})

const open = (item: Assignment) => item.status === 'NOT_STARTED' || item.status === 'IN_PROGRESS'
const left = (item: Assignment) => open(item) ? timeLeft(item.deadlineAt, now.value) : ''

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
    <PageHeading :title="`你好，${viewer?.displayName ?? '同学'}`" :description="summary" />

    <div v-if="next || model.dueReviewCount" class="lead-row">
      <section v-if="next" class="surface-card lead-card" aria-labelledby="next-title">
        <div class="lead-copy">
          <p class="lead-kicker">{{ next.status === 'IN_PROGRESS' ? '接着上次做' : '接下来做' }}</p>
          <h2 id="next-title">{{ next.title }}</h2>
          <p class="lead-meta">
            <span v-if="next.renderer === 'native'">{{ next.questionCount }} 题</span>
            <span>{{ formatDeadline(next.deadlineAt) }}</span>
            <span v-if="left(next)" class="due-soon"><Clock3 :size="15" aria-hidden="true" />{{ left(next) }}</span>
          </p>
          <div v-if="next.answeredCount && next.questionCount" class="lead-progress">
            <p>已答 {{ next.answeredCount }} / {{ next.questionCount }}</p>
            <AppProgress :value="next.answeredCount" :max="next.questionCount" :label="`${next.title}已答题数`" />
          </div>
        </div>
        <AppButton :to="destination(next)" size="md">{{ actionText(next) }}</AppButton>
      </section>
      <section v-if="model.dueReviewCount" class="surface-card lead-card review-card" aria-labelledby="review-title">
        <div class="lead-copy">
          <p class="lead-kicker">错题复习</p>
          <h2 id="review-title">今天可以复习 {{ model.dueReviewCount }} 题</h2>
        </div>
        <AppButton variant="tonal" :to="{ name: 'student-review', query: { due: '1' } }">去复习</AppButton>
      </section>
    </div>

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
            <component :is="item.renderer === 'html' ? CodeXml : BookOpenText" :size="21" aria-hidden="true" />
          </RouterLink>
          <div class="assignment-copy">
            <div class="assignment-title">
              <h3><RouterLink :to="destination(item)" data-page-motion="expand" :data-assignment="item.id" data-share="title">{{ item.title }}</RouterLink></h3>
              <AssignmentChip :status="item.status" />
            </div>
            <div class="assignment-meta">
              <span>{{ [item.classLabel, item.renderer === 'html' ? 'HTML 交互作业' : `${item.questionCount} 题`].filter(Boolean).join(' · ') }}</span>
              <time :datetime="item.publishedAt">{{ published(item.publishedAt) }}</time>
              <span class="assignment-due"><CalendarClock v-if="item.deadlineAt" :size="15" aria-hidden="true" />{{ item.stoppedAt ? '已停止收题' : formatDeadline(item.deadlineAt) }}</span>
              <span v-if="left(item)" class="due-soon">{{ left(item) }}</span>
            </div>
          </div>
          <div v-if="item.answeredCount != null && item.status === 'IN_PROGRESS'" class="assignment-progress">
            <p>{{ item.answeredCount }} / {{ item.questionCount }} 题</p>
            <AppProgress :value="item.answeredCount" :max="item.questionCount" :label="`${item.title}作答进度`" />
          </div>
          <AppButton :to="destination(item)" :variant="open(item) ? 'tonal' : 'text'" class="assignment-action">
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
.lead-row { display: flex; flex-wrap: wrap; gap: 1rem; }
.lead-row > .lead-card { flex: 3 1 24rem; min-width: 0; }
.lead-row > .review-card { flex: 1 1 15rem; }
.review-card .lead-copy { flex-basis: 11rem; }
.assignment-heading { display: flex; align-items: center; gap: .6rem; flex-wrap: wrap; min-width: 0; }
.count { margin-left: .2rem; color: var(--app-muted); font-size: .95rem; font-weight: 560; font-variant-numeric: tabular-nums; }
.lead-progress p { margin-bottom: .25rem; color: var(--app-muted); font-size: .88rem; font-variant-numeric: tabular-nums; }
/* Keep wide intrinsic children from moving row actions beyond the viewport. */
.assignment-section, .assignments-list { grid-template-columns: minmax(0, 1fr); }
.assignments-list { display: grid; border: 1px solid var(--app-border); border-radius: var(--app-radius-card); background: var(--app-paper); }
.assignments-list:empty { display: none; }
.assignment-row { display: flex; align-items: center; gap: .9rem; min-width: 0; padding: 14px 18px; }
.assignment-row + .assignment-row { border-top: 1px solid var(--app-border); }
.assignment-icon { display: grid; place-items: center; flex: 0 0 44px; height: 44px; border-radius: 12px; background: var(--app-surface-container); color: var(--app-muted); }
.assignment-row:hover .assignment-icon { background: var(--app-primary-container); color: var(--app-on-primary-container); }
.assignment-copy { flex: 1; min-width: 0; }
.assignment-title { display: flex; align-items: center; flex-wrap: wrap; gap: .2rem .6rem; }
.assignment-title h3 { font-size: 1.03rem; font-weight: 660; line-height: 1.5; }
.assignment-title a:hover { text-decoration: underline; text-underline-offset: 4px; }
.assignment-meta { display: flex; flex-wrap: wrap; gap: .1rem .85rem; margin-top: .15rem; color: var(--app-muted); font-size: .88rem; }
.assignment-due { display: inline-flex; align-items: center; gap: .3rem; }
.assignment-progress { width: 116px; flex: none; color: var(--app-muted); font-size: .85rem; font-variant-numeric: tabular-nums; }
.assignment-progress p { margin-bottom: .2rem; }
.assignment-action { flex: none; }
:deep(.assignment-chevron) { display: none; }
@media (max-width: 820px) and (min-width: 721px), (max-width: 560px) {
  .assignment-row { display: grid; grid-template-columns: 40px minmax(0, 1fr) auto; padding: 14px; column-gap: .7rem; row-gap: .5rem; }
  .assignment-icon { align-self: start; width: 40px; height: 40px; }
  .assignment-copy { grid-column: 2 / 4; }
  .assignment-progress { grid-column: 2; width: min(100%, 150px); }
  .assignment-action { grid-column: 3; }
}
</style>
