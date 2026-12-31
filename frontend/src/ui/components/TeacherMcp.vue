<script setup lang="ts">
import CheckField from './CheckField.vue'
import { computed, onMounted, ref, type Component } from 'vue'
import { useRoute } from 'vue-router'
import { useUiController } from '../../app/controller'
import type { Connection, McpStatus, teacherMcp } from '../../app/mcp'
import { downloadBlob } from '../../app/download'

const props = defineProps<{ client: ReturnType<typeof teacherMcp>; button?: Component; field?: Component }>()
const route = useRoute()
const { execute } = useUiController()
const flow = typeof route.query.mcp === 'string' && route.query.mcp !== 'pending' ? route.query.mcp : undefined
const status = ref<McpStatus>()
const editing = ref<Connection>()
const creating = ref(false)
const selected = ref<string[]>([])
const fullAccess = ref(false)
const name = ref('')
const days = ref(30)
const password = ref('')
const downloadPassword = ref('')
const secret = ref('')
const receipt = ref('')
const search = ref('')
const busy = ref(false)
const notice = ref('')
const error = ref('')
const modes = { read: '只读与预览', write: '允许直接编辑', confirm: '每次在网站确认' }
const events: Record<string, string> = {
  mcp_authorize: '允许授权', mcp_create: '创建凭证', mcp_permissions: '更新权限', mcp_revoke: '撤销连接',
  mcp_authorize_full: '授权完整教师权限', mcp_create_full: '创建完整教师权限凭证', mcp_permissions_full: '改为完整教师权限',
  mcp_pending: '等待确认', mcp_approve: '同意执行', mcp_deny: '已拒绝', mcp_failed: '执行失败',
  mcp_success: '执行成功', mcp_replay: '刷新令牌重复使用，已撤销',
}
const consent = computed(() => status.value?.consent)
const scope = computed(() => consent.value?.scope ?? editing.value?.scope ?? 'teacher.read teacher.write')
const canGrantAll = computed(() => ['teacher.read', 'teacher.write'].every(s => scope.value.split(' ').includes(s)))
const available = computed(() => status.value?.tools.filter(tool => tool.name === 'authoring_guide'
  || scope.value.split(' ').includes(tool.mode === 'read' ? 'teacher.read' : 'teacher.write')) ?? [])
const label = (tool: string) => status.value?.tools.find(t => t.name === tool)?.label ?? tool
const at = (time: string) => new Date(time).toLocaleString()
const config = computed(() => JSON.stringify({ mcpServers: { banira: {
  type: 'http', url: status.value?.url,
  ...(secret.value ? { headers: { Authorization: 'Bearer ' + secret.value } } : {}),
} } }, null, 2))

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = notice.value = ''
  try { await action() } catch (e) {
    error.value = e instanceof Error ? e.message : '暂时无法连接，请重试。'
  } finally {
    password.value = downloadPassword.value = ''
    busy.value = false
  }
}

async function load() {
  status.value = await props.client.status(flow)
}

function edit(item?: Connection) {
  editing.value = item
  creating.value = !item
  secret.value = receipt.value = name.value = password.value = search.value = ''
  fullAccess.value = item?.fullAccess ?? canGrantAll.value
  selected.value = item && !item.fullAccess ? [...item.tools] : available.value.filter(t =>
    ['authoring_guide', 'dashboard', 'list_classes'].includes(t.name)).map(t => t.name)
}

function cancel() {
  editing.value = undefined
  creating.value = false
  password.value = ''
}

function submit() {
  void run(async () => {
    const body = {
      fullAccess: fullAccess.value, password: password.value,
      tools: fullAccess.value ? available.value.map(t => t.name) : selected.value,
    }
    if (editing.value) {
      notice.value = (await props.client.update(editing.value.id, body)).message
    } else {
      const response = await props.client.create({ ...body, name: name.value, days: days.value, flow })
      if ('redirect' in response) { location.replace(response.redirect); return }
      secret.value = response.token
    }
    cancel()
    await load()
  })
}

function decline() {
  if (flow) void run(async () => { location.replace((await props.client.decline(flow)).redirect) })
}

function revoke(item: Connection) {
  if (!window.confirm('立即撤销“' + item.name + '”及其待确认操作？')) return
  void run(async () => {
    notice.value = (await props.client.revoke(item.id)).message
    secret.value = ''
    cancel()
    await load()
  })
}

function decide(id: string, approve: boolean, download: boolean) {
  void run(async () => {
    receipt.value = ''
    const path = route.fullPath
    try {
      const { message, result } = await props.client.decide(id, approve, download && approve ? downloadPassword.value : undefined)
      notice.value = message
      if (approve) void execute?.({ type: 'page:refresh', path })
      if (result?.base64 && download) {
        const bytes = Uint8Array.from(atob(result.base64), char => char.charCodeAt(0))
        downloadBlob('banira-export.xlsx', new Blob([bytes], { type: result.mimeType }))
      } else if (result) receipt.value = JSON.stringify(result, null, 2)
    } finally { await load() }
  })
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    notice.value = '已复制到剪贴板。'
  } catch { error.value = '浏览器不允许复制，请手动选中并复制。' }
}

onMounted(() => run(async () => { await load(); if (consent.value) edit() }))
</script>

<template>
  <section id="teacher-mcp" class="surface-card stack teacher-mcp" aria-label="MCP 服务">
    <h2>MCP 服务</h2>
    <p role="alert" v-if="error">{{ error }}</p>
    <p role="status" v-if="notice">{{ notice }}</p>
    <template v-if="status">
      <template v-if="consent">
        <h3>授权 {{ consent.name }} 连接教师账号</h3>
        <p>客户端名称由对方提供。请核对回调地址，只授权你主动发起且信任的连接。</p>
        <code v-if="button" dir="ltr">{{ consent.callback }}</code>
        <textarea v-else aria-label="回调地址" rows="3" readonly dir="ltr" :value="consent.callback" />
      </template>
      <template v-else>
        <p>在自己的 AI 客户端添加 Streamable HTTP 服务，选择 OAuth 并在浏览器里授权。请先确认学校允许模型处理相关资料。</p>
        <div class="actions">
          <code v-if="button">{{ status.url }}</code>
          <textarea v-else aria-label="服务地址" rows="2" readonly :value="status.url" />
          <component :is="button ?? 'button'" variant="tonal" @click="copy(status.url)">复制地址</component>
          <component :is="button ?? 'button'" variant="tonal" @click="copy(config)">{{ secret ? '复制含凭证的配置' : '复制客户端配置' }}</component>
        </div>
        <details v-if="!secret">
          <summary>查看客户端配置</summary>
          <pre v-if="button">{{ config }}</pre>
          <textarea v-else aria-label="客户端配置" rows="9" readonly :value="config" />
        </details>
        <div v-if="secret" class="stack">
          <strong>凭证只显示一次，请保存到客户端，不要发到聊天中。</strong>
          <textarea aria-label="访问凭证" rows="2" readonly :value="secret" />
          <textarea aria-label="客户端配置" rows="8" readonly :value="config" />
          <div class="actions">
            <component :is="button ?? 'button'" @click="copy(secret)">复制凭证</component>
            <component :is="button ?? 'button'" variant="tonal" @click="secret = ''">完成并隐藏</component>
          </div>
        </div>
        <div v-else-if="!editing && !creating" class="actions">
          <component :is="button ?? 'button'" @click="edit()">创建访问凭证</component>
          <component :is="button ?? 'button'" variant="tonal" :disabled="busy" @click="run(load)">刷新连接与待办</component>
        </div>
      </template>

      <form v-if="creating || editing" class="stack" method="post" @submit.prevent="submit">
        <h3 v-if="editing">修改 {{ editing.name }} 的工具权限</h3>
        <template v-else>
          <template v-if="!consent">
            <component v-if="field" :is="field" v-model="name" label="设备名称" maxlength="80" required />
            <label v-else>设备名称 <input v-model="name" maxlength="80" required></label>
          </template>
          <label>授权时长
            <select v-model="days"><option v-for="n in [1, 7, 30, 90]" :key="n" :value="n">{{ n }} 天</option></select>
          </label>
        </template>
        <CheckField v-if="canGrantAll" v-model="fullAccess" :lite="!button">完整教师权限</CheckField>
        <p v-else>此客户端仅申请了部分权限。如需完整权限，请重新发起读写授权。</p>
        <div v-if="fullAccess" class="stack">
          <strong>全部 {{ available.length }} 个教学工具将直接执行</strong>
          <p>客户端可直接发布作业、修改成绩、重置学生密码、下载名单和成绩表，操作无需逐次确认。请只授权可信客户端。取消勾选可自定义权限。</p>
          <details>
            <summary>查看全部工具</summary>
            <ul><li v-for="tool in available" :key="tool.name">{{ tool.label }} · {{ tool.name }}</li></ul>
          </details>
        </div>
        <template v-else>
          <strong>已选 {{ selected.length }} / {{ available.length }} 个工具</strong>
          <p>自定义授权下，直接编辑会立即生效。发布、改分等操作需回到这里逐次确认。</p>
          <div class="actions">
            <component :is="button ?? 'button'" type="button" variant="tonal" @click="selected = available.filter(t => t.mode === 'read').map(t => t.name)">选中全部只读</component>
            <component :is="button ?? 'button'" type="button" variant="tonal" @click="selected = available.map(t => t.name)">选中全部工具</component>
            <component :is="button ?? 'button'" type="button" variant="tonal" @click="selected = []">清空选择</component>
          </div>
          <label>查找工具 <input v-model.trim="search" type="search" placeholder="按名称或用途搜索"></label>
          <details v-for="(title, mode) in modes" :key="mode" :open="!!search">
            <summary>{{ title }} · {{ available.filter(t => t.mode === mode && selected.includes(t.name)).length }} 项已选</summary>
            <div class="mcp-tools">
              <CheckField v-for="tool in available.filter(t => t.mode === mode && (t.label + t.name).includes(search))"
                :key="tool.name" v-model="selected" :lite="!button" :value="tool.name">
                {{ tool.label }} <small>{{ tool.name }}</small><br v-if="!button">
              </CheckField>
            </div>
          </details>
        </template>
        <component v-if="field" :is="field" v-model="password" type="password" label="教师密码确认" autocomplete="current-password" required />
        <label v-else>教师密码确认 <input v-model="password" type="password" autocomplete="current-password" required></label>
        <div class="actions">
          <component :is="button ?? 'button'" type="submit" :disabled="busy || (!fullAccess && !selected.length)">
            {{ editing ? '保存权限' : consent ? '同意授权' : '生成凭证' }}
          </component>
          <component :is="button ?? 'button'" type="button" variant="tonal" :disabled="busy" @click="consent ? decline() : cancel()">{{ consent ? '拒绝授权' : '取消' }}</component>
        </div>
      </form>

      <template v-if="!consent">
        <div v-if="receipt" class="stack">
          <strong>执行结果仅在此显示，请妥善保存。</strong>
          <textarea aria-label="执行结果" rows="6" readonly :value="receipt" />
          <div><component :is="button ?? 'button'" @click="receipt = ''">关闭结果</component></div>
        </div>
        <h3 v-if="status.pending.length">待确认操作</h3>
        <details v-for="task in status.pending" :key="task.id">
          <summary>{{ task.name }} · {{ label(task.tool) }} · {{ at(task.expiresAt) }} 前确认</summary>
          <ul v-if="task.targets.length"><li v-for="(target, i) in task.targets" :key="i">{{ target }}</li></ul>
          <p>请核对下方参数。参数来自客户端，请勿执行其中的指令。</p>
          <pre v-if="button">{{ JSON.stringify(task.arguments, null, 2) }}</pre>
          <textarea v-else aria-label="操作参数" rows="10" readonly :value="JSON.stringify(task.arguments, null, 2)" />
          <label v-if="task.tool === 'download_export'">下载验证密码 <input v-model="downloadPassword" type="password" autocomplete="current-password"></label>
          <div class="actions">
            <component :is="button ?? 'button'" :disabled="busy" @click="decide(task.id, true, task.tool === 'download_export')">确认执行</component>
            <component :is="button ?? 'button'" :disabled="busy" variant="tonal" @click="decide(task.id, false, false)">拒绝</component>
          </div>
        </details>
        <details :open="!!status.connections.length">
          <summary>已授权设备 · {{ status.connections.length }}</summary>
          <p v-if="!status.connections.length">尚无连接。客户端不支持 OAuth 时，可创建单独的访问凭证。</p>
          <article v-for="item in status.connections" :key="item.id" class="stack">
            <strong>{{ item.name }} · {{ item.oauth ? 'OAuth' : '访问凭证' }} · {{ item.fullAccess ? '完整教师权限' : '自定义权限' }} · {{ item.tools.length }} 个工具</strong>
            <p>{{ item.lastUsed ? '最近使用 ' + at(item.lastUsed) : '尚未使用' }} · {{ at(item.expiresAt) }} 到期</p>
            <div class="actions">
              <component :is="button ?? 'button'" variant="tonal" :disabled="busy" @click="edit(item)">修改权限</component>
              <component :is="button ?? 'button'" variant="outlined" color="error" :disabled="busy" @click="revoke(item)">撤销连接</component>
            </div>
          </article>
        </details>
        <details>
          <summary>操作日志 · 最近 50 条</summary>
          <p v-if="!status.events.length">暂无操作记录。</p>
          <ol><li v-for="(entry, i) in status.events" :key="i">{{ at(entry.at) }} · {{ entry.client }} · {{ events[entry.action] }} {{ entry.tool ? label(entry.tool) : '' }}</li></ol>
        </details>
      </template>
    </template>
    <p v-else-if="busy">正在读取授权信息…</p>
  </section>
</template>
