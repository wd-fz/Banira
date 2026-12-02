<script setup lang="ts">
import { ref, watch } from 'vue'

const props = defineProps<{ name: string; url?: string }>()
const failed = ref(false)
watch(() => props.url, () => { failed.value = false })
</script>

<template>
  <span class="user-avatar" aria-hidden="true">
    <img v-if="url && !failed" :src="url" alt="" referrerpolicy="no-referrer" @error="failed = true" />
    <span v-else>{{ Array.from(name.trim())[0] ?? '·' }}</span>
  </span>
</template>
