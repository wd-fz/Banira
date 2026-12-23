<script setup lang="ts">
// What the server refused, one line each. No styles of its own, so the HTML-only entry can use it too.
import type { FieldIssue } from '../../app/controller'
import { issueText } from '../../app/format'

defineProps<{ issues: FieldIssue[] }>()
</script>

<template>
  <ul v-if="issues.length"><li v-for="(issue, index) in issues" :key="index">{{ issueText(issue) }}</li></ul>
</template>
