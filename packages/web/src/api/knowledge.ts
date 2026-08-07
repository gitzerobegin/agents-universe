import { apiFetch } from './client'
import type { KnowledgeItem, KnowledgeChildItem, KnowledgeAncestor, CategoryCompleteness } from '@/types'

export interface KnowledgeFileDetail {
  slug: string
  title: string
  content: string
  tags: string[]
  cross_references: string[]
  parent_slug: string | null
  children_slugs: string[]
  depth: number
}

export const knowledgeApi = {
  getItems: (projectId: string, rootOnly = false) =>
    apiFetch<KnowledgeItem[]>(`/api/projects/${projectId}/knowledge${rootOnly ? '?root_only=true' : ''}`),

  getCompleteness: (projectId: string) =>
    apiFetch<CategoryCompleteness>(`/api/projects/${projectId}/knowledge/completeness`),

  getFile: (projectId: string, slug: string) =>
    apiFetch<KnowledgeFileDetail>(`/api/projects/${projectId}/knowledge/${slug}`),

  getChildren: (projectId: string, slug: string) =>
    apiFetch<KnowledgeChildItem[]>(`/api/projects/${projectId}/knowledge/${slug}/children`),

  getAncestors: (projectId: string, slug: string) =>
    apiFetch<KnowledgeAncestor[]>(`/api/projects/${projectId}/knowledge/${slug}/ancestors`),

  saveFile: (projectId: string, slug: string, content: string) =>
    apiFetch<void>(`/api/projects/${projectId}/knowledge/${slug}`, {
      method: 'PUT',
      body: JSON.stringify({ content }),
    }),
}
