<script setup lang="ts">
import { Check, Clock3, Contrast, Lock, Minus, X } from '@lucide/vue'
import type { Outcome } from '../../app/format'

/** How an answer did: an icon and a word, with colour only as support. */
defineProps<{ result: Pick<Outcome, 'state' | 'text'> }>()
const icons = { correct: Check, partial: Contrast, wrong: X, blank: Minus, pending: Clock3, submitted: Lock }
</script>

<template>
  <span class="verdict" :data-verdict="result.state"><component :is="icons[result.state]" :size="15" :stroke-width="2.6" aria-hidden="true" />{{ result.text }}</span>
</template>
