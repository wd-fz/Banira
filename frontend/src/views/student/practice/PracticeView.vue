<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, RouterLink, useRoute, useRouter } from 'vue-router'
import { useUiController } from '../../../app/controller'
import { draftPersistence, editedTime, personalDrafts, type CachedCopy } from '../../../app/draftPersistence'
import { formatDate, formatScore, openCell, questionTypes } from '../../../app/format'
import type { Answer, Answers } from '../../../app/models'
import type { PracticeSet } from '../../../app/practice'
import { useOperation } from '../../../app/useOperation'
import LiteQuestionInput from '../../../lite/LiteQuestionInput.vue'
import EditorButton from '../../teacher/editor/EditorButton.vue'

const props = defineProps<{ model: PracticeSet; lite?: boolean }>()
const AnswerCard = defineAsyncComponent(() => import('../AnswerCard.vue'))
const AppButton = defineAsyncComponent(() => import('../../../ui/components/AppButton.vue'))
const AppDialog = defineAsyncComponent(() => import('../../../ui/components/AppDialog.vue'))
const AppNotice = defineAsyncComponent(() => import('../../../ui/components/AppNotice.vue'))
const AppProgress = defineAsyncComponent(() => import('../../../ui/components/AppProgress.vue'))
const RichContent = defineAsyncComponent(() => import('../../../ui/components/RichContent.vue'))
const QuestionInput = defineAsyncComponent(() => import('../QuestionInput.vue'))
const router = useRouter()
const route = useRoute()
const requested = computed(() => {
  const count = Number(route.query.requested)
  return [5, 10, 20].includes(count) && count > props.model.questionCount ? count : null
})
const { viewer } = useUiController()
const { run, pending, error, code, clear } = useOperation()
const index = ref(0)
const item = computed(() => props.model.questions[index.value])
const answers = ref<Answers>({})
const receipt = ref<string>()
const asking = ref(false)
const expanded = ref(false)
const heading = ref<HTMLElement>()
const ready = ref(false)
const restored = ref(false)
const submitted = ref(false)
const failed = ref(false)
const copies = shallowRef<CachedCopy[]>([])
const personal = computed(() => viewer.value?.personalDraftsAllowed && personalDrafts(viewer.value.id))
const locked = computed(() => pending.value || Boolean(receipt.value))
const cells = computed(() => props.model.questions.map((question, i) => openCell(question, answers.value[question.id], i)))
const missing = computed(() => cells.value.filter(cell => cell.state !== 'answered'))
const answered = computed(() => cells.value.length - missing.value.length)
const reminder = computed(() => missing.value.length ? '第 ' + missing.value.map(cell => cell.index + 1).join('、') + ' 题未完成。' : '')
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

async function move(position: number) {
  expanded.value = false
  index.value = position
  if (dirty.value) void persist()
  await nextTick()
  if (props.lite) return heading.value?.focus()
  heading.value?.focus({ preventScroll: true })
  const top = heading.value?.getBoundingClientRect().top ?? 0
  if (top < 120 || top > window.innerHeight - 200) heading.value?.scrollIntoView({ block: 'start' })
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

function ask() {
  clear()
  asking.value = true
}

// Closing the dialog hands focus back to its button, so the question opens once that is done.
let jumpTo: number | undefined
function jump(position: number) {
  jumpTo = position
  asking.value = false
}
function closed() {
  if (jumpTo !== undefined) void move(jumpTo)
  jumpTo = undefined
}

async function submit() {
  if (pending.value || !dirty.value) return
  if (props.lite && !receipt.value && !window.confirm(reminder.value + '提交本次练习并查看结果？')) return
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
    <header class="page-heading"><div><RouterLink class="back-link" :to="{ name: 'student-review' }">复习</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">{{ model.title }}</h1><h2 v-else>{{ model.title }}</h2>
      <p>练习分数单独记录。未提交的答案暂存在{{ personal ? '本机' : '当前窗口' }}，最长 8 小时，退出登录后清除。</p>
    </div></header>
    <p v-if="requested" role="status">本次请求 {{ requested }} 题，符合条件且不重复的已公开题目只有 {{ model.questionCount }} 题。</p>
    <p v-if="failed" role="alert">本地暂存不可用，请在离开页面前提交。</p>
    <section v-if="copies.length" class="surface-card section-stack">
      <h2>发现不同的练习草稿</h2>
      <p>选择一份继续作答。下次保存时会替换这些旧副本。</p>
      <div class="button-row">
        <EditorButton v-for="(copy, i) in copies" :key="copy.key" :lite="lite" @click="restore(copy)">
          草稿 {{ i + 1 }} · {{ formatDate(new Date(editedTime(copy.entry)).toISOString()) }}
          · 第 {{ copy.entry.revision + 1 }} 题 {{ copy.entry.submission ? '待核对提交' : '' }}
        </EditorButton>
      </div>
    </section>
    <template v-if="ready && item">
      <p v-if="restored" role="status">已恢复练习草稿。</p>
      <p v-if="receipt && !pending" role="status">请核对上次提交，重复核对不会新增练习记录。</p>
      <template v-if="lite">
        <p role="status">已答 {{ answered }} / {{ model.questionCount }}</p>
        <nav aria-label="练习题号">
          <EditorButton v-for="cell in cells" :key="cell.index" lite :aria-current="cell.index === index ? 'step' : undefined" :aria-label="cell.label"
            @click="move(cell.index)">{{ cell.index + 1 }}{{ cell.state === 'answered' ? ' ✓' : '' }}</EditorButton>
        </nav>
        <p v-if="error" role="alert">{{ error }}</p>
        <section :key="item.id">
          <h2 ref="heading" tabindex="-1">第 {{ index + 1 }} 题</h2>
          <p id="practice-question">{{ item.content }}</p>
          <LiteQuestionInput :question="item" label-id="practice-question" :disabled="locked" :model-value="answers[item.id]" @update:model-value="edit" />
          <EditorButton lite :disabled="index === 0" @click="move(index - 1)">上一题</EditorButton>
          <EditorButton lite :disabled="index + 1 === model.questionCount" @click="move(index + 1)">下一题</EditorButton>
          <EditorButton lite :disabled="pending || !dirty" @click="submit">{{ receipt ? '核对提交' : '提交练习' }}</EditorButton>
        </section>
      </template>
      <div v-else class="answering">
        <div class="section-stack">
          <AppNotice v-if="!asking" :error="error" />
          <article :key="item.id" class="question-sheet">
            <div class="surface-card question-body">
              <div class="question-head">
                <strong>{{ questionTypes[item.type] }}</strong><span>{{ index + 1 }} / {{ model.questionCount }}</span>
                <span v-if="item.type === 'multiple_choice'">全部选对才得分</span>
                <span class="question-points">{{ formatScore(item.maxScoreUnits) }} 分</span>
              </div>
              <div id="question-title" ref="heading" role="heading" aria-level="2" tabindex="-1">
                <RichContent :value="item.content" :format="item.contentFormat" />
              </div>
              <QuestionInput :question="item" label-id="question-title" :disabled="locked" :value="answers[item.id]" @change="edit" />
            </div>
            <div class="question-controls">
              <AppButton variant="outlined" :disabled="index === 0 || pending" @click="move(index - 1)">上一题</AppButton>
              <AppButton v-if="index + 1 < model.questionCount" :disabled="pending" @click="move(index + 1)">下一题</AppButton>
              <AppButton v-else :disabled="pending || !dirty" @click="ask">检查并提交</AppButton>
            </div>
          </article>
        </div>
        <aside class="surface-card answer-panel" :data-expanded="expanded || undefined" aria-label="答题卡">
          <div class="panel-summary"><h2>答题卡</h2><span>已答 {{ answered }} / {{ model.questionCount }}</span></div>
          <button type="button" class="panel-toggle" :aria-expanded="expanded" @click="expanded = !expanded">
            <strong>已答 {{ answered }}/{{ model.questionCount }}</strong><span>{{ expanded ? '收起' : '展开' }}答题卡</span>
          </button>
          <AppProgress :value="answered" :max="model.questionCount" label="本次练习作答进度" />
          <AnswerCard :cells="cells" :current="index" label="题号导航" :disabled="pending" @select="move" />
          <div class="panel-actions"><AppButton :disabled="pending || !dirty" @click="ask">{{ receipt ? '核对提交' : '提交练习' }}</AppButton></div>
        </aside>
        <AppDialog :open="asking" title="提交本次练习？" :busy="pending" @close="asking = false" @closed="closed">
          <p>{{ receipt ? '核对时会使用同一份答案。' : (reminder || '全部题目已作答。') + '提交后可以查看每题的答案和解析。' }}</p>
          <AnswerCard v-if="missing.length && !receipt" :cells="missing" label="跳至未完成的题目" :disabled="pending" @select="jump" />
          <AppNotice :error="error" />
          <div class="dialog-actions">
            <AppButton variant="text" :disabled="pending" @click="asking = false">继续作答</AppButton>
            <AppButton :loading="pending" @click="submit">{{ receipt ? '核对提交' : '提交并查看结果' }}</AppButton>
          </div>
        </AppDialog>
      </div>
    </template>
  </div>
</template>
