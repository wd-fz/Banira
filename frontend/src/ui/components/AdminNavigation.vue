<script setup lang="ts">
import { Archive, Bot, ChevronLeft, HardDriveDownload, History, ListChecks, Settings, Users } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import type { AdminTab } from '../../app/admin'
import { adminTabs } from '../../app/admin'
import { useUiEngine } from '../engines'
import AppButton from './AppButton.vue'

defineProps<{ current: AdminTab; labels: Record<AdminTab, string> }>()
const engine = useUiEngine()
const groups = [
  [{ tab: 'users', icon: Users }, { tab: 'settings', icon: Settings }, { tab: 'ai', icon: Bot }],
  [{ tab: 'jobs', icon: ListChecks }, { tab: 'audit', icon: History }, { tab: 'backups', icon: Archive }, { tab: 'updates', icon: HardDriveDownload }],
] as const
const page = (tab: AdminTab) => ({ name: 'admin-home', query: tab === 'overview' ? {} : { tab } })
</script>

<template>
  <nav v-if="engine.applied === 'md3e'" aria-label="管理后台" class="md-admin-nav">
    <AppButton v-for="tab in adminTabs" :key="tab" :to="page(tab)" :variant="tab === current ? 'filled' : 'tonal'"
      :aria-current="tab === current ? 'page' : undefined">{{ labels[tab] }}</AppButton>
  </nav>
  <nav v-else-if="engine.miuix" aria-label="管理后台" class="mx-admin-nav">
    <template v-if="current === 'overview'">
      <component :is="engine.miuix.MiuixCard" v-for="(group, index) in groups" :key="index">
        <RouterLink v-for="item in group" :key="item.tab" :to="page(item.tab)" class="mx-admin-link" data-page-motion="push">
          <component :is="engine.miuix.MiuixBasicComponent" :title="labels[item.tab]">
            <template #start><component :is="item.icon" :size="21" aria-hidden="true" /></template>
            <template #end><component :is="engine.miuix.IconArrowRight" aria-hidden="true" /></template>
          </component>
        </RouterLink>
      </component>
    </template>
    <RouterLink v-else class="back-link" :to="page('overview')">
      <ChevronLeft :size="20" aria-hidden="true" />返回管理概况
    </RouterLink>
  </nav>
</template>

<style scoped>
.md-admin-nav { display: flex; flex-wrap: wrap; gap: .4rem; }
.md-admin-nav .app-button { padding-inline: 1rem; }
.mx-admin-nav { display: grid; grid-template-columns: minmax(0, 1fr); gap: 1rem; align-items: start; }
.mx-admin-link { display: block; position: relative; color: var(--app-on-surface); }
.mx-admin-link:focus-visible { outline-offset: -3px; }
.mx-admin-link:hover { background: var(--app-surface-low); }
.mx-admin-link + .mx-admin-link::before { content: ''; position: absolute; height: 1px; background: var(--app-border); inset: 0 16px auto 56px; }
@media (min-width: 1000px) {
  .mx-admin-nav { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
