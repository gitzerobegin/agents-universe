import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { ProjectSecret } from '@/types'
import { listProjectSecrets, createProjectSecret, updateProjectSecret, deleteProjectSecret } from '@/api/projectSecrets'

export const useProjectSecretsStore = defineStore('projectSecrets', () => {
  const secrets = ref<ProjectSecret[]>([])
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function load(projectId: string) {
    loading.value = true
    error.value = null
    try {
      secrets.value = await listProjectSecrets(projectId)
    } catch (e: unknown) {
      error.value = e instanceof Error ? e.message : 'Failed to load secrets'
    } finally {
      loading.value = false
    }
  }

  async function create(
    projectId: string,
    data: { service_key: string; environment?: string | null; display_name?: string; value: string },
  ) {
    await createProjectSecret(projectId, data)
    await load(projectId)
  }

  async function update(projectId: string, secretId: string, data: { display_name?: string; value?: string }) {
    await updateProjectSecret(projectId, secretId, data)
    await load(projectId)
  }

  async function remove(projectId: string, secretId: string) {
    await deleteProjectSecret(projectId, secretId)
    secrets.value = secrets.value.filter((s) => s.secret_id !== secretId)
  }

  function reset() {
    secrets.value = []
    loading.value = false
    error.value = null
  }

  return { secrets, loading, error, load, create, update, remove, reset }
})
