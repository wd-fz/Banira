<script setup lang="ts">
import { useId } from 'vue'
import { RouterLink, type RouteLocationRaw } from 'vue-router'
import { useMiuix } from '..'

defineProps<{ title: string; summary?: string; to?: RouteLocationRaw; linkLabel?: string }>()
const description = useId()
const { IconArrowRight, MiuixBasicComponent } = useMiuix()
</script>

<template>
  <div class="mx-record">
    <!-- Keep a real link. The library's clickable row emulates a button and consumes key events,
         so checkboxes, menu buttons and other secondary actions are siblings of the link. -->
    <slot name="before" />
    <component :is="to ? RouterLink : 'div'" v-bind="to ? { to, 'aria-label': linkLabel ?? title, 'aria-describedby': description } : {}"
      :class="to ? 'mx-record-link' : 'mx-record-body'">
      <MiuixBasicComponent>
        <template v-if="$slots.icon" #start><slot name="icon" /></template>
        <h3>{{ title }}</h3>
        <div :id="description">
          <p v-if="summary">{{ summary }}</p>
          <slot />
        </div>
        <template v-if="to || $slots.end" #end>
          <slot name="end" />
          <IconArrowRight v-if="to" aria-hidden="true" />
        </template>
      </MiuixBasicComponent>
    </component>
    <div v-if="$slots.actions" class="mx-record-actions"><slot name="actions" /></div>
  </div>
</template>

<style scoped>
.mx-record { display: flex; align-items: center; flex-wrap: wrap; }
.mx-record :is(.mx-record-link, .mx-record-body) { min-width: 0; flex: 1 1 min(11rem, 55%); }
.mx-record .mx-record-link { display: block; text-decoration: none; color: var(--app-on-surface); }
.mx-record .mx-record-link:hover { background: var(--app-surface-low); }
.mx-record .mx-record-link:active { background: var(--app-surface-high); }
.mx-record .mx-record-link:focus-visible { outline-offset: -3px; }
.mx-record :deep(.m-basic-component) { padding: 16px 20px; }
.mx-record h3 { font-size: 1.03rem; font-weight: 590; line-height: 1.45; }
.mx-record p { color: var(--app-muted); margin-top: .2rem; font-size: .86rem; line-height: 1.55; }
.mx-record :deep(.m-basic-component__end) { margin-left: .45rem; gap: .4rem; color: var(--app-muted); }
.mx-record-actions { display: flex; align-items: center; justify-content: end; padding-inline-end: .65rem; margin-inline-start: auto; }
.mx-record-actions :deep(.app-button) { min-width: 0; padding-inline: .6rem; }
@media (max-width: 460px) {
  .mx-record-actions { font-size: .92rem; }
  .mx-record-actions :deep(.app-button) { font-size: inherit; padding-inline: .48rem; }
}
</style>
