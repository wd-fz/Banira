<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { RouteLocationNormalized } from 'vue-router'
import type { Viewer } from '../app/models'
import { roleHome } from '../app/models'
import { useOperation } from '../app/useOperation'
import AppButton from '../ui/components/AppButton.vue'
import AppDialog from '../ui/components/AppDialog.vue'
import AppNotice from '../ui/components/AppNotice.vue'
import QuickAppearance from '../ui/components/QuickAppearance.vue'
import { useUiEngine } from '../ui/engines'

import MaterialNavigation from '../ui/engines/md3e/Navigation.vue'
import { useNavigationOrder } from './navigationOrder'

const props = defineProps<{ viewer: Viewer | null; destination?: RouteLocationNormalized }>()
const route = useRoute()
const router = useRouter()
const engine = useUiEngine()
const order = useNavigationOrder()
const items = computed(() => props.viewer ? order.items(props.viewer) : [])
const appearanceOpen = ref(false)
const leave = ref(false)
const topbarId = useId()
const mainContent = ref<HTMLElement>()
const home = computed(() => props.viewer ? roleHome[props.viewer.role] : 'login')
const leavingPage = computed(() => Boolean(props.destination && props.destination.path !== route.path))
const { pending, error, run, clear } = useOperation()

watch(() => props.destination?.path ?? route.path, () => { appearanceOpen.value = false })

function askLogout() {
  clear()
  leave.value = true
}

async function logout() {
  if (await run({ type: 'logout' })) {
    leave.value = false
    await router.push({ name: 'login' })
  }
}
</script>

<template>
  <div v-if="viewer" class="app-shell" :data-role="viewer.role" :data-focus="route.meta.focus || undefined">
    <a href="#main-content" class="skip-link" @click.prevent="mainContent?.focus()">跳到主要内容</a>
    <!-- Keep the route and its live editor/iframe outside the replaceable navigation. -->
    <component :is="engine.applied === 'miuix' && engine.miuix ? engine.miuix.Navigation : MaterialNavigation"
      :viewer="viewer" :items="items" :home="home" :bar-id="topbarId"
      :section="destination?.meta.section ?? route.meta.section" :destination="destination?.path"
      @appearance="appearanceOpen = true" @logout="askLogout" />
    <div class="shell-body">
      <slot name="toolbar" />
      <main id="main-content" ref="mainContent" class="main-content" tabindex="-1"
        :inert="leavingPage" :aria-busy="destination ? true : undefined"><slot /></main>
    </div>
    <QuickAppearance :open="appearanceOpen" @close="appearanceOpen = false" />
    <AppDialog :open="leave" title="退出登录？" :busy="pending" @close="leave = false">
      <AppNotice :error="error" />
      <div class="dialog-actions">
        <AppButton variant="text" :disabled="pending" @click="leave = false">取消</AppButton>
        <AppButton :loading="pending" @click="logout">退出登录</AppButton>
      </div>
    </AppDialog>
  </div>
  <main v-else id="main-content" class="bare-main" tabindex="-1" :inert="leavingPage" :aria-busy="destination ? true : undefined">
    <slot name="toolbar" /><slot />
  </main>
</template>
