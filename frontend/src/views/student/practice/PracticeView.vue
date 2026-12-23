<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, RouterLink, useRoute, useRouter } from 'vue-router'
import { useUiController } from '../../../app/controller'
import { draftPersistence, editedTime, personalDrafts, type CachedCopy } from '../../../app/draftPersistence'
import { formatDate, hasAnswer } from '../../../app/format'
import type { Answer, Answers } from '../../../app/models'
import type { PracticeSet } from '../../../app/practice'
import { useOperation } from '../../../app/useOperation'
import LiteQuestionInput from '../../../lite/LiteQuestionInput.vue'
import EditorButton from '../../teacher/editor/EditorButton.vue'

const props = defineProps<{ model: PracticeSet; lite?: boolean }>()
const RichContent = defineAsyncComponent(() => import('../../../ui/components/RichContent.vue'))
const QuestionInput = defineAsyncComponent(() => import('../QuestionInput.vue'))
const router = useRouter()
const route = useRoute()
const requested = computed(() => {
  const count = Number(route.query.requested)
  return [5, 10, 20].includes(count) && count > props.model.questionCount ? count : null
})
const { viewer } = useUiController()
const { run, pending, error, code } = useOperation()
const index = ref(0)
const item = computed(() => props.model.questions[index.value])
const answers = ref<Answers>({})
const receipt = ref<string>()

const heading = ref<HTMLElement>()
const ready = ref(false)
const restored = ref(false)
const submitted = ref(false)
const failed = ref(false)
const copies = shallowRef<CachedCopy[]>([])
const personal = computed(() => viewer.value?.personalDraftsAllowed && personalDrafts(viewer.value.id))
const incomplete = computed(() => props.model.questions.flatMap((question, i) =>
  hasAnswer(question, answers.value[question.id]) ? [] : [i + 1]))
const dirty = computed(() => !submitted.value && Boolean(viewer.value) && (Boolean(receipt.value)
  || Object.values(answers.value).some(value => typeof value === 'boolean' || (typeof value === 'string'
    ? value.trim() : Object.values(value ?? {}).some(part => part.trim())))))
let store: ReturnType<typeof draftPersistence> | undefined
let replaced: CachedCopy[] = []

function restore(copy?: CachedCopy) {
  if (copy) {
    const entry = copy.entry
    answers.value = entry.submission?.answers ?? entry.answers
    receipt.value = entry.submission?.requestId
    index.value = Math.min(props.model.questionCount - 1, Math.max(0, entry.revision))
    restored.value = true
  }
  copies.value = []
  ready.value = true
}

watch(() => props.model.id, async id => {
  const account = viewer.value
  if (!account) return
  ready.value = restored.value = submitted.value = failed.value = false
  answers.value = {}
  index.value = 0
  receipt.value = undefined
  copies.value = []
  const current = draftPersistence(account.id, 'practice-' + id, id, Boolean(account.personalDraftsAllowed))
  store = current
  const result = await current.load()
  if (store !== current || viewer.value?.id !== account.id) return
  failed.value = result.failure
  replaced = [...result.copies, ...result.superseded]
  const seen = new Set<string>()
  copies.value = result.copies.sort((a, b) => editedTime(b.entry) - editedTime(a.entry)).filter(({ entry }) => {
    const signature = JSON.stringify([entry.answers, entry.submission?.requestId])
    if (seen.has(signature)) return false
    seen.add(signature)
    return true
  })
  if (copies.value.length <= 1) restore(copies.value[0])
}, { immediate: true })

async function persist() {
  const current = store
  if (!current || !ready.value || !viewer.value) return
  const snapshot: Answers = JSON.parse(JSON.stringify(answers.value))
  const draft = dirty.value ? {
    answers: snapshot, editedAt: Date.now(), revision: index.value,
    submission: receipt.value ? { requestId: receipt.value, baseRevision: 0, answers: snapshot } : undefined,
  } : undefined
  const saved = await current.save(draft, replaced)
  if (store !== current) return
  if (saved) replaced = []
  failed.value = !saved
}

function edit(value: Answer) {
  if (!item.value || pending.value || receipt.value || submitted.value) return
  answers.value[item.value.id] = value
  void persist()
}

function move(position: number) {
  index.value = position
  if (dirty.value) void persist()
  void nextTick(() => heading.value?.focus())
}

function leave() {
  return !viewer.value || (!pending.value && (!dirty.value || window.confirm(
    failed.value ? '练习尚未提交，暂存失败。离开可能丢失答案，确定离开？' : '练习尚未提交，确定离开？',
  )))
}
function unload(event: BeforeUnloadEvent) {
  if (!dirty.value) return
  event.preventDefault()
  event.returnValue = true
}
onBeforeRouteLeave(leave)
onBeforeRouteUpdate((to, from) => to.params.id === from.params.id || leave())
window.addEventListener('beforeunload', unload)
onBeforeUnmount(() => {
  store = undefined
  window.removeEventListener('beforeunload', unload)
})

async function submit() {
  if (pending.value || !dirty.value) return
  const missing = incomplete.value.length ? '第 ' + incomplete.value.join('、') + ' 题未完成。' : ''
  if (!receipt.value && !window.confirm(missing + '提交本次练习并查看结果？')) return
  receipt.value ??= crypto.randomUUID()
  void persist()
  const result = await run({ type: 'practice:submit', id: props.model.id, requestId: receipt.value, answers: answers.value })
  if (result?.practiceResult) {
    submitted.value = true
    await persist()
    await router.push({ name: 'student-practice-result', params: { id: result.practiceResult.id } })
  } else if (['PRACTICE_QUEUE_LIMIT', 'PRACTICE_EMPTY', 'INVALID_ANSWER', 'ANSWERS_TOO_LARGE'].includes(code.value)) {
    receipt.value = undefined
    void persist()
  }
}
</script>
<template>
  <div class="page-stack">
    <header class="page-heading"><div><RouterLink :to="{ name: 'student-review' }">复习</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">{{ model.title }}</h1><h2 v-else>{{ model.title }}</h2>
    </div></header>
    <p v-if="requested" role="status">本次请求 {{ requested }} 题，符合条件且不重复的已公开题目只有 {{ model.questionCount }} 题。</p>
    <p>练习分数单独记录。未提交的答案暂存在{{ personal ? '本机' : '当前窗口' }}，最长 8 小时，退出登录后清除。</p>
    <p v-if="failed" role="alert">本地暂存不可用，请在离开页面前提交。</p>
    <section v-if="copies.length" class="surface-card stack">
      <h2>发现不同的练习草稿</h2>
      <p>选择一份继续作答。下次保存时会替换这些旧副本。</p>
      <EditorButton v-for="(copy, i) in copies" :key="copy.key" :lite="lite" @click="restore(copy)">
        草稿 {{ i + 1 }} · {{ formatDate(new Date(editedTime(copy.entry)).toISOString()) }}
        · 第 {{ copy.entry.revision + 1 }} 题 {{ copy.entry.submission ? '待核对提交' : '' }}
      </EditorButton>
    </section>
    <template v-if="ready">
      <p v-if="restored" role="status">已恢复练习草稿。</p>
      <p v-if="receipt && !pending">请核对上次提交，重复核对不会新增练习记录。</p>
      <p role="status">已答 {{ model.questionCount - incomplete.length }} / {{ model.questionCount }}</p>
      <nav class="button-row" aria-label="练习题号">
        <EditorButton v-for="(question, i) in model.questions" :key="question.id" :lite="lite" :primary="i === index"
          :aria-current="i === index ? 'step' : undefined" :aria-label="'第 ' + (i + 1) + ' 题，' + (incomplete.includes(i + 1) ? '未完成' : '已作答')"
          @click="move(i)">{{ i + 1 }}{{ incomplete.includes(i + 1) ? '' : ' ✓' }}</EditorButton>
      </nav>
    </template>
    <p v-if="error" role="alert">{{ error }}</p>
    <section v-if="ready && item" class="surface-card stack" :key="item.id">
      <h2 ref="heading" tabindex="-1">第 {{ index + 1 }} 题</h2>
      <p v-if="lite" id="practice-question">{{ item.content }}</p>
      <RichContent v-else id="practice-question" :value="item.content" :format="item.contentFormat" />
      <LiteQuestionInput v-if="lite" :question="item" label-id="practice-question" :disabled="pending || Boolean(receipt)"
        :model-value="answers[item.id]" @update:model-value="edit" />
      <QuestionInput v-else :question="item" label-id="practice-question" :disabled="pending || Boolean(receipt)"
        :value="answers[item.id]" @change="edit" />
      <div class="button-row">
        <EditorButton :lite="lite" :disabled="index === 0" @click="move(index - 1)">上一题</EditorButton>
        <EditorButton :lite="lite" :disabled="index + 1 === model.questionCount" @click="move(index + 1)">下一题</EditorButton>
        <EditorButton :lite="lite" primary :disabled="pending || !dirty" @click="submit">{{ receipt ? '核对提交' : '提交练习' }}</EditorButton>
      </div>
    </section>
  </div>
</template>
