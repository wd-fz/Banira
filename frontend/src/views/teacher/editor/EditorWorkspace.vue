<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, RouterLink, useRouter } from 'vue-router'
import { useUiController } from '../../../app/controller'
import { formatDate, formatScore, optionLabel, questionTypes } from '../../../app/format'
import { newQuestion, textFormats, type AuthorQuestion, type HomeworkDocument, type TeacherDraft } from '../../../app/homeworkEditor'
import type { Answer, ContentFormat, Question } from '../../../app/models'
import { useOperation } from '../../../app/useOperation'
import BusinessDownload from '../../../ui/components/BusinessDownload.vue'
import EditorButton from './EditorButton.vue'
import EditorField from './EditorField.vue'
import EditorIssues from './EditorIssues.vue'
import QuestionFields from './QuestionFields.vue'

const QuestionOutline = defineAsyncComponent(() => import('../../../ui/components/QuestionOutline.vue'))
const RichContent = defineAsyncComponent(() => import('../../../ui/components/RichContent.vue'))
const QuestionInput = defineAsyncComponent(() => import('../../student/QuestionInput.vue'))
const props = defineProps<{ model: TeacherDraft; lite?: boolean }>()
const router = useRouter()
const controller = useUiController()
const { error, notice, issues, pending, currentDraft: operationConflict, run, clear } = useOperation()
const { error: saveError, issues: saveIssues, pending: saving, currentDraft: saveConflict, run: persist, clear: clearSave } = useOperation()
const currentDraft = computed(() => saveConflict.value ?? operationConflict.value)
const busy = computed(() => pending.value || saving.value)
const autoSaved = ref(false)
const serialize = (value: HomeworkDocument) => JSON.stringify(value)
const snapshot = ref(serialize(props.model.document))
const document = ref<HomeworkDocument>(JSON.parse(snapshot.value) as HomeworkDocument)
const revision = ref(props.model.revision)
const savedAt = ref(props.model.updatedAt)
const bank = computed(() => ({ name: 'teacher-bank', query: { draft: props.model.id, revision: revision.value } }))
const activeId = ref(document.value.questions[0]?.id)
const active = computed(() => document.value.questions.find(question => question.id === activeId.value))
const activeIndex = computed(() => document.value.questions.findIndex(question => question.id === activeId.value))
const serialized = computed(() => serialize(document.value))
const dirty = computed(() => snapshot.value !== serialized.value)
const suggestions = computed(() => [...new Set([
  ...props.model.knowledgeSuggestions ?? [],
  ...document.value.questions.filter(item => item !== active.value).flatMap(item => item.knowledgePoints ?? []),
])].filter(tag => typeof tag === 'string' && tag.trim().length > 0))
const saveStatus = computed(() => {
  if (saving.value) return '正在保存草稿…'
  if (currentDraft.value) return '草稿有冲突，已暂停自动保存'
  if (saveError.value) return '保存失败，请重试'
  if (dirty.value) return '有未保存的修改'
  return (autoSaved.value ? '已自动保存' : '已保存') + ' · ' + formatDate(savedAt.value)
})
const total = computed(() => document.value.questions.reduce((sum, question) => sum + question.maxScoreUnits, 0))
const closed = computed(() => Boolean(props.model.versionId || currentDraft.value?.versionId))
const preview = ref(false)
const trial = ref<Answer>(null)
let commitId: string | undefined

const publicQuestion = computed(() => {
  if (!active.value) return undefined
  const { id, type, content, contentFormat, maxScoreUnits, options, blanks, code, samples, language, starterCode, ignoreInputPrompts } = active.value
  return {
    id, type, content, contentFormat, maxScoreUnits,
    ...(options ? { options } : {}), ...(blanks ? { blanks } : {}),
    ...(code === undefined ? {} : { code }), ...(samples ? { samples } : {}),
    ...(type === 'programming_full' ? { language, starterCode } : {}),
    ...(type === 'programming' || type === 'programming_full' ? { ignoreInputPrompts } : {}),
  } as Question
})

function select(id?: string) {
  activeId.value = id
  trial.value = null
}

function add() {
  const question = newQuestion('single_choice')
  document.value.questions.push(question)
  select(question.id)
}

function duplicate(question: AuthorQuestion) {
  const copy = JSON.parse(JSON.stringify(question)) as AuthorQuestion
  copy.id = crypto.randomUUID().replaceAll('-', '')
  document.value.questions.splice(activeIndex.value + 1, 0, copy)
  select(copy.id)
}

function remove() {
  if (!window.confirm('删除此题？')) return
  const questions = document.value.questions
  questions.splice(activeIndex.value, 1)
  select(questions[0]?.id)
}

function move(fromId: string, to: number) {
  const questions = document.value.questions
  const from = questions.findIndex(question => question.id === fromId)
  if (from < 0 || to < 0 || to >= questions.length || from === to) return
  const [question] = questions.splice(from, 1)
  if (question) questions.splice(to, 0, question)
}

let timer: number | undefined
let disposed = false

function flush() {
  if (!disposed && dirty.value && !closed.value && !busy.value && !currentDraft.value) void save(true)
}

function schedule() {
  window.clearTimeout(timer)
  if (!disposed && dirty.value && !currentDraft.value && !closed.value) {
    timer = window.setTimeout(flush, 2000)
  }
}

watch(serialized, () => {
  if (!currentDraft.value) clear()
  schedule()
})
watch(pending, value => { if (!value) schedule() })

function load(draft: TeacherDraft) {
  window.clearTimeout(timer)
  clearSave()
  autoSaved.value = false
  snapshot.value = serialize(draft.document)
  document.value = JSON.parse(snapshot.value) as HomeworkDocument
  revision.value = draft.revision
  savedAt.value = draft.updatedAt
  select(document.value.questions.find(question => question.id === activeId.value)?.id ?? document.value.questions[0]?.id)
  commitId = undefined
  clear()
}

async function save(automatic = false) {
  if (busy.value || currentDraft.value || closed.value) return false
  window.clearTimeout(timer)
  // A second edit while the request is in flight must stay dirty until its own save succeeds.
  const sent = serialized.value
  const result = await persist({
    type: 'editor:save', id: props.model.id, baseRevision: revision.value,
    document: JSON.parse(sent) as HomeworkDocument,
  })
  if (!result?.draft) {
    if (sent !== serialized.value) schedule()
    return false
  }
  snapshot.value = sent
  autoSaved.value = automatic
  if (dirty.value) schedule()
  else if (!automatic) notice.value = result.message ?? '草稿已保存。'
  revision.value = result.draft.revision
  savedAt.value = result.draft.updatedAt
  commitId = undefined
  return true
}

async function saveAs() {
  const result = await run({ type: 'editor:create', document: document.value })
  if (!result?.draft) return
  snapshot.value = serialize(document.value)
  await router.push({ name: 'teacher-editor', params: { id: result.draft.id } })
}

async function validate() {
  await run({ type: 'editor:validate', id: props.model.id, baseRevision: revision.value, document: document.value })
}

async function commit() {
  if (dirty.value && !await save()) return
  if (dirty.value || busy.value || currentDraft.value) return
  const result = await run({ type: 'editor:commit', id: props.model.id, baseRevision: revision.value, requestId: commitId ??= crypto.randomUUID() })
  if (result?.templateId && result.versionId) {
    await router.push({ name: 'teacher-template', params: { id: result.templateId }, query: { version: result.versionId } })
  }
}

function preventUnload(event: BeforeUnloadEvent) {
  if (dirty.value) event.preventDefault()
}
function visibilityChanged() {
  if (window.document.visibilityState === 'hidden') flush()
}
onMounted(() => {
  window.addEventListener('beforeunload', preventUnload)
  window.addEventListener('online', flush)
  window.document.addEventListener('visibilitychange', visibilityChanged)
})
onUnmounted(() => {
  disposed = true
  window.clearTimeout(timer)
  window.removeEventListener('beforeunload', preventUnload)
  window.removeEventListener('online', flush)
  window.document.removeEventListener('visibilitychange', visibilityChanged)
})
onBeforeRouteLeave(() => !dirty.value || window.confirm('作业草稿有未保存的修改。离开页面？'))
</script>

<template>
  <div class="page-stack">
    <header class="page-heading">
      <div>
        <RouterLink class="back-link" :to="{ name: 'teacher-drafts' }">作业草稿</RouterLink>
        <h1 v-if="!lite" id="page-title" tabindex="-1">编辑作业</h1><h2 v-else>编辑作业</h2>
        <p role="status">{{ saveStatus }} · {{ document.questions.length }} 题 · {{ formatScore(total) }} 分</p>
      </div>
      <div v-if="!closed" class="button-row">
        <EditorButton :lite="lite" :disabled="busy || Boolean(currentDraft)" @click="save()">保存草稿</EditorButton>
        <EditorButton :lite="lite" :disabled="busy || Boolean(currentDraft)" @click="validate">校验作业</EditorButton>
        <EditorButton v-if="!controller.demo" :lite="lite" :disabled="busy || Boolean(currentDraft)" primary @click="commit">保存为作业版本</EditorButton>
        <!-- Saved every few seconds, so what needs a saved draft waits in its place instead of coming and going. -->
        <EditorButton v-if="dirty && !controller.demo" :lite="lite" quiet disabled>导出 HWF</EditorButton>
        <BusinessDownload v-else-if="!controller.demo" :path="'/teacher/homework-drafts/' + model.id + '/export'">导出 HWF</BusinessDownload>
      </div>
      <RouterLink v-else-if="model.templateId || currentDraft?.templateId"
        :to="{ name: 'teacher-template', params: { id: model.templateId || currentDraft?.templateId }, query: { version: model.versionId || currentDraft?.versionId } }">查看已保存版本</RouterLink>
    </header>
    <p v-if="controller.demo">演示草稿仅在当前演示中保存。</p>

    <section v-if="error || notice || saveError" class="surface-card stack">
      <p v-if="saveError" role="alert">{{ saveError }}</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <p v-if="notice" role="status">{{ notice }}</p>
      <EditorIssues :issues="[...issues, ...saveIssues]" :questions="document.questions" :lite="lite"
        @select="select(document.questions[$event]?.id)" />
      <div v-if="currentDraft" class="stack">
        <p>服务端修订 {{ currentDraft.revision }} · {{ currentDraft.title || '未命名作业' }} · {{ currentDraft.document.questions.length }} 题</p>
        <div class="button-row">
          <EditorButton :lite="lite" :disabled="pending || Boolean(currentDraft.versionId)" @click="load(currentDraft)">打开服务端草稿</EditorButton>
          <EditorButton :lite="lite" :disabled="pending" @click="saveAs">另存本地修改</EditorButton>
        </div>
      </div>
    </section>

    <fieldset :disabled="closed || pending" class="surface-card stack" aria-label="作业信息">
      <div class="form-grid">
        <EditorField v-model="document.title" :lite="lite" label="作业名称" :maxlength="160" />
        <EditorField :lite="lite" label="说明格式" :options="textFormats" :model-value="document.descriptionFormat ?? 'plain'"
          @update:model-value="document.descriptionFormat = $event as ContentFormat" />
      </div>
      <EditorField :lite="lite" label="作业说明" :rows="3" :maxlength="12000" :model-value="document.description ?? ''"
        @update:model-value="document.description = $event" />
    </fieldset>

    <div class="homework-editor-grid">
      <section v-if="lite" aria-label="题目导航">
        <h2>题目</h2>
        <ol>
          <li v-for="question in document.questions" :key="question.id">
            <button type="button" :aria-current="question.id === activeId ? 'step' : undefined" @click="select(question.id)">
              {{ question.content?.trim().slice(0, 26) || questionTypes[question.type] }}
            </button>
          </li>
        </ol>
        <div data-editor-field="添加题目">
          <EditorButton lite :disabled="closed || pending || document.questions.length >= 200" @click="add">添加题目</EditorButton>
          <EditorButton v-if="!closed && dirty" lite disabled>从题库选题</EditorButton>
          <EditorButton v-else-if="!closed" lite :to="bank">从题库选题</EditorButton>
        </div>
      </section>
      <QuestionOutline v-else :questions="document.questions" :active="activeId" :disabled="closed || pending" @select="select" @move="move">
        <div class="button-row" data-editor-field="添加题目">
          <EditorButton primary :disabled="closed || pending || document.questions.length >= 200" @click="add">添加题目</EditorButton>
          <EditorButton v-if="!closed" quiet :disabled="dirty" :to="bank">从题库选题</EditorButton>
        </div>
      </QuestionOutline>
      <section v-if="active" class="surface-card stack" aria-label="当前题目">
        <div class="section-heading">
          <h2>第 {{ activeIndex + 1 }} 题</h2>
          <div class="button-row">
            <EditorButton :lite="lite" quiet :disabled="closed || pending || activeIndex === 0" @click="move(active.id, activeIndex - 1)">上移</EditorButton>
            <EditorButton :lite="lite" quiet :disabled="closed || pending || activeIndex === document.questions.length - 1" @click="move(active.id, activeIndex + 1)">下移</EditorButton>
            <EditorButton :lite="lite" quiet :disabled="closed || pending || document.questions.length >= 200" @click="duplicate(active)">复制题目</EditorButton>
            <EditorButton :lite="lite" quiet :disabled="closed || pending" @click="remove">删除题目</EditorButton>
            <EditorButton :lite="lite" quiet :disabled="pending" @click="run({ type: 'bank:create', question: active, difficulty: 3, chapter: '' })">收入题库</EditorButton>
          </div>
        </div>
        <QuestionFields :key="active.id" :suggestions="suggestions" :model-value="active" :lite="lite" :disabled="closed || pending"
          @update:model-value="document.questions[activeIndex] = $event; trial = null" />
      </section>
      <aside v-if="publicQuestion" class="surface-card stack">
        <h2>学生视角</h2>
        <EditorButton :lite="lite" @click="preview = !preview">{{ preview ? '收起预览' : '预览题目' }}</EditorButton>
        <template v-if="preview">
          <template v-if="lite">
            <p>{{ publicQuestion.content }}</p>
            <ul v-if="'options' in publicQuestion"><li v-for="(option, optionIndex) in publicQuestion.options" :key="option.id">{{ optionLabel(optionIndex) }}. {{ option.text }}</li></ul>
            <pre v-if="publicQuestion.type === 'programming'">{{ publicQuestion.code }}</pre>
          </template>
          <template v-else>
            <div id="editor-question-title"><RichContent :value="publicQuestion.content" :format="publicQuestion.contentFormat" /></div>
            <QuestionInput :key="publicQuestion.id" :question="publicQuestion" :value="trial" label-id="editor-question-title" @change="trial = $event" />
          </template>
        </template>
      </aside>
    </div>
  </div>
</template>
