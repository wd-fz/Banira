<script setup lang="ts">
import { vSegmented } from '../../ui/segmented'
import { FolderOpen, Upload } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import type { SourceFiles, StorageSource } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppDialog from '../../ui/components/AppDialog.vue'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AppFile from '../../ui/components/AppFile.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppSelect from '../../ui/components/AppSelect.vue'

const props = defineProps<{ open: boolean; sources: StorageSource[]; sourceFiles?: SourceFiles; templateId?: string }>()
const emit = defineEmits<{ close: []; imported: [message: string] }>()
const mode = ref<'local' | 'cloud'>('local')
const format = ref('json')
const file = ref<File | null>(null)
const questions = ref<File | null>(null)
const sourceId = ref('')
const remote = computed(() => props.sourceFiles?.sourceId === sourceId.value ? props.sourceFiles : undefined)
const { pending, error, issues, run, clear } = useOperation()
const formats = [{ id: 'json', text: 'JSON 原生作业' }, { id: 'zip', text: 'ZIP 作业包' }, { id: 'html', text: 'HTML + 私有 JSON' }]
const accept = computed(() => format.value === 'zip' ? '.zip,application/zip' : format.value === 'html' ? '.html,.htm,text/html' : '.json,application/json')

watch(() => props.open, open => {
  if (open) {
    clear()
    mode.value = 'local'
    format.value = 'json'
    sourceId.value = ''
  }
})
watch([format, () => props.open], () => {
  file.value = null
  questions.value = null
})

async function upload() {
  if (!file.value) return
  const result = await run({ type: 'template:import', templateId: props.templateId, file: file.value, questionsFile: questions.value ?? undefined })
  if (result) emit('imported', result.message ?? '作业已导入。')
}

async function importRemote(fileId: string) {
  const result = await run({ type: 'storage:import', sourceId: sourceId.value, fileId, templateId: props.templateId })
  if (result) emit('imported', result.message ?? '作业已导入。')
}

function browse(path = '', cursor?: string) {
  if (sourceId.value) void run({ type: 'storage:browse', sourceId: sourceId.value, path, cursor })
}
</script>

<template>
  <AppDialog :open="open" :title="templateId ? '导入新版本' : '导入作业'" presentation="sheet" :busy="pending" @close="emit('close')">
    <div v-segmented class="filter-row" aria-label="导入来源">
      <button type="button" :aria-pressed="mode === 'local'" :disabled="pending" @click="mode = 'local'; clear()">本地上传</button>
      <button type="button" :aria-pressed="mode === 'cloud'" :disabled="pending" @click="mode = 'cloud'; clear()">云端导入</button>
    </div>
    <form v-if="mode === 'local'" class="stack" @submit.prevent="upload">
      <AppSelect v-model="format" label="作业格式" :options="formats" :disabled="pending" />
      <AppFile :key="format" v-model="file" :label="format === 'html' ? 'HTML 文件' : '作业文件'" :accept="accept" :disabled="pending" required
        :hint="format === 'zip' ? 'ZIP 上限 20 MiB' : '文件上限 2 MiB'" />
      <AppFile v-if="format === 'html'" v-model="questions" label="私有题目定义" accept=".json,application/json" hint="选择配套的 questions.json。" :disabled="pending" required />
      <AppNotice v-if="format !== 'json'">请勿在公开 HTML、脚本或其他资源中放入标准答案、判分逻辑、凭据或真实学生资料。</AppNotice>
      <AppNotice :error="error" :issues="issues" />
      <div class="dialog-actions"><AppButton type="submit" :loading="pending"><Upload :size="18" aria-hidden="true" /> 校验并导入</AppButton></div>
    </form>
    <AppEmpty v-else-if="!sources.length" title="尚未配置云端导入来源" description="可以使用本地作业文件。" />
    <section v-else class="section-stack">
      <form class="controls" @submit.prevent="browse()">
        <AppSelect v-model="sourceId" label="导入来源" placeholder="选择来源" :options="sources.map(source => ({ id: source.id, text: source.name }))" :disabled="pending" required />
        <AppButton variant="outlined" type="submit" :loading="pending">浏览文件</AppButton>
      </form>
      <AppNotice>请确认公开资源中只包含可下发给学生的内容。</AppNotice>
      <AppNotice :error="error" :issues="issues" />
      <div v-if="remote" class="section-stack">
        <div class="section-heading">
          <p class="muted">{{ remote.path || '根目录' }}</p>
          <AppButton v-if="remote.path" variant="text" :disabled="pending" @click="browse(remote.path.split('/').slice(0, -1).join('/'))">上一级</AppButton>
        </div>
        <AppEmpty v-if="!remote.files.length" title="目录中没有可导入作业" />
        <div v-for="item in remote.files" :key="item.id" class="remote-row">
          <span>{{ item.name }}</span>
          <AppButton v-if="item.directory" variant="text" :disabled="pending" @click="browse(item.id)"><FolderOpen :size="17" aria-hidden="true" /> 打开</AppButton>
          <AppButton v-else variant="tonal" :disabled="pending" @click="importRemote(item.id)">导入</AppButton>
        </div>
        <div v-if="remote.nextCursor"><AppButton variant="outlined" :loading="pending" @click="browse(remote.path, remote.nextCursor || undefined)">更多文件</AppButton></div>
      </div>
    </section>
  </AppDialog>
</template>

<style scoped>
.remote-row { display: flex; justify-content: space-between; align-items: center; gap: .5rem; border-bottom: 1px solid var(--app-border); }
.remote-row > span { overflow-wrap: anywhere; }
</style>
