<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useUiController } from '../../app/controller'
import type { ImportKind, SpreadsheetPreview } from '../../app/publications'
import { useOperation } from '../../app/useOperation'
import BusinessDownload from '../../ui/components/BusinessDownload.vue'
import EditorButton from './editor/EditorButton.vue'

const props = defineProps<{ kind: ImportKind; classId?: string; lite?: boolean }>()
const { demo } = useUiController()
const { pending, error, notice, run } = useOperation()
const file = ref<File>()
const preview = ref<SpreadsheetPreview>()
const partial = ref(false)
const created = ref<string>()
const credentials = ref<{ username: string; temporaryPassword: string }[]>()

function choose(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0]
  preview.value = undefined
  credentials.value = undefined
}

async function check() {
  if (!file.value) return
  const result = await run({ type: 'excel:preview', kind: props.kind, classId: props.classId, file: file.value })
  preview.value = result?.spreadsheet
  partial.value = false
}

async function commit() {
  if (!preview.value) return
  const result = await run({ type: 'excel:commit', id: preview.value.id, validRowsOnly: partial.value })
  if (result) {
    credentials.value = result.credentials
    created.value = result.draftId
    preview.value = undefined
  }
}
</script>

<template>
  <details v-if="!demo" class="surface-card stack">
    <summary>Excel 批量导入</summary>
    <div class="stack">
      <BusinessDownload :path="'/teacher/import-templates/' + kind">下载 Excel 模板</BusinessDownload>
      <label>Excel 文件 <input type="file" accept=".xlsx" :disabled="pending" @change="choose"></label>
      <div><EditorButton :lite="lite" :disabled="!file || pending" @click="check">预览 Excel 导入</EditorButton></div>
      <p v-if="error" role="alert">{{ error }}</p>
      <p v-if="notice" role="status">{{ notice }}</p>
      <template v-if="preview">
        <p>有效 {{ preview.validCount }} 行 · 有 {{ preview.errorCount }} 条错误</p>
        <ul v-if="preview.issues.length">
          <li v-for="(issue, index) in preview.issues" :key="index">{{ issue.path }} · {{ issue.message }}</li>
        </ul>
        <p v-if="preview.errorCount"><BusinessDownload :path="'/teacher/imports/' + preview.id + '/errors'">下载错误报告</BusinessDownload></p>
        <label v-if="preview.errorCount"><input v-model="partial" type="checkbox"> 仅导入有效行</label>
        <div><EditorButton primary :lite="lite" :disabled="pending || !preview.validCount || Boolean(preview.errorCount && !partial)" @click="commit">确认导入 Excel</EditorButton></div>
      </template>
      <RouterLink v-if="created" :to="{ name: 'teacher-editor', params: { id: created } }">打开导入的作业草稿</RouterLink>
      <div v-if="credentials?.length" role="region" aria-label="初始密码">
        <p>学生可直接登录，无需强制改密。初始密码相同，请提醒学生尽快自行修改。</p>
        <ul><li v-for="item in credentials" :key="item.username">{{ item.username }} <code>{{ item.temporaryPassword }}</code></li></ul>
        <EditorButton :lite="lite" @click="credentials = undefined">完成</EditorButton>
      </div>
    </div>
  </details>
</template>
