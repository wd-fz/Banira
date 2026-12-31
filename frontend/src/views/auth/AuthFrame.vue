<script setup lang="ts">
import OfflineStatus from '../../ui/components/OfflineStatus.vue'
import { useUiEngine } from '../../ui/engines'
import MaterialFrame from '../../ui/engines/md3e/AuthFrame.vue'
import MiuixFrame from '../../ui/engines/miuix/AuthFrame.vue'

const engine = useUiEngine()
</script>

<template>
  <component :is="engine.applied === 'miuix' ? MiuixFrame : MaterialFrame">
    <OfflineStatus />
    <slot />
  </component>
</template>
