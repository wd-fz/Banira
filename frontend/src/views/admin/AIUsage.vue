<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { destinations, type AIAdmin, type Counters } from '../../app/aiAdmin'
import { useOperation } from '../../app/useOperation'
import EditorButton from '../teacher/editor/EditorButton.vue'

const props = defineProps<{ model: AIAdmin; lite?: boolean }>()
const usage = ref(props.model.usage)
const { pending, run, error } = useOperation()
const features: Record<string, string> = { ...destinations, learning: '学生学习', guided: '编程辅导', test: '连接测试' }
const previous = ref(false)
const sum = (name: keyof Counters) => usage.value.rows.reduce((total, row) => total + row[name], 0)
const totals = computed(() => [
  ['全校请求', usage.value.schoolRequests, '不含连接测试'],
  ['模型调用', sum('calls'), '含重试和测试'],
  ['内容审核', sum('moderation'), '输入与回复'],
  ['Token', sum('inputTokens') + sum('outputTokens'), '服务商已返回的用量'],
])
const quotas = computed(() => props.model.school.profiles.map(profile => ({
  id: profile.id, label: profile.name, limit: profile.monthlyRequests,
  used: usage.value.rows.filter(row => row.profileId === profile.id && row.feature !== 'test')
    .reduce((total, row) => total + row.requests, 0),
})))
const costs = computed(() => {
  const amounts = new Map<string, number>()
  for (const item of usage.value.rows) {
    if (item.calls > item.unmetered) amounts.set(item.currency, (amounts.get(item.currency) ?? 0) + item.cost)
  }
  return Array.from(amounts, ([currency, cost]) => price(currency, cost)).join(' · ') || '暂无可估算费用'
})
function price(currency: string, cost: number) {
  return currency + ' ' + cost.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 8 })
}
function label(id: string) { return props.model.school.profiles.find(p => p.id === id)?.name }
async function load(lastMonth: boolean) {
  const result = await run({ type: 'admin:ai-usage', previous: lastMonth })
  if (result?.aiUsage) {
    previous.value = lastMonth
    usage.value = result.aiUsage
  }
}
onMounted(() => { void load(false) })
</script>

<template>
  <section class="surface-card stack">
    <div class="section-heading">
      <h2>调用与费用 · {{ usage.month }}（UTC）</h2>
      <div class="button-row">
        <EditorButton :lite="lite" :disabled="pending" @click="load(!previous)">{{ previous ? '查看本月' : '查看上月' }}</EditorButton>
        <EditorButton :lite="lite" :disabled="pending" @click="load(previous)">刷新用量</EditorButton>
      </div>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <div class="stat-grid">
      <div v-for="[name, value, note] in totals" :key="name" class="stat-card">
        <span class="stat-label">{{ name }} </span><strong class="stat-value">{{ value }} </strong><span class="stat-detail">{{ note }}</span>
      </div>
    </div>
    <p><strong>预估费用　{{ costs }}</strong></p>
    <p v-if="sum('unmetered')">{{ sum('unmetered') }} 次调用缺少单价或完整用量，未计入费用。</p>
    <p class="muted">按请求当时的输入、输出单价分别计算。审核、缓存优惠和其他费用以服务商账单为准。升级前的请求仅计入全校总数。</p>
    <section v-if="quotas.length && !previous" class="stack">
      <h3>本月模型配额</h3>
      <div v-for="quota in quotas" :key="quota.id">
        <label>{{ quota.label }} · {{ quota.used }} / {{ quota.limit }} 次
          <progress :value="Math.min(quota.used, quota.limit)" :max="quota.limit"></progress>
        </label>
        <strong v-if="quota.used >= quota.limit"> 已用完</strong>
      </div>
    </section>
    <h3>按模型和用途统计</h3>
    <p v-if="!usage.rows.length">该月暂无调用明细。</p>
    <ul v-else class="row-list">
      <li v-for="row in usage.rows" :key="JSON.stringify([row.profileId, row.model, row.feature, row.currency])">
        <div class="row-main">
          <strong>{{ label(row.profileId) ?? '历史模型' }} · {{ row.model }} · {{ features[row.feature] }}</strong>
          <span class="row-meta">请求 {{ row.requests }} · 成功 {{ row.succeeded }} · 失败 {{ row.failed }} · 已取消 {{ row.cancelled }} · 处理中 {{ row.pending }}</span>
          <span class="row-meta">模型 {{ row.calls }} 次 · 审核 {{ row.moderation }} 次 · 输入 {{ row.inputTokens }} / 输出 {{ row.outputTokens }} Token</span>
        </div>
        <strong>{{ row.calls > row.unmetered ? price(row.currency, row.cost) : '暂无估价' }}</strong>
      </li>
    </ul>
    <details v-if="usage.days.length">
      <summary>每日统计</summary>
      <ul class="row-list">
        <li v-for="day in usage.days" :key="day.day">
          <strong>{{ day.day }}</strong>
          <span>请求 {{ day.requests }} · 模型 {{ day.calls }} · 审核 {{ day.moderation }} · 失败 {{ day.failed }} · {{ day.inputTokens + day.outputTokens }} Token</span>
        </li>
      </ul>
    </details>
  </section>
</template>
