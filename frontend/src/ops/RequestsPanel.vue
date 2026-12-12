<script setup lang="ts">
import { ChevronDown, ClipboardList, RefreshCw } from '@lucide/vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import AuthForm from './AuthForm.vue'
import { errorReason, OpsFailure, request, type Identity } from './transport'

interface Field {
  enum?: string[]
  pattern?: string
}
interface Action { name: string; risk: string; fields: Record<string, Field> }
interface RequestRow {
  requestId: string; actorId: string; action: string; state: string; revision: number
  updatedAt: string; errorCode?: string; result?: Record<string, unknown>
}

const props = defineProps<{ identity: Identity }>()
const actions = ref<Action[]>([])
const rows = ref<RequestRow[]>([])
const selectedName = ref('')
const fields = ref<Record<string, string>>({})
const error = ref('')
const notice = ref('')
const submitting = ref(false)
const needsReauth = ref(false)
const selected = computed(() => actions.value.find(action => action.name === selectedName.value))
const writable = computed(() => props.identity.role === 'owner' || props.identity.role === 'operator')
let timer: number | undefined
let disposed = false
let queued: { action: string; requestId: string; params: Record<string, string> } | undefined

const labels: Record<string, string> = {
  'status.refresh': '立即采集状态', 'network.diagnose': '诊断部署网络', 'tls.diagnose': '诊断证书',
  'service.restart': '重启指定服务', 'backup.create': '创建完整备份', 'backup.verify': '校验备份',
  'database.check': '检查数据库', 'database.maintain': '执行数据库维护', 'jobs.retry': '重试失败任务',
  'backup.restore-drill': '独立恢复演练', 'backup.apply': '申请正式恢复', 'backup.prune': '申请清理备份',
  'release.prefetch': '预下载发行版', 'release.preflight': '发行版升级预检', 'release.update': '申请升级',
  'tls.renew': '申请托管证书续期',
}
const stages: Record<string, string> = {
  SUBMITTED: '已提交', PENDING_APPROVAL: '待宿主审批', APPROVED: '已审批',
  SCHEDULED: '等待执行', RUNNING: '执行中', SUCCEEDED: '已完成',
  FAILED_SAFE: '安全失败', RECOVERY_REQUIRED: '需要宿主恢复', CANCELLED: '已取消', EXPIRED: '已过期',
}
const fieldLabels: Record<string, string> = {
  service: '服务', backupId: '备份 ID', operation: '维护动作', version: '发行版本', jobId: '任务 ID',
}

async function refresh() {
  window.clearTimeout(timer)
  try {
    const data = await request<{ items: RequestRow[]; actions: Action[] }>('/requests')
    rows.value = data.items
    actions.value = data.actions
    if (!selectedName.value && data.actions[0]) selectedName.value = data.actions[0].name
  } catch (failure) {
    error.value = errorReason(failure)
  } finally {
    if (!disposed) timer = window.setTimeout(refresh, 8_000)
  }
}

watch(selected, action => {
  fields.value = Object.fromEntries(Object.entries(action?.fields ?? {}).map(([name, value]) => [name, value.enum?.[0] ?? '']))
}, { immediate: true })

async function send() {
  if (!queued || submitting.value) return
  submitting.value = true
  error.value = ''
  notice.value = ''
  try {
    await request('/requests', queued)
    queued = undefined
    notice.value = '申请已提交，执行结果以宿主代理状态为准。'
    await refresh()
  } catch (failure) {
    if (failure instanceof OpsFailure && failure.code === 'OPS_REAUTH_REQUIRED') needsReauth.value = true
    else error.value = errorReason(failure)
  } finally { submitting.value = false }
}

function create() {
  if (!selected.value) return
  queued = { action: selected.value.name, requestId: crypto.randomUUID().replaceAll('-', ''), params: { ...fields.value } }
  void send()
}

async function cancel(row: RequestRow) {
  try {
    await request(`/requests/${row.requestId}/cancel`, {})
    notice.value = '取消申请已提交，等待宿主确认。'
    await refresh()
  } catch (failure) { error.value = errorReason(failure) }
}

onMounted(refresh)
onUnmounted(() => { disposed = true; window.clearTimeout(timer) })
</script>

<template>
  <AuthForm v-if="needsReauth" reauth @authenticated="needsReauth = false; send()" @cancel="needsReauth = false" />
  <section v-else-if="writable" class="ops-card">
    <div class="ops-card-heading"><h2>提交维护申请</h2><ClipboardList :size="20" aria-hidden="true" /></div>
    <form v-if="selected" class="ops-form" @submit.prevent="create">
      <label>操作<select v-model="selectedName"><option v-for="action in actions" :key="action.name" :value="action.name">{{ labels[action.name] ?? action.name }}</option></select></label>
      <label v-for="(field, name) in selected.fields" :key="name">{{ fieldLabels[name] ?? name }}
        <select v-if="field.enum" v-model="fields[name]"><option v-for="value in field.enum" :key="value">{{ value }}</option></select>
        <input v-else v-model="fields[name]" :pattern="field.pattern" required>
      </label>
      <p class="ops-muted">{{ selected.risk }} · {{ selected.risk === 'R1' ? '受限诊断，由宿主代理执行' : '需要再次认证及宿主审批，并受教学窗口限制' }}</p>
      <button class="ops-button primary" :disabled="submitting">提交申请 <ChevronDown :size="15" aria-hidden="true" /></button>
    </form>
    <p v-else class="ops-muted">正在读取宿主动作权限。</p>
  </section>
  <p v-if="notice" class="ops-muted" role="status">{{ notice }}</p>
  <p v-if="error" class="ops-error" role="alert">{{ error }}</p>
  <section class="ops-card">
    <div class="ops-card-heading"><h2>维护记录</h2><button class="ops-button icon" aria-label="刷新维护记录" @click="refresh"><RefreshCw :size="16" /></button></div>
    <div v-if="rows.length" class="ops-table-wrap"><table>
      <thead><tr><th scope="col">申请</th><th scope="col">状态</th><th scope="col">最近更新</th><th scope="col">结果</th><th scope="col">操作</th></tr></thead>
      <tbody><tr v-for="row in rows" :key="row.requestId">
        <th scope="row">{{ labels[row.action] ?? row.action }}<small class="ops-request-id">{{ row.requestId }}</small></th>
        <td>{{ stages[row.state] ?? row.state }}</td><td>{{ new Date(row.updatedAt).toLocaleString('zh-CN') }}</td>
        <td>{{ row.errorCode ?? row.result?.backupId ?? '—' }}</td>
        <td><button v-if="writable && row.actorId === identity.id && ['SUBMITTED','PENDING_APPROVAL','APPROVED','SCHEDULED'].includes(row.state)" class="ops-button" @click="cancel(row)">取消申请</button></td>
      </tr></tbody>
    </table></div>
    <p v-else class="ops-muted">暂无维护申请。</p>
  </section>
</template>
