<script setup lang="ts">
import { Send, Tags } from '@lucide/vue'
import { computed, ref } from 'vue'
import { timeZoneLabel } from '../../app/format'
import type { PublicationInput } from '../../app/controller'
import DeletedPublications from './DeletedPublications.vue'
import PublicationClasses from './PublicationClasses.vue'
import PublicationRules from './PublicationRules.vue'
import PublicationSummary from './PublicationSummary.vue'
import type { Publications, PublicationPreview, SolutionPolicy } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import AppButton from '../../ui/components/AppButton.vue'
import AppDialog from '../../ui/components/AppDialog.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppSelect from '../../ui/components/AppSelect.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import KnowledgeEditor from './KnowledgeEditor.vue'
import PublicationTable from './PublicationTable.vue'

const props = defineProps<{ model: Publications }>()
const { field, page } = useQuery()
const deleted = field('deleted')
const versionId = ref(field('version').value)
const classIds = ref<string[]>([])
const deadlineLocal = ref('')
const validation = ref('')
const title = ref('')
const policy = ref<SolutionPolicy>('question')
const retry = ref(false)
// `question` outlives the dialog, so its words stay while it closes.
const asking = ref(false)
const question = ref<{ input: PublicationInput; preview: PublicationPreview }>()
const { pending, error, notice, issues, run, clear } = useOperation()
const taggable = computed(() => props.model.versionQuestions?.[versionId.value] ?? [])
// Optional: knowledge points only add a breakdown to 学情分析, so the editor stays folded until asked for.
const tagging = ref(false)

async function preview() {
  validation.value = classIds.value.length ? '' : '请选择至少一个班级。'
  if (validation.value) return
  const input = { versionId: versionId.value, classIds: [...classIds.value], deadlineLocal: deadlineLocal.value,
    title: title.value.trim(), solutionPolicy: policy.value, allowRetry: retry.value }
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
    <section class="surface-card stack">
      <h2>新发布</h2>
      <form class="stack" @submit.prevent="preview">
        <div class="form-grid">
          <AppSelect v-model="versionId" label="作业版本" placeholder="选择版本" :options="model.versions" required :disabled="pending" />
          <AppTextField v-model="title" label="作业显示名称（可留空）" hint="留空使用版本名称" maxlength="160" :disabled="pending" />
          <AppTextField v-model="deadlineLocal" label="截止时间" type="datetime-local" :hint="'留空则无截止时间 · ' + timeZoneLabel()" :disabled="pending" />
        </div>
        <PublicationClasses v-model="classIds" :classes="model.classes" :disabled="pending" @update:model-value="validation = ''" />
        <PublicationRules v-model:policy="policy" v-model:retry="retry" :deadline="deadlineLocal" :disabled="pending" />
        <AppNotice v-if="!asking" :error="validation || error" :issues="issues" :notice="notice" />
        <div><AppButton type="submit" :loading="pending && !asking" :disabled="!model.versions.length || !model.classes.length"><Send :size="17" aria-hidden="true" /> 预览发布</AppButton></div>
      </form>
    </section>
    <div v-if="versionId && taggable.length && !tagging">
      <AppButton variant="text" @click="tagging = true"><Tags :size="17" aria-hidden="true" /> 标注知识点（可选）</AppButton>
    </div>
    <KnowledgeEditor v-if="versionId && taggable.length && tagging" :version-id="versionId" :questions="taggable" :suggestions="model.knowledgeSuggestions ?? []" />
    <section class="section-stack">
      <div class="section-heading"><h2>发布记录</h2></div>
      <PublicationTable :rows="model.assignments" @page="page" />
    </section>
    <AppDialog :open="asking" title="确认发布作业" :busy="pending" @close="dismiss">
      <PublicationSummary v-if="question" :preview="question.preview" />
      <AppNotice :error="error" :issues="issues" />
      <div class="dialog-actions">
        <AppButton variant="text" :disabled="pending" @click="dismiss">返回修改</AppButton>
        <AppButton :loading="pending" :disabled="question?.preview.audienceCount === 0" @click="publish">确认发布</AppButton>
      </div>
    </AppDialog>
  </div>
</template>
