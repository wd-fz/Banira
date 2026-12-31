<script setup lang="ts">
import CheckField from '../../ui/components/CheckField.vue'
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { guideSteps, type GuideStep, aiStates, attachmentLabels, type LearningAttachment, learningContexts, learningModes, type ConversationDetail, type LearningMode } from '../../app/ai'
import { formatDate, questionTypes } from '../../app/format'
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
const latest = props.model.messages.page === 1 ? props.model.messages.items[0] : undefined
const mode = ref(router.currentRoute.value.query.mode === 'guided' || latest?.mode === 'guided' ? 'guided' : 'hint')
const step = ref<GuideStep>(latest?.step ?? 'read')
const stages = Object.keys(guideSteps) as GuideStep[]
const nextStep = computed(() => {
  const last = props.model.messages.items[0]
  if (props.model.messages.page === 1 && last?.step && last.reply && last.mode === 'guided' && last.step === step.value)
    return stages[stages.indexOf(last.step) + 1]
  return undefined
})
const modeName = computed(() => learningModes[mode.value as LearningMode])
const include = ref<LearningAttachment[]>([])
const preview = computed(() => props.model.preview)
const fields = computed(() => (Object.keys(attachmentLabels) as LearningAttachment[])
  .filter(key => Boolean(preview.value?.attachments[key])))
const kind = computed(() => questionTypes[preview.value?.context.questionType as keyof typeof questionTypes])
const text = ref('')
const consent = ref(false)
const useHistory = ref(false)
const { run, pending, error } = useOperation()
const hasRequest = computed(() => props.model.messages.items.some(item => item.state === 'PENDING'))
const { disconnected, refresh } = usePageRefresh(() => hasRequest.value)

watch([mode, step, text, useHistory, include], () => { consent.value = false })
watch(() => [props.model.id, preview.value?.revision] as const, (next, old) => {
  if (next[0] === old[0] && next[1] === old[1]) return
  if (next[0] !== old[0]) text.value = ''
  consent.value = useHistory.value = false
  include.value = []
})

async function ask() {
  if (!consent.value || !preview.value || !text.value.trim()) return
  if (await run({ type: 'ai:ask', id: props.model.id, input: {
    include: include.value, previewRevision: preview.value.revision,
    mode: mode.value as LearningMode, step: mode.value === 'guided' ? step.value : undefined, text: text.value.trim(), consent: consent.value, useHistory: useHistory.value,
  } })) {
    text.value = ''
    include.value = []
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
      <RouterLink class="back-link" :to="{ name: 'student-learn' }">AI 学习助手</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">{{ learningContexts[model.context] }}</h1>
      <p>我的学习会话 · 记录保留至 {{ formatDate(model.expiresAt) }}</p>
    </div></header>
    <p v-if="error" role="alert">{{ error }} <RouterLink :to="{ name: 'student-review' }">返回普通解析与练习</RouterLink></p>
    <p v-if="disconnected" role="status">暂时无法获取新回复。</p>
    <section v-if="model.enabled && preview" class="surface-card stack">
      <EditorField v-model="mode" :lite="lite" label="学习方式" :disabled="pending || hasRequest"
        :options="Object.entries(learningModes).map(([id, name]) => ({ id, text: name }))" />
      <section v-if="mode === 'guided'" class="stack" aria-label="分步编程辅导">
        <h2>分步编程辅导</h2>
        <p>每次只给一条提示和一个自查问题。先自己尝试，再写下你的思路或遇到的困难。</p>
        <EditorField v-model="step" :lite="lite" label="当前步骤" :disabled="pending || hasRequest"
          :options="stages.map(id => ({ id, text: guideSteps[id].label }))" />
        <p>{{ guideSteps[step].prompt }}</p>
        <div v-if="nextStep && !hasRequest">
          <EditorButton :lite="lite" :disabled="pending" @click="step = nextStep">继续到 {{ guideSteps[nextStep].label }}</EditorButton>
        </div>
      </section>
      <EditorField v-model="text" :lite="lite" :label="mode === 'guided' ? '我的尝试' : mode === 'code' ? '代码选段和出错现象' : '本次学习问题'"
        :rows="5" :maxlength="1600" :disabled="pending || hasRequest" />
      <p>学校配置的模型和审核服务会处理下列内容。请勿填写个人信息或凭据。</p>
      <fieldset v-if="model.context === 'review'" :disabled="pending || hasRequest">
        <legend>选择随问题附上的内容</legend>
        <p>每项最多 3000 字。空白、含链接或疑似含个人信息的内容无法勾选。</p>
        <div v-for="field in fields" :key="field">
          <CheckField :lite="lite" v-model="include" :value="field">附上{{ attachmentLabels[field] }}</CheckField>
        </div>
        <p v-if="!fields.length">这道题没有可附上的内容。</p>
      </fieldset>
      <CheckField v-if="preview.history.length" :lite="lite" v-model="useHistory" :disabled="pending || hasRequest">
        附上本会话最近两轮已完成的问答，每段最多 600 字
      </CheckField>
      <section aria-label="发送预览" class="stack">
        <h2>本次将发送</h2>
        <p>{{ modeName }}<template v-if="mode === 'guided'"> · {{ guideSteps[step].label }}</template><template v-if="kind"> · {{ kind }}</template></p>
        <p v-if="preview.context.topic?.length">知识点 · {{ preview.context.topic.join('、') }}</p>
        <pre>{{ text.trim() || '（尚未输入问题）' }}</pre>
        <div v-for="field in include" :key="field">
          <strong>{{ attachmentLabels[field] }}</strong>
          <pre>{{ preview.attachments[field] }}</pre>
        </div>
        <template v-if="useHistory">
          <div v-for="(turn, i) in preview.history" :key="i">
            <strong>历史问题和回复 {{ i + 1 }}</strong>
            <pre>{{ turn.question }}</pre><pre>{{ turn.reply }}</pre>
          </div>
        </template>
      </section>
      <CheckField :lite="lite" v-model="consent" :disabled="pending || hasRequest">我已检查发送内容，其中没有个人信息或凭据</CheckField>
      <div><EditorButton :lite="lite" primary :disabled="pending || hasRequest || !consent || !text.trim()" @click="ask">发送{{ mode === 'variation' ? '变式练习请求' : '学习问题' }}</EditorButton></div>
    </section>
    <p v-else>AI 学习功能已停用。<RouterLink :to="{ name: 'student-review' }">返回普通解析与练习</RouterLink></p>
    <article v-for="item in model.messages.items" :key="item.id" class="surface-card stack">
      <h2>{{ item.mode ? learningModes[item.mode] : '学习请求' }}<template v-if="item.step"> · {{ guideSteps[item.step].label }}</template></h2>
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
