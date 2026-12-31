<script setup lang="ts">
import { MFab } from '@m3ui-vue/m3ui-vue'
import { Archive, Bot, FilePenLine, Upload } from '@lucide/vue'
import { useUiEngine } from '../engines'
import MiuixRecord from '../engines/miuix/RecordItem.vue'
import AppButton from './AppButton.vue'
import PageHeading from './PageHeading.vue'

const emit = defineEmits<{ upload: [] }>()
const engine = useUiEngine()
const links = [
  { name: 'teacher-bank', title: '私人题库', icon: Archive },
  { name: 'teacher-drafts', title: '作业草稿', icon: FilePenLine },
  { name: 'teacher-ai', title: 'AI 出题助手', icon: Bot },
]
</script>

<template>
  <PageHeading v-if="engine.applied === 'md3e'" title="作业模板" description="导入题目，预览内容并管理版本。">
    <template #actions>
      <AppButton v-for="link in links" :key="link.name" :to="{ name: link.name }" variant="tonal">{{ link.title }}</AppButton>
      <MFab icon="add" label="导入作业" @click="emit('upload')" />
    </template>
  </PageHeading>
  <template v-else-if="engine.miuix">
    <PageHeading title="作业模板" description="导入题目，预览内容并管理版本。" />
    <component :is="engine.miuix.MiuixCard" class="mx-author">
      <component :is="engine.miuix.MiuixArrowPreference" title="导入作业" aria-haspopup="dialog" @click="emit('upload')">
        <template #start><Upload :size="21" aria-hidden="true" /></template>
      </component>
      <MiuixRecord v-for="link in links" :key="link.name" :to="{ name: link.name }" :title="link.title">
        <template #icon><component :is="link.icon" :size="21" aria-hidden="true" /></template>
      </MiuixRecord>
    </component>
  </template>
</template>

<style scoped>
.mx-author > * + * { position: relative; }
.mx-author > * + *::before { content: ''; position: absolute; inset: 0 20px auto 56px; height: 1px; background: var(--app-border); }
</style>
