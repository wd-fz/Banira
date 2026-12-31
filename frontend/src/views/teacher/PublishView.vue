<script setup lang="ts">
import { Tags } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useUiEngine } from '../../ui/engines'
import MaterialPublishForm from '../../ui/engines/md3e/PublishForm.vue'
import MiuixPublishForm from '../../ui/engines/miuix/PublishForm.vue'
import type { PublicationInput } from '../../app/controller'
import DeletedPublications from './DeletedPublications.vue'
import PublicationSummary from './PublicationSummary.vue'
import type { Publications, PublicationPreview } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import AppButton from '../../ui/components/AppButton.vue'
import AppDialog from '../../ui/components/AppDialog.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import KnowledgeEditor from './KnowledgeEditor.vue'
import PublicationTable from './PublicationTable.vue'

const props = defineProps<{ model: Publications }>()
const { field, page } = useQuery()
const deleted = field('deleted')
const engine = useUiEngine()
const draft = ref<PublicationInput>({
  versionId: field('version').value, classIds: [], deadlineLocal: '', title: '', solutionPolicy: 'question', allowRetry: false,
})
const validation = ref('')
watch(() => draft.value.classIds, () => { validation.value = '' })
// `question` outlives the dialog, so its words stay while it closes.
const asking = ref(false)
const question = ref<{ input: PublicationInput; preview: PublicationPreview }>()
const { pending, error, notice, issues, run, clear } = useOperation()
const taggable = computed(() => props.model.versionQuestions?.[draft.value.versionId] ?? [])
// Optional: knowledge points only add a breakdown to 学情分析, so the editor stays folded until asked for.
const tagging = ref(false)

async function preview() {
  const { classIds, title } = draft.value
  validation.value = classIds.length ? '' : '请选择至少一个班级。'
  if (validation.value) return
  const input: PublicationInput = { ...draft.value, classIds: [...classIds], title: title.trim() }
  const result = await run({ type: 'publish:preview', ...input })
  if (!result?.publicationPreview) return
  question.value = { input, preview: result.publicationPreview }
  asking.value = true
}

function dismiss() {
  asking.value = false
  clear()
}

async function publish() {
  if (!question.value) return
  const { input, preview } = question.value
  if (await run({ type: 'publish:confirm', ...input, expectedAudienceCount: preview.audienceCount })) {
    asking.value = false
  }
}
</script>

<template>
  <DeletedPublications v-if="deleted === '1'" :rows="model.assignments" />
  <div v-else class="page-stack">
    <PageHeading title="发布作业" description="选择作业版本和班级。默认无截止时间。">
      <template #actions>
        <AppButton :to="{ name: 'teacher-publish', query: { deleted: '1' } }" variant="text">回收站</AppButton>
        <AppButton :to="{ name: 'teacher-schedule' }" variant="outlined">定时发布</AppButton>
      </template>
    </PageHeading>
    <component :is="engine.applied === 'miuix' ? MiuixPublishForm : MaterialPublishForm"
      v-model="draft" :data="model" :pending="pending" @preview="preview">
      <AppNotice v-if="!asking" :error="validation || error" :issues="issues" :notice="notice" />
    </component>
    <div v-if="draft.versionId && taggable.length && !tagging">
      <AppButton variant="text" @click="tagging = true"><Tags :size="17" aria-hidden="true" /> 标注知识点（可选）</AppButton>
    </div>
    <KnowledgeEditor v-if="draft.versionId && taggable.length && tagging" :version-id="draft.versionId" :questions="taggable" :suggestions="model.knowledgeSuggestions ?? []" />
    <section class="section-stack">
      <div class="section-heading"><h2>发布记录</h2></div>
      <PublicationTable :rows="model.assignments" @page="page" />
    </section>
    <AppDialog :open="asking" title="确认发布作业" :presentation="engine.applied === 'miuix' ? 'sheet' : 'confirm'" :busy="pending" @close="dismiss">
      <PublicationSummary v-if="question" :preview="question.preview" />
      <AppNotice :error="error" :issues="issues" />
      <div class="dialog-actions">
        <AppButton variant="text" :disabled="pending" @click="dismiss">返回修改</AppButton>
        <AppButton :loading="pending" :disabled="question?.preview.audienceCount === 0" @click="publish">确认发布</AppButton>
      </div>
    </AppDialog>
  </div>
</template>
