<script setup lang="ts">
import CheckField from '../../ui/components/CheckField.vue'
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { disclosureLabel, formatDate, retryLabel } from '../../app/format'
import type { Publication } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import LiteNotice from '../../lite/LiteNotice.vue'
import EditorButton from './editor/EditorButton.vue'
import EditorField from './editor/EditorField.vue'

const props = defineProps<{ model: Publication; lite?: boolean }>()
const router = useRouter()
const title = ref(props.model.title)
const hide = ref(false)
const action = ref<'withdraw' | 'stop' | 'rename' | 'delete'>()
const { pending, error, issues, notice, clear, run } = useOperation()
watch([() => props.model.id, () => props.model.title], () => {
  action.value = undefined
  title.value = props.model.title
  hide.value = false
  clear()
})
async function confirm() {
  const assignmentId = props.model.id
  if (!action.value) return
  if (action.value === 'delete') {
    if (await run({ type: 'publish:delete', assignmentId }) && props.model.id === assignmentId) {
      await router.replace({ name: 'teacher-publish' })
    }
    return
  }
  const result = await run(action.value === 'rename' ? { type: 'publish:rename', assignmentId, title: title.value.trim() }
    : action.value === 'stop' ? { type: 'publish:stop', assignmentId, hideUnstarted: hide.value }
      : { type: 'publish:withdraw', assignmentId })
  if (result) action.value = undefined
}
</script>

<template>
  <section class="surface-card stack">
    <h2>发布管理</h2>
    <p>{{ disclosureLabel(model.solutionPolicy) }}。{{ retryLabel(model.allowRetry) }}</p>
    <p v-if="model.withdrawnAt" role="status">已于 {{ formatDate(model.withdrawnAt) }} 撤回，学生不可见。</p>
    <p v-else-if="model.stoppedAt" role="status">已于 {{ formatDate(model.stoppedAt) }} 停止收题。{{ model.hideUnstarted ? '已对未开始的学生隐藏。' : '' }}</p>
    <div v-if="!action" class="button-row">
      <EditorButton v-if="!model.withdrawnAt" :lite="lite" :disabled="pending" @click="action = 'rename'">修改显示名称</EditorButton>
      <EditorButton v-if="!model.stoppedAt && !model.withdrawnAt" :lite="lite" quiet :disabled="pending" @click="action = 'stop'">停止收题</EditorButton>
      <EditorButton v-if="model.canWithdraw" :lite="lite" quiet :disabled="pending" @click="action = 'withdraw'">撤回作业</EditorButton>
      <EditorButton :lite="lite" quiet :disabled="pending" @click="action = 'delete'">删除作业</EditorButton>
    </div>
    <fieldset v-if="action" class="stack" :disabled="pending">
      <legend>{{ model.title }} · {{ model.classLabel }}</legend>
      <EditorField v-if="action === 'rename'" v-model="title" label="作业显示名称" :lite="lite" :maxlength="160" :disabled="pending" />
      <p v-else-if="action === 'withdraw'">撤回后学生将看不到这份作业。此操作无法撤销，如要恢复需重新发布。</p>
      <p v-else-if="action === 'delete'">
        删除后，这份作业会从师生列表和学情统计中移除。已提交的 {{ model.submittedCount }} 份答卷、成绩和草稿会保留。
        可在「发布作业 → 回收站」恢复，原截止时间不变。
      </p>
      <template v-else>
        <p>立即停止接收作答并保留已有成绩。仅收取学生明确提交过的答案，草稿不计分。停止后不能重新开放。</p>
        <p v-if="model.solutionPolicy === 'deadline'">答案仍在原截止时间公开。</p>
        <CheckField :lite="lite" v-model="hide">对未开始的学生隐藏作业</CheckField>
      </template>
      <div class="button-row">
        <EditorButton :lite="lite" primary :disabled="pending || (action === 'rename' && !title.trim())" @click="confirm">
          {{ action === 'delete' ? '确认删除' : action === 'rename' ? '保存显示名称' : action === 'withdraw' ? '确认撤回' : '确认停止收题' }}
        </EditorButton>
        <EditorButton :lite="lite" quiet :disabled="pending" @click="action = undefined; clear()">取消</EditorButton>
      </div>
    </fieldset>
    <LiteNotice :notice="notice" :error="error" :issues="issues" />
  </section>
</template>
