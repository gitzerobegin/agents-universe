<template>
  <div class="knowledge-browser-page">
    <div class="knowledge-browser-sidebar">
      <div class="knowledge-browser-header">
        <h2 class="page-title">知识条目</h2>
      </div>
      <div class="knowledge-tree">
        <div
          v-for="item in treeItems"
          :key="item.knowledge_id"
          class="knowledge-tree-item"
          :class="{ active: selectedSlug === item.slug, index: item.knowledge_level === 'index' }"
          :style="{ paddingLeft: `${item.depth * 12 + 12}px` }"
          @click="selectedSlug = item.slug"
        >
          <span class="knowledge-tree-icon">{{ item.knowledge_level === 'index' ? '📂' : '📄' }}</span>
          <span class="knowledge-tree-title">{{ item.title }}</span>
          <span class="knowledge-tree-score">{{ Math.round(item.completeness_score) }}%</span>
        </div>
      </div>
    </div>

    <div class="knowledge-browser-content">
      <div v-if="!selectedSlug" class="knowledge-browser-empty">请从左侧选择一个知识文件</div>
      <template v-else>
        <div class="knowledge-content-header">
          <h3>{{ currentFile?.title ?? selectedSlug }}</h3>
          <div class="knowledge-content-actions">
            <button v-if="!editing" class="btn-ghost" @click="startEdit">编辑</button>
            <template v-else>
              <button class="btn-ghost" @click="cancelEdit">取消</button>
              <button class="btn-primary" :disabled="saving" @click="saveEdit">
                {{ saving ? '保存中…' : '保存' }}
              </button>
            </template>
          </div>
        </div>

        <div v-if="loading" class="knowledge-content-loading">加载中…</div>
        <template v-else-if="currentFile">
          <template v-if="!editing">
            <div class="knowledge-content-body markdown-body" v-html="htmlContent" />
            <MermaidBlock
              v-for="(code, i) in mermaidBlocks"
              :key="i"
              :code="code"
            />
          </template>
          <textarea
            v-else
            v-model="editContent"
            class="knowledge-editor-textarea"
          />
        </template>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useKnowledgeStore } from '@/stores/knowledge'
import { knowledgeApi } from '@/api/knowledge'
import { renderKnowledgeMarkdown } from '@/utils/markdown'
import { useKnowledgeData } from '@/composables/useKnowledgeData'
import MermaidBlock from '@/components/chat/MermaidBlock.vue'

const route = useRoute()
const knowledgeStore = useKnowledgeStore()

const projectId = computed(() => route.params.projectId as string)
useKnowledgeData(projectId)

const selectedSlug = ref<string | null>(null)
const currentFile = ref<Awaited<ReturnType<typeof knowledgeApi.getFile>> | null>(null)
const loading = ref(false)
const editing = ref(false)
const editContent = ref('')
const saving = ref(false)

// Build tree with depth from parent_slug chain
const treeItems = computed(() => {
  const items = knowledgeStore.items
  const slugToDepth = new Map<string, number>()
  function getDepth(slug: string): number {
    if (slugToDepth.has(slug)) return slugToDepth.get(slug)!
    const item = items.find((i) => i.slug === slug)
    const depth = item?.parent_slug ? getDepth(item.parent_slug) + 1 : 0
    slugToDepth.set(slug, depth)
    return depth
  }
  return items.map((i) => ({ ...i, depth: getDepth(i.slug) }))
})

const renderedContent = computed(() =>
  currentFile.value ? renderKnowledgeMarkdown(currentFile.value.content) : '',
)

const htmlContent = computed(() =>
  renderedContent.value.replace(/<pre class="mermaid-block"[^>]*><\/pre>/g, ''),
)

const mermaidBlocks = computed(() => {
  if (!currentFile.value) return []
  const matches = [...currentFile.value.content.matchAll(/```mermaid\n([\s\S]*?)```/g)]
  return matches.map((m) => m[1].trim())
})

watch(selectedSlug, async (slug) => {
  if (!slug || !projectId.value) return
  loading.value = true
  editing.value = false
  try {
    currentFile.value = await knowledgeApi.getFile(projectId.value, slug)
    editContent.value = currentFile.value.content
  } catch (e) {
    console.error('Failed to load file', e)
  } finally {
    loading.value = false
  }
})

function startEdit() {
  editContent.value = currentFile.value?.content ?? ''
  editing.value = true
}

function cancelEdit() {
  editing.value = false
}

async function saveEdit() {
  if (!selectedSlug.value || !projectId.value) return
  saving.value = true
  try {
    await knowledgeApi.saveFile(projectId.value, selectedSlug.value, editContent.value)
    if (currentFile.value) currentFile.value = { ...currentFile.value, content: editContent.value }
    editing.value = false
    knowledgeStore.triggerRefresh()
  } catch (e) {
    console.error('Failed to save file', e)
  } finally {
    saving.value = false
  }
}
</script>
