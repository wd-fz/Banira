<script setup lang="ts">
import { computed, ref } from 'vue'
import { useUiController } from '../../app/controller'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import CredentialFields from '../../ui/components/CredentialFields.vue'
import AuthFrame from './AuthFrame.vue'

const controller = useUiController()
const username = ref('')
const password = ref('')
const connected = Boolean(controller.execute)
const { pending, error, issues, run } = useOperation()
const fieldError = computed(() => Object.fromEntries(issues.value.map(issue => [issue.path, issue.message])))

async function login() {
  if (await run({ type: 'login', username: username.value.trim(), password: password.value })) {
    password.value = ''
  }
}
</script>

<template>
  <AuthFrame>
    <div class="stack">
      <div class="page-heading">
        <div>
          <h1>登录 Banira</h1>
          <p>使用学校发放的账号登录。</p>
        </div>
      </div>
      <form class="stack" @submit.prevent="login">
        <p v-if="controller.studentSession?.notice.value" role="status">{{ controller.studentSession.notice.value }}</p>
        <CredentialFields>
          <AppTextField v-model="username" label="账号" name="username" autocomplete="username" required maxlength="100"
            :error="fieldError.username" :disabled="pending" />
          <AppTextField v-model="password" label="密码" type="password" name="password" autocomplete="current-password" required
            :error="fieldError.password" :disabled="pending" />
        </CredentialFields>
        <AppNotice :error="error" />
        <AppButton type="submit" size="md" :disabled="!connected" :loading="pending">登录</AppButton>
        <AppNotice v-if="!connected">账号服务待接入。</AppNotice>
      </form>
      <p class="muted login-help">忘记密码？请联系任课老师。</p>
    </div>
  </AuthFrame>
</template>

<style scoped>
.login-help { font-size: .91rem; }
</style>
