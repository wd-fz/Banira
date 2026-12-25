<script setup lang="ts">
import { Upload, UserPlus } from '@lucide/vue'
import { computed, ref } from 'vue'
import type { TemporaryCredential, UiAction } from '../../app/controller'
import type { ClassDetail, Student } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import AppButton from '../../ui/components/AppButton.vue'
import AppChip from '../../ui/components/AppChip.vue'
import AppDialog from '../../ui/components/AppDialog.vue'
import AppFile from '../../ui/components/AppFile.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import SpreadsheetImport from './SpreadsheetImport.vue'
import AppTable from '../../ui/components/AppTable.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import ClassDialog from './ClassDialog.vue'

const props = defineProps<{ model: ClassDetail }>()
const { page } = useQuery()
const { pending, error, issues, notice, run, clear } = useOperation()
const editor = ref(false)
const editNotice = ref('')
const dialog = ref<'create' | 'batch' | 'archive' | 'manage' | 'confirm' | 'credentials' | null>(null)
const selected = ref<Student>()
const confirmation = ref<{ title: string; description: string; action: UiAction }>()
const username = ref('')
const displayName = ref('')
const csv = ref<File | null>(null)
const credentials = ref<TemporaryCredential[]>([])
const resetting = computed(() => confirmation.value?.action.type === 'student:reset-password')
const classInfo = computed(() => props.model.classInfo)
const presentation = computed(() => {
  if (dialog.value === 'create' || dialog.value === 'batch') return 'sheet'
  if (dialog.value === 'archive' || dialog.value === 'confirm') return 'confirm'
  return undefined
})
const headers = [
  { id: 'name', label: '昵称' }, { id: 'username', label: '账号' }, { id: 'status', label: '状态' }, { id: 'actions', label: '操作' },
]
const dialogTitle = computed(() => {
  switch (dialog.value) {
    case 'create': return '添加学生'
    case 'batch': return '批量添加学生'
    case 'archive': return '归档班级？'
    case 'manage': return selected.value?.displayName ?? '管理学生'
    case 'confirm': return confirmation.value?.title ?? '确认操作'
    case 'credentials': return resetting.value ? '已恢复初始密码' : '初始密码'
    default: return ''
  }
})

function close() {
  dialog.value = null
  credentials.value = []
  csv.value = null
  username.value = ''
  displayName.value = ''
  selected.value = undefined
  confirmation.value = undefined
}
function open(kind: 'create' | 'batch' | 'archive' | 'manage') {
  clear()
  editNotice.value = ''
  dialog.value = kind
}

function manage(student: Student) {
  selected.value = student
  open('manage')
}

function restoreClass() {
  clear()
  editNotice.value = ''
  confirmation.value = {
    title: '取消归档？', description: `恢复 ${classInfo.value.name} 后，可继续管理名单和发布作业。已停用的账号将保持停用。`,
    action: { type: 'class:restore', classId: classInfo.value.id },
  }
  dialog.value = 'confirm'
}

function ask(kind: 'remove' | 'reset' | 'deactivate' | 'reactivate') {
  const student = selected.value
  if (!student) return
  switch (kind) {
    case 'remove':
      confirmation.value = {
        title: '移出班级？', description: `将 ${student.displayName} 移出本班级。历史答卷和成绩会保留。`,
        action: { type: 'student:remove', classId: classInfo.value.id, studentId: student.id },
      }
      break
    case 'reset':
      confirmation.value = {
        title: '重置密码？', description: `将 ${student.displayName} 的密码重置为 123456。现有登录会失效，重新登录后无需强制改密。`,
        action: { type: 'student:reset-password', studentId: student.id },
      }
      break
    case 'reactivate':
      confirmation.value = {
        title: '重新启用账号？', description: `${student.displayName}（${student.username}）将可用原密码重新登录，历史答卷和成绩不变。`,
        action: { type: 'student:reactivate', studentId: student.id },
      }
      break
    case 'deactivate':
      confirmation.value = {
        title: '停用账号？', description: `停用后，${student.displayName}（${student.username}）将退出所有设备，无法登录。历史答卷和成绩会保留，可在此重新启用。`,
        action: { type: 'student:deactivate', studentId: student.id },
      }
  }
  dialog.value = 'confirm'
}

async function mutate(action: UiAction, message: string) {
  const result = await run(action)
  if (!result) return
  if (result.credentials?.length) {
    credentials.value = result.credentials
    dialog.value = 'credentials'
    csv.value = null
  } else {
    editNotice.value = result.message ?? message
    close()
  }
}

function batch() {
  if (csv.value) void mutate({ type: 'student:batch', classId: classInfo.value.id, file: csv.value }, '学生名单已更新。')
}
</script>

<template>
  <div class="page-stack">
    <PageHeading :title="classInfo.name" :description="[classInfo.grade, `${classInfo.memberCount} 名学生`].filter(Boolean).join(' · ')"
      :back="{ to: { name: 'teacher-classes' }, label: '班级管理' }">
      <template #summary><AppChip v-if="classInfo.archivedAt">已归档</AppChip></template>
      <template #actions>
        <AppButton v-if="classInfo.archivedAt" @click="restoreClass">取消归档</AppButton>
        <template v-else>
          <AppButton variant="text" @click="open('archive')">归档班级</AppButton>
          <AppButton variant="outlined" @click="editor = true; clear(); editNotice = ''">编辑班级</AppButton>
        </template>
      </template>
    </PageHeading>
    <AppNotice v-if="!dialog" :notice="editNotice || notice" />
    <SpreadsheetImport v-if="!classInfo.archivedAt" kind="students" :class-id="classInfo.id" />
    <section class="section-stack">
      <div class="section-heading">
        <h2>学生名单</h2>
        <div v-if="!classInfo.archivedAt" class="button-row">
          <AppButton variant="tonal" @click="open('batch')"><Upload :size="17" aria-hidden="true" /> 导入 CSV</AppButton>
          <AppButton @click="open('create')"><UserPlus :size="18" aria-hidden="true" /> 添加学生</AppButton>
        </div>
      </div>
      <AppTable label="学生名单" :headers="headers" :rows="model.students" empty="班级暂无学生" @page="page">
        <template #default="{ row }">
          <td><strong>{{ row.displayName }}</strong></td><td data-label="账号">{{ row.username }}</td>
          <td data-label="状态"><AppChip :tone="row.active ? 'success' : 'neutral'">{{ row.active ? '已启用' : '已停用' }}</AppChip></td>
          <td><AppButton v-if="!classInfo.archivedAt" variant="text" :aria-label="`管理 ${row.displayName}`" @click="manage(row)">管理</AppButton><span v-else>—</span></td>
        </template>
      </AppTable>
    </section>
    <ClassDialog :open="editor" :class-info="classInfo" @close="editor = false" @saved="editor = false; editNotice = $event ?? '班级资料已保存。'" />
    <AppDialog :open="dialog !== null" :title="dialogTitle" :presentation="presentation" :busy="pending" @close="close">
      <form v-if="dialog === 'create'" class="stack" @submit.prevent="mutate({ type: 'student:create', classId: classInfo.id, username: username.trim(), displayName: displayName.trim() }, '学生已添加。')">
        <AppTextField v-model="username" label="学生账号" required maxlength="100" autocomplete="off" :disabled="pending" />
        <AppTextField v-model="displayName" label="学生昵称" required maxlength="80" :disabled="pending" />
        <AppNotice :error="error" :issues="issues" />
        <div class="dialog-actions"><AppButton type="submit" :loading="pending">创建学生</AppButton></div>
      </form>
      <form v-else-if="dialog === 'batch'" class="stack" @submit.prevent="batch">
        <AppFile v-model="csv" label="学生名单 CSV" accept=".csv,text/csv" hint="使用 UTF-8 编码，包含 username 和 displayName 两列。" :disabled="pending" required />
        <AppNotice :error="error" :issues="issues" />
        <div class="dialog-actions"><AppButton type="submit" :loading="pending">导入学生</AppButton></div>
      </form>
      <template v-else-if="dialog === 'archive'">
        <p>归档 {{ classInfo.name }} 后将暂停名单管理与新作业发布。历史作业与成绩会保留，可在此取消归档。</p>
        <AppNotice :error="error" />
        <div class="dialog-actions">
          <AppButton variant="text" :disabled="pending" @click="close">取消</AppButton>
          <AppButton color="error" :loading="pending" @click="mutate({ type: 'class:archive', classId: classInfo.id }, '班级已归档。')">确认归档</AppButton>
        </div>
      </template>
      <template v-else-if="dialog === 'manage' && selected">
        <p class="muted">账号 {{ selected.username }}</p>
        <div class="button-row">
          <AppButton variant="outlined" @click="ask('remove')">移出班级</AppButton>
          <AppButton v-if="selected.managed && selected.active" variant="outlined" @click="ask('reset')">重置密码</AppButton>
          <AppButton v-if="selected.managed && selected.active" variant="text" color="error" @click="ask('deactivate')">停用账号</AppButton>
          <AppButton v-if="selected.canReactivate" @click="ask('reactivate')">重新启用</AppButton>
          <p v-else-if="selected.managed && !selected.active">请联系学校管理员重新启用该账号。</p>
        </div>
      </template>
      <template v-else-if="dialog === 'confirm' && confirmation">
        <p>{{ confirmation.description }}</p>
        <AppNotice :error="error" />
        <div class="dialog-actions">
          <AppButton variant="text" :disabled="pending" @click="close">取消</AppButton>
          <AppButton :color="confirmation.action.type === 'student:reactivate' || confirmation.action.type === 'class:restore' ? 'primary' : 'error'"
            :loading="pending" @click="mutate(confirmation.action, '记录已更新。')">确认操作</AppButton>
        </div>
      </template>
      <template v-else-if="dialog === 'credentials'">
        <p>学生可直接登录，无需强制改密。初始密码相同，请提醒学生尽快自行修改。</p>
        <dl class="credentials" tabindex="0" aria-label="学生账号与初始密码">
          <template v-for="credential in credentials" :key="credential.username">
            <dt>{{ credential.username }}</dt><dd><code>{{ credential.temporaryPassword }}</code></dd>
          </template>
        </dl>
        <div class="dialog-actions"><AppButton @click="close">完成</AppButton></div>
      </template>
    </AppDialog>
  </div>
</template>

<style scoped>
.credentials { display: grid; grid-template-columns: 1fr 1fr; gap: .3rem .65rem; background: var(--app-surface-low); border-radius: 15px; padding: .65rem .9rem; max-height: 45vh; overflow: auto; overflow-wrap: anywhere; }
</style>
