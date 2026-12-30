<script setup lang="ts">
import { ref, watch, type Component } from 'vue'
import { useUiController } from '../../app/controller'
import { useRouter } from 'vue-router'
import { useOperation } from '../../app/useOperation'

defineProps<{ button?: Component }>()
const controller = useUiController()
const { seconds, error, pending, renew } = controller.studentSession!
const dialog = ref<HTMLDialogElement>()
const router = useRouter()
const { run, pending: signingOut, error: logoutError, clear } = useOperation(controller)
watch(dialog, element => {
  if (element) {
    clear()
    element.showModal()
  }
}, { flush: 'post' })

async function logout() {
  if (await run({ type: 'logout' })) void router.replace({ name: 'login' })
}
</script>

<template>
  <dialog v-if="seconds" ref="dialog" class="app-dialog" data-presentation="confirm" aria-labelledby="idle-title"
    aria-describedby="idle-info" @cancel.prevent>
    <div class="dialog-content stack">
      <h2 id="idle-title">登录即将超时</h2>
      <p id="idle-info">为保护你的账号，系统将在 <strong>{{ seconds }}</strong> 秒后自动退出。未同步的作答可能丢失。</p>
      <p v-if="error || logoutError" role="alert">{{ error || logoutError }}</p>
      <div class="dialog-actions">
        <component :is="button ?? 'button'" type="button" variant="text" :disabled="pending || signingOut" @click="logout">退出登录</component>
        <component :is="button ?? 'button'" type="button" autofocus :disabled="pending || signingOut" @click="renew">
          {{ pending ? '正在连接…' : '继续使用' }}
        </component>
      </div>
    </div>
  </dialog>
</template>
