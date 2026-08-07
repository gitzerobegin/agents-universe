<template>
  <Teleport to="body">
    <div class="modal-overlay" @click.self="emit('close')">
      <div class="modal-dialog create-project-dialog">
        <div class="modal-header">
          <div class="modal-header-left">
            <span class="modal-header-icon">
              <FolderPlus :size="18" />
            </span>
            <h3 class="modal-title">新建项目</h3>
          </div>
          <button class="modal-close" @click="emit('close')" title="关闭">
            <X :size="16" />
          </button>
        </div>

        <p class="modal-hint">创建一个新的工作项目以组织对话与知识库</p>

        <div class="modal-body">
          <label class="input-label" for="project-name">项目名称</label>
          <input
            id="project-name"
            v-model="name"
            class="input"
            placeholder="例如：季度报告分析"
            autofocus
            @keydown.enter="create"
            @keydown.esc="emit('close')"
          />
          <p v-if="error" class="modal-error">{{ error }}</p>
        </div>

        <div class="modal-actions">
          <button class="btn-ghost" @click="emit('close')">取消</button>
          <button
            class="btn-primary"
            :disabled="!name.trim() || loading"
            @click="create"
          >
            {{ loading ? '创建中…' : '创建项目' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { FolderPlus, X } from 'lucide-vue-next'
import { useProjectStore } from '@/stores/project'
import { projectsApi } from '@/api/projects'

const emit = defineEmits<{ close: [] }>()

const projectStore = useProjectStore()
const router = useRouter()
const name = ref('')
const loading = ref(false)
const error = ref('')

async function create() {
  if (!name.value.trim() || loading.value) return

  loading.value = true
  error.value = ''
  try {
    const project = await projectsApi.createProject(name.value.trim())
    projectStore.addProject(project)
    projectStore.setCurrentProject(project)
    const query = project.onboarding_recommended ? '?onboarding=1' : ''
    router.push(`/projects/${project.project_id}/chat${query}`)
    emit('close')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '创建失败'
  } finally {
    loading.value = false
  }
}
</script>
