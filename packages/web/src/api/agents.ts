import { apiFetch } from './client'
import type { AgentInfo, ModelConfig } from '@/types'

interface AgentApiResponse {
  agent_id: string
  slug: string
  display_name: string
  description?: string | null
  category?: string | null
  skills: Array<{ slug: string; description: string }>
  workflows: Array<{ slug: string; description: string }>
}

export const agentsApi = {
  getAgents: async (): Promise<AgentInfo[]> => {
    const data = await apiFetch<AgentApiResponse[]>('/api/agents')
    return data.map((a) => ({
      agent_id: a.agent_id,
      slug: a.slug,
      label: a.display_name,
      description: a.description ?? '',
      category: a.category ?? 'agile-development',
      skills: a.skills ?? [],
      workflows: a.workflows ?? [],
    }))
  },

  getModelConfigs: async (): Promise<ModelConfig[]> => {
    return await apiFetch<ModelConfig[]>('/api/model-configs')
  },
}
