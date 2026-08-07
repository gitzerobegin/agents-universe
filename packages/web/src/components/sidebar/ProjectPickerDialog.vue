<template>
  <Teleport to="body">
    <div class="modal-overlay" @click.self="emit('close')" @keydown.esc="emit('close')">
      <div class="modal-dialog picker-dialog">
        <!-- Header -->
        <div class="modal-header">
          <div class="modal-header-left">
            <span class="modal-header-icon"><FolderHeart :size="18" /></span>
            <h3 class="modal-title">管理收藏项目</h3>
          </div>
          <button class="modal-close" @click="emit('close')" title="关闭">
            <X :size="16" />
          </button>
        </div>

        <p class="modal-hint">选择要在侧边栏显示的项目，或创建新项目</p>

        <!-- Search -->
        <div class="picker-search-wrapper">
          <Search :size="14" class="picker-search-icon" />
          <input
            v-model="search"
            class="picker-search"
            placeholder="搜索项目…"
            autofocus
            @keydown.esc="emit('close')"
          />
        </div>

        <!-- Project List -->
        <div class="picker-list">
          <div
            v-for="project in filteredProjects"
            :key="project.project_id"
            class="picker-item"
            @click="selectProject(project)"
          >
            <Folder :size="14" class="picker-item-icon" />
            <span class="picker-item-name">{{ project.display_name }}</span>
            <button
              class="picker-star"
              :class="{ favorited: favoritesStore.isProjectFavorited(project.project_id) }"
              title="切换收藏"
              @click.stop="favoritesStore.toggleProjectFavorite(project.project_id)"
            >
              <Star :size="14" />
            </button>
            <button
              v-if="project.can_delete"
              class="picker-delete-btn"
              title="永久删除项目"
              @click.stop="openDeleteDialog(project)"
            >
              <Trash2 :size="14" />
            </button>
          </div>
          <div v-if="filteredProjects.length === 0" class="picker-empty">
            没有匹配的项目
          </div>
        </div>

        <!-- Create project inline -->
        <div v-if="!showCreateForm" class="picker-footer">
          <button class="btn-ghost picker-create-btn" @click="showCreateForm = true">
            <Plus :size="14" /> 新建项目
          </button>
        </div>
        <div v-else class="picker-create-form">
          <div class="picker-create-row">
            <input
              v-model="newName"
              class="picker-search"
              placeholder="输入项目名称…"
              @keydown.enter="createProject"
              @keydown.esc="showCreateForm = false"
              ref="createInput"
            />
            <button
              class="btn-primary btn-sm"
              :disabled="!newName.trim() || creating"
              @click="createProject"
            >
              {{ creating ? '…' : '创建' }}
            </button>
          </div>
          <p v-if="createError" class="modal-error">{{ createError }}</p>
        </div>
      </div>
    </div>
  </Teleport>

  <DeleteProjectDialog
    v-if="deletingProject"
    :project="deletingProject"
    @close="deletingProject = null"
    @deleted="onProjectDeleted"
  />
</template>

<script setup lang="ts">
import { ref, computed, nextTick, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Folder, FolderHeart, Star, Search, Plus, X, Trash2 } from 'lucide-vue-next'
import { useProjectStore } from '@/stores/project'
import { useFavoritesStore } from '@/stores/favorites'
import { projectsApi } from '@/api/projects'
import type { Project } from '@/types'
import DeleteProjectDialog from './DeleteProjectDialog.vue'

const emit = defineEmits<{ close: [] }>()

const projectStore = useProjectStore()
const favoritesStore = useFavoritesStore()
const router = useRouter()

const search = ref('')
const showCreateForm = ref(false)
const newName = ref('')
const creating = ref(false)
const createError = ref('')
const createInput = ref<HTMLInputElement | null>(null)
const deletingProject = ref<Project | null>(null)

function openDeleteDialog(project: Project) {
  deletingProject.value = project
}

async function onProjectDeleted(projectId: string) {
  deletingProject.value = null
  const wasCurrent = await projectStore.clearProject(projectId)
  favoritesStore.removeProjectFavorite(projectId)

  if (wasCurrent) {
    // Pick fallback: remaining favorited → first in list → /app
    const remaining = projectStore.projects
    const favFirst = favoritesStore.resolvedFavoriteProjects[0]
    const next = favFirst ?? remaining[0] ?? null
    if (next) {
      projectStore.setCurrentProject(next)
      router.push(`/projects/${next.project_id}/chat`)
      emit('close')
    } else {
      router.push('/app')
      emit('close')
    }
  }
}

const filteredProjects = computed(() => {
  const q = search.value.trim().toLowerCase()
  if (!q) return projectStore.projects
  return projectStore.projects.filter(p =>
    p.display_name.toLowerCase().includes(q)
  )
})

function selectProject(project: Project) {
  projectStore.setCurrentProject(project)
  router.push(`/projects/${project.project_id}/chat`)
  emit('close')
}

watch(showCreateForm, (v) => {
  if (v) nextTick(() => createInput.value?.focus())
})

async function createProject() {
  if (!newName.value.trim() || creating.value) return
  creating.value = true
  createError.value = ''
  try {
    const project = await projectsApi.createProject(newName.value.trim())
    projectStore.addProject(project)
    favoritesStore.toggleProjectFavorite(project.project_id)
    projectStore.setCurrentProject(project)
    router.push(`/projects/${project.project_id}/chat`)
    emit('close')
  } catch (e) {
    createError.value = e instanceof Error ? e.message : '创建失败'
  } finally {
    creating.value = false
  }
}
</script>
