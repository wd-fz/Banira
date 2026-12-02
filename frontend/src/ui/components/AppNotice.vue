<script setup lang="ts">
import { CircleAlert, CircleCheck, Info } from '@lucide/vue'
import type { FieldIssue } from '../../app/controller'

defineProps<{ error?: string; notice?: string; issues?: FieldIssue[] }>()
</script>

<template>
  <div v-if="error || notice" class="app-notice" :data-tone="error ? 'error' : 'success'" :role="error ? 'alert' : 'status'">
    <CircleAlert v-if="error" :size="20" aria-hidden="true" />
    <CircleCheck v-else :size="20" aria-hidden="true" />
    <div>
      {{ error || notice }}
      <ul v-if="issues?.length" class="notice-issues">
        <li v-for="(issue, index) in issues" :key="index"><code>{{ issue.path }}</code> {{ issue.message }}</li>
      </ul>
    </div>
  </div>
  <div v-else-if="$slots.default" class="app-notice" role="status">
    <Info :size="20" aria-hidden="true" />
    <div><slot /></div>
  </div>
</template>
