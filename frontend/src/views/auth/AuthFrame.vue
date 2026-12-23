<script setup lang="ts">
import { Palette } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import BrandMark from '../../ui/components/BrandMark.vue'
import { useUiEngine } from '../../ui/engines'

const engine = useUiEngine()
/** A filled-in answer card: which of A to D is marked in each row. */
const marks = [[2], [0], [3], [1, 3], [0], [2], [1], [0, 2], [3], [1]]
</script>

<template>
  <div class="auth-shell">
    <aside v-if="engine.applied !== 'miuix'" class="auth-side">
      <BrandMark />
      <p class="auth-title"><span>信息技术课</span>作业工作台</p>
      <div class="auth-card" aria-hidden="true">
        <div v-for="(row, index) in marks" :key="index" class="auth-row">
          <span>{{ index + 1 }}</span>
          <i v-for="(letter, at) in 'ABCD'" :key="letter" class="answer-bubble" :data-filled="row.includes(at) || undefined"
            :data-multiple="row.length > 1 || undefined">{{ letter }}</i>
        </div>
      </div>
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
.auth-shell { display: grid; grid-template-columns: minmax(320px, 1fr) minmax(360px, 1.15fr); min-height: 100dvh; background: var(--app-paper); }
.auth-side {
  display: grid; grid-template-rows: auto auto minmax(0, 1fr); gap: clamp(1.5rem, 5vh, 3.5rem); overflow: hidden;
  padding: clamp(28px, 4vw, 56px) clamp(28px, 4vw, 56px) 0;
  background: var(--app-primary-container); color: var(--app-on-primary-container);
}
.auth-title { font-size: clamp(1.9rem, 3vw, 2.75rem); font-weight: 760; line-height: 1.3; letter-spacing: -.02em; }
.auth-title span { display: block; font-size: 1.05rem; font-weight: 620; letter-spacing: 0; }
/* The card runs off the lower edge, as paper pushed under something would. */
.auth-card {
  display: grid; align-content: start; justify-self: start; gap: clamp(.7rem, 1.7vh, 1.15rem); max-width: 100%; min-height: 22rem;
  padding: clamp(1.4rem, 2.4vw, 2.4rem) clamp(1.4rem, 3vw, 3rem); border-radius: 18px 18px 0 0; background: var(--app-paper); color: var(--app-muted);
}
.auth-row { display: flex; align-items: center; gap: clamp(.6rem, 1.3vw, 1.2rem); font-weight: 640; font-variant-numeric: tabular-nums; }
.auth-row > span { width: 1.6rem; }
.auth-row > .answer-bubble { min-width: clamp(44px, 4.6vw, 66px); height: clamp(30px, 3vw, 42px); font-size: clamp(.95rem, 1.2vw, 1.15rem); font-style: normal; }
.auth-body { display: grid; grid-template-rows: auto 1fr; padding: 19px clamp(22px, 4vw, 64px) 38px; }
.auth-top { display: flex; justify-content: flex-end; align-items: center; gap: .5rem; }
.auth-main { align-self: center; width: min(100%, 400px); margin: 24px auto 50px; }
.compact-brand { display: none; }
@media (max-width: 760px) {
  .auth-shell { display: block; }
  .auth-side { display: none; }
  .auth-body { min-height: 100dvh; padding: 17px 20px 28px; }
  .auth-top { justify-content: space-between; }
  .compact-brand { display: inline-flex; }
  .auth-main { align-self: start; margin: 46px auto; }
}
</style>
