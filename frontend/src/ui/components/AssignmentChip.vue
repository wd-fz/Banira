<script setup lang="ts">
import { assignmentStates } from '../../app/format'
import type { AssignmentStatus } from '../../app/models'
import AppChip from './AppChip.vue'

defineProps<{ status: AssignmentStatus }>()
</script>

<template>
  <AppChip :tone="assignmentStates[status].tone">{{ assignmentStates[status].label }}</AppChip>
</template>
