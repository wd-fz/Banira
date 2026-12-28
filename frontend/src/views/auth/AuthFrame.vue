<script setup lang="ts">
import { Palette } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import OfflineStatus from '../../ui/components/OfflineStatus.vue'
import BrandMark from '../../ui/components/BrandMark.vue'
</script>

<template>
  <div class="auth-body">
    <header class="auth-top">
      <BrandMark />
      <RouterLink :to="{ name: 'appearance' }" class="topbar-appearance">
        <Palette :size="19" aria-hidden="true" /><span>外观设置</span>
      </RouterLink>
    </header>
    <div class="auth-main">
      <OfflineStatus />
      <slot />
    </div>
  </div>
</template>

<style scoped>
.auth-body {
  display: grid; grid-template-rows: auto 1fr; min-height: 100dvh;
  padding: 20px clamp(16px, 4vw, 64px);
}
.auth-top { display: flex; align-items: center; justify-content: space-between; gap: .5rem; }
.auth-main {
  align-self: center; width: min(100%, 460px); margin: 24px auto 64px;
  background: var(--app-paper); padding: clamp(20px, 4vw, 38px); border-radius: var(--app-radius-card);
}
.auth-main > :deep([role="status"]) {
  margin-bottom: 1rem; padding: .75rem 1rem; border-radius: var(--app-radius-row);
  background: var(--app-primary-container); color: var(--app-on-primary-container);
}
.auth-main > :deep([role="status"] button) { text-decoration: underline; font-weight: 650; }
@media (max-width: 600px), (max-height: 600px) {
  .auth-main { margin-block: 24px; }
}
</style>
