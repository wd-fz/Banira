<script setup lang="ts">
import { MButton, MIcon } from '@m3ui-vue/m3ui-vue'
import { LoaderCircle } from '@lucide/vue'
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
      <component :is="engine.miuix.IconCheck" v-else class="option-mark" aria-hidden="true" />
    </template>
  </component>
  <MButton v-else class="md3-option" type="button" shape="squared" :variant="selected ? 'tonal' : 'outlined'"
    :disabled="disabled" :aria-pressed="selected" :aria-busy="busy || undefined" @click="emit('click', $event)">
    <slot name="icon" />
    <span class="option-copy">
      <strong><slot name="label">{{ label }}</slot></strong>
      <small v-if="description">{{ description }}</small>
    </span>
    <LoaderCircle v-if="busy" class="option-mark spin" :size="18" aria-hidden="true" />
    <MIcon v-else-if="selected" name="check" class="option-mark" :size="18" aria-hidden="true" />
  </MButton>
</template>

<style scoped>
.md3-option { height: auto; white-space: normal; }
.option-copy { display: grid; min-width: 0; flex: 1; white-space: normal; overflow-wrap: anywhere; }
.option-copy strong { font-size: .95rem; }
.option-copy small { font-size: .8rem; font-weight: 400; }
.option-mark { flex: none; color: var(--app-primary); }
.md3-option[aria-pressed="true"] .option-mark { color: inherit; }
.spin { animation: banira-spin .8s linear infinite; }
</style>
