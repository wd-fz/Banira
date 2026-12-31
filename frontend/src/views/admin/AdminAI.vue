<script setup lang="ts">
import CheckField from '../../ui/components/CheckField.vue'
import { computed, ref, watch } from 'vue'
import { destinations, draftProfile, invalidProfile, profileInput, validCount, type AIAdmin, type ProfileDraft, type SchoolAI } from '../../app/aiAdmin'
import { useUiController } from '../../app/controller'
import { useOperation } from '../../app/useOperation'
import EditorButton from '../teacher/editor/EditorButton.vue'
import EditorField from '../teacher/editor/EditorField.vue'
import AIProfile from './AIProfile.vue'
import AIUsage from './AIUsage.vue'

const props = defineProps<{ model: AIAdmin; lite?: boolean }>()
const { operations } = useUiController()
const { run, pending, error, notice, clear, issues } = useOperation()
const password = ref('')
const reason = ref('')
const testing = ref(false)
const usage = ref(false)
const selected = ref(0)
const enabled = ref(false)
const form = ref<SchoolAI<ProfileDraft>>()
const item = computed(() => form.value?.profiles[selected.value])
const options = computed(() => [
  { id: '', text: '关闭该用途' }, ...(form.value?.profiles ?? []).map(p => ({ id: p.id, text: p.name + ' · ' + p.model })),
])
const limits = {
  dailyPerUser: '每人每日请求上限', monthlyRequests: '全校每月请求上限',
  pendingLimit: '同时待处理请求上限', retentionHours: '记录保留时间（1–168 小时）',
}
const features = Object.keys(destinations) as (keyof typeof destinations)[]
const hasStudentReview = computed(() => form.value?.profiles.some(p =>
  p.id === form.value?.routes.learning && p.moderationModel.trim()))

function load() {
  const school = props.model.school
  enabled.value = props.model.enabled
  form.value = { profiles: school.profiles.map(draftProfile), routes: { ...school.routes },
    dailyPerUser: school.dailyPerUser, monthlyRequests: school.monthlyRequests,
    retentionHours: school.retentionHours, pendingLimit: school.pendingLimit, studentApproved: school.studentApproved }
  selected.value = 0
  reason.value = password.value = ''
}
watch(() => props.model, load, { immediate: true })

function add() {
  if (!form.value) return
  const id = Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(16).padStart(8, '0')).join('')
  const profiles = form.value.profiles
  profiles.push(draftProfile({
    id, name: '教学模型 ' + (profiles.length + 1), baseUrl: '', model: '', reasoningEffort: 'default', local: false, moderationModel: '',
    proxyUrl: '', proxyLocal: false, proxyUser: '', hasApiKey: false, hasProxyPassword: false, locked: false,
    timeoutSeconds: 20, maxOutputTokens: 2500, dailyPerUser: form.value.dailyPerUser, monthlyRequests: form.value.monthlyRequests,
    inputPrice: null, outputPrice: null, currency: 'CNY',
  }))
  if (profiles.length === 1) {
    form.value.routes = { generation: id, analytics: id, comments: id, learning: id }
  }
  selected.value = profiles.length - 1
  clear()
}

function assign(key: keyof typeof destinations, id: string) {
  if (!form.value) return
  if (key === 'learning' && form.value.routes[key] !== id) form.value.studentApproved = false
  form.value.routes[key] = id || null
}

function remove() {
  if (!form.value || !item.value || !window.confirm('移除此模型并关闭关联用途？保存后将删除它的凭据。')) return
  const id = item.value.id
  for (const key of features) {
    if (form.value.routes[key] === id) {
      form.value.routes[key] = null
      if (key === 'learning') form.value.studentApproved = false
    }
  }
  form.value.profiles.splice(selected.value, 1)
  if (!form.value.profiles.length) enabled.value = false
  selected.value = 0
  clear()
}

async function submit(test: boolean) {
  if (pending.value || !form.value) return
  testing.value = test
  clear()
  const school = form.value
  for (const profile of test && item.value ? [item.value] : school.profiles) {
    const problem = invalidProfile(profile)
    if (problem) {
      selected.value = school.profiles.indexOf(profile)
      error.value = (profile.name || '当前模型') + ' · ' + problem
      return
    }
  }
  if (!test && school.studentApproved && !hasStudentReview.value) {
    error.value = '开放学生入口前，请为学生指定模型并填写内容审核模型。'
    return
  }
  if (!test && enabled.value && !features.some(key => school.routes[key] && (key !== 'learning' || school.studentApproved))) {
    error.value = '启用前请至少为一项已开放的用途指定模型。'
    return
  }
  if (!test && (!validCount(school.retentionHours, 168) || !validCount(school.pendingLimit, 1000) ||
    !validCount(school.dailyPerUser, 1_000_000) || !validCount(school.monthlyRequests, 100_000_000))) {
    error.value = '请使用整数。个人每日上限 1 至 100 万，全校每月上限 1 至 1 亿，待处理上限 1 至 1000，保留时间 1 至 168 小时。'
    return
  }
  const auth = { password: password.value, reason: reason.value.trim() }
  const revision = props.model.revision
  const result = test && item.value
    ? await run({ type: 'admin:ai-test', revision, profile: profileInput(item.value), ...auth })
    : await run({ type: 'admin:ai-save', input: { revision, enabled: enabled.value,
        school: { ...school, profiles: school.profiles.map(profileInput) } }, ...auth })
  password.value = ''
  if (result && !test) load()
}
</script>

<template>
  <section class="surface-card lead-card">
    <div class="lead-copy">
      <span class="lead-kicker">AI 服务 · {{ model.enabled ? '已启用' : '已关闭' }}</span>
      <h2>{{ usage ? '用量与费用' : '学校模型设置' }}</h2>
      <p>{{ model.school.profiles.length }} 个已保存模型 · 本月 {{ model.usage.schoolRequests }} / {{ model.school.monthlyRequests }} 次请求</p>
    </div>
    <EditorButton :lite="lite" :disabled="pending" @click="usage = !usage">{{ usage ? '返回模型设置' : '查看用量与费用' }}</EditorButton>
  </section>
  <AIUsage v-if="usage" :model="model" :lite="lite" />
  <template v-else-if="form">
    <section class="surface-card stack">
      <div class="section-heading">
        <h2>1　连接模型</h2>
        <EditorButton :lite="lite" :primary="!form.profiles.length" :disabled="pending || form.profiles.length >= 16" @click="add">添加模型</EditorButton>
      </div>
      <p v-if="!model.school.managed && model.school.profiles.length">已读取原有部署配置。首次保存后，由管理后台接管全部 AI 设置。</p>
      <p v-if="!form.profiles.length">添加一个模型，测试连接后即可分配给教师或学生。所有设置都可在这里完成。</p>
      <template v-else>
        <div class="button-row">
          <EditorButton v-for="(profile, i) in form.profiles" :key="profile.id" :lite="lite" :primary="selected === i"
            :disabled="pending || selected === i" @click="selected = i; clear()">{{ profile.name || '新模型' }}</EditorButton>
          <EditorButton :lite="lite" quiet :disabled="pending" @click="remove">移除当前模型</EditorButton>
        </div>
        <AIProfile v-if="item" :key="item.id" :model-value="item" :lite="lite" @update:model-value="form.profiles[selected] = $event" />
      </template>
    </section>
    <section class="surface-card stack">
      <h2>2　分配用途</h2>
      <CheckField :lite="lite" v-model="enabled">启用 AI 服务</CheckField>
      <div class="form-grid">
        <EditorField v-for="key in features" :key="key" :model-value="form.routes[key] ?? ''" :lite="lite"
          :label="destinations[key]" :options="options" @update:model-value="assign(key, $event)" />
      </div>
      <CheckField :lite="lite" v-model="form.studentApproved">学校已审核模型和隐私条款，批准开放学生学习助手</CheckField>
      <p class="muted">学生请求和回复均须通过内容审核。{{ hasStudentReview ? '建议先测试学生使用的模型。' : '请先为学生选择模型并填写其内容审核模型。' }}</p>
    </section>
    <section class="surface-card stack">
      <h2>3　全校额度与保留时间</h2>
      <div class="form-grid">
        <EditorField v-for="(label, key) in limits" :key="key" :model-value="String(form[key] || '')" :lite="lite"
          :label="label" type="number" @update:model-value="form[key] = Number($event)" />
      </div>
      <p class="muted">全校与模型额度同时生效，按 UTC 重置。每人同一时间可提交 1 个请求。保留时间适用于新任务和新会话。</p>
    </section>
    <section class="surface-card stack" aria-label="确认 AI 设置">
      <h2>测试与保存</h2>
      <p>连接测试使用当前模型和代理，仅发送合成文本，可能产生费用。保存全部设置后立即生效，未完成的 AI 任务会取消。</p>
      <div class="form-grid">
        <EditorField v-if="!operations" v-model="password" :lite="lite" label="当前管理员密码" type="password" autocomplete="current-password" :maxlength="256" />
        <EditorField v-model="reason" :lite="lite" label="操作理由" placeholder="例如 验证校内模型并开放教师出题" :maxlength="200" />
      </div>
      <div class="button-row">
        <EditorButton v-if="item" :lite="lite" :disabled="pending || !reason.trim() || (!operations && !password)"
          @click="submit(true)">测试连接 · {{ item.name }}</EditorButton>
        <EditorButton :lite="lite" primary :disabled="pending || !reason.trim() || (!operations && !password)" @click="submit(false)">保存 AI 设置</EditorButton>
        <EditorButton :lite="lite" quiet :disabled="pending" @click="load(); clear()">放弃修改</EditorButton>
      </div>
      <p v-if="pending" role="status">{{ testing ? '正在测试连接，请稍候…' : '正在保存…' }}</p>
      <p v-if="error" role="alert">{{ error }} {{ issues.map(i => i.path).join('、') }}</p>
      <p v-if="notice" role="status">{{ notice }}</p>
    </section>
  </template>
</template>
