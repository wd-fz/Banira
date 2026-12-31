<script setup lang="ts">
import { MCard, MIcon, MShape } from '@m3ui-vue/m3ui-vue'
import { CalendarClock, Clock3, MoveRight } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { useAppearance } from '../../../stores/appearance'
import type { AssignmentBoardProps, AssignmentEvents } from '../../../views/student/assignments'
import AppButton from '../../components/AppButton.vue'
import AppEmpty from '../../components/AppEmpty.vue'
import AppPagination from '../../components/AppPagination.vue'
import AppProgress from '../../components/AppProgress.vue'
import AppSegmented from '../../components/AppSegmented.vue'
import AssignmentChip from '../../components/AssignmentChip.vue'
import PageHeading from '../../components/PageHeading.vue'
import { retireLayer } from '../../motion/activity'
import AssignmentSearch from './AssignmentSearch.vue'

const props = defineProps<AssignmentBoardProps>()
const emit = defineEmits<AssignmentEvents>()
const query = defineModel<string>('query', { required: true })
const appearance = useAppearance()
const next = computed(() => props.board.next)
const summary = computed(() => {
  const { todo, pending, graded } = props.board.counts
  return [todo ? `${todo} 份待完成` : '没有待完成的作业', pending && `${pending} 份待批改`, graded && `${graded} 份已批改`]
    .filter(Boolean).join('，') + '。'
})
</script>

<template>
  <div class="page-stack md-assignments">
    <PageHeading :title="title" :description="summary" />
    <div v-if="next || board.dueReviewCount" class="md-priorities">
      <MCard v-if="next" class="md-next lead-card" variant="filled" shape="extra-large-increased"
        container-color="primary-container" role="region" aria-labelledby="next-title">
        <div class="md-emblem" aria-hidden="true">
          <MShape shape="Cookie9Sided" fill="var(--app-primary)" :animate="false" />
          <MIcon :name="next.renderer === 'html' ? 'code' : 'auto_stories'" :size="36" />
        </div>
        <div class="lead-copy">
          <p class="md-kicker">{{ next.status === 'IN_PROGRESS' ? '接着上次做' : '接下来做' }}</p>
          <h2 id="next-title">{{ next.title }}</h2>
          <p class="md-meta">
            <span v-if="next.renderer === 'native'">{{ next.questionCount }} 题</span>
            <span>{{ next.due }}</span>
            <span v-if="next.left"><Clock3 :size="15" aria-hidden="true" />{{ next.left }}</span>
          </p>
          <div v-if="next.progress" class="lead-progress">
            <p>已答 {{ next.answeredCount }} / {{ next.questionCount }}</p>
            <AppProgress :value="next.answeredCount ?? 0" :max="next.questionCount" :label="`${next.title}已答题数`" />
          </div>
        </div>
        <AppButton :to="next.to" size="md">{{ next.action }} <MoveRight :size="20" aria-hidden="true" /></AppButton>
      </MCard>
      <MCard v-if="board.dueReviewCount" class="md-review" shape="extra-large" variant="outlined"
        container-color="tertiary-container" role="region" aria-labelledby="review-title">
        <p class="md-kicker">错题复习</p>
        <h2 id="review-title">今天可以复习 {{ board.dueReviewCount }} 题</h2>
        <AppButton variant="tonal" :to="{ name: 'student-review', query: { due: '1' } }">去复习</AppButton>
      </MCard>
    </div>
    <section class="section-stack" aria-labelledby="assignments-title">
      <div class="section-heading">
        <div class="md-tools">
          <h2 id="assignments-title">我的作业 <span>{{ board.pagination.total }}</span></h2>
          <AssignmentSearch v-model="query" @search="emit('search', $event)" />
        </div>
        <AppSegmented class="md-filters" :model-value="status" :options="board.filters" label="按作业状态筛选" @update:model-value="emit('filter', $event)" />
      </div>
      <TransitionGroup tag="div" name="motion-list" :css="appearance.motionEnabled" class="md-task-grid"
        @before-leave="element => retireLayer(element as HTMLElement)">
        <MCard v-for="item in board.entries" :key="item.id" class="assignment-row" variant="filled" shape="extra-large"
          container-color="surface-container-low" role="article">
          <div class="md-task-top">
            <RouterLink :to="item.to" class="assignment-icon" data-page-motion="expand" :data-assignment="item.id" data-share="icon"
              :aria-label="`打开${item.title}`" :class="{ interactive: item.renderer === 'html' }">
              <MIcon :name="item.renderer === 'html' ? 'code' : 'assignment'" />
            </RouterLink>
            <AssignmentChip :status="item.status" />
          </div>
          <h3 class="assignment-title"><RouterLink :to="item.to" data-page-motion="expand" :data-assignment="item.id" data-share="title">{{ item.title }}</RouterLink></h3>
          <p class="md-meta">{{ item.subject }}<time :datetime="item.publishedAt">{{ item.published }}</time></p>
          <div v-if="item.progress" class="md-progress">
            <AppProgress :value="item.answeredCount ?? 0" :max="item.questionCount" :label="`${item.title}作答进度`" />
            {{ item.answeredCount }} / {{ item.questionCount }} 题
          </div>
          <div class="md-task-end">
            <p class="md-meta">
              <span><CalendarClock v-if="item.deadlineAt" :size="16" aria-hidden="true" />{{ item.due }}</span>
              <strong v-if="item.left">{{ item.left }}</strong>
            </p>
            <AppButton :to="item.to" :variant="item.open ? 'tonal' : 'text'" class="assignment-action">{{ item.action }}</AppButton>
          </div>
        </MCard>
      </TransitionGroup>
      <AppEmpty v-if="!board.entries.length" :title="searching ? '没有找到匹配的作业' : '当前筛选下没有作业'" />
      <AppPagination v-bind="board.pagination" @page="emit('page', $event)" />
    </section>
  </div>
</template>

<style scoped>
.md-assignments > section { grid-template-columns: minmax(0, 1fr); }
.md-priorities { display: flex; gap: 1rem; flex-wrap: wrap; }
.md-next, .md-review { min-width: 0; padding: clamp(20px, 2.5vw, 32px); }
.md-next { flex: 3 1 35rem; }
.md-emblem { width: 84px; height: 84px; position: relative; flex: none; display: grid; place-items: center; color: var(--app-on-primary); }
.md-emblem > :first-child { position: absolute; inset: 0; width: 100%; height: 100%; }
.md-emblem > :last-child { position: relative; }
.md-kicker { font-size: .9rem; font-weight: 660; }
.lead-copy h2 { font-size: clamp(1.3rem, 2.25vw, 1.85rem); font-weight: 760; }
.lead-progress { font-size: .86rem; }
.lead-progress :deep([role="progressbar"]) { background: var(--app-paper); border-radius: 99px; }
.md-review { flex: 1 1 16rem; display: grid; align-content: center; justify-items: start; gap: .45rem; }
.md-review h2 { font-size: 1.22rem; }
.md-tools { display: flex; align-items: center; min-width: 0; gap: .6rem; flex-wrap: wrap; }
.md-tools h2 { display: flex; gap: .5rem; align-items: center; }
.md-tools h2 span { padding: .05rem .6rem; border-radius: 99px; background: var(--app-secondary-container); font-size: .88rem; color: var(--app-on-secondary-container); }
.md-task-grid { position: relative; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 20rem), 1fr)); gap: 12px; }
.md-task-grid:empty { display: none; }
.assignment-row { display: flex; flex-direction: column; min-width: 0; padding: 18px 20px 14px; gap: .32rem; }
.md-task-top, .md-task-end, .md-progress { display: flex; align-items: center; gap: .6rem; justify-content: space-between; flex-wrap: wrap; }
.md-task-top { margin-bottom: .45rem; }
.assignment-icon { width: 40px; height: 40px; display: grid; place-items: center; border-radius: 50%; background: var(--app-secondary-container); color: var(--app-on-secondary-container); }
.assignment-icon.interactive { border-radius: 12px; background: var(--app-tertiary-container); color: var(--app-on-tertiary-container); }
.assignment-title { font-size: 1.13rem; font-weight: 710; line-height: 1.36; }
.assignment-title a:hover { text-decoration: underline; text-underline-offset: 4px; }
.md-meta { display: flex; gap: .2rem .72rem; flex-wrap: wrap; align-items: center; font-size: .87rem; }
.assignment-row .md-meta { color: var(--app-muted); }
.md-meta span { display: inline-flex; align-items: center; gap: .3rem; }
.md-progress { font-size: .85rem; }
.md-progress > div { flex: 1; }
.md-task-end { margin-top: auto; padding-top: .5rem; }
.md-task-end .md-meta { flex: 1 1 8rem; }
.md-task-end strong { color: var(--app-error); }
/* A six-way selector becomes two connected triples instead of hiding options off screen. */
@media (max-width: 720px) {
  .md-filters { width: 100%; }
  .md-assignments .md-filters :deep(.md3-segments) {
    width: 100%; min-width: 0; grid-auto-flow: row;
    grid-template-columns: repeat(3, minmax(0, 1fr)); row-gap: 6px;
  }
  .md-assignments .md-filters :deep(.md3-segments button) { margin-block: 0; padding-inline: 4px; }
  .md-filters :deep(button:nth-child(3n+1)) { border-start-start-radius: 100px; border-end-start-radius: 100px; margin-inline-start: 0; }
  .md-filters :deep(button:nth-child(3n)) { border-start-end-radius: 100px; border-end-end-radius: 100px; }

  .md-next { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: .85rem; }
  .md-next > .app-button { grid-column: 1 / -1; }
  .md-emblem { width: 54px; height: 54px; }
  .md-emblem > :last-child { font-size: 26px !important; }
  .assignment-row { gap: .18rem; padding: 16px; }
}
</style>
