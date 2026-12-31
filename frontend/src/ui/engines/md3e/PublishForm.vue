<script setup lang="ts">
import { MCard } from '@m3ui-vue/m3ui-vue'
import { Send } from '@lucide/vue'
import type { PublicationInput } from '../../../app/controller'
import { timeZoneLabel } from '../../../app/format'
import type { Publications } from '../../../app/models'
import PublicationRules from '../../../views/teacher/PublicationRules.vue'
import AppButton from '../../components/AppButton.vue'
import AppSelect from '../../components/AppSelect.vue'
import AppTextField from '../../components/AppTextField.vue'
import PublicationClasses from '../../components/PublicationClasses.vue'

defineProps<{ data: Publications; pending: boolean }>()
const emit = defineEmits<{ preview: [] }>()
const draft = defineModel<PublicationInput>({ required: true })
</script>

<template>
  <form class="md-compose" aria-label="新发布" @submit.prevent="emit('preview')">
    <MCard class="md-source stack" variant="filled" shape="extra-large" container-color="surface-container-low">
      <h2>新发布</h2>
      <AppSelect v-model="draft.versionId" label="作业版本" placeholder="选择版本" :options="data.versions" required :disabled="pending" />
      <AppTextField v-model="draft.title" label="作业显示名称（可留空）" hint="留空使用版本名称" maxlength="160" :disabled="pending" />
      <PublicationClasses v-model="draft.classIds" :classes="data.classes" :disabled="pending" />
    </MCard>
    <MCard class="md-timing stack" variant="filled" shape="extra-large" container-color="surface-container">
      <AppTextField v-model="draft.deadlineLocal" label="截止时间" type="datetime-local" :hint="'留空则无截止时间 · ' + timeZoneLabel()" :disabled="pending" />
      <PublicationRules v-model:policy="draft.solutionPolicy" v-model:retry="draft.allowRetry" :deadline="draft.deadlineLocal" :disabled="pending" />
      <slot />
      <AppButton type="submit" size="md" :loading="pending" :disabled="!data.versions.length || !data.classes.length">
        <Send :size="19" aria-hidden="true" /> 预览发布
      </AppButton>
    </MCard>
  </form>
</template>

<style scoped>
.md-compose { display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(20rem, 1fr); gap: 12px; align-items: start; }
.md-compose > div { min-width: 0; padding: clamp(16px, 2.2vw, 28px); grid-template-columns: minmax(0, 1fr); }
.md-source h2 { font-size: 1.32rem; font-weight: 690; }
.md-timing > .app-button { justify-self: end; }
@media (max-width: 1000px) {
  .md-compose { grid-template-columns: minmax(0, 1fr); }
  .md-timing > .app-button { justify-self: stretch; }
}
</style>
