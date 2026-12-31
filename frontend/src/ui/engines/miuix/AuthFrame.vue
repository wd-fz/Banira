<script setup lang="ts">
import { BookOpen, Palette } from '@lucide/vue'
import { RouterLink } from 'vue-router'
</script>

<template>
  <div class="mx-auth">
    <RouterLink :to="{ name: 'appearance' }" class="topbar-appearance">
      <Palette :size="20" aria-hidden="true" />外观设置
    </RouterLink>
    <div class="mx-signin">
      <div class="mx-book" aria-hidden="true"><BookOpen :size="37" :stroke-width="2.3" /></div>
      <slot />
    </div>
  </div>
</template>

<style scoped>
.mx-auth { min-height: 100dvh; display: grid; grid-template-rows: auto 1fr; padding: 16px clamp(20px, 5vw, 60px); }
.topbar-appearance { justify-self: end; }
.mx-signin { align-self: center; width: min(100%, 400px); margin: 32px auto 96px; }
.mx-signin :deep(.page-heading), .mx-signin :deep(.login-help) { text-align: center; }
.mx-signin :deep(.page-heading h1) { font-size: 1.85rem; font-weight: 570; }
.mx-signin :deep(form) { gap: 1.4rem; margin-block: 1.3rem .5rem; }
.mx-book {
  display: grid; place-items: center; width: 76px; height: 76px; margin: 0 auto 1.2rem;
  border-radius: 23px; background: var(--app-primary); color: var(--app-on-primary);
}
.mx-signin :deep(.app-button[type="submit"]) { border-radius: 15px; width: 100%; }
@media (max-height: 720px) {
  .mx-signin { margin-block: 26px; }
  .mx-book { width: 62px; height: 62px; }
}
</style>
