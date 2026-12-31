<script setup lang="ts">
import CheckField from '../../ui/components/CheckField.vue'
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { adminTabs, jobKinds, jobStates, type AccountOperation, type AdminAccount, type AdminPage, type AdminSettings } from '../../app/admin'
import { useUiController, type UiAction } from '../../app/controller'
import { formatDate } from '../../app/format'
import { roleLabel } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import LitePagination from '../../lite/LitePagination.vue'
import EditorButton from '../teacher/editor/EditorButton.vue'
import EditorField from '../teacher/editor/EditorField.vue'
import AdminUpdates from './AdminUpdates.vue'

const props = defineProps<{ model: AdminPage; lite?: boolean }>()
const { demo, operations } = useUiController()
const AdminNavigation = defineAsyncComponent(() => import('../../ui/components/AdminNavigation.vue'))
const Pagination = defineAsyncComponent(() => import('../../ui/components/AppPagination.vue'))
const AdminAI = defineAsyncComponent(() => import('./AdminAI.vue'))
const labels = { ai: 'AI 服务', overview: '概况', users: '账号', settings: '系统设置', jobs: '后台任务', audit: '操作日志', backups: '备份', updates: '系统更新' }
const actions = { deactivate: '停用账号', 'reset-password': '重置密码', 'revoke-sessions': '撤销所有会话' }
const { page, update, draft } = useQuery()
const { error, pending, notice, run, clear } = useOperation()
const settings = ref<AdminSettings>()
const search = draft('q')
const username = ref('')
const name = ref('')
const password = ref('')
const reason = ref('')
const credentials = ref<{ username: string; temporaryPassword: string }[]>()
const selection = ref<{ label: string; action: Omit<Extract<UiAction, { type: 'admin:account' }>, 'password' | 'reason'> |
  Omit<Extract<UiAction, { type: 'admin:backup' }>, 'password' | 'reason'> | { type: 'admin:create' } | { type: 'admin:settings' } }>()
const rows = computed(() => 'items' in props.model.data ? props.model.data : undefined)
watch(() => props.model, value => {
  if (value.tab === 'settings') settings.value = { ...value.data }
}, { immediate: true })

watch(() => props.model.tab, () => {
  clear()
  credentials.value = undefined
  selection.value = undefined
  password.value = ''
  reason.value = ''
})

function account(user: AdminAccount, operation: AccountOperation) {
  choose((operation === 'reactivate' ? '重新启用学生账号' : actions[operation]) + ' · ' + user.username, { type: 'admin:account', id: user.id, operation })
}

function choose(label: string, action: NonNullable<typeof selection.value>['action']) {
  clear()
  selection.value = { label, action }
  password.value = ''
  reason.value = ''
  credentials.value = undefined
}

async function confirm() {
  if (!selection.value) return
  const authorization = { password: password.value, reason: reason.value.trim() }
  const action = selection.value.action
  const result = await run(action.type === 'admin:create' ? { ...action, ...authorization, username: username.value, displayName: name.value }
    : action.type === 'admin:settings' && settings.value ? { ...action, ...authorization, settings: settings.value }
    : action.type === 'admin:account' || action.type === 'admin:backup' ? { ...action, ...authorization }
    : { type: 'page:reload', path: '/admin' })
  password.value = ''
  if (result) {
    selection.value = undefined
    reason.value = ''
    credentials.value = result.credentials
  }
}
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div><h1 v-if="!lite" id="page-title" tabindex="-1">管理后台</h1></div></header>
    <nav v-if="!demo && lite" aria-label="管理后台">
      <RouterLink v-for="tab in adminTabs" :key="tab" :to="{ name: 'admin-home', query: tab === 'overview' ? {} : { tab } }"
        :aria-current="model.tab === tab ? 'page' : undefined">{{ labels[tab] }}</RouterLink>
    </nav>
    <AdminNavigation v-else-if="!demo" :labels="labels" :current="model.tab" />
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <section v-if="selection" aria-label="确认管理操作" class="surface-card stack">
      <h2>{{ selection.label }}</h2>
      <template v-if="selection.action.type === 'admin:create'">
        <EditorField v-model="username" :lite="lite" label="教师账号" :maxlength="100" />
        <EditorField v-model="name" :lite="lite" label="教师姓名" :maxlength="80" />
      </template>
      <EditorField v-if="!operations" v-model="password" :lite="lite" label="当前管理员密码" type="password" :maxlength="256" />
      <EditorField v-model="reason" :lite="lite" label="操作理由" :maxlength="200" />
      <div class="button-row">
        <EditorButton :lite="lite" :disabled="pending || (!operations && !password) || !reason.trim()" primary @click="confirm">确认操作</EditorButton>
        <EditorButton :lite="lite" quiet :disabled="pending" @click="selection = undefined; password = ''">取消</EditorButton>
      </div>
    </section>
    <section v-if="credentials?.length" aria-label="初始密码" class="surface-card stack">
      <h2>初始密码</h2>
      <ul class="row-list"><li v-for="item in credentials" :key="item.username"><span class="row-main">{{ item.username }}</span> <code>{{ item.temporaryPassword }}</code></li></ul>
      <EditorButton :lite="lite" @click="credentials = undefined">完成</EditorButton>
    </section>
    <section v-if="model.tab === 'overview'" class="surface-card stack">
      <h2>系统概况</h2>
      <dl>
        <dt>数据库</dt><dd>{{ model.data.database }} · 迁移 {{ model.data.migration }}</dd>
        <dt>发布版本</dt><dd>{{ model.data.releaseVersion ?? '源码构建' }}</dd>
        <dt>主站</dt><dd>已响应 · {{ formatDate(model.data.serverNow) }}</dd>
        <dt>后台任务进程</dt><dd>{{ model.data.workerOnline ? '已收到心跳' : '暂无近期心跳' }}
          <template v-if="model.data.workerLastSeen"> · {{ formatDate(model.data.workerLastSeen) }}</template></dd>
        <dt>用户数</dt><dd>教师 {{ model.data.users.teacher ?? 0 }} · 学生 {{ model.data.users.student ?? 0 }} · 管理员 {{ model.data.users.admin ?? 0 }}</dd>
        <dt>班级</dt><dd>{{ model.data.classCount }}</dd>
        <dt>等待及执行中任务</dt><dd>{{ (model.data.jobs.QUEUED ?? 0) + (model.data.jobs.RUNNING ?? 0) }}</dd>
        <dt>AI 服务</dt><dd>{{ model.data.ai.enabled ? '已启用' : model.data.ai.configured ? '已配置，当前关闭' : '未配置' }}</dd>
        <dt>学生 AI 学习</dt><dd>{{ model.data.ai.learningEnabled ? '已启用' : '未启用' }}</dd>
        <dt>本月 AI 请求</dt><dd>{{ model.data.ai.monthRequests }} / {{ model.data.ai.monthLimit }}</dd>
        <dt>判分运行时</dt><dd>{{ model.data.sandboxInstalled ? '文件已安装' : '未安装' }}</dd>
        <dt>可用磁盘</dt><dd>{{ (model.data.freeBytes / 1024 ** 3).toFixed(1) }} GiB</dd>
        <dt>最近一次后台备份</dt><dd>{{ model.data.lastBackupAt ? formatDate(model.data.lastBackupAt) : '暂无' }}</dd>
      </dl>
    </section>
    <template v-else-if="model.tab === 'users'">
      <form role="search" class="surface-card controls" @submit.prevent="update({ q: search || undefined })">
        <EditorField v-model="search" :lite="lite" label="账号或姓名" />
        <EditorButton :lite="lite" submit>搜索账号</EditorButton>
        <EditorButton :lite="lite" primary @click="choose('创建教师账号', { type: 'admin:create' })">创建教师</EditorButton>
      </form>
      <p v-if="!model.data.items.length" class="surface-card empty-note">没有符合条件的账号。</p>
      <div v-else class="surface-card">
        <ul class="row-list">
          <li v-for="item in model.data.items" :key="item.id">
            <span class="row-main">
              <strong>{{ item.displayName }}</strong>
              <span class="row-meta">{{ item.username }} · {{ roleLabel[item.role] }} · {{ item.active ? '启用' : '停用' }}</span>
            </span>
            <span v-if="item.active" class="row-actions">
              <EditorButton v-for="(label, action) in actions" :key="action" :lite="lite" quiet :disabled="pending" @click="account(item, action)">{{ label }}</EditorButton>
            </span>
            <EditorButton v-else-if="item.role === 'student'" :lite="lite" quiet :disabled="pending"
              @click="account(item, 'reactivate')">重新启用学生账号</EditorButton>
          </li>
        </ul>
      </div>
    </template>
    <section v-else-if="model.tab === 'settings' && settings" class="surface-card stack">
      <h2>系统设置</h2>
      <EditorField v-model="settings.schoolName" :lite="lite" label="学校显示名称" :maxlength="80" />
      <EditorField :model-value="String(settings.classroomLimit)" :lite="lite" type="number" label="课堂人数上限"
        @update:model-value="settings.classroomLimit = Number($event)" />
      <CheckField :lite="lite" v-model="settings.personalDrafts">允许个人设备启用持久草稿</CheckField>
      <CheckField :lite="lite" v-model="settings.aiEnabled">启用已配置的 AI 服务</CheckField>
      <RouterLink :to="{ query: { tab: 'ai' } }">配置模型、代理与用量</RouterLink>
      <div><EditorButton :lite="lite" primary @click="choose('保存系统设置', { type: 'admin:settings' })">保存设置</EditorButton></div>
    </section>
    <section v-else-if="model.tab === 'jobs' || model.tab === 'backups'" class="surface-card stack">
      <h2>{{ labels[model.tab] }}</h2>
      <div class="button-row">
        <EditorButton :lite="lite" @click="run({ type: 'page:reload', path: '' })">刷新状态</EditorButton>
        <EditorButton v-if="model.tab === 'backups'" :lite="lite" primary @click="choose('排队执行服务器备份', { type: 'admin:backup' })">创建备份</EditorButton>
      </div>
      <p v-if="!model.data.items.length" class="empty-note">暂无记录。</p>
      <ul v-else class="row-list">
        <li v-for="item in model.data.items" :key="item.id">
          <div class="row-main">
            <strong>{{ jobKinds[item.kind] ?? item.kind }}</strong>
            <span class="row-meta">{{ formatDate(item.updatedAt) }} · 已执行 {{ item.attempts }} / {{ item.maxAttempts }} 次<template v-if="item.errorCode"> · {{ item.errorCode }}</template></span>
            <span v-if="item.cleanupAfter" class="row-meta">清理日期 {{ formatDate(item.cleanupAfter) }}</span>
            <details v-if="item.sha256"><summary>SHA-256 校验值</summary>
              <code><template v-for="(part, index) in item.sha256.match(/.{1,16}/g)" :key="index">{{ part }}<wbr></template></code>
            </details>
          </div>
          <span class="row-meta">{{ jobStates[item.state] ?? item.state }}</span>
          <EditorButton v-if="item.kind === 'backup' && item.state === 'FAILED'" :lite="lite" @click="choose('重试备份', { type: 'admin:backup', retryId: item.id })">重试</EditorButton>
        </li>
      </ul>
    </section>
    <section v-else-if="model.tab === 'audit'" class="surface-card stack">
      <h2>操作日志</h2>
      <p v-if="!model.data.items.length" class="empty-note">暂无记录。</p>
      <ul v-else class="row-list">
        <li v-for="item in model.data.items" :key="item.id">
          <span class="row-main">
            <strong>{{ item.action }}</strong>
            <span class="row-meta">{{ item.targetType }} {{ item.targetId }}</span>
            <span v-if="item.detail?.reason">理由：{{ item.detail.reason }}</span>
          </span>
          <span class="row-meta">{{ formatDate(item.createdAt) }}</span>
        </li>
      </ul>
    </section>
    <AdminAI v-else-if="model.tab === 'ai'" :model="model.data" :lite="lite" />
    <AdminUpdates v-else-if="model.tab === 'updates'" :model="model.data" :lite="lite" />
    <template v-if="rows">
      <LitePagination v-if="lite" :rows="rows" />
      <Pagination v-else :total="rows.total" :page="rows.page" :page-size="rows.pageSize" @page="page" />
    </template>
  </div>
</template>
