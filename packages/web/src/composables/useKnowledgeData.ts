import { watch, onUnmounted } from 'vue'
import type { Ref } from 'vue'
import { useKnowledgeStore } from '@/stores/knowledge'
import { knowledgeApi } from '@/api/knowledge'

export function useKnowledgeData(projectId: Ref<string | undefined>) {
  const store = useKnowledgeStore()
  let controller: AbortController | null = null

  async function load(id: string) {
    controller?.abort()
    controller = new AbortController()
    try {
      const [items, completeness] = await Promise.all([
        knowledgeApi.getItems(id),
        knowledgeApi.getCompleteness(id),
      ])
      store.setItems(items)
      store.setCompleteness(completeness)
    } catch (e) {
      if (!(e instanceof DOMException && e.name === 'AbortError')) {
        console.error('Failed to load knowledge data', e)
      }
    }
  }

  const stop = watch(
    [projectId, () => store.refreshToken],
    ([id]) => { if (id) load(id) },
    { immediate: true },
  )

  onUnmounted(() => {
    stop()
    controller?.abort()
  })
}
