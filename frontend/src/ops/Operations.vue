<script setup lang="ts">
import { Activity, Boxes, Clock3, Database, HardDrive, House, KeyRound, LogOut, Network, ShieldCheck } from '@lucide/vue'
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { createApi } from '../app/api'
import { downloadBlob } from '../app/download'
import { RouterLink, useRoute } from 'vue-router'
import BusinessPages from './BusinessPages.vue'
import AuthForm from './AuthForm.vue'
import RequestsPanel from './RequestsPanel.vue'
import { errorReason, OpsFailure, request, type Identity, type Session } from './transport'
import type { Sample } from './MetricChart.vue'

const MetricChart = defineAsyncComponent(() => import('./MetricChart.vue'))
type State = 'current' | 'stale' | 'unavailable'
interface Health { name: string; state: string; health?: string }
interface Certificate { notAfter: string; notBefore: string; sha256: string }
interface Status {
  state: State; sampledAt?: string; source?: string; version?: string; desiredVersion?: string
  uptimeSeconds?: number; candidate?: { version?: string; digest?: string; checkedAt?: string; errorCode?: string }
  services?: Health[]; database?: { engine: string; schema: string; diagnostics?: {
    sizeBytes?: number | null; connections?: number | null; lockWaits?: number | null
  } }
  jobs?: { states: Record<string, number | null>; heartbeatAt?: string; oldestReadyAt?: string;
    recent?: { id: string; kind: string; state: string; attempts: number; updatedAt: string; errorCode?: string }[] }
  backup?: { latestId?: string; lastTransactionBackupAt?: string; items?: {
    id: string; version: string; createdAt: string; sizeBytes: number; state: string
  }[] }
  transaction?: { phase?: string; errorCode?: string }
  lifecycle?: { state?: string; version?: string; errorCode?: string }
  network?: { origins: Record<string, string>; dnsProvider?: string; endpoint?: {
    mode: string; listenAddress?: string; httpPort?: number | null; httpsPort?: number; appPort?: number; resourcePort?: number
  }; tls: { mode: string; ok: boolean; errorCode?: string; certificates?: Record<string, Certificate> } }
  logs?: { service: string; code: string; at?: number; requestId?: string }[]
}
interface AuditEvent { id: number; at: number; actor?: string; event: string; result: string }
interface BusinessAudit { id: string; at: number; actor: string; teacher?: string; method: string; path: string; reason: string; status?: number; changes?: number }
const menus = [
  { name: 'overview', label: '运行概况', icon: House },
  { name: 'monitor', label: '系统监控', icon: Activity },
  { name: 'services', label: '容器服务', icon: Boxes },
  { name: 'database', label: '数据库与任务', icon: Database },
  { name: 'backup', label: '备份与版本', icon: HardDrive },
  { name: 'network', label: '网络与证书', icon: Network },
  { name: 'requests', label: '维护申请', icon: Clock3 },
  { name: 'logs', label: '日志中心', icon: Activity },
  { name: 'audit', label: '安全审计', icon: ShieldCheck },
  { name: 'session', label: '个人会话', icon: KeyRound },
]
const labels: Record<Identity['role'], string> = { owner: 'Owner', operator: 'Operator', viewer: 'Viewer' }
const knownState: Record<State, string> = { current: '代理在线', stale: '代理状态陈旧', unavailable: '等待宿主代理采样' }
const backupStates: Record<string, string> = { available: '大小与清单一致', missing: '归档缺失', 'size-mismatch': '大小与清单不符' }
const route = useRoute()
const currentPage = computed(() => String(route.meta.diagnostic ?? 'overview'))
const workspace = computed(() => route.meta.role === 'teacher' || route.meta.role === 'admin' ? route.meta.role : undefined)
const teachers = ref<{ id: string; username: string; displayName: string }[]>([])
const teacher = ref('')
const selectedTeacher = ref<(typeof teachers.value)[number]>()
const schoolZone = ref<string>()
const findTeacher = ref('')
const businessRead = createApi()
const teachingLinks = [
  ['teacher-home', '教师工作台'], ['teacher-classes', '班级与学生'], ['teacher-templates', '作业模板'],
  ['teacher-drafts', '作业草稿'], ['teacher-bank', '题库'], ['teacher-ai', 'AI 出题'],
  ['teacher-publish', '发布'], ['teacher-schedule', '定时发布'], ['teacher-submissions', '提交与批改'],
  ['teacher-analytics', '学情'], ['teacher-exports', '导出'], ['teacher-live', '实时课堂'],
] as const

async function loadTeachers() {
  try {
    const args = new URLSearchParams({ role: 'teacher', pageSize: '100', q: findTeacher.value })
    const [selection, details] = await Promise.all([
      businessRead.get<{ items: typeof teachers.value }>('/admin/users?' + args),
      businessRead.get<{ schoolTimeZone: string }>('/admin/overview'),
    ])
    teachers.value = selectedTeacher.value && !selection.items.some(account => account.id === selectedTeacher.value?.id)
      ? [selectedTeacher.value, ...selection.items] : selection.items
    schoolZone.value = details.schoolTimeZone
  } catch (failure) { error.value = errorReason(failure) }
}
watch(workspace, value => { if (value === 'teacher' && view.value?.role === 'owner') void loadTeachers() })
const status = ref<Status>({ state: 'unavailable' })
const samples = ref<Sample[]>([])
const events = ref<AuditEvent[]>([])
const businessEvents = ref<BusinessAudit[]>([])
const session = ref<Session>()
const ready = ref(false)
const error = ref('')
const refreshing = ref(false)
let timer: number | undefined
let disposed = false
const title = computed(() => menus.find(item => item.name === currentPage.value)?.label)
const running = computed(() => status.value.services?.filter(service => service.state === 'running').length)
const last = computed(() => samples.value.at(-1))
const view = computed(() => session.value?.user)

function local(value?: string | number) {
  return value ? new Date(value).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }) : '待采样'
}

function gib(bytes?: number) {
  return bytes === undefined ? '待采样' : new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 }).format(bytes / 1024 ** 3) + ' GiB'
}

function exportDiagnostics() {
  downloadBlob('banira-diagnostics.json', new Blob([JSON.stringify(status.value, null, 2)], { type: 'application/json' }))
}

async function refresh() {
  if (!view.value || refreshing.value) return
  refreshing.value = true
  window.clearTimeout(timer)
  try {
    const [data, history] = await Promise.all([
      request<Status>('/status'), request<{ samples: Sample[] }>('/metrics'),
    ])
    status.value = data
    samples.value = history.samples
    if (currentPage.value === 'audit') {
      const audit = await request<{ items: AuditEvent[]; business: BusinessAudit[] }>('/audit')
      events.value = audit.items
      businessEvents.value = audit.business
    }
    error.value = ''
  } catch (failure) {
    if (failure instanceof OpsFailure && failure.status === 401) session.value = undefined
    else {
      status.value = { ...status.value, state: status.value.sampledAt ? 'stale' : 'unavailable' }
      error.value = errorReason(failure)
    }
  } finally {
    refreshing.value = false
    if (view.value && !disposed) timer = window.setTimeout(refresh, error.value ? 30_000 : 15_000)
  }
}

watch(currentPage, page => { if (page === 'audit') void refresh() })

function authenticated(value: Session) {
  const oldActor = session.value?.user?.id
  session.value = value
  if (value.user?.id !== oldActor) {
    selectedTeacher.value = undefined
    if (value.user?.role === 'owner') {
      try {
        const saved = JSON.parse(localStorage.getItem('banira.ops.teacher.' + value.user.id) ?? 'null')
        if (saved && /^[a-f0-9]{32}$/.test(saved.id) && typeof saved.username === 'string' &&
            typeof saved.displayName === 'string') selectedTeacher.value = saved
      } catch { /* The picker works when browser storage is unavailable. */ }
    }
    teacher.value = selectedTeacher.value?.id ?? ''
  }
  if (workspace.value === 'teacher' && value.user?.role === 'owner') void loadTeachers()
  void refresh()
}

function rememberTeacher() {
  const identity = view.value
  if (!identity || identity.role !== 'owner') return
  selectedTeacher.value = teachers.value.find(account => account.id === teacher.value)
  const key = 'banira.ops.teacher.' + identity.id
  try {
    if (selectedTeacher.value) localStorage.setItem(key, JSON.stringify(selectedTeacher.value))
    else localStorage.removeItem(key)
  } catch { /* The active selection still applies in this tab. */ }
}

async function logout() {
  try {
    await request('/auth/logout', {})
    session.value = undefined
    window.clearTimeout(timer)
  } catch (failure) { error.value = errorReason(failure) }
}

onMounted(async () => {
  try { authenticated(await request('/auth/session')) }
  catch (failure) { error.value = errorReason(failure) }
  finally { ready.value = true }
})
onUnmounted(() => {
  disposed = true
  window.clearTimeout(timer)
})
</script>

<template>
  <div v-if="!view" class="ops-entry">
    <header class="ops-entry-brand"><ShieldCheck :size="24" aria-hidden="true" /> Banira Operations</header>
    <p v-if="!ready" role="status">正在检查运维会话…</p>
    <AuthForm v-else @authenticated="authenticated" />
    <p v-if="error" class="ops-error" role="alert">{{ error }}</p>
  </div>
  <div v-else class="ops-shell">
    <aside class="ops-rail">
      <div class="ops-brand"><span><ShieldCheck :size="27" aria-hidden="true" /></span><div>Banira<small>Operations</small></div></div>
      <nav aria-label="运维导航">
        <RouterLink v-for="item in menus" :key="item.name" :to="'/' + item.name" :aria-current="currentPage === item.name ? 'page' : undefined">
          <component :is="item.icon" :size="19" aria-hidden="true" /> {{ item.label }}
        </RouterLink>
      </nav>
      <div class="ops-account"><strong>{{ view.username }}</strong><span>{{ labels[view.role] }}</span></div>
    </aside>
    <main class="ops-main">
      <nav v-if="view.role === 'owner'" class="ops-workspaces" aria-label="工作区">
        <RouterLink class="ops-button" :to="{ name: 'teacher-home' }" :aria-current="workspace === 'teacher' ? 'page' : undefined">教学管理</RouterLink>
        <RouterLink class="ops-button" :to="{ name: 'admin-home' }" :aria-current="workspace === 'admin' ? 'page' : undefined">系统管理</RouterLink>
        <RouterLink class="ops-button" to="/overview" :aria-current="!workspace ? 'page' : undefined">高级运维</RouterLink>
      </nav>
      <template v-if="workspace">
        <p v-if="view.role !== 'owner'" class="ops-error" role="alert">此工作区需要 Owner 权限。</p>
        <template v-else>
          <template v-if="workspace === 'teacher'">
            <div class="ops-scope ops-form">
              <label>查找业务归属教师<input v-model="findTeacher" @keyup.enter="loadTeachers"></label>
              <label>业务归属教师<select v-model="teacher" @change="rememberTeacher"><option value="">选择教师</option><option v-for="account in teachers" :key="account.id" :value="account.id">{{ account.displayName }}（{{ account.username }}）</option></select></label>
            </div>
            <nav class="ops-business-nav" aria-label="教学管理">
              <RouterLink v-for="[name,label] in teachingLinks" :key="name" class="ops-button" :to="{ name }">{{ label }}</RouterLink>
            </nav>
          </template>
          <p v-if="error" class="ops-error" role="alert">{{ error }}</p>
          <BusinessPages v-if="workspace === 'admin' || teacher" :key="workspace + teacher" :identity="view" :role="workspace" :teacher="teacher" :school-zone="schoolZone" />
        </template>
      </template>
      <template v-else>
      <header class="ops-header">
        <div><span class="ops-workspace">高级运维</span><h1>{{ title }}</h1></div>
        <div class="ops-toolbar">
          <span class="ops-state" :class="status.state"><i />{{ knownState[status.state] }}</span>
          <button class="ops-button" :disabled="refreshing" @click="refresh">刷新</button>
          <button class="ops-button icon" aria-label="退出登录" @click="logout"><LogOut :size="20" aria-hidden="true" /></button>
        </div>
      </header>
      <p v-if="error" class="ops-error" role="alert">{{ error }}</p>
      <p v-else-if="status.state === 'stale'" class="ops-warning" role="status">正在显示上次采样。宿主代理重新连接后会刷新。</p>
      <template v-if="currentPage === 'overview' || currentPage === 'monitor'">
        <div class="ops-metrics">
          <article><Activity :size="22" /><span>CPU 使用率</span><strong>{{ last?.cpuPercent === undefined || last.cpuPercent === null ? '待采样' : Math.round(last.cpuPercent) + '%' }}</strong></article>
          <article><Database :size="22" /><span>可用内存</span><strong>{{ gib(last?.memory?.freeBytes) }}</strong></article>
          <article><HardDrive :size="22" /><span>可用磁盘</span><strong>{{ gib(last?.disk?.freeBytes) }}</strong></article>
          <article><Boxes :size="22" /><span>运行服务</span><strong>{{ running ?? '待采样' }}</strong></article>
        </div>
        <section class="ops-card">
          <div class="ops-card-heading"><div><h2>宿主机资源</h2><p>采样时间 {{ local(status.sampledAt) }} <span v-if="status.source">· 宿主维护代理</span></p></div><Clock3 :size="21" aria-hidden="true" /></div>
          <MetricChart v-if="samples.length" :samples="samples" />
          <p v-else class="ops-muted ops-empty">宿主代理提供样本后，此处显示资源趋势。</p>
        </section>
      </template>
      <section v-if="currentPage === 'overview' || currentPage === 'services'" class="ops-card">
        <div class="ops-card-heading"><h2>服务健康</h2><span>{{ status.version ?? '版本待采样' }}</span></div>
        <p v-if="status.uptimeSeconds != null" class="ops-muted">宿主已运行 {{ Math.floor(status.uptimeSeconds / 3600) }} 小时</p>
        <div v-if="status.services?.length" class="ops-table-wrap"><table><thead><tr><th scope="col">服务</th><th scope="col">运行状态</th><th scope="col">健康检查</th></tr></thead>
          <tbody><tr v-for="service in status.services" :key="service.name"><th scope="row">{{ service.name }}</th><td>{{ service.state }}</td><td>{{ service.health ?? '暂无记录' }}</td></tr></tbody></table></div>
        <p v-else class="ops-muted">暂无服务状态。</p>
      </section>
      <section v-if="currentPage === 'database'" class="ops-card">
        <h2>数据库与后台任务</h2>
        <dl class="ops-facts"><dt>数据库引擎</dt><dd>{{ status.database?.engine ?? '待采样' }}</dd><dt>架构修订</dt><dd>{{ status.database?.schema ?? '待采样' }}</dd>
          <dt>数据库容量</dt><dd>{{ gib(status.database?.diagnostics?.sizeBytes ?? undefined) }}</dd>
          <template v-if="status.database?.engine === 'postgresql'">
            <dt>数据库连接</dt><dd>{{ status.database.diagnostics?.connections ?? '待采样' }}</dd>
            <dt>等待锁的连接</dt><dd>{{ status.database.diagnostics?.lockWaits ?? '待采样' }}</dd>
          </template>
          <dt>Worker 心跳</dt><dd>{{ local(status.jobs?.heartbeatAt) }}</dd><dt>最早可执行任务</dt><dd>{{ local(status.jobs?.oldestReadyAt) }}</dd>
          <template v-for="(count, state) in status.jobs?.states" :key="state"><dt>{{ state }}</dt><dd>{{ count ?? '待采样' }}</dd></template></dl>
        <div v-if="status.jobs?.recent?.length" class="ops-table-wrap"><table>
          <thead><tr><th scope="col">任务</th><th scope="col">状态</th><th scope="col">尝试次数</th><th scope="col">更新时间</th><th scope="col">错误代码</th></tr></thead>
          <tbody><tr v-for="job in status.jobs.recent" :key="job.id"><td>{{ job.kind }}<small class="ops-request-id">{{ job.id }}</small></td><td>{{ job.state }}</td><td>{{ job.attempts }}</td><td>{{ local(job.updatedAt) }}</td><td>{{ job.errorCode ?? '—' }}</td></tr></tbody>
        </table></div>
      </section>
      <section v-if="currentPage === 'backup' || currentPage === 'overview'" class="ops-card">
        <h2>备份与版本</h2>
        <dl class="ops-facts"><dt>当前版本</dt><dd>{{ status.version ?? '待采样' }}</dd>
          <dt>目标版本</dt><dd>{{ status.desiredVersion ?? '待采样' }}</dd><dt>最近快照</dt><dd>{{ status.backup?.latestId ?? '暂无记录' }}</dd>
          <dt>恢复点</dt><dd>{{ local(status.backup?.lastTransactionBackupAt) }}</dd>
          <dt>候选版本检查</dt><dd>{{ local(status.candidate?.checkedAt) }} {{ status.candidate?.errorCode }}</dd>
          <template v-if="status.candidate?.version"><dt>受信候选</dt><dd>{{ status.candidate.version }} {{ status.candidate.digest }}</dd></template>
          <dt>事务状态</dt><dd>{{ status.transaction?.phase ?? '暂无事务' }}</dd><template v-if="status.transaction?.errorCode"><dt>错误代码</dt><dd>{{ status.transaction.errorCode }}</dd></template>
          <template v-if="status.lifecycle?.state"><dt>控制台运行状态</dt><dd>{{ status.lifecycle.state }} {{ status.lifecycle.version }} {{ status.lifecycle.errorCode }}</dd></template></dl>
        <div v-if="currentPage === 'backup' && status.backup?.items?.length" class="ops-table-wrap"><table>
          <thead><tr><th scope="col">备份 ID</th><th scope="col">版本</th><th scope="col">创建时间</th><th scope="col">大小</th><th scope="col">归档状态</th></tr></thead>
          <tbody><tr v-for="item in status.backup.items" :key="item.id">
            <td>{{ item.id }}</td><td>{{ item.version }}</td><td>{{ local(item.createdAt) }}</td>
            <td>{{ Math.ceil(item.sizeBytes / 1024) }} KiB</td><td>{{ backupStates[item.state] ?? item.state }}</td>
          </tr></tbody>
        </table></div>
      </section>
      <section v-if="currentPage === 'network'" class="ops-card">
        <h2>网络与证书</h2>
        <dl class="ops-facts"><dt>证书模式</dt><dd>{{ status.network?.tls.mode ?? '待采样' }}</dd>
          <template v-if="status.network?.endpoint?.mode === 'managed'">
            <dt>监听地址</dt><dd>{{ status.network.endpoint.listenAddress }}</dd>
            <dt>HTTPS 端口</dt><dd>{{ status.network.endpoint.httpsPort }}</dd>
            <dt>HTTP 端口</dt><dd>{{ status.network.endpoint.httpPort ?? '已关闭' }}</dd>
          </template>
          <template v-if="status.network?.endpoint?.mode === 'external'">
            <dt>外部代理应用上游</dt><dd>{{ status.network.endpoint.appPort }}</dd>
            <dt>外部代理资源上游</dt><dd>{{ status.network.endpoint.resourcePort }}</dd>
          </template>
          <template v-if="status.network?.dnsProvider"><dt>DNS-01 服务商</dt><dd>{{ status.network.dnsProvider }}</dd></template>
          <template v-for="(origin, name) in status.network?.origins" :key="name"><dt>{{ name }}</dt><dd>{{ origin }}</dd></template>
          <template v-for="(certificate, name) in status.network?.tls.certificates" :key="name"><dt>{{ name }} 到期</dt><dd>{{ local(certificate.notAfter) }}</dd><dt>SHA-256</dt><dd>{{ certificate.sha256 }}</dd></template>
          <template v-if="status.network?.tls.errorCode"><dt>诊断代码</dt><dd>{{ status.network.tls.errorCode }}</dd></template>
        </dl>
      </section>
      <RequestsPanel v-if="currentPage === 'requests'" :identity="view" />
      <section v-if="currentPage === 'logs'" class="ops-card">
        <div class="ops-card-heading"><h2>近期服务事件</h2><button class="ops-button" :disabled="!status.sampledAt" @click="exportDiagnostics">导出脱敏诊断</button></div>
        <div v-if="status.logs?.length" class="ops-table-wrap"><table>
          <thead><tr><th scope="col">服务</th><th scope="col">事件</th><th scope="col">时间</th><th scope="col">关联 ID</th></tr></thead>
          <tbody><tr v-for="(item, index) in status.logs" :key="index"><td>{{ item.service }}</td><td>{{ item.code }}</td><td>{{ item.at ? local(item.at * 1000) : '—' }}</td><td>{{ item.requestId ?? '—' }}</td></tr></tbody>
        </table></div>
        <p v-else class="ops-muted">近期暂无可展示的服务事件。</p>
      </section>
      <section v-if="currentPage === 'audit'" class="ops-card">
        <h2>最近的安全事件</h2>
        <div v-if="events.length" class="ops-table-wrap"><table><thead><tr><th scope="col">发生时间</th><th scope="col">运维身份</th><th scope="col">事件</th><th scope="col">结果</th></tr></thead>
          <tbody><tr v-for="event in events" :key="event.id"><td>{{ local(event.at * 1000) }}</td><td>{{ event.actor ?? '匿名' }}</td><td>{{ event.event }}</td><td>{{ event.result }}</td></tr></tbody></table></div>
        <p v-else class="ops-muted">暂无审计记录。</p>
      </section>
      <section v-if="currentPage === 'audit' && view.role === 'owner'" class="ops-card">
        <h2>业务代管审计</h2>
        <div v-if="businessEvents.length" class="ops-table-wrap"><table><thead><tr>
          <th scope="col">发生时间</th><th scope="col">运维身份</th><th scope="col">业务归属</th><th scope="col">操作</th><th scope="col">代管理由</th><th scope="col">结果</th>
        </tr></thead><tbody><tr v-for="event in businessEvents" :key="event.id">
          <td>{{ local(event.at * 1000) }}</td><td>{{ event.actor }}</td><td>{{ event.teacher ?? '系统管理' }}</td>
          <td>{{ event.method }} {{ event.path }}</td><td>{{ event.reason || '—' }}</td>
          <td>{{ event.status ?? '待核对' }}<span v-if="event.changes">（{{ event.changes }} 项变更）</span></td>
        </tr></tbody></table></div>
        <p v-else class="ops-muted">暂无业务代管记录。</p>
      </section>
      <section v-if="currentPage === 'session'" class="ops-card">
        <h2>独立运维会话</h2><dl class="ops-facts"><dt>账号</dt><dd>{{ view.username }}</dd><dt>身份 ID</dt><dd>{{ view.id }}</dd><dt>权限</dt><dd>{{ labels[view.role] }}</dd></dl>
        <button class="ops-button" @click="logout">撤销当前会话</button>
      </section>
      </template>
    </main>
  </div>
</template>
