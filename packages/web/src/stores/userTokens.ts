import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { UserTokenEntry } from '@/types'
import { userTokensApi } from '@/api/userTokens'

export const useUserTokensStore = defineStore('userTokens', () => {
  const tokens = ref<UserTokenEntry[]>([])
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function load() {
    loading.value = true
    error.value = null
    try {
      tokens.value = await userTokensApi.list()
    } catch (e: unknown) {
      error.value = e instanceof Error ? e.message : 'Failed to load user tokens'
    } finally {
      loading.value = false
    }
  }

  async function upsert(
    serviceKey: string,
    data: { value?: string; display_name?: string; base_url?: string | null },
  ) {
    await userTokensApi.upsert(serviceKey, data)
    await load()
  }

  async function remove(serviceKey: string) {
    await userTokensApi.remove(serviceKey)
    tokens.value = tokens.value.filter((t) => t.service_key !== serviceKey)
  }

  function reset() {
    tokens.value = []
    loading.value = false
    error.value = null
  }

  return { tokens, loading, error, load, upsert, remove, reset }
})
