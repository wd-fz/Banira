<script setup lang="ts">
import { BookOpenText, CodeXml, History, ListFilter, Play } from '@lucide/vue'
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useAppearance } from '../../../stores/appearance'
import type { AssignmentBoardProps, AssignmentEvents } from '../../../views/student/assignments'
import AppDialog from '../../components/AppDialog.vue'
import AppOption from '../../components/AppOption.vue'
import AppEmpty from '../../components/AppEmpty.vue'
import AppPagination from '../../components/AppPagination.vue'
import AppProgress from '../../components/AppProgress.vue'
import AppSegmented from '../../components/AppSegmented.vue'
import PageHeading from '../../components/PageHeading.vue'
import { retireLayer } from '../../motion/activity'
import SearchBar from './SearchBar.vue'
import { useMiuix } from '..'

const props = defineProps<AssignmentBoardProps>()
const emit = defineEmits<AssignmentEvents>()
const query = defineModel<string>('query', { required: true })
const appearance = useAppearance()
const { IconArrowRight, MiuixBasicComponent, MiuixCard, MiuixIconButton } = useMiuix()
const filtering = ref(false)
// A choice made in the sheet stays selected in the compact tab row, even after navigating back.
const quickFilters = computed(() => {
  const selected = props.board.filters.find(option => option.value === props.status)
  const third = selected && !['', 'todo'].includes(selected.value) ? selected.value : 'GRADED'
  return props.board.filters.filter(option => ['', 'todo', third].includes(option.value))
})
const next = computed(() => props.board.next)
const counts = computed(() => [
  { label: '待完成', count: props.board.counts.todo, value: 'todo' },
  { label: '待批改', count: props.board.counts.pending, value: 'PENDING_REVIEW' },
  { label: '已批改', count: props.board.counts.graded, value: 'GRADED' },
])
</script>

<template>
  <div class="page-stack mx-assignments">
    <PageHeading :title="title" />
    <SearchBar v-model="query" label="作业名称" placeholder="按作业名称搜索" @search="emit('search', $event)" />
    <MiuixCard class="mx-overview">
      <div role="group" aria-label="作业概览" class="mx-counts">
        <button v-for="entry in counts" :key="entry.value" type="button" :aria-pressed="entry.value === status"
          @click="emit('filter', status === entry.value ? '' : entry.value)">
          <strong>{{ entry.count }}</strong>{{ entry.label }}
        </button>
      </div>
      <RouterLink v-if="next" class="mx-item mx-next" :to="next.to" data-page-motion="push">
        <MiuixBasicComponent :title="next.title" :summary="[next.action, next.due, next.left].filter(Boolean).join(' · ')">
          <template #start><span class="mx-glyph"><Play :size="20" aria-hidden="true" /></span></template>
          <template #end><IconArrowRight aria-hidden="true" /></template>
        </MiuixBasicComponent>
      </RouterLink>
      <RouterLink v-if="board.dueReviewCount" class="mx-item" :to="{ name: 'student-review', query: { due: '1' } }" data-page-motion="push">
        <MiuixBasicComponent title="错题复习" :summary="`今天可以复习 ${board.dueReviewCount} 题`">
          <template #start><span class="mx-glyph"><History :size="20" aria-hidden="true" /></span></template>
          <template #end><IconArrowRight aria-hidden="true" /></template>
        </MiuixBasicComponent>
      </RouterLink>
    </MiuixCard>

    <section class="section-stack" aria-labelledby="assignments-title">
      <div class="section-heading">
        <h2 id="assignments-title">我的作业 <span>{{ board.pagination.total }}</span></h2>
        <AppSegmented class="mx-all-filters" :model-value="status" :options="board.filters" label="按作业状态筛选" @update:model-value="emit('filter', $event)" />
        <div class="mx-quick-filters">
          <AppSegmented :model-value="status" :options="quickFilters" label="按作业状态筛选" @update:model-value="emit('filter', $event)" />
          <MiuixIconButton aria-label="全部筛选条件" aria-haspopup="dialog" @click="filtering = true">
            <ListFilter :size="21" aria-hidden="true" />
          </MiuixIconButton>
        </div>
        <AppDialog :open="filtering" title="按作业状态筛选" presentation="sheet" @close="filtering = false">
          <div>
            <AppOption v-for="option in board.filters" :key="option.value" :label="option.label" :selected="status === option.value"
              @click="emit('filter', option.value); filtering = false" />
          </div>
        </AppDialog>
      </div>
      <MiuixCard v-if="board.entries.length">
        <TransitionGroup tag="div" name="motion-list" :css="appearance.motionEnabled" class="assignments-list"
          @before-leave="element => retireLayer(element as HTMLElement)">
          <RouterLink v-for="item in board.entries" :key="item.id" :to="item.to" class="mx-item assignment-action"
            :aria-label="item.title" :data-assignment="item.id" data-page-motion="expand">
            <MiuixBasicComponent>
              <template #start>
                <span class="mx-glyph assignment-icon" :data-assignment="item.id" data-share="icon">
                  <component :is="item.renderer === 'html' ? CodeXml : BookOpenText" :size="21" aria-hidden="true" />
                </span>
              </template>
              <div class="mx-title">
                <h3 :data-assignment="item.id" data-share="title">{{ item.title }}</h3>
                <span>{{ item.state }}</span>
              </div>
              <p>{{ item.subject }} <time :datetime="item.publishedAt">{{ item.published }}</time></p>
              <p>{{ item.due }} <strong v-if="item.left">{{ item.left }}</strong></p>
              <div v-if="item.progress" class="mx-progress">
                <AppProgress :value="item.answeredCount ?? 0" :max="item.questionCount" :label="`${item.title}作答进度`" />
                {{ item.answeredCount }} / {{ item.questionCount }} 题
              </div>
              <template #end>
                <span class="mx-action">{{ item.action }}</span><IconArrowRight aria-hidden="true" />
              </template>
            </MiuixBasicComponent>
          </RouterLink>
        </TransitionGroup>
      </MiuixCard>
      <AppEmpty v-else :title="searching ? '没有找到匹配的作业' : '当前筛选下没有作业'" />
      <AppPagination v-bind="board.pagination" @page="emit('page', $event)" />
    </section>
  </div>
</template>

<style scoped>
.mx-assignments { --m-radius-md: 20px; }
.mx-search { margin-top: -.45rem; }
.mx-quick-filters { display: none; }
.mx-overview { margin-top: -.45rem; }
.mx-counts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); padding: 16px 4px; }
.mx-counts button { display: grid; gap: 3px; color: var(--app-muted); font-size: .84rem; }
.mx-counts strong { font-size: 1.85rem; color: var(--app-on-surface); font-weight: 540; line-height: 1.2; }
.mx-counts button + button { border-left: 1px solid var(--app-border); }
.mx-counts button[aria-pressed=true], .mx-counts button[aria-pressed=true] strong { color: var(--app-primary); }
.mx-counts button[aria-pressed=true] { font-weight: 680; text-decoration: underline; text-underline-offset: 4px; }
.mx-assignments .section-stack { grid-template-columns: minmax(0, 1fr); }
.mx-assignments .section-heading h2 { margin-left: 12px; color: var(--app-muted); font-size: .94rem; }
.mx-assignments .section-heading h2 span { font-weight: 480; margin-left: .32rem; }
.assignments-list { display: grid; grid-template-columns: minmax(0, 1fr); gap: 0; }
.mx-item { display: block; min-width: 0; position: relative; color: var(--app-on-surface); }
.mx-item:focus-visible { outline-offset: -3px; }
.mx-item:hover { background: var(--app-surface-low); }
.mx-item:active { background: var(--app-surface-high); }
.mx-overview .mx-item::before, .mx-item + .mx-item::before { content: ''; position: absolute; inset: 0 18px auto 74px; height: 1px; background: var(--app-border); }
.mx-overview .mx-next::before { left: 18px; }
.mx-item :deep(.m-basic-component) { padding: 16px 20px; }
.mx-item :deep(.m-basic-component__end) { margin-left: .5rem; color: var(--app-muted); gap: .5rem; }
.mx-glyph { display: grid; place-items: center; width: 42px; height: 42px; border-radius: 13px; background: var(--app-primary-container); color: var(--app-on-primary-container); }
.mx-next .mx-glyph { background: var(--app-primary); color: var(--app-on-primary); border-radius: 50%; }
.mx-title, .mx-progress { display: flex; gap: .2rem .7rem; align-items: center; flex-wrap: wrap; }
.mx-title h3 { font-size: 1.03rem; font-weight: 580; }
.mx-title span, .mx-item p, .mx-progress { font-size: .83rem; color: var(--app-muted); }
.mx-title span { margin-left: auto; }
.mx-progress { margin-top: .3rem; }
.mx-progress > div { flex: 1; }
.mx-item p strong { color: var(--app-error); }
.mx-action { font-size: .9rem; color: var(--app-primary); }
@media (max-width: 740px) {
  .mx-all-filters { display: none; }
  .mx-quick-filters { display: flex; width: 100%; justify-content: space-between; align-items: center; }
  .mx-item p time { display: inline-block; }
  .mx-item :deep(.m-basic-component) { padding: 14px; }
  .mx-item :deep(.m-basic-component__start) { margin-right: 10px; }
  .mx-item :deep(.m-basic-component__end) { margin-left: 4px; }
  .mx-glyph { width: 34px; height: 34px; border-radius: 10px; }
  .mx-action { display: none; }
  .mx-title span { margin-left: 0; }
}
</style>
