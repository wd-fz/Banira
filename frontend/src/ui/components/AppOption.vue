<script setup lang="ts">
import { MButton } from '@m3ui-vue/m3ui-vue'
import { Check, LoaderCircle } from '@lucide/vue'
import { useUiEngine } from '../engines'

defineProps<{ label: string; description?: string; selected: boolean; busy?: boolean; disabled?: boolean }>()
const emit = defineEmits<{ click: [event: MouseEvent] }>()
const engine = useUiEngine()
</script>

<template>
  <component :is="engine.miuix.MiuixBasicComponent" v-if="engine.applied === 'miuix' && engine.miuix"
    :title="label" :summary="description" clickable :disabled="disabled" role="button" :aria-disabled="disabled || undefined"
    :aria-pressed="selected" :aria-busy="busy || undefined" @click="emit('click', $event)">
    <template v-if="$slots.icon" #start><slot name="icon" /></template>
    <template v-if="$slots.label" #default>
      <span class="option-copy">
        <strong><slot name="label" /></strong>
        <small v-if="description">{{ description }}</small>
      </span>
    </template>
    <template v-if="busy || selected" #end>
      <LoaderCircle v-if="busy" class="option-mark spin" :size="18" aria-hidden="true" />
      <Check v-else class="option-mark" :size="18" aria-hidden="true" />
    </template>
  </component>
  <component :is="engine.konsta.KonstaListItem" v-else-if="engine.applied === 'konsta' && engine.konsta"
    component="div" class="konsta-option" link link-component="button" :chevron="false" dividers
    :title="$slots.label ? '' : label" :subtitle="description"
    :link-props="{ type: 'button', disabled, 'aria-pressed': selected, 'aria-busy': busy || undefined, onClick: (event: MouseEvent) => emit('click', event) }">
    <template v-if="$slots.icon" #media><slot name="icon" /></template>
    <template v-if="$slots.label" #title><slot name="label" /></template>
    <template v-if="busy || selected" #after>
      <LoaderCircle v-if="busy" class="option-mark spin" :size="18" aria-hidden="true" />
      <Check v-else class="option-mark" :size="18" aria-hidden="true" />
    </template>
  </component>
  <MButton v-else type="button" shape="squared" :variant="selected ? 'tonal' : 'outlined'"
    :disabled="disabled" :aria-pressed="selected" :aria-busy="busy || undefined" @click="emit('click', $event)">
    <slot name="icon" />
    <span class="option-copy">
      <strong><slot name="label">{{ label }}</slot></strong>
      <small v-if="description">{{ description }}</small>
    </span>
    <LoaderCircle v-if="busy" class="option-mark spin" :size="18" aria-hidden="true" />
    <Check v-else-if="selected" class="option-mark" :size="18" aria-hidden="true" />
  </MButton>
</template>

<style scoped>
.option-copy { display: grid; min-width: 0; flex: 1; white-space: normal; }
.option-copy strong { font-size: .95rem; }
.option-copy small { font-size: .8rem; opacity: .78; }
.option-mark { flex: none; color: var(--app-primary); }
.spin { animation: banira-spin .8s linear infinite; }
</style>
