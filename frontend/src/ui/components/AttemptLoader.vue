<script setup lang="ts">
import { FileText } from '@lucide/vue'

defineProps<{ title?: string }>()
</script>

<template>
  <!-- Shown over the current page while an attempt opens; it fades away as the attempt page arrives. -->
  <div class="attempt-loader" role="status" aria-live="polite">
    <div class="loader-card">
      <div class="loader-mark" aria-hidden="true">
        <svg class="loader-ring" viewBox="0 0 64 64">
          <circle class="loader-track" cx="32" cy="32" r="28" />
          <circle class="loader-arc" cx="32" cy="32" r="28" pathLength="100" />
        </svg>
        <FileText class="loader-icon" :size="24" />
      </div>
      <div class="loader-copy">
        <strong>{{ title ? '正在打开《' + title + '》' : '正在准备作答' }}</strong>
        <span>正在加载题目与草稿…</span>
      </div>
      <div class="loader-dots" aria-hidden="true"><i /><i /><i /></div>
    </div>
  </div>
</template>

<style scoped>
.attempt-loader {
  position: fixed; inset: 0; z-index: 25; display: grid; place-items: center; padding: 24px;
  background: color-mix(in srgb, var(--app-surface) 62%, transparent);
  pointer-events: auto;
}
.loader-card {
  display: grid; justify-items: center; gap: .9rem; width: min(320px, 100%); padding: 28px 24px 22px;
  border-radius: 28px; background: var(--app-paper); color: var(--app-on-surface); text-align: center;
  box-shadow: 0 1px 2px #0000000f, 0 18px 48px -16px #1a10304d;
}
.loader-mark { position: relative; display: grid; place-items: center; width: 64px; height: 64px; }
.loader-ring { position: absolute; inset: 0; width: 100%; height: 100%; transform: rotate(-90deg); }
.loader-track, .loader-arc { fill: none; stroke-width: 5; }
.loader-track { stroke: var(--app-primary-container); }
.loader-arc { stroke: var(--app-primary); stroke-linecap: round; stroke-dasharray: 28 100; }
.loader-icon { color: var(--app-primary); }
.loader-copy { display: grid; gap: .25rem; }
.loader-copy strong { font-size: 1.02rem; font-weight: 700; overflow-wrap: anywhere; }
.loader-copy span { font-size: .86rem; color: var(--app-muted); }
.loader-dots { display: flex; gap: 6px; }
.loader-dots i { width: 6px; height: 6px; border-radius: 50%; background: var(--app-primary); opacity: .35; }

/* With motion: the arc sweeps round, the page icon breathes and the dots ripple. */
.banira[data-motion="full"] .loader-ring { animation: loader-turn 1.1s linear infinite; }
.banira[data-motion="full"] .loader-arc { animation: loader-sweep 1.6s var(--effects-default) infinite alternate; }
.banira[data-motion="full"] .loader-icon { animation: loader-breathe 1.2s var(--effects-default) infinite alternate; }
.banira[data-motion="full"] .loader-dots i { animation: loader-dot .9s var(--effects-default) infinite alternate; }
.banira[data-motion="full"] .loader-dots i:nth-child(2) { animation-delay: .15s; }
.banira[data-motion="full"] .loader-dots i:nth-child(3) { animation-delay: .3s; }
@keyframes loader-turn { to { transform: rotate(270deg); } }
@keyframes loader-sweep { to { stroke-dasharray: 72 100; } }
@keyframes loader-breathe { from { transform: scale(.9); opacity: .7; } }
@keyframes loader-dot { to { opacity: 1; transform: translateY(-3px); } }

/* The overlay fades; the card rises in and settles back as it leaves. */
.attempt-loader-enter-from, .attempt-loader-leave-to { opacity: 0; }
.attempt-loader-enter-from .loader-card { transform: translateY(12px) scale(.96); }
.attempt-loader-leave-to .loader-card { transform: scale(.97); }
.banira[data-motion="full"] .attempt-loader-enter-active { transition: opacity var(--effects-default-component) var(--effects-default); }
.banira[data-motion="full"] .attempt-loader-enter-active .loader-card { transition: transform var(--spatial-default-component) var(--spatial-default); }
.banira[data-motion="full"] .attempt-loader-leave-active { transition: opacity var(--effects-fast-component) var(--effects-fast); }
.banira[data-motion="full"] .attempt-loader-leave-active .loader-card { transition: transform var(--effects-fast-component) var(--effects-fast); }
</style>
