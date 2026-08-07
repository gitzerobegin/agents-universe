import { apiFetch } from './client'
import type { Project } from '@/types'

export const projectsApi = {
  getProjects: () =>
    apiFetch<Project[]>('/api/projects'),

  createProject: (displayName: string) =>
    apiFetch<Project>('/api/projects', {
      method: 'POST',
      body: JSON.stringify({ display_name: displayName }),
    }),

  deleteProject: (projectId: string, confirmation: string) =>
    apiFetch<void>(`/api/projects/${projectId}`, {
      method: 'DELETE',
      body: JSON.stringify({ confirmation }),
    }, 204),
}
