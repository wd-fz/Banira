<script setup lang="ts">
import { KeyRound, LockKeyhole, ShieldCheck } from '@lucide/vue'
import { ref } from 'vue'
import { errorReason, request, verifyWebAuthn, type Pending, type Session } from './transport'

const props = defineProps<{ reauth?: boolean }>()
const emit = defineEmits<{ authenticated: [Session]; cancel: [] }>()
const username = ref('')
const password = ref('')
const code = ref('')
const stage = ref<Pending>()
const totp = ref<{ secret: string; uri: string }>()
const busy = ref(false)
const error = ref('')

async function attempt(work: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try { await work() }
  catch (failure) { error.value = errorReason(failure) }
  finally { busy.value = false }
}

function passwordStep() {
  void attempt(async () => {
    const credentials = props.reauth ? { password: password.value } : { username: username.value, password: password.value }
    password.value = ''
    stage.value = await request<Pending>(props.reauth ? '/auth/reauth' : '/auth/login', credentials)
  })
}

function enrollTotp() {
  void attempt(async () => { totp.value = await request('/auth/totp/enroll', {}) })
}

function verifyTotp() {
  void attempt(async () => {
    const value = code.value.trim()
    code.value = ''
    emit('authenticated', await request('/auth/totp/verify', { code: value }))
  })
}

function webauthn() {
  void attempt(async () => { emit('authenticated', await verifyWebAuthn(stage.value?.stage === 'enroll')) })
}

function back() {
  if (props.reauth) emit('cancel')
  else {
    stage.value = undefined
    totp.value = undefined
    code.value = ''
    error.value = ''
  }
}
</script>

<template>
  <section class="ops-auth" aria-labelledby="ops-auth-title">
    <div class="ops-auth-icon"><ShieldCheck :size="30" aria-hidden="true" /></div>
    <h1 id="ops-auth-title">{{ reauth ? '再次认证' : '登录运维控制台' }}</h1>
    <p class="ops-muted">{{ stage ? '完成二次验证以继续。' : '使用宿主机维护者配置的独立运维账号。' }}</p>
    <form v-if="!stage" class="ops-form" @submit.prevent="passwordStep">
      <label v-if="!reauth">运维账号<input v-model="username" autocomplete="username" autocapitalize="none" required minlength="3" maxlength="64"></label>
      <label>运维密码<input v-model="password" type="password" autocomplete="current-password" required maxlength="256"></label>
      <button class="ops-button primary" :disabled="busy"><LockKeyhole :size="16" aria-hidden="true" />{{ busy ? '正在验证…' : '继续' }}</button>
      <button v-if="reauth" type="button" class="ops-button" @click="back">取消</button>
    </form>
    <div v-else class="ops-form">
      <template v-if="stage.stage === 'enroll'">
        <p>选择一种二次认证方式完成注册。</p>
        <button v-if="!totp" class="ops-button" :disabled="busy" @click="enrollTotp">设置身份验证器</button>
        <template v-else>
          <label>身份验证器密钥<input :value="totp.secret" readonly aria-label="身份验证器密钥" @focus="($event.target as HTMLInputElement).select()"></label>
          <p class="ops-muted">在验证器中添加基于时间的账号，再输入新验证码。</p>
        </template>
      </template>
      <form v-if="totp || stage.methods.includes('totp')" class="ops-form" @submit.prevent="verifyTotp">
        <label>六位验证码<input v-model="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required></label>
        <button class="ops-button primary" :disabled="busy">验证</button>
      </form>
      <button v-if="stage.stage === 'enroll' || stage.methods.includes('webauthn')" class="ops-button" :disabled="busy" @click="webauthn">
        <KeyRound :size="17" aria-hidden="true" />{{ stage.stage === 'enroll' ? '注册通行密钥' : '使用通行密钥' }}
      </button>
      <button class="ops-button text" @click="back">返回</button>
    </div>
    <p v-if="error" class="ops-error" role="alert">{{ error }}</p>
  </section>
</template>
