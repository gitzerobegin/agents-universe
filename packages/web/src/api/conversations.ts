import { apiFetch } from './client'
import type { CompressResult, ConversationItem, DbMessage, DbTask } from '@/types'

export const conversationsApi = {
  list: (projectId: string, agentSlug: string) =>
    apiFetch<ConversationItem[]>(`/api/projects/${projectId}/conversations?agent_slug=${agentSlug}`),

  getMessages: (conversationId: string) =>
    apiFetch<DbMessage[]>(`/api/conversations/${conversationId}/messages`),

  getTasks: (conversationId: string) =>
    apiFetch<DbTask[]>(`/api/conversations/${conversationId}/tasks`),

  delete: (conversationId: string) =>
    apiFetch<void>(`/api/conversations/${conversationId}`, { method: 'DELETE' }),

  compress: (conversationId: string) =>
    apiFetch<CompressResult>(`/api/conversations/${conversationId}/compress`, { method: 'POST' }),

  getLatest: (projectId: string, agentSlug: string) =>
    apiFetch<{ conversation_id: string } | null>(
      `/api/projects/${projectId}/conversations/latest?agent_slug=${agentSlug}`,
    ),

  create: (projectId: string, agentSlug: string | null) =>
    apiFetch<{ conversation_id: string; project_id: string; token_budget: number }>(
      `/api/projects/${projectId}/conversations`,
      { method: 'POST', body: JSON.stringify({ agent_id: agentSlug }) },
    ),
}
