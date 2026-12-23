<script setup lang="ts">
import { optionLabel } from '../../app/format'
import { Tags, Upload } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUiController } from '../../app/controller'
import { formatDate, formatScore, questionTypes } from '../../app/format'
import type { TemplateDetail } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppChip from '../../ui/components/AppChip.vue'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppSelect from '../../ui/components/AppSelect.vue'
import BusinessDownload from '../../ui/components/BusinessDownload.vue'
import HtmlFrame from '../../ui/components/HtmlFrame.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import RichContent from '../../ui/components/RichContent.vue'
import ProgramInput from '../student/ProgramInput.vue'
import KnowledgeEditor from './KnowledgeEditor.vue'
import TemplateImport from './TemplateImport.vue'

const props = defineProps<{ model: TemplateDetail }>()
const controller = useUiController()
const { setFrame } = controller
const route = useRoute()
const router = useRouter()
const { error, pending, notice: actionNotice, run } = useOperation(controller)
const open = ref(false)
const notice = ref('')
const versionId = ref(typeof route.query.version === 'string' ? route.query.version : '')
const version = computed(() => props.model.versions.find(item => item.id === versionId.value))
// Programs open filled with each blank's first accepted answer, so the reference solution can be run here.
const trials = ref<Record<string, Record<string, string>>>({})
function reference(questionId: string) {
  const rule = version.value?.grading?.[questionId] as { blanks?: Record<string, { accepted: string[] }> } | undefined
  return Object.fromEntries(Object.entries(rule?.blanks ?? {}).map(([id, blank]) => [id, blank.accepted[0] ?? '']))
}
watch(versionId, () => { trials.value = {} })
const taggable = computed(() => (version.value?.questions ?? []).map(question => ({
  id: question.id, type: question.type, content: question.content, knowledge: version.value?.knowledge?.[question.id] ?? [],
})))
/** Points used across this template's versions, most frequent first. */
const suggestions = computed(() => {
  const counts = new Map<string, number>()
  for (const item of props.model.versions) for (const list of Object.values(item.knowledge ?? {})) for (const name of list ?? []) counts.set(name, (counts.get(name) ?? 0) + 1)
  return [...counts].sort((a, b) => b[1] - a[1]).map(([name]) => name)
})
const editing = ref(false)
async function copy() {
  const result = version.value && await run({ type: 'editor:copy', versionId: version.value.id })
  if (result?.draft) await router.push({ name: 'teacher-editor', params: { id: result.draft.id } })
}
watch(() => props.model.versions, versions => {
  if (!versions.some(item => item.id === versionId.value)) versionId.value = versions[0]?.id ?? ''
}, { immediate: true })
</script>

<template>
  <div class="page-stack">
    <PageHeading :title="model.template.title" :description="version?.description" :description-format="version?.descriptionFormat"
      :back="{ to: { name: 'teacher-templates' }, label: '作业模板' }">
      <template #actions><AppButton @click="open = true"><Upload :size="18" aria-hidden="true" /> 导入新版本</AppButton></template>
    </PageHeading>
    <AppNotice :notice="actionNotice || notice" :error="error" />
    <section v-if="version" class="section-stack">
      <div class="surface-card controls">
        <AppSelect v-model="versionId" label="预览版本" :options="model.versions.map(item => ({ id: item.id, text: `版本 ${item.version} · ${formatDate(item.createdAt)}` }))" />
        <div class="control-actions">
          <AppButton variant="text" :aria-expanded="editing" @click="editing = !editing"><Tags :size="17" aria-hidden="true" /> {{ editing ? '收起知识点标注' : '标注知识点（可选）' }}</AppButton>
          <AppButton variant="tonal" data-page-motion="sheet" :to="{ name: 'teacher-publish', query: { version: version.id } }">发布此版本</AppButton>
          <AppButton v-if="version.renderer === 'native'" variant="outlined" :loading="pending" @click="copy">复制为草稿</AppButton>
          <BusinessDownload v-if="!controller.demo" :path="'/teacher/versions/' + version.id + '/export'">导出版本</BusinessDownload>
        </div>
      </div>
      <KnowledgeEditor v-if="editing" :version-id="version.id" :questions="taggable" :suggestions="suggestions" />
      <HtmlFrame v-if="version.renderer === 'html'" :key="version.id" @frame="setFrame?.(version.id, $event)" :resource="version.html" :title="`${version.title}预览`" />
      <article v-for="(question, index) in version.questions" :key="question.id" class="surface-card section-stack">
        <div class="section-heading">
          <AppChip tone="primary">第 {{ index + 1 }} 题 · {{ questionTypes[question.type] }}</AppChip><span class="muted">{{ formatScore(question.maxScoreUnits) }} 分</span>
        </div>
        <RichContent class="question-copy" :value="question.content" :format="question.contentFormat" />
        <div v-if="version.renderer === 'native' && question.type !== 'short_answer' && question.type !== 'essay'">
          <AppButton variant="text" :disabled="pending" @click="run({ type: 'bank:import-version', versionId: version.id, questionIds: [question.id] })">收入题库</AppButton>
        </div>
        <div v-if="version.knowledge?.[question.id]?.length" class="question-knowledge" aria-label="知识点">
          <span v-for="name in version.knowledge[question.id]" :key="name">{{ name }}</span>
        </div>
        <ul v-if="'options' in question" class="question-options">
          <li v-for="(option, optionIndex) in question.options" :key="option.id">{{ optionLabel(optionIndex) }}. <RichContent :value="option.text" :format="option.textFormat ?? question.contentFormat" inline /></li>
        </ul>
        <details v-if="version.grading && Object.hasOwn(version.grading, question.id)" class="private-grading">
          <summary>判分规则</summary><pre>{{ JSON.stringify(version.grading[question.id], null, 2) }}</pre>
        </details>
        <div v-if="version.explanations?.[question.id]" class="template-explanation">
          <strong>解析</strong><span class="muted">（按发布时选择的公开时机显示）</span>
          <RichContent :value="version.explanations[question.id]!" :format="version.explanationFormats?.[question.id]" />
        </div>
        <ProgramInput v-if="question.type === 'programming'" :code="question.code" :blanks="question.blanks"
          :samples="question.samples" :ignore-input-prompts="question.ignoreInputPrompts" :value="trials[question.id] ?? reference(question.id)"
          @change="trials[question.id] = $event as Record<string, string>" />
        <p v-else-if="'blanks' in question" class="muted">{{ question.blanks.length }} 个填空</p>
      </article>
    </section>
    <div v-else class="surface-card"><AppEmpty title="暂无可预览的版本" /></div>
    <TemplateImport :open="open" :sources="model.sources" :source-files="model.sourceFiles" :template-id="model.template.id" @close="open = false" @imported="notice = $event; open = false" />
  </div>
</template>

<style scoped>
.private-grading { color: var(--app-muted); }
.private-grading pre { white-space: pre-wrap; overflow-wrap: anywhere; }
.template-explanation { padding: .7rem .82rem; border-radius: 14px; background: color-mix(in srgb, var(--app-primary) 8%, var(--app-surface-low)); }
.template-explanation p { margin-top: .2rem; white-space: pre-wrap; overflow-wrap: anywhere; }
.control-actions { display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; }
.question-knowledge { display: flex; flex-wrap: wrap; gap: .35rem; }
.question-knowledge span { padding: .12rem .6rem; border-radius: 999px; background: var(--app-secondary-container); color: var(--app-on-secondary-container); font-size: .8rem; font-weight: 650; }
.question-copy { white-space: pre-wrap; overflow-wrap: anywhere; font-weight: 650; }
.question-options { margin: 0; padding-left: 1.2rem; color: var(--app-muted); }
</style>
