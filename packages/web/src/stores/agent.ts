import { defineStore } from 'pinia'
import { ref } from 'vue'
import { agentsApi } from '@/api/agents'
import { modelConfigsApi } from '@/api/modelConfigs'
import type { AgentInfo, ModelConfig } from '@/types'

const STORAGE_KEY = 'agents-universe:currentAgentSlug'
const STORAGE_KEY_CONFIG_ID = 'agents-universe:selectedConfigId'

export const useAgentStore = defineStore('agent', () => {
  const agents = ref<AgentInfo[]>([])
  const currentAgent = ref<AgentInfo | null>(null)
  const selectedConfigId = ref<string | null>(null)
  const modelConfigs = ref<ModelConfig[]>([])
  const modelConfigsLoading = ref(false)
  const modelConfigsError = ref<string | null>(null)
  const loaded = ref(false)
  // Agents list is cached per project scope (null = global only); project
  // agents must be re-fetched when the current project changes.
  const loadedForProject = ref<string | null | undefined>(undefined)

  function setCurrentAgent(agent: AgentInfo) {
    currentAgent.value = agent
    localStorage.setItem(STORAGE_KEY, agent.slug)
  }

  function setAgents(list: AgentInfo[]) {
    agents.value = list
  }

  function setSelectedConfigId(configId: string | null) {
    selectedConfigId.value = configId
    if (configId) {
      localStorage.setItem(STORAGE_KEY_CONFIG_ID, configId)
    } else {
      localStorage.removeItem(STORAGE_KEY_CONFIG_ID)
    }
  }

  async function fetchAgents(projectId?: string | null) {
    const scope: string | null = projectId ?? null
    if (loadedForProject.value === scope) return
    try {
      const data = await agentsApi.getAgents(scope ?? undefined)
      agents.value = data
      // A project agent from another project must never leak into this scope:
      // reset the current agent if it is scoped elsewhere.
      if (currentAgent.value?.project_id && currentAgent.value.project_id !== scope) {
        currentAgent.value = null
      }
      if (data.length > 0 && !currentAgent.value) {
        const savedSlug = localStorage.getItem(STORAGE_KEY)
        const saved = savedSlug
          ? data.find(a => a.slug === savedSlug && !a.project_id) ?? data.find(a => a.slug === savedSlug)
          : null
        currentAgent.value = saved ?? data[0]
      }
      loadedForProject.value = scope
      loaded.value = true
    } catch (e) {
      console.error('Failed to fetch agents', e)
    }
  }

  async function reloadAgents(projectId?: string | null) {
    loadedForProject.value = undefined
    await fetchAgents(projectId)
  }

  async function syncAgents(projectId: string) {
    await agentsApi.syncAgents(projectId)
    await reloadAgents(projectId)
  }

  async function fetchModelConfigs() {
    modelConfigsLoading.value = true
    modelConfigsError.value = null
    try {
      modelConfigs.value = await agentsApi.getModelConfigs()
      const savedConfigId = localStorage.getItem(STORAGE_KEY_CONFIG_ID)
      if (savedConfigId && modelConfigs.value.some(c => c.config_id === savedConfigId)) {
        selectedConfigId.value = savedConfigId
      } else if (savedConfigId) {
        // The saved model config no longer exists; clear the stale cache entry.
        localStorage.removeItem(STORAGE_KEY_CONFIG_ID)
      }
    } catch (e) {
      modelConfigsError.value = e instanceof Error ? e.message : String(e)
    } finally {
      modelConfigsLoading.value = false
    }
  }

  async function reloadModelConfigs() {
    await fetchModelConfigs()
  }

  async function addModelConfig(body: { provider: string; model_id: string; api_key?: string; base_url?: string; url_mode?: string }) {
    const created = await modelConfigsApi.create(body)
    modelConfigs.value = [...modelConfigs.value.filter(c => !c.is_system), created, ...modelConfigs.value.filter(c => c.is_system)]
    return created
  }

  async function updateModelConfig(configId: string, body: { model_id?: string; api_key?: string; base_url?: string; url_mode?: string }) {
    const updated = await modelConfigsApi.update(configId, body)
    modelConfigs.value = modelConfigs.value.map(c => c.config_id === configId ? updated : c)
    return updated
  }

  async function removeModelConfig(configId: string) {
    await modelConfigsApi.remove(configId)
    modelConfigs.value = modelConfigs.value.filter(c => c.config_id !== configId)
    if (selectedConfigId.value === configId) {
      setSelectedConfigId(modelConfigs.value[0]?.config_id ?? null)
    }
  }

  return {
    agents,
    currentAgent,
    selectedConfigId,
    modelConfigs,
    modelConfigsLoading,
    modelConfigsError,
    loaded,
    setCurrentAgent,
    setAgents,
    setSelectedConfigId,
    fetchAgents,
    reloadAgents,
    syncAgents,
    fetchModelConfigs,
    reloadModelConfigs,
    addModelConfig,
    updateModelConfig,
    removeModelConfig,
  }
})
