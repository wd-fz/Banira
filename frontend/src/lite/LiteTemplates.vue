<script setup lang="ts">
import { optionLabel } from '../app/format'
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useUiController } from '../app/controller'
import { formatDate, formatScore, questionTypes } from '../app/format'
import type { TemplateDetail, Templates } from '../app/models'
import { useOperation } from '../app/useOperation'
import { fields, file, text } from './form'
import LiteNotice from './LiteNotice.vue'
import LitePagination from './LitePagination.vue'
import LiteProgram from './LiteProgram.vue'
import LiteSandbox from './LiteSandbox.vue'
import LiteText from './LiteText.vue'
import SpreadsheetImport from '../views/teacher/SpreadsheetImport.vue'

const props = defineProps<{ model: TemplateDetail | Templates }>()
const controller = useUiController()
const router = useRouter()
const route = useRoute()
const demo = Boolean(controller.transferDemo)
const { run, pending, error, notice, issues } = useOperation(controller)
const templateId = computed(() => 'template' in props.model ? props.model.template.id : undefined)
const versions = computed(() => 'template' in props.model ? props.model.versions : [])
const versionId = ref(typeof route.query.version === 'string' ? route.query.version : '')
const version = computed(() => versions.value.find(item => item.id === versionId.value))
const trials = ref<Record<string, Record<string, string>>>({})
watch(versionId, () => { trials.value = {} })

function reference(questionId: string) {
  const rule = version.value?.grading?.[questionId] as { blanks?: Record<string, { accepted: string[] }> } | undefined
  return Object.fromEntries(Object.entries(rule?.blanks ?? {}).map(([id, blank]) => [id, blank.accepted[0] ?? '']))
}
watch(versions, items => {
  if (!items.some(item => item.id === versionId.value)) versionId.value = items[0]?.id ?? ''
}, { immediate: true })
const sourceId = ref('')
const remote = computed(() => props.model.sourceFiles?.sourceId === sourceId.value ? props.model.sourceFiles : undefined)
const format = ref('json')
const accept = computed(() => format.value === 'zip' ? '.zip,application/zip'
  : format.value === 'html' ? '.html,.htm,text/html' : '.json,application/json')

async function upload(event: Event) {
  const data = fields(event)
  const homework = file(data, 'file')
  const form = event.currentTarget as HTMLFormElement
  if (homework && await run({ type: 'template:import', templateId: templateId.value, file: homework, questionsFile: file(data, 'questions') })) {
    form.reset()
  }
}

function browse(path = '', cursor?: string) {
  if (sourceId.value) void run({ type: 'storage:browse', sourceId: sourceId.value, path, cursor })
}

function browseSource(event: Event) {
  sourceId.value = text(fields(event), 'source')
  browse()
}

async function copy() {
  const result = version.value && await run({ type: 'editor:copy', versionId: version.value.id })
  if (result?.draft) await router.push({ name: 'teacher-editor', params: { id: result.draft.id } })
}
</script>

<template>
  <LiteNotice :error="error" :notice="notice" :issues="issues" />
  <p v-if="!templateId">
    <RouterLink :to="{ name: 'teacher-drafts' }">作业草稿</RouterLink>
    · <RouterLink :to="{ name: 'teacher-bank' }">私人题库</RouterLink>
    · <RouterLink :to="{ name: 'teacher-ai' }">AI 出题助手</RouterLink>
  </p>
  <details v-if="!demo">
    <summary>{{ templateId ? '导入新版本' : '导入作业' }}</summary>
    <form @submit.prevent="upload">
      <p><label>作业格式<br>
        <select v-model="format">
          <option value="json">JSON 原生作业</option>
          <option value="zip">ZIP 作业包</option>
          <option value="html">HTML + 私有 JSON</option>
        </select>
      </label></p>
      <p><label>作业文件<br><input :key="format" type="file" name="file" :accept="accept" required></label></p>
      <p v-if="format === 'html'"><label>私有题目定义<br><input type="file" name="questions" accept=".json,application/json" required></label></p>
      <p v-if="format !== 'json'">请将题目与判分规则放在私有 JSON 中。</p>
      <button :disabled="pending">校验并导入</button>
    </form>
  </details>
  <details v-if="model.sources.length">
    <summary>从云端导入</summary>
    <form @submit.prevent="browseSource">
      <p><label>导入来源<br>
        <select name="source" required>
          <option value="">选择来源</option>
          <option v-for="source in model.sources" :key="source.id" :value="source.id">{{ source.name }}</option>
        </select>
      </label></p>
      <button :disabled="pending">浏览文件</button>
    </form>
    <template v-if="remote">
      <p>{{ remote.path || '根目录' }}</p>
      <button v-if="remote.path" type="button" :disabled="pending" @click="browse(remote.path.split('/').slice(0, -1).join('/'))">上一级</button>
      <ul>
        <li v-for="item in remote.files" :key="item.id">
          {{ item.name }}
          <button v-if="item.directory" type="button" :disabled="pending" @click="browse(item.id)">打开</button>
          <button v-else type="button" :disabled="pending" @click="run({ type: 'storage:import', sourceId, fileId: item.id, templateId })">导入</button>
        </li>
      </ul>
      <p v-if="!remote.files.length">目录中没有可导入作业。</p>
      <button v-if="remote.nextCursor" type="button" :disabled="pending" @click="browse(remote.path, remote.nextCursor)">更多文件</button>
    </template>
  </details>
  <template v-if="'templates' in model">
    <SpreadsheetImport kind="homework" lite />
    <ul v-if="model.templates.items.length">
      <li v-for="item in model.templates.items" :key="item.id">
        <RouterLink :to="{ name: 'teacher-template', params: { id: item.id } }">{{ item.title }}</RouterLink>
        — {{ item.renderer === 'html' ? 'HTML' : '原生' }} · {{ item.versionCount }} 个版本
      </li>
    </ul>
    <p v-else>暂无作业模板。</p>
    <LitePagination :rows="model.templates" />
  </template>
  <template v-else>
    <h2>{{ model.template.title }}</h2>
    <p v-if="version">
      <label>预览版本
        <select v-model="versionId">
          <option v-for="item in versions" :key="item.id" :value="item.id">版本 {{ item.version }} · {{ formatDate(item.createdAt) }}</option>
        </select>
      </label>
      <RouterLink :to="{ name: 'teacher-publish', query: { version: version.id } }">发布此版本</RouterLink>
      <button v-if="version.renderer === 'native'" type="button" :disabled="pending" @click="copy">复制为草稿</button>
      <a v-if="!demo" :href="'/api/v1/teacher/versions/' + version.id + '/export'">导出版本</a>
    </p>
    <template v-if="version">
      <LiteSandbox v-if="version.renderer === 'html'" :key="version.id" :id="version.id" :resource="version.html" :title="version.title + '预览'" />
      <ol>
        <li v-for="question in version.questions" :key="question.id">
          <p>{{ questionTypes[question.type] }} · {{ formatScore(question.maxScoreUnits) }} 分</p>
          <p><LiteText :value="question.content" /></p>
          <button v-if="version.renderer === 'native' && question.type !== 'short_answer' && question.type !== 'essay'"
            type="button" :disabled="pending" @click="run({ type: 'bank:import-version', versionId: version.id, questionIds: [question.id] })">收入题库</button>
          <ul v-if="'options' in question">
            <li v-for="(option, optionIndex) in question.options" :key="option.id">{{ optionLabel(optionIndex) }}. {{ option.text }}</li>
          </ul>
          <LiteProgram v-if="question.type === 'programming'" :key="version.id" :question="question"
            :value="trials[question.id] ?? reference(question.id)" editable @change="trials[question.id] = $event" />
          <details v-if="version.grading && Object.hasOwn(version.grading, question.id)">
            <summary>判分规则</summary>
            <p><textarea aria-label="判分规则" readonly cols="24" rows="5" :value="JSON.stringify(version.grading[question.id], null, 2)"></textarea></p>
          </details>
          <p v-if="version.explanations?.[question.id]">解析：<LiteText :value="version.explanations[question.id]!" /></p>
        </li>
      </ol>
    </template>
    <p v-else>暂无可预览的版本。</p>
  </template>
</template>
