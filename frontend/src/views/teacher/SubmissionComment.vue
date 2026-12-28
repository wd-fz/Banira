<script setup lang="ts">
import { ref, watch } from 'vue'
import { useUiController } from '../../app/controller'
import type { Grade } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import EditorButton from './editor/EditorButton.vue'
import EditorField from './editor/EditorField.vue'

const props = defineProps<{ model: Grade; lite?: boolean }>()
const emit = defineEmits<{ saved: [] }>()
const { demo } = useUiController()
const { pending, notice, error, run, clear } = useOperation()
const editing = ref(false)
const comment = ref('')
watch(() => props.model.id, () => { editing.value = false; clear() })

async function save() {
  if (await run({ type: 'grade:comment', submissionId: props.model.id, revision: props.model.revision, comment: comment.value })) {
    editing.value = false
    emit('saved')
  }
}
</script>

<template>
  <section v-if="!demo" class="surface-card stack" aria-label="答卷总评">
    <div class="section-heading">
      <h2>答卷总评</h2>
      <EditorButton v-if="!editing" :lite="lite" quiet @click="editing = true; comment = model.teacherComment ?? ''; clear()">
        {{ model.teacherComment ? '修改总评' : '添加总评' }}
      </EditorButton>
    </div>
    <p v-if="!editing && model.teacherComment">{{ model.teacherComment }}</p>
    <template v-if="editing">
      <EditorField v-model="comment" :lite="lite" label="教师总评" :maxlength="600" :rows="3" />
      <p>学生在成绩公开后可查看。留空保存可清除总评。</p>
      <div class="button-row">
        <EditorButton :lite="lite" primary :disabled="pending" @click="save">保存总评</EditorButton>
        <EditorButton :lite="lite" :disabled="pending" @click="editing = false; clear()">取消</EditorButton>
      </div>
    </template>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
  </section>
</template>
