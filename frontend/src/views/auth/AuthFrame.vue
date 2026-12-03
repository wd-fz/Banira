<script setup lang="ts">
import { Palette } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import study from '../../assets/study.webp'
import BrandMark from '../../ui/components/BrandMark.vue'
import { useUiEngine } from '../../ui/engines'

const engine = useUiEngine()
</script>

<template>
  <div class="auth-shell">
    <aside v-if="engine.applied !== 'miuix'" class="auth-hero">
      <BrandMark />
      <div class="auth-hero-copy">
        <p>信息技术课</p>
        <h2>作业工作台</h2>
      </div>
      <img :src="study" alt="" class="auth-art" width="860" height="646" />
    </aside>
    <div class="auth-body">
      <div class="auth-top">
        <span class="compact-brand"><BrandMark /></span>
        <RouterLink :to="{ name: 'appearance' }" class="topbar-appearance">
          <Palette :size="19" aria-hidden="true" /><span>外观设置</span>
        </RouterLink>
      </div>
      <div class="auth-main"><slot /></div>
    </div>
  </div>
</template>

<style scoped>
.auth-shell { display: grid; grid-template-columns: minmax(340px, 1.05fr) minmax(360px, 1fr); gap: 0; min-height: 100dvh; }
.auth-hero {
  position: relative; isolation: isolate; overflow: hidden; display: grid; align-content: start; justify-items: start; gap: 4.2vh;
  margin: 20px; padding: clamp(26px, 4vw, 62px); border-radius: 38px;
  color: var(--app-hero-ink); background: linear-gradient(145deg, var(--app-hero-start), var(--app-hero-end));
}
.auth-hero::after {
  content: ''; position: absolute; z-index: -1; bottom: -28%; left: -20%; width: 134%; aspect-ratio: 1;
  transform: rotate(22deg); border-radius: 40%; border: 2px solid var(--app-hero-mark);
  box-shadow: 0 0 0 40px var(--app-hero-mark), 0 0 0 94px var(--app-hero-mark);
}
.auth-hero-copy { position: relative; z-index: 1; margin-top: min(9vh, 75px); }
.auth-hero-copy p { font-size: clamp(1rem, 1.8vw, 1.36rem); font-weight: 700; color: var(--app-hero-muted); }
.auth-hero-copy h2 { font-size: clamp(2.4rem, 5.3vw, 5rem); font-weight: 830; line-height: 1.2; letter-spacing: -.065em; }
.auth-art { position: absolute; width: min(88%, 660px); height: min(62%, 590px); object-fit: contain; bottom: 1%; right: -.5%; filter: drop-shadow(0 20px 22px #36196233); }
.auth-body { display: grid; grid-template-rows: auto 1fr; padding: 19px clamp(22px, 4vw, 64px) 38px; }
.auth-top { display: flex; justify-content: flex-end; align-items: center; gap: .5rem; }
.auth-main { align-self: center; width: min(100%, 410px); margin: 24px auto 50px; }
.compact-brand { display: none; }
@media (max-width: 760px) {
  .auth-shell { display: block; }
  .auth-hero { display: none; }
  .auth-body { min-height: 100dvh; padding: 17px 20px 28px; }
  .auth-top { justify-content: space-between; }
  .compact-brand { display: inline-flex; }
  .auth-main { margin: 46px auto; align-self: start; }
}
</style>
