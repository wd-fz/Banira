<script setup lang="ts">
import CheckField from '../../ui/components/CheckField.vue'
import { computed } from 'vue'
import { reasoningOptions, type ProfileDraft } from '../../app/aiAdmin'
import EditorField from '../teacher/editor/EditorField.vue'

defineProps<{ lite?: boolean }>()
const item = defineModel<ProfileDraft>({ required: true })
const host = computed(() => {
  try { return new URL(item.value.baseUrl).host } catch { return '' }
})
const limits = {
  dailyPerUser: '该模型每人每日请求上限', monthlyRequests: '该模型全校每月请求上限',
  timeoutSeconds: '单次超时（2–30 秒）', maxOutputTokens: '最大输出（256–8000 Token）',
}
</script>

<template>
  <p v-if="item.locked" role="alert">实例密钥已变化，旧凭据无法读取。请重新填写或清除后保存。</p>
  <div class="form-grid">
    <EditorField v-model="item.name" :lite="lite" label="显示名称" :maxlength="120" placeholder="例如 校内教学模型" />
    <EditorField v-model="item.model" :lite="lite" label="模型名称" :maxlength="120" placeholder="服务商提供的模型 ID" />
  </div>
  <div class="form-grid">
    <EditorField v-model="item.baseUrl" :lite="lite" label="API 基础地址" :maxlength="512" placeholder="https://model.example.edu/v1" />
    <EditorField v-model="item.apiKey" :lite="lite" label="API 密钥" :maxlength="2048" type="password" autocomplete="new-password"
      :disabled="item.local && item.clearKey" :placeholder="item.hasApiKey ? '已保存，留空保留' : item.local ? '按需填写' : '填写 API Key'" />
  </div>
  <p class="muted">使用 OpenAI 兼容接口，地址不含 /chat/completions。<template v-if="host">仅授权访问 <strong>{{ host }}</strong>。</template> 更换服务地址时请重新输入密钥。</p>
  <CheckField :lite="lite" v-model="item.local" @update:model-value="item.clearKey = false">使用受信任的内网或本机模型</CheckField>
  <CheckField v-if="item.hasApiKey && item.local" :lite="lite" v-model="item.clearKey">清除已保存的 API 密钥</CheckField>
  <p v-if="item.local" class="muted">只允许私有网络和回环地址。HTTP 不加密，请优先使用 HTTPS。容器内的 localhost 指向容器自身。</p>
  <div class="form-grid">
    <EditorField v-model="item.reasoningEffort" :lite="lite" label="推理强度" :options="[...reasoningOptions]" />
    <EditorField v-model="item.moderationModel" :lite="lite" label="内容审核模型（学生助手必填）" :maxlength="120" placeholder="同一服务的 /moderations 模型 ID" />
  </div>
  <p class="muted">跟随模型时沿用服务商默认设置。提高强度可能增加等待时间和费用，推理也会占用输出额度。不同模型支持的档位不同，请先测试连接。</p>
  <CheckField :lite="lite" v-model="item.proxy">使用网络代理</CheckField>
  <section v-if="item.proxy" class="stack" aria-label="网络代理">
    <p>通过 HTTP 或 HTTPS 代理建立 CONNECT 隧道，模型地址必须使用 HTTPS。代理故障时不会自动直连。</p>
    <EditorField v-model="item.proxyUrl" :lite="lite" label="代理地址" :maxlength="512" placeholder="http://192.168.1.10:7890" />
    <CheckField :lite="lite" v-model="item.proxyLocal">受信任的内网或本机代理</CheckField>
    <p v-if="item.proxyLocal" class="muted">内网代理可使用 HTTP。HTTP 代理的认证信息在网络中未加密。</p>
    <div class="form-grid">
      <EditorField v-model="item.proxyUser" :lite="lite" label="代理用户名（可选）" autocomplete="off" :maxlength="128" />
      <EditorField v-model="item.proxyPassword" :lite="lite" label="代理密码" type="password" autocomplete="new-password"
        :maxlength="512" :disabled="item.clearPassword" :placeholder="item.hasProxyPassword ? '已保存，留空保留' : '无需认证时留空'" />
    </div>
    <CheckField v-if="item.hasProxyPassword" :lite="lite" v-model="item.clearPassword">清除已保存的代理密码</CheckField>
    <p v-if="item.hasProxyPassword" class="muted">更换代理地址或用户名需重填代理密码，取消使用代理后保存会删除代理凭据。</p>
  </section>
  <h3>模型额度与调用限制</h3>
  <div class="form-grid">
    <EditorField v-for="(label, key) in limits" :key="key" :model-value="String(item[key] || '')" :lite="lite"
      :label="label" type="number" @update:model-value="item[key] = Number($event)" />
  </div>
  <details>
    <summary>费用估算 · {{ item.inputPrice === '' ? '未设置单价' : item.currency }}</summary>
    <p>填写每百万 Token 的单价。免费模型请填 0，留空表示费用未知。</p>
    <div class="form-grid">
      <EditorField v-model="item.currency" :lite="lite" label="结算币种"
        :options="[{ id: 'CNY', text: '人民币 CNY' }, { id: 'USD', text: '美元 USD' }]" />
      <EditorField v-model="item.inputPrice" :lite="lite" label="输入单价" inputmode="decimal" />
      <EditorField v-model="item.outputPrice" :lite="lite" label="输出单价" inputmode="decimal" />
    </div>
  </details>
</template>
