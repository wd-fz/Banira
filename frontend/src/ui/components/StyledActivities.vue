<script setup lang="ts">
import { MCard } from '@m3ui-vue/m3ui-vue'
import { RouterLink } from 'vue-router'
import { useUiEngine } from '../engines'
import MiuixRecord from '../engines/miuix/RecordItem.vue'
import type { Activity } from './ActivityList.vue'
import AppButton from './AppButton.vue'
import AppChip from './AppChip.vue'

defineProps<{ entries: Activity[] }>()
const engine = useUiEngine()
</script>

<template>
  <ul v-if="engine.applied === 'md3e'" class="md-activities">
    <li v-for="(entry, index) in entries" :key="entry.id">
      <MCard variant="filled" shape="extra-large" container-color="surface-container-low">
        <div class="section-heading">
          <RouterLink :to="entry.to">{{ entry.title }}</RouterLink>
          <AppChip v-if="entry.status" :tone="entry.action ? 'primary' : 'neutral'">{{ entry.status }}</AppChip>
        </div>
        <p class="muted">{{ entry.detail }}</p>
        <div v-if="$slots.actions || entry.action" class="button-row">
          <AppButton v-if="entry.action" :to="entry.to">{{ entry.action }}</AppButton>
          <slot name="actions" :index="index" />
        </div>
      </MCard>
    </li>
  </ul>
  <component :is="engine.miuix.MiuixCard" v-else-if="engine.miuix">
    <ul class="mx-activities">
      <li v-for="(entry, index) in entries" :key="entry.id">
        <MiuixRecord :title="entry.title" :to="entry.to" :summary="[entry.detail, entry.status].filter(Boolean).join(' · ')">
          <template v-if="entry.action" #end><span class="mx-join">{{ entry.action }}</span></template>
          <template v-if="$slots.actions" #actions><slot name="actions" :index="index" /></template>
        </MiuixRecord>
      </li>
    </ul>
  </component>
</template>

<style scoped>
ul { margin: 0; list-style: none; padding: 0; }
li { min-width: 0; overflow-wrap: anywhere; }
.md-activities { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(18rem, 100%), 1fr)); gap: .8rem; }
.md-activities li > div { display: grid; align-content: start; height: 100%; gap: .7rem; padding: 1.2rem; }
.md-activities .section-heading a { font-size: 1.05rem; font-weight: 690; }
.md-activities .button-row { justify-content: end; }
.mx-activities li + li { border-top: 1px solid var(--app-border); }
.mx-join { font-size: .9rem; color: var(--app-primary); }
</style>
