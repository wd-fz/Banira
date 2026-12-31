<script setup lang="ts">
import { MCard } from '@m3ui-vue/m3ui-vue'
import { ref } from 'vue'
import { useUiEngine } from '../engines'
import AppButton from './AppButton.vue'
import AppDialog from './AppDialog.vue'
import AppOption from './AppOption.vue'
import AppSegmented from './AppSegmented.vue'

defineProps<{
  sizes: { value: string; label: string }[]
  topics: { title: string; summary: string }[]
  disabled: boolean
}>()
const size = defineModel<string>({ required: true })
const emit = defineEmits<{ start: [topic: string] }>()
const engine = useUiEngine()
const choosing = ref(false)
</script>

<template>
  <section class="section-stack" aria-label="专项练习">
    <template v-if="engine.applied === 'md3e'">
      <div class="section-heading">
        <h2>专项练习</h2>
        <AppSegmented v-model="size" label="每次练习的题量" :options="sizes" />
      </div>
      <ul v-if="topics.length" class="md-practice">
        <li v-for="item in topics" :key="item.title">
          <MCard variant="filled" shape="extra-large" container-color="secondary-container">
            <h3>{{ item.title }}</h3>
            <p>{{ item.summary }}</p>
            <AppButton :disabled="disabled" @click="emit('start', item.title)">开始专项练习</AppButton>
          </MCard>
        </li>
      </ul>
    </template>
    <template v-else-if="engine.miuix">
      <div class="section-heading"><h2>专项练习</h2></div>
      <component :is="engine.miuix.MiuixCard" class="mx-practice">
        <component :is="engine.miuix.MiuixArrowPreference" title="每次练习的题量" :hold-down="choosing"
          :disabled="disabled" aria-haspopup="dialog" @click="choosing = true">
          <template #end>{{ size }} 题</template>
        </component>
        <component :is="engine.miuix.MiuixArrowPreference" v-for="item in topics" :key="item.title" :title="item.title"
          :summary="item.summary" :disabled="disabled" @click="emit('start', item.title)">
          <template #end>
            <span class="sr-only">开始专项练习</span>
            <span class="start" aria-hidden="true"><span>开始专项</span>练习</span>
          </template>
        </component>
      </component>
      <AppDialog :open="choosing" title="每次练习的题量" presentation="sheet" @close="choosing = false">
        <div>
          <AppOption v-for="item in sizes" :key="item.value" :label="item.label" :selected="size === item.value"
            @click="size = item.value; choosing = false" />
        </div>
      </AppDialog>
    </template>
    <p v-if="!topics.length" class="muted">已公开的题目样本不足，可从下方错题开始复习。</p>
  </section>
</template>

<style scoped>
.md-practice { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 17rem), 1fr)); gap: .8rem; padding: 0; margin: 0; list-style: none; }
.md-practice li > div { display: grid; grid-template-rows: auto 1fr auto; gap: .6rem; height: 100%; padding: 1.2rem; color: var(--app-on-secondary-container); overflow-wrap: anywhere; }
.md-practice h3 { font-size: 1.22rem; }
.md-practice .app-button { justify-self: end; margin-top: .5rem; }
.mx-practice > * + * { border-top: 1px solid var(--app-border); }
.mx-practice .start { font-size: .9rem; color: var(--app-primary); white-space: nowrap; }
@media (max-width: 430px) {
  .mx-practice .start > span { display: none; }
}
</style>
