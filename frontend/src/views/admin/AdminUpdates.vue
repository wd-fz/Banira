<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import type { UpdatePage, UpdateRequest } from '../../app/admin'
import { useUiController } from '../../app/controller'
import { useOperation } from '../../app/useOperation'
import { useQuery } from '../../app/useQuery'
import LitePagination from '../../lite/LitePagination.vue'
import EditorButton from '../teacher/editor/EditorButton.vue'
import EditorField from '../teacher/editor/EditorField.vue'

const props = defineProps<{ model: UpdatePage; lite?: boolean }>()
const Pagination = defineAsyncComponent(() => import('../../ui/components/AppPagination.vue'))
const route = useRoute()
const { page } = useQuery()
const controller = useUiController()
const { error, notice, pending, clear, run } = useOperation(controller)
const state = computed(() => props.model.status)
const history = computed(() => props.model.history)
const edit = ref<'request' | UpdateRequest>()
const heading = ref<HTMLElement>()
const maintenance = ref('')
const minutes = ref('60')
const reason = ref('')
const password = ref('')
const reconnecting = ref(false)
const checking = ref(false)
let returnFocus: HTMLElement | undefined
let requestId = ''
let polling = false
let timer: number | undefined
let checkingUntil = 0

const agentNames = { disabled: '未启用', offline: '代理离线', online: '在线' }
const states: Record<string, string> = {
  IDLE: '空闲', QUEUED: '等待送达', PENDING_APPROVAL: '等待宿主机批准', APPROVED: '已批准，等待维护时段',
  EXECUTING: '更新中', CHECKING: '核对版本', PREFLIGHT: '预检', STAGED: '已备齐更新文件',
  MAINTENANCE: '正在停写', BACKING_UP: '正在备份', BACKUP_VERIFIED: '备份已校验',
  SWITCHING: '切换部署', MIGRATING: '正在迁移', VERIFYING: '验证服务与数据',
  SUCCEEDED: '成功', FAILED_SAFE: '更新未完成，业务已保全', RECOVERY_REQUIRED: '需要宿主机恢复',
  CANCELLED: '已撤销', EXPIRED: '维护窗口已过期', REJECTED: '申请未通过',
}
const modes: Record<string, string> = {
  image: 'GHCR 镜像', archive: '发行归档构建', 'compose-build': 'Compose 本地构建', source: '源码部署',
}
const errors: Record<string, string> = {
  TEACHING_WINDOW: '当前有课堂、临近截止作业或判分任务，请重新选择维护时段。',
  CURRENT_VERSION_CONFLICT: '运行版本已变化，请刷新状态后重新申请。',
  UPDATE_SOURCE_UNAVAILABLE: '更新源暂时不可达，保留上次检查结果。',
  WINDOW_EXPIRED: '指定的维护时段已经结束。',
  INTERRUPTED_OR_UNVERIFIED: '请在宿主机运行 banira status 核对迁移和备份。',
}
const canSchedule = computed(() => !controller.demo && !reconnecting.value && state.value.canRequest
  && !!state.value.candidate && !state.value.checkErrorCode && !state.value.activeRequest
  && !history.value.items.some(item => item.state === 'QUEUED'))
const schoolDate = computed(() => new Intl.DateTimeFormat('zh-CN', {
  timeZone: state.value.schoolTimeZone, dateStyle: 'short', timeStyle: 'short', hourCycle: 'h23',
}))

function date(value: string | null) {
  return value ? schoolDate.value.format(new Date(value)) : '暂无'
}

function label(item: UpdateRequest) {
  return states[item.phase ?? ''] ?? states[item.state] ?? item.state
}

function cancellable(item: UpdateRequest) {
  return ['PENDING_APPROVAL', 'APPROVED'].includes(item.state) ||
    (item.state === 'EXECUTING' && ['CHECKING', 'PREFLIGHT', 'STAGED'].includes(item.phase ?? ''))
}

function choose(action: 'request' | UpdateRequest) {
  returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : undefined
  clear()
  reason.value = ''
  password.value = ''
  requestId = crypto.randomUUID().replaceAll('-', '')
  edit.value = action
  void nextTick(() => heading.value?.focus())
}

function close() {
  edit.value = undefined
  password.value = ''
  void nextTick(() => returnFocus?.focus())
}

async function poll() {
  if (controller.demo || polling || document.hidden || !controller.execute) return
  polling = true
  try {
    const result = await controller.execute({ type: 'admin:update-poll', path: route.fullPath })
    reconnecting.value = !result.ok
    if (Date.now() >= checkingUntil) checking.value = false
  } finally {
    polling = false
  }
}

onMounted(() => { timer = window.setInterval(() => void poll(), 10_000) })
onUnmounted(() => window.clearInterval(timer))
watch(() => state.value.checkedAt, () => { checking.value = false })

async function check() {
  if (await run({ type: 'admin:update-check', requestId: crypto.randomUUID().replaceAll('-', '') })) {
    checking.value = true
    checkingUntil = Date.now() + 90_000
    void poll()
  }
}

async function submit() {
  if (!edit.value) return
  const authorization = { password: password.value, reason: reason.value.trim() }
  const actual = state.value
  const result = edit.value === 'request'
    ? actual.candidate && actual.currentVersion && await run({ type: 'admin:update-request', input: {
      ...authorization, requestId, targetVersion: actual.candidate.version, expectedCurrentVersion: actual.currentVersion,
      expectedCurrentDigest: actual.currentDigest, maintenanceLocal: maintenance.value, maintenanceMinutes: Number(minutes.value),
    } })
    : await run({ type: 'admin:update-cancel', id: edit.value.requestId, expectedRevision: edit.value.revision, ...authorization })
  password.value = ''
  if (result) {
    close()
    void poll()
  }
}
</script>

<template>
  <section class="surface-card stack" aria-labelledby="system-updates">
    <h2 id="system-updates">系统更新</h2>
    <p v-if="controller.demo" role="status">前端演示 · 以下是虚构的维护记录</p>
    <p v-if="reconnecting" role="status">主站暂时不可达，正在重新连接。更新结果以维护代理的记录为准。</p>
    <dl>
      <dt>运行版本</dt><dd>{{ state.currentVersion ?? '源码构建' }}</dd>
      <dt>部署方式</dt><dd>{{ modes[state.mode] ?? state.mode }}</dd>
      <dt>数据库修订</dt><dd><code>{{ state.schemaRevision ?? '未知' }}</code></dd>
      <template v-if="state.currentDigest"><dt>镜像摘要</dt><dd><code :title="state.currentDigest">{{ state.currentDigest.slice(0, 19) }}</code></dd></template>
      <dt>维护代理</dt><dd>{{ agentNames[state.agent] }}<template v-if="state.agentLastSeenAt"> · {{ date(state.agentLastSeenAt) }}</template></dd>
      <template v-if="state.components">
        <dt>宿主机 CLI</dt><dd>{{ state.components.cli }}</dd>
        <dt>代理版本</dt><dd>{{ state.components.agent }}</dd>
        <dt>组件兼容性</dt><dd>{{ state.components.compatible ? '协议兼容，版本一致' : '请在宿主机核对版本' }} · {{ date(state.components.sampledAt) }}</dd>
      </template>
      <template v-else-if="state.agent !== 'disabled'"><dt>宿主机组件</dt><dd>暂无有效采样</dd></template>
      <dt>最后检查</dt><dd>{{ date(state.checkedAt) }}</dd>
      <dt>升级前备份</dt><dd>{{ date(state.backupAt) }}</dd>
      <dt>更新阶段</dt><dd>{{ states[state.phase] ?? state.phase }}</dd>
    </dl>
    <p v-if="state.agent === 'disabled'">如需检查或更新，请到宿主机使用维护 CLI。
      <a href="https://github.com/wd-fz/Banira/blob/main/deploy/README.md#宿主机维护命令">部署文档</a>
    </p>
    <p v-if="state.checkErrorCode" role="status">{{ errors[state.checkErrorCode] ?? state.checkErrorCode }}</p>
    <p v-if="state.activeRequest">当前申请 {{ state.activeRequest.targetVersion }} · {{ label(state.activeRequest) }}
      <span v-if="state.activeRequest.notBefore"> · {{ date(state.activeRequest.notBefore) }}（{{ state.schoolTimeZone }}）</span>
    </p>
    <div v-if="!controller.demo" class="button-row">
      <EditorButton :lite="lite" @click="poll">刷新状态</EditorButton>
      <EditorButton v-if="state.agent === 'online'" :lite="lite" :disabled="pending || checking || reconnecting" @click="check">检查更新</EditorButton>
    </div>
    <p v-if="checking" role="status">正在等待维护代理检查。</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <section v-if="state.candidate" aria-label="可用更新" class="stack">
      <h3>可用更新 {{ state.candidate.version }}</h3>
      <p>更新期间主站会暂停写入，学生提交和判分可能暂时不可用。请选择课外维护时段。</p>
      <details v-if="state.candidate.notes">
        <summary>发行说明</summary>
        <p><template v-for="(piece, index) in state.candidate.notes.match(/.{1,36}/gsu)" :key="index">{{ piece }}<wbr></template></p>
      </details>
      <div v-if="canSchedule"><EditorButton :lite="lite" primary :disabled="pending" @click="choose('request')">申请更新</EditorButton></div>
    </section>
    <form v-if="edit" aria-labelledby="confirm-update" class="stack" @submit.prevent="submit">
      <h3 id="confirm-update" ref="heading" tabindex="-1">{{ edit === 'request' ? '确认更新申请' : '确认撤销申请' }}</h3>
      <template v-if="edit === 'request'">
        <EditorField v-model="maintenance" :lite="lite" type="datetime-local" :label="'维护开始时间（' + state.schoolTimeZone + '）'" />
        <EditorField v-model="minutes" :lite="lite" type="number" label="维护窗口（15 到 240 分钟）" />
      </template>
      <EditorField v-model="reason" :lite="lite" label="操作理由" :maxlength="200" />
      <EditorField v-if="!controller.operations" v-model="password" :lite="lite" label="当前管理员密码" type="password" :maxlength="256" />
      <div class="button-row">
        <EditorButton :lite="lite" :disabled="pending" @click="close">关闭</EditorButton>
        <EditorButton :lite="lite" primary :disabled="pending || (!controller.operations && !password) || !reason.trim() || (edit === 'request' && (!maintenance || Number(minutes) < 15 || Number(minutes) > 240))"
          @click="submit">{{ edit === 'request' ? '确认提交申请' : '确认撤销' }}</EditorButton>
      </div>
    </form>
  </section>
  <section class="surface-card stack" aria-labelledby="update-history">
    <h2 id="update-history">更新记录</h2>
    <p v-if="!history.items.length">暂无申请。</p>
    <ul v-else>
      <li v-for="item in history.items" :key="item.requestId">
        {{ item.targetVersion }} · {{ label(item) }} · {{ date(item.updatedAt) }}
        <p v-if="item.errorCode">{{ errors[item.errorCode] ?? item.errorCode }}</p>
        <details v-if="item.notBefore">
          <summary>申请详情</summary>
          <p>维护时段 {{ date(item.notBefore) }} 至 {{ date(item.expiresAt) }}（{{ state.schoolTimeZone }}）</p>
          <p>申请编号 <code>{{ item.requestId.slice(0, 8) }}<wbr>{{ item.requestId.slice(8, 16) }}<wbr>{{ item.requestId.slice(16, 24) }}<wbr>{{ item.requestId.slice(24) }}</code></p>
        </details>
        <EditorButton v-if="!controller.demo && !reconnecting && state.agent === 'online' && cancellable(item)"
          :lite="lite" :disabled="pending" @click="choose(item)">撤销申请</EditorButton>
      </li>
    </ul>
    <template v-if="history.total > history.pageSize">
      <LitePagination v-if="lite" :rows="history" />
      <Pagination v-else :total="history.total" :page="history.page" :page-size="history.pageSize" @page="page" />
    </template>
  </section>
</template>
