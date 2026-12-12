<script setup lang="ts">
import { computed, onUnmounted, provide, ref } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import { createApi } from '../app/api'
import { uiControllerKey, type Pages } from '../app/controller'
import { createServiceController } from '../app/serviceController'
import AuthForm from './AuthForm.vue'
import type { Identity } from './transport'

const props = defineProps<{ identity: Identity; role: 'teacher' | 'admin'; teacher?: string; schoolZone?: string }>()
const router = useRouter()
const route = useRoute()
const reason = ref('')
const reauthentication = ref(false)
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
    return new Promise(resolve => { pending = resolve })
  },
})
const { controller, initialize } = createServiceController(router, {
  api: delegated,
  operationsIdentity: {
    id: props.identity.id, username: props.identity.username, displayName: props.identity.username, role: props.role,
    schoolTimeZone: props.schoolZone, appearance: { uiEngine: 'md3e', colorMode: 'light', accent: 'violet', animations: false },
  },
})
provide(uiControllerKey, controller)
const page = computed(() => controller.pages?.[route.name as keyof Pages]?.(route))
void initialize()

function complete(accepted: boolean) {
  reauthentication.value = false
  pending?.(accepted)
  pending = undefined
}

onUnmounted(() => complete(false))
</script>

<template>
  <AuthForm v-if="reauthentication" reauth @authenticated="complete(true)" @cancel="complete(false)" />
  <label class="ops-form ops-reason">代管理由<input v-model="reason" maxlength="160" placeholder="记录本次访问或变更的学校授权用途"></label>
  <div class="banira ops-business" data-ui-engine="md3e" data-theme="light" data-color-mode="light" data-accent="violet">
    <RouterView v-slot="{ Component }">
      <component :is="Component" v-if="page?.status === 'ready'" :model="page.data" />
      <p v-else-if="page?.status === 'error'" class="ops-error" role="alert">{{ page.message }}</p>
      <p v-else class="ops-muted" role="status">正在读取业务数据…</p>
    </RouterView>
  </div>
</template>
