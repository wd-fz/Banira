<script setup lang="ts">
import { Activity, Boxes, Clock3, Database, HardDrive, House, KeyRound, LogOut, Network, ShieldCheck } from '@lucide/vue'
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref } from 'vue'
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
  services?: Health[]; database?: { engine: string; schema: string };
  jobs?: { states: Record<string, number | null>; heartbeatAt?: string; oldestReadyAt?: string }
  backup?: { latestId?: string; lastTransactionBackupAt?: string }
  transaction?: { phase?: string; errorCode?: string }
  network?: { origins: Record<string, string>; tls: { mode: string; ok: boolean; errorCode?: string; certificates?: Record<string, Certificate> } }
}
interface AuditEvent { id: number; at: number; actor?: string; event: string; result: string }
const menus = [
  { name: 'overview', label: '运行概况', icon: House },
  { name: 'monitor', label: '系统监控', icon: Activity },
  { name: 'services', label: '容器服务', icon: Boxes },
  { name: 'database', label: '数据库与任务', icon: Database },
  { name: 'backup', label: '备份与版本', icon: HardDrive },
  { name: 'network', label: '网络与证书', icon: Network },
  { name: 'requests', label: '维护申请', icon: Clock3 },
  { name: 'audit', label: '安全审计', icon: ShieldCheck },
  { name: 'session', label: '个人会话', icon: KeyRound },
]
const labels: Record<Identity['role'], string> = { owner: 'Owner', operator: 'Operator', viewer: 'Viewer' }
const knownState: Record<State, string> = { current: '代理在线', stale: '代理状态陈旧', unavailable: '等待宿主代理采样' }
const currentPage = ref('overview')
const status = ref<Status>({ state: 'unavailable' })
const samples = ref<Sample[]>([])
const events = ref<AuditEvent[]>([])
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
    if (currentPage.value === 'audit') events.value = (await request<{ items: AuditEvent[] }>('/audit')).items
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

function navigate() {
  const page = location.hash.slice(1)
  currentPage.value = menus.some(item => item.name === page) ? page : 'overview'
  if (currentPage.value === 'audit') void refresh()
}

function authenticated(value: Session) {
  session.value = value
  void refresh()
}

async function logout() {
  try {
    await request('/auth/logout', {})
    session.value = undefined
    window.clearTimeout(timer)
  } catch (failure) { error.value = errorReason(failure) }
}

onMounted(async () => {
  navigate()
  window.addEventListener('hashchange', navigate)
  try { authenticated(await request('/auth/session')) }
  catch (failure) { error.value = errorReason(failure) }
  finally { ready.value = true }
})
onUnmounted(() => {
  disposed = true
  window.clearTimeout(timer)
  window.removeEventListener('hashchange', navigate)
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
        <a v-for="item in menus" :key="item.name" :href="'#' + item.name" :aria-current="currentPage === item.name ? 'page' : undefined">
          <component :is="item.icon" :size="19" aria-hidden="true" /> {{ item.label }}
        </a>
      </nav>
      <div class="ops-account"><strong>{{ view.username }}</strong><span>{{ labels[view.role] }}</span></div>
    </aside>
    <main class="ops-main">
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
        <div v-if="status.services?.length" class="ops-table-wrap"><table><thead><tr><th scope="col">服务</th><th scope="col">运行状态</th><th scope="col">健康检查</th></tr></thead>
          <tbody><tr v-for="service in status.services" :key="service.name"><th scope="row">{{ service.name }}</th><td>{{ service.state }}</td><td>{{ service.health ?? '暂无记录' }}</td></tr></tbody></table></div>
        <p v-else class="ops-muted">暂无服务状态。</p>
      </section>
      <section v-if="currentPage === 'database'" class="ops-card">
        <h2>数据库与后台任务</h2>
        <dl class="ops-facts"><dt>数据库引擎</dt><dd>{{ status.database?.engine ?? '待采样' }}</dd><dt>架构修订</dt><dd>{{ status.database?.schema ?? '待采样' }}</dd>
          <dt>Worker 心跳</dt><dd>{{ local(status.jobs?.heartbeatAt) }}</dd><dt>最早可执行任务</dt><dd>{{ local(status.jobs?.oldestReadyAt) }}</dd>
          <template v-for="(count, state) in status.jobs?.states" :key="state"><dt>{{ state }}</dt><dd>{{ count ?? '待采样' }}</dd></template></dl>
      </section>
      <section v-if="currentPage === 'backup' || currentPage === 'overview'" class="ops-card">
        <h2>备份与版本</h2>
        <dl class="ops-facts"><dt>当前版本</dt><dd>{{ status.version ?? '待采样' }}</dd>
          <dt>目标版本</dt><dd>{{ status.desiredVersion ?? '待采样' }}</dd><dt>最近快照</dt><dd>{{ status.backup?.latestId ?? '暂无记录' }}</dd>
          <dt>事务状态</dt><dd>{{ status.transaction?.phase ?? '暂无事务' }}</dd><template v-if="status.transaction?.errorCode"><dt>错误代码</dt><dd>{{ status.transaction.errorCode }}</dd></template></dl>
      </section>
      <section v-if="currentPage === 'network'" class="ops-card">
        <h2>网络与证书</h2>
        <dl class="ops-facts"><dt>证书模式</dt><dd>{{ status.network?.tls.mode ?? '待采样' }}</dd>
          <template v-for="(origin, name) in status.network?.origins" :key="name"><dt>{{ name }}</dt><dd>{{ origin }}</dd></template>
          <template v-for="(certificate, name) in status.network?.tls.certificates" :key="name"><dt>{{ name }} 到期</dt><dd>{{ local(certificate.notAfter) }}</dd><dt>SHA-256</dt><dd>{{ certificate.sha256 }}</dd></template>
          <template v-if="status.network?.tls.errorCode"><dt>诊断代码</dt><dd>{{ status.network.tls.errorCode }}</dd></template>
        </dl>
      </section>
      <RequestsPanel v-if="currentPage === 'requests'" :identity="view" />
      <section v-if="currentPage === 'audit'" class="ops-card">
        <h2>最近的安全事件</h2>
        <div v-if="events.length" class="ops-table-wrap"><table><thead><tr><th scope="col">发生时间</th><th scope="col">运维身份</th><th scope="col">事件</th><th scope="col">结果</th></tr></thead>
          <tbody><tr v-for="event in events" :key="event.id"><td>{{ local(event.at * 1000) }}</td><td>{{ event.actor ?? '匿名' }}</td><td>{{ event.event }}</td><td>{{ event.result }}</td></tr></tbody></table></div>
        <p v-else class="ops-muted">暂无审计记录。</p>
      </section>
      <section v-if="currentPage === 'session'" class="ops-card">
        <h2>独立运维会话</h2><dl class="ops-facts"><dt>账号</dt><dd>{{ view.username }}</dd><dt>身份 ID</dt><dd>{{ view.id }}</dd><dt>权限</dt><dd>{{ labels[view.role] }}</dd></dl>
        <button class="ops-button" @click="logout">撤销当前会话</button>
      </section>
    </main>
  </div>
</template>
