<script setup lang="ts">
import type { PublicationInput } from '../../../app/controller'
import { timeZoneLabel } from '../../../app/format'
import type { Publications } from '../../../app/models'
import PublicationRules from '../../../views/teacher/PublicationRules.vue'
import AppButton from '../../components/AppButton.vue'
import AppSelect from '../../components/AppSelect.vue'
import AppTextField from '../../components/AppTextField.vue'
import PublicationClasses from '../../components/PublicationClasses.vue'
import { useMiuix } from '..'

defineProps<{ data: Publications; pending: boolean }>()
const emit = defineEmits<{ preview: [] }>()
const draft = defineModel<PublicationInput>({ required: true })
const { MiuixCard, MiuixSmallTitle } = useMiuix()
</script>

<template>
  <form class="mx-compose" aria-label="新发布" @submit.prevent="emit('preview')">
    <fieldset>
      <legend><MiuixSmallTitle>作业内容</MiuixSmallTitle></legend>
      <MiuixCard>
        <div class="mx-fields">
          <AppSelect v-model="draft.versionId" label="作业版本" placeholder="选择版本" :options="data.versions" required :disabled="pending" />
          <AppTextField v-model="draft.title" label="作业显示名称（可留空）" hint="留空使用版本名称" maxlength="160" :disabled="pending" />
        </div>
      </MiuixCard>
    </fieldset>
    <fieldset>
      <legend><MiuixSmallTitle>发布范围与时间</MiuixSmallTitle></legend>
      <MiuixCard>
        <PublicationClasses v-model="draft.classIds" :classes="data.classes" :disabled="pending" />
        <div class="mx-fields">
          <AppTextField v-model="draft.deadlineLocal" label="截止时间" type="datetime-local"
            :hint="'留空则无截止时间 · ' + timeZoneLabel()" :disabled="pending" />
        </div>
      </MiuixCard>
    </fieldset>
    <fieldset>
      <legend><MiuixSmallTitle>作答规则</MiuixSmallTitle></legend>
      <PublicationRules v-model:policy="draft.solutionPolicy" v-model:retry="draft.allowRetry" :deadline="draft.deadlineLocal" :disabled="pending" />
    </fieldset>
    <slot />
    <AppButton type="submit" size="md" :loading="pending" :disabled="!data.versions.length || !data.classes.length">预览发布</AppButton>
  </form>
</template>

<style scoped>
.mx-compose { display: grid; gap: .85rem; grid-template-columns: minmax(0, 1fr); --m-radius-md: 19px; }
.mx-compose legend { margin-bottom: 0; }
.mx-compose :deep(.m-small-title) { padding: .1rem 12px .5rem; }
.mx-fields { padding: 1.1rem 1.25rem; display: grid; gap: 1rem; grid-template-columns: minmax(0, 1fr); }
.mx-compose :deep(.app-field:not(.library-field) select) { background: var(--app-surface-low); }
.mx-compose :deep(.muted) { padding: .9rem 1.25rem; }
.mx-compose :deep(.mx-targets + .mx-fields) { border-top: 1px solid var(--app-border); }
.mx-compose > .app-button { width: min(100%, 26rem); justify-self: center; margin-top: .6rem; }
@media (min-width: 600px) {
  .mx-compose :deep(.app-field) { grid-template-columns: minmax(170px, 1fr) minmax(260px, 2fr); align-items: center; }
  .mx-compose :deep(.app-field-hint) { grid-column: 2; }
}
</style>
