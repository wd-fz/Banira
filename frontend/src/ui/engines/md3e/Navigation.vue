<script setup lang="ts">
import { MAppBar, MIconButton, MNavigationBar, MNavigationRail } from '@m3ui-vue/m3ui-vue'
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import type { Destination, NavigationProps } from '../../../layouts/navigationOrder'
import AppButton from '../../components/AppButton.vue'
import AppDialog from '../../components/AppDialog.vue'
import BrandMark from '../../components/BrandMark.vue'
import UserAvatar from '../../components/UserAvatar.vue'

const props = defineProps<NavigationProps>()
const emit = defineEmits<{ appearance: []; logout: [] }>()
const route = useRoute()
const expanded = ref(false)
const drawer = ref(false)
// Top-level destinations have their own large heading. Keep the app name
// in the small bar there and show the task title on detail routes.
const showTask = computed(() => route.name === props.home || route.name !== route.meta.section)
const symbols: Record<Destination, string> = {
  'student-assignments': 'auto_stories', 'student-grades': 'assignment_turned_in',
  'student-review': 'history', 'student-live': 'school', 'teacher-home': 'home',
  'teacher-classes': 'groups', 'teacher-templates': 'library_books', 'teacher-publish': 'send',
  'teacher-submissions': 'assignment', 'teacher-analytics': 'analytics', 'teacher-live': 'school',
  'admin-home': 'home', settings: 'settings',
}
const destinations = computed(() => props.items.map(({ name, label }) => ({
  value: name, label, icon: symbols[name], to: { name },
})))
watch(() => props.destination ?? route.path, () => { drawer.value = false })
</script>

<template>
  <aside class="sidebar md-sidebar">
    <MNavigationRail class="md-rail" aria-label="主导航" :model-value="section ?? ''"
      :items="destinations" :expanded="expanded" :divider="false" :safe-area="false">
      <template #menu>
        <MIconButton :label="expanded ? '收起导航' : '展开导航'" :aria-expanded="expanded"
          :icon="expanded ? 'menu_open' : 'menu'" @click="expanded = !expanded" />
      </template>
    </MNavigationRail>
    <MIconButton icon="logout" label="退出登录" title="退出登录" @click="emit('logout')" />
  </aside>
  <header class="topbar md-bar">
    <MAppBar>
      <template #leading>
        <span class="md-menu">
          <MIconButton :id="barId + '-menu'" label="打开导航" icon="menu" aria-haspopup="dialog" @click="drawer = true" />
        </span>
        <RouterLink class="md-brand" :class="{ paired: showTask }" :to="{ name: home }" aria-label="Banira 工作台"><BrandMark /></RouterLink>
      </template>
      <span v-if="showTask" class="md-section">{{ route.meta.title }}</span>
      <template #trailing>
        <MIconButton :id="barId + '-appearance'" label="外观" title="外观" icon="palette" variant="tonal"
          aria-haspopup="dialog" @click="emit('appearance')" />
        <RouterLink :to="{ name: 'settings' }" class="md-avatar" aria-label="个人设置">
          <UserAvatar :name="viewer.displayName" :url="viewer.avatarUrl" />
        </RouterLink>
      </template>
    </MAppBar>
  </header>
  <MNavigationBar v-if="viewer.role === 'student'" class="bottom-nav md-bottom" aria-label="主导航"
    :items="destinations" :model-value="section ?? ''" :safe-area="false" />
  <AppDialog :open="drawer" title="导航" presentation="drawer" @close="drawer = false">
    <MNavigationRail class="md-drawer" aria-label="主导航" :model-value="section ?? ''" :items="destinations"
      :safe-area="false" :divider="false" expanded @update:model-value="drawer = false" />
    <AppButton variant="tonal" @click="drawer = false; emit('logout')">退出登录</AppButton>
  </AppDialog>
</template>

<style scoped>
.md-sidebar {
  grid-area: navigation;
  display: flex;
  flex-direction: column;
  align-items: center;
  position: sticky;
  top: 0;
  height: 100dvh;
  padding-bottom: .85rem;
}
.md-sidebar .md-rail { min-height: 0; flex: 1; }
.md-sidebar .md-rail :deep(> div) { padding-top: .75rem; }
.md-rail :deep([data-rail-header]) { padding-bottom: 1.5rem; }
.md-rail :deep(.m3-rail-tlabel) { max-width: 94px; font-size: min(.78rem, 15px); }
.md-rail :deep(.m3-rail-gap) { row-gap: .55rem; }
.md-brand { display: inline-flex; align-items: center; margin-right: .8rem; }
.md-brand :deep(.brand-symbol) { display: none; }
.md-bar { grid-area: bar; position: sticky; top: 0; z-index: 10; }
.md-bar :deep(.h-16) { padding-inline: clamp(20px, 3vw, 42px); }
.md-section { font-size: 1.08rem; font-weight: 590; color: var(--app-muted); }
.md-avatar { display: inline-flex; margin-left: .45rem; border-radius: 50%; }
.md-menu, .md-bottom { display: none; }
.md-drawer.m3-rail { height: auto; width: 100% !important; background: transparent; }
.md-drawer :deep(> div) { padding-top: 0; }
@media (max-width: 720px) {
  .md-sidebar, .md-brand.paired { display: none; }
  .md-brand { margin-inline: 8px 0; }
  .md-menu { display: inline-flex; }
  .md-bar :deep(.h-16) { padding-inline: 6px 14px; height: 56px; }
  .md-section { font-size: 1.14rem; color: var(--app-on-surface); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .md-avatar :deep(.user-avatar) { width: 35px; height: 35px; font-size: .95rem; }
  .md-bottom {
    position: fixed;
    z-index: 5;
    display: flex;
    inset: auto 0 0;
    height: calc(72px + env(safe-area-inset-bottom, 0px));
    padding: 0 6px env(safe-area-inset-bottom, 0px);
    gap: 0;
  }
  .md-bottom :deep(.text-label-medium) { font-size: min(.75rem, 2.9vw); }
}
</style>
