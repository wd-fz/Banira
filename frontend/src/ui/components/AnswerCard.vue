<script setup lang="ts">
import type { AnswerList } from '../answering'
import { useUiEngine } from '../engines'
import MaterialCard from '../engines/md3e/AnswerCard.vue'
import MiuixList from '../engines/miuix/AnswerList.vue'

const props = defineProps<AnswerList>()
const emit = defineEmits<{ select: [index: number] }>()
const engine = useUiEngine()
</script>

<template>
  <component :is="engine.applied === 'miuix' ? MiuixList : MaterialCard"
    v-bind="props" @select="emit('select', $event)" />
</template>
