<script setup lang="ts">
import { MCard, MIcon, MShape } from '@m3ui-vue/m3ui-vue'
import AppButton from '../../components/AppButton.vue'
import BrandMark from '../../components/BrandMark.vue'
</script>

<template>
  <div class="md-auth">
    <header>
      <BrandMark />
      <AppButton variant="tonal" :to="{ name: 'appearance' }"><MIcon name="palette" :size="19" />外观设置</AppButton>
    </header>
    <MCard class="md-auth-panel" variant="filled" shape="extra-large-increased" container-color="surface-container-low">
      <span class="md-stamp" aria-hidden="true">
        <MShape shape="Cookie9Sided" fill="var(--app-primary-container)" :animate="false" />
        <MIcon name="auto_stories" :size="28" />
      </span>
      <slot />
    </MCard>
  </div>
</template>

<style scoped>
.md-auth { min-height: 100dvh; display: grid; grid-template-rows: auto 1fr; padding: 20px clamp(16px, 4vw, 64px); }
.md-auth header { display: flex; align-items: center; gap: .5rem; justify-content: space-between; }
.md-auth-panel { align-self: center; width: min(100%, 464px); margin: 24px auto 72px; padding: clamp(22px, 4.5vw, 42px); }
.md-auth-panel :deep(form) { gap: 1.25rem; margin-block: .7rem; }
.md-stamp { position: relative; display: grid; place-items: center; margin-bottom: 1rem; width: 64px; height: 64px; color: var(--app-on-primary-container); }
.md-stamp > :first-child { position: absolute; inset: 0; width: 100%; height: 100%; }
.md-stamp > :last-child { position: relative; }
@media (max-width: 600px), (max-height: 720px) {
  .md-auth-panel { margin-block: 24px; padding: 22px; }
  .md-stamp { width: 52px; height: 52px; }
}
</style>
