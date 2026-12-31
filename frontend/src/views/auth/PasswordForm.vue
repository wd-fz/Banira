<script setup lang="ts">
import { ref } from 'vue'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import CredentialFields from '../../ui/components/CredentialFields.vue'

const props = defineProps<{ initial?: boolean }>()
const current = ref('')
const next = ref('')
const repeat = ref('')
const mismatch = ref('')
const { pending, error, issues, notice, run } = useOperation()

async function submit() {
  mismatch.value = next.value === repeat.value ? '' : '两次输入的新密码不一致。'
  if (mismatch.value) return
  const result = await run({ type: 'profile:password', currentPassword: current.value, newPassword: next.value })
  if (result) {
    current.value = ''
    next.value = ''
    repeat.value = ''
  }
}
</script>

<template>
  <form class="stack" @submit.prevent="submit">
    <CredentialFields>
      <AppTextField v-model="current" :label="props.initial ? '初始密码' : '当前密码'" type="password"
        autocomplete="current-password" required :disabled="pending" />
      <AppTextField v-model="next" label="新密码" type="password" autocomplete="new-password" required
        minlength="4" maxlength="256" hint="请输入 4 至 256 个字符，不能全为空白。建议使用较长的独立密码。" :disabled="pending" />
      <AppTextField v-model="repeat" label="确认新密码" type="password" autocomplete="new-password" required
        :error="mismatch" :disabled="pending" @input="mismatch = ''" />
    </CredentialFields>
    <AppNotice :error="error" :notice="notice" :issues="issues" />
    <div><AppButton type="submit" :loading="pending">保存新密码</AppButton></div>
  </form>
</template>
