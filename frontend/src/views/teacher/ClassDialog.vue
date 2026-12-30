<script setup lang="ts">
import { ref, watch } from 'vue'
import type { ClassSummary } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppDialog from '../../ui/components/AppDialog.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppTextField from '../../ui/components/AppTextField.vue'

const props = defineProps<{ open: boolean; classInfo?: ClassSummary }>()
const emit = defineEmits<{ close: []; saved: [message?: string] }>()
const name = ref('')
const grade = ref('')
const { pending, error, issues, run, clear } = useOperation()

watch(() => props.open, open => {
  if (!open) return
  clear()
  name.value = props.classInfo?.name ?? ''
  grade.value = props.classInfo?.grade ?? ''
})

async function submit() {
  const fields = { name: name.value.trim(), grade: grade.value.trim() }
  const result = await run(props.classInfo ? { type: 'class:edit', classId: props.classInfo.id, ...fields } : { type: 'class:create', ...fields })
  if (result) emit('saved', result.message)
}
</script>

<template>
  <AppDialog :open="open" :title="classInfo ? '编辑班级' : '新建班级'" presentation="sheet" :busy="pending" @close="emit('close')">
    <form class="stack" @submit.prevent="submit">
      <AppTextField v-model="name" label="班级名称" required maxlength="100" :disabled="pending" />
      <AppTextField v-model="grade" label="年级（选填）" maxlength="60" :disabled="pending" />
      <p class="muted">学情预警按年级统计。同年级各班请填写相同的年级名称。</p>
      <AppNotice :error="error" :issues="issues" />
      <div class="dialog-actions">
        <AppButton variant="text" :disabled="pending" @click="emit('close')">取消</AppButton>
        <AppButton type="submit" :loading="pending">保存班级</AppButton>
      </div>
    </form>
  </AppDialog>
</template>
