<script setup lang="ts">
import CheckField from '../../ui/components/CheckField.vue'
import { defineAsyncComponent, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { formatDate } from '../../app/format'
import type { SupplementPage } from '../../app/publications'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import LitePagination from '../../lite/LitePagination.vue'
import EditorButton from './editor/EditorButton.vue'

const props = defineProps<{ model: SupplementPage; lite?: boolean }>()
const Pagination = defineAsyncComponent(() => import('../../ui/components/AppPagination.vue'))
const route = useRoute()
const { page } = useQuery()
const { error, pending, run } = useOperation()
const selection = ref<string[]>([])
const preview = ref<{ amount: number; ids: string[]; requestId: string }>()
const success = ref<number>()

async function check() {
  const ids = [...selection.value]
  const result = await run({ type: 'supplement:preview', id: String(route.params.id), studentIds: ids })
  if (result && result.addedCount != null) preview.value = { amount: result.addedCount, ids, requestId: crypto.randomUUID() }
}

async function send() {
  if (!preview.value) return
  const result = await run({
    type: 'supplement:confirm', id: String(route.params.id), studentIds: preview.value.ids, requestId: preview.value.requestId,
  })
  if (result) {
    success.value = result.addedCount
    selection.value = []
    preview.value = undefined
  }
}

function selectCurrentPage() {
  selection.value = [...new Set([...selection.value, ...props.model.students.items.map(item => item.id)])]
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div><RouterLink class="back-link" :to="{ name: 'teacher-publication', params: { id: String(route.params.id) } }">发布详情</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">补发学生</h1>
    </div></header>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="success != null" role="status">已补发给 {{ success }} 名学生。</p>
    <section v-if="model.available" class="surface-card stack">
      <p v-if="!model.students.items.length" class="empty-note">当前没有可补发的学生。</p>
      <div v-else class="section-heading">
        <h2>原班级中尚未收到作业的学生</h2>
        <EditorButton :lite="lite" quiet :disabled="pending || Boolean(preview)" @click="selectCurrentPage">选择本页全部</EditorButton>
      </div>
      <fieldset v-if="model.students.items.length" class="check-group" :disabled="pending || Boolean(preview)" aria-label="补发学生">
        <p v-for="item in model.students.items" :key="item.id">
          <CheckField :lite="lite" v-model="selection" :value="item.id">{{ item.displayName }}（{{ item.username }}）</CheckField>
        </p>
      </fieldset>
      <div v-if="preview" class="button-row">
        <p>将补发给 {{ preview.amount }} 名学生。</p>
        <EditorButton :lite="lite" :disabled="pending || !preview.amount" primary @click="send">确认补发</EditorButton>
        <EditorButton :lite="lite" quiet :disabled="pending" @click="preview = undefined">返回修改</EditorButton>
      </div>
      <div v-else-if="selection.length"><EditorButton :lite="lite" primary :disabled="pending" @click="check">预览补发（{{ selection.length }} 人）</EditorButton></div>
      <LitePagination v-if="lite" :rows="model.students" />
      <Pagination v-else :total="model.students.total" :page="model.students.page" :page-size="model.students.pageSize" @page="page" />
    </section>
    <p v-else class="surface-card">答案已到公开时间，需要创建新作业才能补发。</p>
    <section v-if="model.history.length" class="surface-card stack">
      <h2>补发记录</h2>
      <ul class="row-list"><li v-for="item in model.history" :key="item.id">
        <span class="row-main">新增 {{ item.addedCount }} 人</span> <span class="row-meta">原名单 {{ item.previousCount }} 人 · {{ formatDate(item.createdAt) }}</span>
      </li></ul>
    </section>
  </div>
</template>
