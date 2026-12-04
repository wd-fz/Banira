<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import type { EditorView } from '@codemirror/view'

const props = defineProps<{ label: string; readonly?: boolean; disabled?: boolean; maxlength?: number }>()
const value = defineModel<string>({ required: true })
const editor = ref<HTMLDivElement>()
const loaded = ref(false)
let view: EditorView | undefined
let dispose = false

onMounted(async () => {
  try {
    const [{ basicSetup }, { python }, { Compartment, EditorState, Transaction }, { EditorView }] = await Promise.all([
      import('codemirror'), import('@codemirror/lang-python'), import('@codemirror/state'), import('@codemirror/view'),
    ])
    if (!editor.value || dispose) return
    const mode = new Compartment()
    const readOnly = () => props.readonly || props.disabled || false
    const inputMode = () => [
      EditorState.readOnly.of(readOnly()), EditorView.editable.of(!readOnly()),
      EditorView.contentAttributes.of({ 'aria-label': props.label, 'aria-readonly': String(readOnly()), spellcheck: 'false' }),
    ]
    view = new EditorView({
      parent: editor.value,
      state: EditorState.create({
        doc: value.value,
        extensions: [
          basicSetup, python(), EditorView.lineWrapping, mode.of(inputMode()),
          EditorState.changeFilter.of(edit => !edit.docChanged || edit.newDoc.length <= (props.maxlength ?? 20_000)),
          EditorView.theme({
            '&': { backgroundColor: 'var(--app-surface-low)', color: 'var(--app-on-surface)', border: '1px solid var(--app-border)' },
            '.cm-content': { minHeight: '10rem', paddingBlock: '.5rem' },
            '.cm-scroller': { maxHeight: '45vh', fontFamily: 'ui-monospace, monospace' },
            '.cm-gutters': { backgroundColor: 'var(--app-surface)', color: 'var(--app-muted)', borderColor: 'var(--app-border)' },
            '.cm-cursor': { borderLeftColor: 'var(--app-on-surface)' },
            '.cm-activeLine, .cm-activeLineGutter': { backgroundColor: 'var(--app-surface-high)' },
            '&.cm-focused': { outline: '2px solid var(--app-focus-ring)' },
          }),
          EditorView.updateListener.of(update => {
            if (update.docChanged && value.value !== update.state.doc.toString()) value.value = update.state.doc.toString()
          }),
        ],
      }),
    })
    loaded.value = true
    stopWatching = watch([() => props.readonly, () => props.disabled, () => props.label], () => {
      view?.dispatch({ effects: mode.reconfigure(inputMode()) })
    })
    stopValueWatch = watch(value, next => {
      if (!view || view.state.doc.toString() === next) return
      const cursor = Math.min(next.length, view.state.selection.main.head)
      view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: next }, selection: { anchor: cursor },
        annotations: Transaction.addToHistory.of(false) })
    })
  } catch {
    // The original textarea stays usable if the editor chunk fails to load.
  }
})
let stopWatching: (() => void) | undefined
let stopValueWatch: (() => void) | undefined
onUnmounted(() => {
  dispose = true
  stopWatching?.()
  stopValueWatch?.()
  view?.destroy()
})
</script>

<template>
  <div class="code-editor">
    <div ref="editor" v-show="loaded" />
    <textarea v-if="!loaded" v-model="value" :aria-label="label" :readonly="readonly" :disabled="disabled"
      :maxlength="maxlength ?? 20000" rows="9" spellcheck="false" autocapitalize="off" />
  </div>
</template>

<style scoped>
.code-editor { min-width: 0; }
.code-editor textarea { width: 100%; font-family: ui-monospace, monospace; }
</style>
