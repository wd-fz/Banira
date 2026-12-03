<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ value: string }>()
const lines = computed(() => props.value.replace(/\t/g, '    ').split(/\r\n?|\n/).map(line =>
  line.replace(/ {2,}/g, spaces => '\u00a0'.repeat(spaces.length - 1) + ' '),
))
</script>

<template>
  <template v-for="(line, index) in lines" :key="index"><br v-if="index">{{ line }}</template>
</template>
