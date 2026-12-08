<script setup lang="ts">
import { BookOpen, GraduationCap } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import type { SchoolRole } from '../app/models'

defineProps<{ role: SchoolRole }>()
const emit = defineEmits<{ choose: [role: SchoolRole] }>()
</script>

<template>
  <section class="demo-toolbar" aria-label="Banira 前端演示">
    <div class="demo-intro">
      <strong>前端演示</strong>
      <span>虚构数据，刷新后恢复样例</span>
    </div>
    <div class="demo-roles" role="group" aria-label="切换演示身份">
      <button type="button" :aria-pressed="role === 'student'" @click="emit('choose', 'student')">
        <BookOpen :size="16" aria-hidden="true" /> 学生端
      </button>
      <button type="button" :aria-pressed="role === 'teacher'" @click="emit('choose', 'teacher')">
        <GraduationCap :size="17" aria-hidden="true" /> 教师端
      </button>
    </div>
    <RouterLink :to="{ name: 'admin-home', query: { tab: 'updates' } }">系统更新演示</RouterLink>
  </section>
</template>

<style scoped>
.demo-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: .55rem 1rem;
  padding: .55rem clamp(22px, 3.15vw, 50px);
  border-bottom: 1px solid var(--app-border);
  background: var(--app-surface-low);
}
.demo-intro { display: flex; align-items: baseline; flex-wrap: wrap; gap: .25rem .7rem; }
.demo-intro strong { color: var(--app-primary); font-size: .9rem; }
.demo-intro span { color: var(--app-muted); font-size: .82rem; }
.demo-roles { display: inline-flex; border: 1px solid var(--app-border); border-radius: 100px; overflow: hidden; }
.demo-roles button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: .38rem;
  min-height: 36px;
  padding: .25rem .75rem;
  color: var(--app-muted);
  font-size: .85rem;
  font-weight: 650;
}
.demo-roles button + button { border-left: 1px solid var(--app-border); }
.demo-roles button[aria-pressed="true"] { background: var(--app-primary-container); color: var(--app-on-primary-container); }
.demo-roles button:hover:not([aria-pressed="true"]) { background: var(--app-surface-container); }
.demo-roles button:focus-visible { outline-offset: -3px; }
@media (max-width: 720px) {
  .demo-toolbar { padding-inline: 1rem; }
}
</style>
