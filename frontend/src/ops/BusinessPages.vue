<script setup lang="ts">
import { computed, onUnmounted, provide, ref, watch } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import { themeTokens } from '../ui/materialColors'
import { defaultAppearance } from '../app/interfaceMode'
import { ApiFailure, createApi } from '../app/api'
import { uiControllerKey, type Pages } from '../app/controller'
import { createServiceController } from '../app/serviceController'
import AuthForm from './AuthForm.vue'
import type { Identity } from './transport'

const palette = themeTokens(defaultAppearance, false)
const props = defineProps<{ identity: Identity; role: 'teacher' | 'admin'; teacher?: string; schoolZone?: string }>()
const router = useRouter()
const route = useRoute()
const reason = ref('')
const reauthentication = ref(false)
const challenge = ref<HTMLDialogElement>()
// A pending business dialog makes the rest of the page inert, including inline MFA.
watch(challenge, element => element?.showModal(), { flush: 'post' })
let pending: ((accepted: boolean) => void) | undefined
const delegated = createApi({
  csrfPath: '/ops/auth/session',
  headers: () => ({
    'X-Banira-Ops-Teacher': props.teacher ?? '',
    'X-Banira-Ops-Reason': encodeURIComponent(reason.value.trim()),
  }),
  reauthenticate() {
    if (pending) return Promise.resolve(false)
    reauthentication.value = true
    return new Promise<boolean>((resolve, reject) => {
      pending = accepted => {
        if (accepted) resolve(true)
        else reject(new ApiFailure(403, 'OPS_REAUTH_CANCELLED', '已取消再次认证，操作未执行。'))
      }
    })
  },
})
const { controller, initialize } = createServiceController(router, {
  api: delegated,
  operationsIdentity: {
    id: props.identity.id, username: props.identity.username, displayName: props.identity.username, role: props.role,
    schoolTimeZone: props.schoolZone, appearance: { ...defaultAppearance, colorMode: 'light', animations: false },
  },
})
provide(uiControllerKey, controller)
const page = computed(() => controller.pages?.[route.name as keyof Pages]?.(route))
void initialize()

function complete(accepted: boolean) {
  challenge.value?.close()
  reauthentication.value = false
  pending?.(accepted)
  pending = undefined
}

watch(() => route.fullPath, () => complete(false))
onUnmounted(() => complete(false))
</script>

<template>
  <dialog v-if="reauthentication" ref="challenge" class="ops-challenge" aria-labelledby="ops-auth-title"
    @cancel.prevent="complete(false)">
    <AuthForm reauth @authenticated="complete(true)" @cancel="complete(false)" />
  </dialog>
  <label class="ops-form ops-reason">代管理由<input v-model="reason" minlength="4" maxlength="160" placeholder="填写 4 至 160 个字符的学校授权用途"></label>
  <div class="banira ops-business" :style="palette" data-ui-engine="md3e" data-theme="light" data-color-mode="light" data-accent="violet">
    <RouterView v-slot="{ Component }">
      <component :is="Component" v-if="page?.status === 'ready'" :model="page.data" />
      <p v-else-if="page?.status === 'error'" class="ops-error" role="alert">{{ page.message }}</p>
      <p v-else class="ops-muted" role="status">正在读取业务数据…</p>
    </RouterView>
  </div>
</template>
