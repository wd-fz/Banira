<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { learningContexts } from '../../app/ai'
import type { ConversationList } from '../../app/ai'
import { useUiController } from '../../app/controller'
import { formatDate } from '../../app/format'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import ActivityList from '../../ui/components/ActivityList.vue'
import LitePagination from '../../lite/LitePagination.vue'
import EditorButton from '../teacher/editor/EditorButton.vue'

const props = defineProps<{ model: ConversationList; lite?: boolean }>()
const Pagination = defineAsyncComponent(() => import('../../ui/components/AppPagination.vue'))
const router = useRouter()
const { demo } = useUiController()
const { page, field } = useQuery()
const selectedContext = field('context')
const contextId = field('id')
const context = computed(() => selectedContext.value === 'review' || selectedContext.value === 'practice' ? selectedContext.value : 'study')
const { run, pending, notice, error } = useOperation()

async function start(guided = false) {
  const result = await run({ type: 'ai:conversation', input: {
    context: context.value, contextId: context.value === 'study' ? undefined : contextId.value,
  } })
  if (result?.conversationId) await router.push({ name: 'student-learn-session', params: { id: result.conversationId }, query: guided ? { mode: 'guided' } : {} })
}

async function remove(id: string) {
  if (!window.confirm('清除这条学习会话和其中的内容？')) return
  if (await run({ type: 'ai:delete-conversation', id })) {
    if (props.model.items.page > 1 && props.model.items.items.length === 1) await page(props.model.items.page - 1)
    else await run({ type: 'page:reload', path: router.currentRoute.value.fullPath })
  }
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div>
      <RouterLink class="back-link" :to="{ name: 'student-review' }">复习</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">AI 学习助手</h1>
    </div></header>
    <p v-if="!model.enabled" class="surface-card empty-note">学校暂未启用 AI 学习助手。已公开的解析和专项练习可继续使用。</p>
    <p v-else-if="!model.allowed" class="surface-card empty-note">你已关闭 AI 学习助手。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <section v-if="model.enabled && model.allowed" class="surface-card stack">
      <h2>{{ learningContexts[context] }}</h2>
      <p>可以请求分步提示、概念讲解、代码选段分析和练习示例。请勿输入姓名、联系方式或账号凭据。</p>
      <div class="button-row">
        <EditorButton :lite="lite" primary :disabled="pending" @click="start()">开启{{ learningContexts[context] }}</EditorButton>
        <EditorButton :lite="lite" :disabled="pending" @click="start(true)">分步编程辅导</EditorButton>
      </div>
    </section>
    <section v-if="model.items.items.length" class="section-stack">
      <h2>我的学习记录</h2>
      <ActivityList :lite="lite" :items="model.items.items" :describe="item => ({
        title: learningContexts[item.context], to: { name: 'student-learn-session', params: { id: item.id } },
        detail: formatDate(item.createdAt),
      })">
        <template #actions="{ item }">
          <EditorButton :lite="lite" quiet :disabled="pending" @click="remove(item.id)">清除会话</EditorButton>
        </template>
      </ActivityList>
      <LitePagination v-if="lite" :rows="model.items" />
      <Pagination v-else :total="model.items.total" :page="model.items.page" :page-size="model.items.pageSize" @page="page" />
    </section>
    <details v-if="!demo" class="surface-card">
      <summary>学习设置</summary>
      <p>关闭时会取消等待或处理中的请求。已保存的会话可手动清除，也会按显示的时间过期。</p>
      <EditorButton :lite="lite" :disabled="pending || (!model.allowed && !model.enabled)"
        @click="run({ type: 'ai:learning-settings', allowed: !model.allowed })">{{ model.allowed ? '关闭 AI 学习助手' : '开启 AI 学习助手' }}</EditorButton>
    </details>
  </div>
</template>
