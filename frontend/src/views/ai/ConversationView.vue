<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { aiStates, learningContexts, learningModes, type ConversationDetail, type LearningMode } from '../../app/ai'
import { formatDate } from '../../app/format'
import { useOperation } from '../../app/useOperation'
import { usePageRefresh } from '../../app/usePageRefresh'
import { useQuery } from '../../app/useQuery'
import LitePagination from '../../lite/LitePagination.vue'
import EditorButton from '../teacher/editor/EditorButton.vue'
import EditorField from '../teacher/editor/EditorField.vue'

const props = defineProps<{ model: ConversationDetail; lite?: boolean }>()
const RichContent = defineAsyncComponent(() => import('../../ui/components/RichContent.vue'))
const Pagination = defineAsyncComponent(() => import('../../ui/components/AppPagination.vue'))
const router = useRouter()
const { page } = useQuery()
const mode = ref('hint')
const text = ref('')
const consent = ref(false)
const useHistory = ref(false)
const { run, pending, error } = useOperation()
const hasRequest = computed(() => props.model.messages.items.some(item => item.state === 'PENDING'))
const { disconnected, refresh } = usePageRefresh(() => hasRequest.value)

async function ask() {
  if (await run({ type: 'ai:ask', id: props.model.id, input: {
    mode: mode.value as LearningMode, text: text.value.trim(), consent: consent.value, useHistory: useHistory.value,
  } })) {
    text.value = ''
    consent.value = false
    useHistory.value = false
    if (props.model.messages.page > 1) await page(1)
  }
}

async function remove() {
  if (!window.confirm('清除这条学习会话和其中的内容？')) return
  if (await run({ type: 'ai:delete-conversation', id: props.model.id })) await router.push({ name: 'student-learn' })
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div>
      <RouterLink :to="{ name: 'student-learn' }">AI 学习助手</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">{{ learningContexts[model.context] }}</h1>
      <p>我的学习会话 · 记录保留至 {{ formatDate(model.expiresAt) }}</p>
    </div></header>
    <p v-if="error" role="alert">{{ error }} <RouterLink :to="{ name: 'student-review' }">返回普通解析与练习</RouterLink></p>
    <p v-if="disconnected" role="status">暂时无法获取新回复。</p>
    <section v-if="model.enabled" class="surface-card stack">
      <EditorField v-model="mode" :lite="lite" label="学习方式" :disabled="pending || hasRequest"
        :options="Object.entries(learningModes).map(([id, name]) => ({ id, text: name }))" />
      <EditorField v-model="text" :lite="lite" :label="mode === 'code' ? '代码选段和出错现象' : '本次学习问题'"
        :rows="5" :maxlength="1600" :disabled="pending || hasRequest" />
      <p>
        学校配置的模型和审核服务会处理本次输入。<template v-if="model.context === 'review'">错题上下文包含知识点和题型。</template>
        <template v-if="model.context === 'practice'">专项练习上下文包含知识点。</template>
      </p>
      <label v-if="model.messages.total"><input v-model="useHistory" type="checkbox" :disabled="pending || hasRequest"> 附上本会话最近两轮已完成的问答，每段最多 600 字</label>
      <label><input v-model="consent" type="checkbox" :disabled="pending || hasRequest"> 我已检查发送内容，其中没有个人信息或凭据</label>
      <div><EditorButton :lite="lite" primary :disabled="pending || hasRequest || !consent || !text.trim()" @click="ask">发送{{ mode === 'variation' ? '变式练习请求' : '学习问题' }}</EditorButton></div>
    </section>
    <p v-else>AI 学习功能已停用。<RouterLink :to="{ name: 'student-review' }">返回普通解析与练习</RouterLink></p>
    <article v-for="item in model.messages.items" :key="item.id" class="surface-card stack">
      <h2>{{ item.mode ? learningModes[item.mode] : '学习请求' }}</h2>
      <RichContent v-if="!lite && item.text" :value="item.text" />
      <pre v-else-if="item.text">{{ item.text }}</pre>
      <p role="status">{{ aiStates[item.state] }} · {{ formatDate(item.createdAt) }}</p>
      <template v-if="item.reply">
        <p><strong>{{ item.reply.unverifiedExample ? 'AI 生成 · 未验证的练习示例' : 'AI 学习建议 · 请自行核对' }}</strong></p>
        <pre v-if="lite">{{ item.reply.text }}</pre>
        <RichContent v-else :value="item.reply.text" format="markdown" no-links />
      </template>
      <p v-if="item.state === 'FAILED'">
        {{ item.errorCode === 'AI_CONTENT_RESTRICTED' ? '这个请求或回复无法用于课堂学习。' : '未收到可用建议。' }}
        <RouterLink :to="{ name: 'student-review' }">查看普通解析与练习</RouterLink>
      </p>
      <div v-if="item.state === 'PENDING'" class="button-row">
        <EditorButton :lite="lite" @click="refresh">刷新状态</EditorButton>
        <EditorButton :lite="lite" :disabled="pending" @click="run({ type: 'ai:cancel-message', id: model.id, messageId: item.id })">取消此请求</EditorButton>
      </div>
    </article>
    <LitePagination v-if="lite" :rows="model.messages" />
    <Pagination v-else :total="model.messages.total" :page="model.messages.page" :page-size="model.messages.pageSize" @page="page" />
    <div><EditorButton :lite="lite" :disabled="pending" @click="remove">清除本次会话</EditorButton></div>
  </div>
</template>
