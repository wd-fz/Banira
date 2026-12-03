<script setup lang="ts">
import type { FieldIssue } from '../app/controller'

defineProps<{ error?: string; notice?: string; issues?: FieldIssue[] }>()
</script>

<template>
  <p v-if="error" role="alert">{{ error }}</p>
  <ul v-if="issues?.length">
    <li v-for="(item, index) in issues" :key="index">{{ item.path }} — {{ item.message }}</li>
  </ul>
  <p v-if="notice" role="status">{{ notice }}</p>
</template>
