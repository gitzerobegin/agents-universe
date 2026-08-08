import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Project } from '@/types'

const STORAGE_KEY = 'agents-universe:currentProjectId'

export const useProjectStore = defineStore('project', () => {
  const currentProject = ref<Project | null>(null)
  const projects = ref<Project[]>([])

  function setCurrentProject(project: Project | null) {
    const changed = project?.project_id !== currentProject.value?.project_id
    currentProject.value = project

    if (project) {
      localStorage.setItem(STORAGE_KEY, project.project_id)
    } else {
      localStorage.removeItem(STORAGE_KEY)
    }

    if (changed && project !== null) {
      import('./conversation').then(({ useConversationStore }) => useConversationStore().reset())
      import('./knowledge').then(({ useKnowledgeStore }) => useKnowledgeStore().reset())
      import('./memory').then(({ useMemoryStore }) => useMemoryStore().reset())
      import('./projectSecrets').then(({ useProjectSecretsStore }) => useProjectSecretsStore().reset())
    }
  }

  function setProjects(list: Project[]) {
    projects.value = list
  }

  function addProject(project: Project) {
    projects.value.push(project)
  }

  function removeProject(projectId: string): boolean {
    const existed = projects.value.some(project => project.project_id === projectId)
    projects.value = projects.value.filter(project => project.project_id !== projectId)
    return existed
  }

  async function clearProject(projectId: string): Promise<boolean> {
    const wasCurrent = currentProject.value?.project_id === projectId
    removeProject(projectId)
    if (!wasCurrent) return false

    try {
      localStorage.removeItem(STORAGE_KEY)
    } catch { /* ignore storage failures */ }
    const [{ useConversationStore }, { useKnowledgeStore }, { useMemoryStore }, { useProjectSecretsStore }] = await Promise.all([
      import('./conversation'),
      import('./knowledge'),
      import('./memory'),
      import('./projectSecrets'),
    ])
    const conversationStore = useConversationStore()
    conversationStore.clearProjectStorage(projectId)
    conversationStore.reset()
    useKnowledgeStore().reset()
    useMemoryStore().reset()
    useProjectSecretsStore().reset()
    currentProject.value = null
    return true
  }

  // Backwards-compatible name for callers handling a completed deletion.
  const clearDeletedProject = clearProject

  function getSavedProjectId(): string | null {
    try {
      return localStorage.getItem(STORAGE_KEY)
    } catch { return null }
  }

  return {
    currentProject,
    projects,
    setCurrentProject,
    setProjects,
    addProject,
    removeProject,
    clearProject,
    clearDeletedProject,
    getSavedProjectId,
  }
})
