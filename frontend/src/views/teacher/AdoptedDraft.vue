<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useOperation } from '../../app/useOperation'
import EditorButton from './editor/EditorButton.vue'

const props = defineProps<{ versionId: string; submissionId: string; lite?: boolean }>()
const { run, pending, error } = useOperation()
const draft = ref<string>()
async function copy() {
  const result = await run({ type: 'editor:copy', versionId: props.versionId, adoptedFrom: props.submissionId })
  draft.value = result?.draft?.id
}
</script>

<template>
  <section class="surface-card stack">
    <h2>在后续作业中使用已采纳的写法</h2>
    <p>将原作业复制到私人草稿，追加本答卷已采纳的写法。原版本和其他学生的成绩保持不变。请先检查写法中是否包含个人信息。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <RouterLink v-if="draft" :to="{ name: 'teacher-editor', params: { id: draft } }">查看包含已采纳写法的草稿</RouterLink>
    <div v-else><EditorButton :lite="lite" :disabled="pending" @click="copy">将已采纳的写法加入新草稿</EditorButton></div>
  </section>
</template>
