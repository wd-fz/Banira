<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { RouterLink } from 'vue-router'
import { formatDate, formatDeadline } from '../../app/format'
import type { ListPage, Publication } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import LiteNotice from '../../lite/LiteNotice.vue'
import LitePagination from '../../lite/LitePagination.vue'
import EditorButton from './editor/EditorButton.vue'

const Pagination = defineAsyncComponent(() => import('../../ui/components/AppPagination.vue'))
const props = defineProps<{ rows: ListPage<Publication>; lite?: boolean }>()
const { page } = useQuery()
const { run, error, pending, issues, notice } = useOperation()

async function restore(item: Publication) {
  const state = item.withdrawnAt ? '仍为已撤回。' : item.stoppedAt ? '仍为已停止收题。' : '原名单中的学生可以再次看到作业，截止时间不变。'
  if (!window.confirm('恢复《' + item.title + '》？' + state)) return
  const { items, page: current } = props.rows
  const last = items.length === 1 && current > 1
  if (await run({ type: 'publish:restore', assignmentId: item.id }) && last) await page(current - 1)
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading">
      <div>
        <RouterLink class="back-link" :to="{ name: 'teacher-publish' }">返回发布作业</RouterLink>
        <h2 v-if="lite">回收站</h2>
        <h1 v-else id="page-title" tabindex="-1">回收站</h1>
        <p>恢复后沿用原名单、收题状态和截止时间，保留草稿、答卷和成绩。</p>
      </div>
    </header>
    <LiteNotice :notice="notice" :error="error" :issues="issues" />
    <p v-if="!rows.items.length" class="surface-card">回收站暂无作业。</p>
    <article v-for="item in rows.items" :key="item.id" class="surface-card stack">
      <h3>{{ item.title }}</h3>
      <p>{{ item.classLabel }} · {{ formatDate(item.publishedAt) }} 发布 · 已提交 {{ item.submittedCount }} / {{ item.audienceCount }}</p>
      <p>{{ item.withdrawnAt ? '已撤回' : item.stoppedAt ? '已停止收题' : formatDeadline(item.deadlineAt) }}</p>
      <div><EditorButton :lite="lite" :disabled="pending" @click="restore(item)">恢复作业</EditorButton></div>
    </article>
    <LitePagination v-if="lite" :rows="rows" />
    <Pagination v-else :total="rows.total" :page="rows.page" :page-size="rows.pageSize" @page="page" />
  </div>
</template>
