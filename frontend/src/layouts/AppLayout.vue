<script setup lang="ts">
import { LogOut, Menu, Palette } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import type { Viewer } from '../app/models'
import { useOperation } from '../app/useOperation'
import AppButton from '../ui/components/AppButton.vue'
import AppDialog from '../ui/components/AppDialog.vue'
import AppNotice from '../ui/components/AppNotice.vue'
import QuickAppearance from '../ui/components/QuickAppearance.vue'
import BrandMark from '../ui/components/BrandMark.vue'
import UserAvatar from '../ui/components/UserAvatar.vue'
import { useUiEngine } from '../ui/engines'
import { useLiquidGlass } from '../ui/engines/liquidGlass'
import SideNav from './SideNav.vue'

const props = defineProps<{ viewer: Viewer | null }>()
const route = useRoute()
const router = useRouter()
const drawer = ref(false)
const appearanceOpen = ref(false)
const leave = ref(false)
const mainContent = ref<HTMLElement>()
const sidebar = ref<HTMLElement>()
const bottomNav = ref<HTMLElement>()
const engine = useUiEngine()
const glass = () => engine.applied === 'konsta'
useLiquidGlass(sidebar, glass, 26)
useLiquidGlass(bottomNav, glass)
const home = computed(() => props.viewer?.role === 'teacher' ? 'teacher-home' : 'student-assignments')
const { pending, error, run, clear } = useOperation()

watch(() => route.path, () => { drawer.value = false })

function askLogout() {
  drawer.value = false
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
  <div v-if="viewer" class="app-shell" :data-role="viewer.role">
    <a href="#main-content" class="skip-link" @click.prevent="mainContent?.focus()">跳到主要内容</a>
    <aside ref="sidebar" class="sidebar">
      <RouterLink :to="{ name: home }" class="sidebar-brand" aria-label="Banira 工作台"><BrandMark /></RouterLink>
      <div class="sidebar-role">{{ viewer.role === 'teacher' ? '教师工作台' : '学生工作台' }}</div>
      <SideNav :role="viewer.role" />
      <div class="sidebar-account">
        <RouterLink :to="{ name: 'settings' }" class="account-link">
          <UserAvatar :name="viewer.displayName" :url="viewer.avatarUrl" />
          <span class="account-name">
            <strong>{{ viewer.displayName }}</strong>
            <small>{{ viewer.role === 'teacher' ? '教师' : '学生' }}</small>
          </span>
        </RouterLink>
        <button type="button" class="app-icon-button" aria-label="退出登录" @click="askLogout">
          <LogOut :size="20" aria-hidden="true" />
        </button>
      </div>
    </aside>
    <div class="shell-body">
      <header class="topbar">
        <div class="topbar-start">
          <button type="button" class="app-icon-button mobile-menu" aria-label="打开导航" @click="drawer = true">
            <Menu :size="23" aria-hidden="true" />
          </button>
          <span class="topbar-title">{{ route.meta.title }}</span>
        </div>
        <div class="topbar-actions">
          <button type="button" class="topbar-appearance" @click="appearanceOpen = true">
            <Palette :size="19" aria-hidden="true" /><span>外观</span>
          </button>
          <RouterLink :to="{ name: 'settings' }" class="topbar-avatar" aria-label="个人设置">
            <UserAvatar :name="viewer.displayName" :url="viewer.avatarUrl" />
          </RouterLink>
        </div>
      </header>
      <slot name="toolbar" />
      <main id="main-content" ref="mainContent" class="main-content" tabindex="-1"><slot /></main>
    </div>
    <div v-if="viewer.role === 'student'" ref="bottomNav" class="bottom-nav"><SideNav role="student" /></div>
    <QuickAppearance :open="appearanceOpen" @close="appearanceOpen = false" />
    <AppDialog :open="drawer" title="导航" @close="drawer = false">
      <SideNav :role="viewer.role" />
      <div class="dialog-actions"><AppButton variant="outlined" @click="askLogout">退出登录</AppButton></div>
    </AppDialog>
    <AppDialog :open="leave" title="退出登录？" :busy="pending" @close="leave = false">
      <AppNotice :error="error" />
      <div class="dialog-actions">
        <AppButton variant="text" :disabled="pending" @click="leave = false">取消</AppButton>
        <AppButton :loading="pending" @click="logout">退出登录</AppButton>
      </div>
    </AppDialog>
  </div>
  <main v-else id="main-content" class="bare-main" tabindex="-1"><slot name="toolbar" /><slot /></main>
</template>
