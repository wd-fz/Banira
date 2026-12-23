<script setup lang="ts">
import { Send, Tags } from '@lucide/vue'
import { computed, ref } from 'vue'
import { timeZoneLabel } from '../../app/format'
import type { PublicationInput } from '../../app/controller'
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
const versionId = ref(field('version').value)
const classIds = ref<string[]>([])
const deadlineLocal = ref('')
const validation = ref('')
const title = ref('')
const policy = ref<SolutionPolicy>('question')
const retry = ref(false)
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
  if (result?.publicationPreview) question.value = { input, preview: result.publicationPreview }
}

function dismiss() {
  question.value = undefined
  clear()
}

async function publish() {
  if (!question.value) return
  const { input, preview } = question.value
  if (await run({ type: 'publish:confirm', ...input, expectedAudienceCount: preview.audienceCount })) {
    question.value = undefined
  }
}
</script>

<template>
  <div class="page-stack">
    <PageHeading title="发布作业" description="选择作业版本和班级。默认无截止时间。">
      <template #actions><AppButton :to="{ name: 'teacher-schedule' }" variant="outlined">定时发布</AppButton></template>
    </PageHeading>
    <section class="surface-card stack">
      <h2>新发布</h2>
      <form class="stack" @submit.prevent="preview">
        <div class="form-grid">
          <AppSelect v-model="versionId" label="作业版本" placeholder="选择版本" :options="model.versions" required :disabled="pending" />
          <AppTextField v-model="deadlineLocal" label="截止时间" type="datetime-local" :hint="'留空则无截止时间 · ' + timeZoneLabel()" :disabled="pending" />
        </div>
        <AppTextField v-model="title" label="作业显示名称（可留空）" hint="留空使用版本名称" maxlength="160" :disabled="pending" />
        <PublicationRules v-model:policy="policy" v-model:retry="retry" :deadline="deadlineLocal" :disabled="pending" />
        <fieldset class="publish-classes" :disabled="pending">
          <legend class="app-field-label">目标班级</legend>
          <p v-if="!model.classes.length" class="muted">暂无可发布的班级。</p>
          <label v-for="item in model.classes" :key="item.id">
            <input v-model="classIds" type="checkbox" :value="item.id" @change="validation = ''" />
            {{ item.text }}
          </label>
        </fieldset>
        <AppNotice v-if="!question" :error="validation || error" :issues="issues" :notice="notice" />
        <div><AppButton type="submit" :loading="pending && !question" :disabled="!model.versions.length || !model.classes.length"><Send :size="17" aria-hidden="true" /> 预览发布</AppButton></div>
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
    <AppDialog :open="Boolean(question)" title="确认发布作业" :busy="pending" @close="dismiss">
      <PublicationSummary v-if="question" :preview="question.preview" />
      <AppNotice :error="error" :issues="issues" />
      <div class="dialog-actions">
        <AppButton variant="text" :disabled="pending" @click="dismiss">返回修改</AppButton>
        <AppButton :loading="pending" :disabled="question?.preview.audienceCount === 0" @click="publish">确认发布</AppButton>
      </div>
    </AppDialog>
  </div>
</template>

<style scoped>
.publish-classes { display: flex; flex-wrap: wrap; gap: .5rem; }
.publish-classes label {
  display: flex; align-items: center; gap: .46rem; border: 1px solid var(--app-border);
  border-radius: 12px; background: var(--app-surface-low); padding: .45rem .72rem;
}
.publish-classes legend { margin-bottom: .32rem; }
.publish-classes input { accent-color: var(--app-primary); width: 17px; height: 17px; }
.publish-classes label:has(input:checked) { background: var(--app-primary-container); }
</style>
