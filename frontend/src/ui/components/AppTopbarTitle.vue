<script setup lang="ts">
// The page title in the top bar, drawn by the active engine's own app bar where it has one.
import { useUiEngine } from '../engines'
import KonstaScope from '../engines/konsta/KonstaScope.vue'

defineProps<{ title?: string }>()
const engine = useUiEngine()
</script>

<template>
  <component :is="engine.miuix.MiuixTopAppBar" v-if="engine.applied === 'miuix' && engine.miuix" class="miuix-topbar-title" :title="title" />
  <KonstaScope :is="engine.konsta.KonstaNavbar" v-else-if="engine.applied === 'konsta' && engine.konsta"
    class="konsta-topbar-title" :title="title" :center-title="false" :outline="false" />
  <span v-else class="topbar-title">{{ title }}</span>
</template>
