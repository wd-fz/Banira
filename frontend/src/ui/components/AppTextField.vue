<script setup lang="ts">
import { MTextField } from '@m3ui-vue/m3ui-vue'
import { Eye, EyeOff } from '@lucide/vue'
import { computed, ref, useAttrs, useId } from 'vue'
import { useUiEngine } from '../engines'

defineOptions({ inheritAttrs: false })

const props = withDefaults(defineProps<{
  label: string
  type?: 'text' | 'password' | 'number' | 'datetime-local' | 'date'
  hint?: string
  error?: string
  multiline?: boolean
  rows?: number
  name?: string
  required?: boolean
  disabled?: boolean
  readonly?: boolean
  autocomplete?: string
  placeholder?: string
}>(), { type: 'text', rows: 4 })
const model = defineModel<string>({ required: true })
const emit = defineEmits<{ input: [event: Event]; change: [event: Event] }>()
const attrs = useAttrs()
const engine = useUiEngine()
const id = useId()
const reveal = ref(false)
const description = computed(() => props.error || props.hint ? `${id}-description` : undefined)
const password = computed(() => !props.multiline && props.type === 'password')
const inputType = computed(() => password.value && reveal.value ? 'text' : props.type)
// The library can copy overflowing values to a tooltip. Password fields need a masked native input.
const md3 = computed(() => engine.applied === 'md3e' && !password.value)
const miuix = computed(() => engine.applied === 'miuix' && (props.multiline || props.type === 'text') ? engine.miuix?.MiuixInput : undefined)
const konsta = computed(() => engine.applied === 'konsta' ? engine.konsta?.KonstaListInput : undefined)
const nativeProps = computed(() => ({
  name: props.name,
  required: props.required,
  readonly: props.readonly,
  disabled: props.disabled,
  autocomplete: props.autocomplete,
  placeholder: props.placeholder,
}))

// Forward the constraints and accessibility attributes that the library leaves off its inner field.
function applyInputAttributes(root: HTMLElement) {
  if (!md3.value && !miuix.value && !konsta.value) return
  const input = root.querySelector('input, textarea')
  if (!input) return
  const extra = md3.value ? {
    min: attrs.min, max: attrs.max, step: attrs.step,
    maxlength: attrs.maxlength, minlength: attrs.minlength, pattern: attrs.pattern, inputmode: attrs.inputmode,
    readonly: props.readonly, placeholder: props.placeholder ?? ' ', 'aria-label': props.label,
  } : {
    ...(miuix.value ? {
      id, name: props.name, autocomplete: props.autocomplete, required: props.required,
      maxlength: attrs.maxlength, minlength: attrs.minlength, pattern: attrs.pattern, inputmode: attrs.inputmode,
    } : {}),
    rows: props.multiline ? props.rows : undefined,
    'aria-invalid': props.error ? 'true' : undefined,
    'aria-describedby': description.value,
  }
  for (const [attribute, value] of Object.entries(extra)) {
    if (value == null || value === false) input.removeAttribute(attribute)
    else input.setAttribute(attribute, value === true ? '' : String(value))
  }
}
const vFieldInput = { mounted: applyInputAttributes, updated: applyInputAttributes }

function update(event: Event) {
  model.value = (event.target as HTMLInputElement | HTMLTextAreaElement).value
}
</script>

<template>
  <div v-field-input class="app-field" :class="{ 'library-field': md3 || miuix || konsta }"
    :data-invalid="Boolean(error)" @input="emit('input', $event)" @change="emit('change', $event)">
    <MTextField v-if="md3" v-model="model" class="md3-text-field"
      :label="label" :type="type" :name="name" :autocomplete="autocomplete" :required="required" :disabled="disabled"
      :hint="hint" :error="error" :multiline="multiline" :rows="rows" variant="outlined" />
    <template v-else>
      <label :for="id" class="app-field-label">{{ label }}</label>
      <div class="app-input-wrap" :class="{ 'with-password-button': password }">
        <component :is="miuix" v-if="miuix" v-model="model" :single-line="!multiline"
          :placeholder="placeholder" :disabled="disabled" :readonly="readonly" />
        <component :is="konsta" v-else-if="konsta" class="konsta-text-field" component="div" :input-id="id"
          v-bind="{ ...$attrs, ...nativeProps }" :type="multiline ? 'textarea' : inputType"
          :value="model" @input="update" />
        <component :is="multiline ? 'textarea' : 'input'" v-else :id="id" v-bind="{ ...$attrs, ...nativeProps }"
          :type="multiline ? undefined : inputType" :rows="multiline ? rows : undefined" :value="model"
          :aria-describedby="description" :aria-invalid="Boolean(error) || undefined" @input="update" />
        <button v-if="password" type="button" class="app-icon-button field-trailing"
          :aria-label="reveal ? '隐藏密码' : '显示密码'" :aria-pressed="reveal" @click="reveal = !reveal">
          <component :is="reveal ? EyeOff : Eye" :size="19" aria-hidden="true" />
        </button>
      </div>
      <p v-if="description" :id="description" class="app-field-hint">{{ error || hint }}</p>
    </template>
  </div>
</template>

<style scoped>
.md3-text-field :deep(:is(input, textarea):focus::placeholder) { color: var(--app-muted); }
.konsta-text-field :deep(textarea) { height: auto; resize: vertical; }
.with-password-button :deep(input) { padding-inline-end: 3.35rem; }
</style>
