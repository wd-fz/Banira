<script setup lang="ts">
import type { PaperNavigation, PaperEvents } from '../answering'
import { useUiEngine } from '../engines'
import MaterialNavigator from '../engines/md3e/QuestionNavigator.vue'
import MiuixNavigator from '../engines/miuix/QuestionNavigator.vue'

const props = defineProps<PaperNavigation>()
const emit = defineEmits<PaperEvents>()
const engine = useUiEngine()
</script>

<template>
  <component :is="engine.applied === 'miuix' ? MiuixNavigator : MaterialNavigator" v-bind="props"
    @select="emit('select', $event)" @save="emit('save')" @submit="emit('submit')" />
</template>

<style src="./answering.css"></style>
