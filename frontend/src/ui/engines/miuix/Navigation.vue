<script setup lang="ts">
import {
  BookOpen, ChartNoAxesCombined, ClipboardCheck, ClipboardList, House,
  LibraryBig, LogOut, Menu, Palette, Send, Settings, Users,
} from '@lucide/vue'
import { IconArrowRight, MiuixBasicComponent, MiuixCard, MiuixIconButton, MiuixTopAppBar } from 'miuix-vue'
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { roleLabel } from '../../../app/models'
import type { Destination, NavigationProps } from '../../../layouts/navigationOrder'
import AppDialog from '../../components/AppDialog.vue'
import BrandMark from '../../components/BrandMark.vue'
import UserAvatar from '../../components/UserAvatar.vue'

const props = defineProps<NavigationProps>()
const emit = defineEmits<{ appearance: []; logout: [] }>()
const icons = {
  'student-assignments': BookOpen, 'student-grades': ClipboardCheck, 'student-review': LibraryBig, 'student-live': Users,
  'teacher-home': House, 'teacher-classes': Users, 'teacher-templates': LibraryBig, 'teacher-publish': Send,
  'teacher-submissions': ClipboardList, 'teacher-analytics': ChartNoAxesCombined, 'teacher-live': Users,
  'admin-home': House, settings: Settings,
} satisfies Record<Destination, typeof House>
const route = useRoute()
const drawer = ref(false)
const compact = ref(false)
watch(() => props.destination ?? route.path, () => { drawer.value = false })
function updateTitle() {
  compact.value = window.scrollY > 64
}
onMounted(() => {
  updateTitle()
  window.addEventListener('scroll', updateTitle, { passive: true })
})
onUnmounted(() => window.removeEventListener('scroll', updateTitle))
</script>

<template>
  <aside class="sidebar mx-sidebar">
    <RouterLink :to="{ name: home }" class="mx-brand" aria-label="Banira 工作台"><BrandMark /></RouterLink>
    <RouterLink :to="{ name: 'settings' }" class="mx-account">
      <MiuixBasicComponent :title="viewer.displayName" :summary="roleLabel[viewer.role]">
        <template #start><UserAvatar :name="viewer.displayName" :url="viewer.avatarUrl" /></template>
        <template #end><IconArrowRight aria-hidden="true" /></template>
      </MiuixBasicComponent>
      <span class="sr-only">个人设置</span>
    </RouterLink>
    <nav class="mx-links" aria-label="主导航">
      <RouterLink v-for="item in items" :key="item.name" :to="{ name: item.name }"
        :class="{ 'nav-current': item.name === section }" :aria-current="route.meta.section === item.name ? 'page' : undefined">
        <component :is="icons[item.name]" :size="21" aria-hidden="true" />{{ item.label }}
      </RouterLink>
    </nav>
    <button class="mx-signout" type="button" @click="emit('logout')"><LogOut :size="20" aria-hidden="true" />退出登录</button>
  </aside>
  <header class="topbar mx-bar" :class="{ compact }">
    <MiuixTopAppBar color="transparent" :title="route.meta.title">
      <template #navigation>
        <MiuixIconButton :id="barId + '-menu'" class="mx-menu" aria-label="打开导航" aria-haspopup="dialog" @click="drawer = true">
          <Menu :size="24" aria-hidden="true" />
        </MiuixIconButton>
      </template>
      <template #actions>
        <MiuixIconButton :id="barId + '-appearance'" aria-label="外观" title="外观" aria-haspopup="dialog" @click="emit('appearance')">
          <Palette :size="22" aria-hidden="true" />
        </MiuixIconButton>
        <RouterLink :to="{ name: 'settings' }" class="mx-mobile-account" aria-label="个人设置">
          <UserAvatar :name="viewer.displayName" :url="viewer.avatarUrl" />
        </RouterLink>
      </template>
    </MiuixTopAppBar>
  </header>
  <!-- Keep actual links for browser history, context menus and the independent resource origin. -->
  <nav v-if="viewer.role === 'student'" class="bottom-nav mx-bottom" aria-label="主导航">
    <RouterLink v-for="item in items" :key="item.name" :to="{ name: item.name }"
      :class="{ 'nav-current': item.name === section }" :aria-current="route.meta.section === item.name ? 'page' : undefined">
      <component :is="icons[item.name]" :size="24" :stroke-width="item.name === section ? 2.6 : 1.8" aria-hidden="true" />
      {{ item.label }}
    </RouterLink>
  </nav>
  <AppDialog :open="drawer" title="导航" presentation="sheet" @close="drawer = false">
    <MiuixCard>
      <nav class="mx-links" aria-label="主导航">
        <RouterLink v-for="item in items" :key="item.name" :to="{ name: item.name }"
          :class="{ 'nav-current': item.name === section }" :aria-current="route.meta.section === item.name ? 'page' : undefined"
          @click="drawer = false">
          <component :is="icons[item.name]" :size="21" aria-hidden="true" />{{ item.label }}
          <IconArrowRight class="mx-more" aria-hidden="true" />
        </RouterLink>
      </nav>
    </MiuixCard>
    <button class="mx-signout" type="button" @click="drawer = false; emit('logout')"><LogOut :size="20" aria-hidden="true" />退出登录</button>
  </AppDialog>
</template>

<style scoped>
.mx-sidebar {
  grid-area: navigation;
  position: sticky;
  display: flex;
  flex-direction: column;
  gap: 18px;
  height: 100dvh;
  top: 0;
  overflow-y: auto;
  padding: 30px 18px 22px;
}
.mx-brand { margin-left: 12px; }
.mx-brand :deep(.brand-symbol) { border-radius: 13px; }
.mx-account { background: var(--app-paper); border-radius: 18px; }
.mx-account :deep(.m-basic-component) { padding: 14px; }
.mx-account :deep(.m-text) { max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mx-account :deep(.m-basic-component__start) { margin-right: 10px; }
.mx-links { display: grid; gap: 3px; }
.mx-links a, .mx-signout {
  display: flex;
  align-items: center;
  text-align: start;
  gap: .8rem;
  min-height: 50px;
  padding: .55rem 16px;
  border-radius: 14px;
  font-weight: 500;
}
.mx-links a:hover, .mx-signout:hover, .mx-account:hover { background: var(--app-surface-high); }
.mx-links .nav-current { background: var(--app-primary-container); color: var(--app-on-primary-container); font-weight: 650; }
.mx-more { margin-left: auto; }
.mx-signout { margin-top: auto; color: var(--app-muted); }
.mx-bar {
  grid-area: bar;
  position: sticky;
  top: 0;
  z-index: 10;
  background: var(--app-surface);
  border-bottom: 1px solid transparent;
}
.mx-bar.compact { border-bottom-color: var(--app-border); }
.mx-bar :deep(.m-top-app-bar__row) { padding-bottom: 0 !important; }
.mx-bar :deep(.m-top-app-bar__title) {
  max-width: calc(100% - 180px);
  padding: 0;
  opacity: 0;
  transform: translateY(8px);
  transition: opacity .18s, transform .24s var(--app-spring);
}
.mx-bar :deep(.m-text) { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mx-bar.compact :deep(.m-top-app-bar__title) { opacity: 1; transform: none; }
.mx-mobile-account, .mx-bar .mx-menu, .mx-bottom { display: none; }
@media (max-width: 820px) {
  .mx-sidebar { display: none; }
  .mx-bar :deep(.m-top-app-bar__actions) { padding-right: 10px; }
  .mx-bar :deep(.m-top-app-bar__nav) { padding-left: 9px; }
  .mx-bar .mx-menu, .mx-mobile-account { display: inline-grid; place-items: center; }
  .mx-mobile-account { width: 40px; height: 40px; }
  .mx-mobile-account :deep(.user-avatar) { width: 31px; height: 31px; font-size: .9rem; }
  .mx-bottom {
    position: fixed;
    z-index: 5;
    inset: auto 0 0;
    display: flex;
    padding: 0 4px env(safe-area-inset-bottom, 0px);
    background: var(--app-paper);
    border-top: 1px solid var(--app-border);
  }
  .mx-bottom a {
    display: grid;
    justify-items: center;
    align-content: center;
    gap: 3px;
    flex: 1;
    min-height: 62px;
    font-size: min(.75rem, 3vw);
    font-weight: 500;
    color: var(--app-muted);
  }
  .mx-bottom a.nav-current { color: var(--app-primary); font-weight: 700; }
  .mx-bottom a:active > svg { transform: scale(.9); }
}
</style>
