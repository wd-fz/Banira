<script setup lang="ts">
// Draw the title with the active engine's heading component.
import { useUiEngine } from '../engines'

defineProps<{ title?: string }>()
const engine = useUiEngine()
</script>

<template>
  <component :is="engine.miuix.MiuixTopAppBar" v-if="engine.applied === 'miuix' && engine.miuix" class="miuix-topbar-title" :title="title" />
  <component :is="engine.konsta.KonstaBlockTitle" v-else-if="engine.applied === 'konsta' && engine.konsta"
    class="konsta-topbar-title">{{ title }}</component>
  <span v-else class="topbar-title">{{ title }}</span>
</template>
