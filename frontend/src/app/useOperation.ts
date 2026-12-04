import { ref } from 'vue'
import { useUiController } from './controller'
import type { FieldIssue, UiAction } from './controller'
import type { TeacherDraft } from './homeworkEditor'

export function useOperation(controller = useUiController()) {
  const pending = ref(false)
  const error = ref('')
  const notice = ref('')
  const issues = ref<FieldIssue[]>([])
  const code = ref('')
  const currentDraft = ref<TeacherDraft>()

  function clear() {
    error.value = ''
    notice.value = ''
    issues.value = []
    code.value = ''
    currentDraft.value = undefined
  }

  async function run(action: UiAction) {
    if (pending.value) return
    clear()
    if (!controller.execute) {
      error.value = '服务尚未接入。'
      return
    }
    pending.value = true
    try {
      const result = await controller.execute(action)
      if (result.ok) {
        notice.value = result.message ?? ''
        return result
      }
      error.value = result.message
      issues.value = result.issues ?? []
      code.value = result.code ?? ''
      currentDraft.value = result.currentDraft
    } catch {
      error.value = '操作暂时无法完成，请重试。'
    } finally {
      pending.value = false
    }
  }

  return { pending, error, notice, issues, code, currentDraft, run, clear }
}
