<script setup lang="ts">
import { MAlert } from '@m3ui-vue/m3ui-vue'
import { CircleAlert, CircleCheck, Info } from '@lucide/vue'
import { useUiEngine } from '../engines'
import type { FieldIssue } from '../../app/controller'
import { issueText } from '../../app/format'

defineProps<{
  error?: string
  notice?: string
  issues?: FieldIssue[]
  /** The problems are in a file the reader edits, so show each position in it as the file has it. */
  inFile?: boolean
}>()
const engine = useUiEngine()
</script>

<template>
  <component
    :is="engine.applied === 'md3e' ? MAlert : 'div'"
    v-if="error || notice || $slots.default"
    :class="engine.applied === 'md3e' ? 'md3-notice' : 'app-notice'"
    v-bind="engine.applied === 'md3e' ? { type: error ? 'error' : notice ? 'success' : 'info' }
      : { 'data-tone': error ? 'error' : notice ? 'success' : undefined }"
    :role="error ? 'alert' : 'status'"
  >
    <component v-if="engine.applied !== 'md3e'" :is="error ? CircleAlert : notice ? CircleCheck : Info" :size="20" aria-hidden="true" />
    <div>
      <template v-if="error || notice">{{ error || notice }}</template>
      <slot v-else />
      <ul v-if="(error || notice) && issues?.length" class="notice-issues">
        <li v-for="(issue, index) in issues" :key="index">
          <template v-if="inFile"><code>{{ issue.path }}</code> {{ issue.message }}</template>
          <template v-else>{{ issueText(issue) }}</template>
        </li>
      </ul>
    </div>
  </component>
</template>

<style scoped>
.md3-notice { overflow-wrap: anywhere; }
</style>
