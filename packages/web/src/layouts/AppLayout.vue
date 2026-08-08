<template>
  <div class="app-layout">
    <!-- Left Sidebar -->
    <aside class="sidebar-left" :class="{ collapsed: leftCollapsed }">
      <div class="sidebar-header">
        <span class="sidebar-title"><Bot :size="16" class="sidebar-title-icon" /> Agents Universe</span>
        <button class="sidebar-toggle" @click="leftCollapsed = !leftCollapsed" title="Toggle sidebar">
          <ChevronLeft v-if="!leftCollapsed" :size="16" />
          <ChevronRight v-else :size="16" />
        </button>
      </div>
      <template v-if="!leftCollapsed">
        <ProjectTree />
        <AgentSwitcher />
        <SidebarFooter />
      </template>
    </aside>

    <!-- Center panel -->
    <main class="center-panel">
      <Transition name="route-fade" mode="out-in">
        <RouterView />
      </Transition>
    </main>

    <!-- Right Panel -->
    <aside class="panel-right" :class="{ collapsed: rightCollapsed }">
      <div class="panel-right-header">
        <div class="panel-tabs" v-if="!rightCollapsed">
          <button
            v-for="tab in tabs"
            :key="tab.id"
            class="panel-tab"
            :class="{ active: activeTab === tab.id }"
            @click="activeTab = tab.id"
          ><component :is="tab.icon" :size="13" /> {{ tab.label }}</button>
        </div>
        <button class="sidebar-toggle" @click="rightCollapsed = !rightCollapsed" title="Toggle panel">
          <ChevronRight v-if="!rightCollapsed" :size="16" />
          <ChevronLeft v-else :size="16" />
        </button>
      </div>

      <template v-if="!rightCollapsed">
        <ContextMeter />
        <component
          :is="panelComponent"
          :key="activeTab"
          v-bind="panelProps"
          @new-conversation="handleNewConversation"
        />
      </template>
    </aside>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { RouterView, useRouter } from 'vue-router'
import { ChevronLeft, ChevronRight, Bot, MessageSquare, BookOpen, Brain } from 'lucide-vue-next'
import { useProjectStore } from '@/stores/project'
import { useAgentStore } from '@/stores/agent'
import { useConversationStore } from '@/stores/conversation'
import ProjectTree from '@/components/sidebar/ProjectTree.vue'
import AgentSwitcher from '@/components/sidebar/AgentSwitcher.vue'
import SidebarFooter from '@/components/sidebar/SidebarFooter.vue'
import ContextMeter from '@/components/knowledge/ContextMeter.vue'
import ConversationTreePanel from '@/components/conversations/ConversationTreePanel.vue'
import KnowledgePanel from '@/components/knowledge/KnowledgePanel.vue'
import MemoryPanel from '@/components/memory/MemoryPanel.vue'
import { useProjectData } from '@/composables/useProjectData'

useProjectData()

const leftCollapsed = ref(false)
const rightCollapsed = ref(false)
const activeTab = ref<'conversations' | 'knowledge' | 'memory'>('conversations')

const tabs = [
  { id: 'conversations' as const, label: '会话', icon: MessageSquare },
  { id: 'knowledge' as const, label: '知识', icon: BookOpen },
  { id: 'memory' as const, label: '记忆', icon: Brain },
]

const projectStore = useProjectStore()
const agentStore = useAgentStore()
const convStore = useConversationStore()
const router = useRouter()

const currentProjectId = computed(() => projectStore.currentProject?.project_id)
const currentAgentSlug = computed(() => agentStore.currentAgent?.slug)

const panelComponent = computed(() => {
  switch (activeTab.value) {
    case 'knowledge': return KnowledgePanel
    case 'memory': return MemoryPanel
    default: return ConversationTreePanel
  }
})

const panelProps = computed(() => {
  switch (activeTab.value) {
    case 'knowledge': return { projectId: currentProjectId.value }
    case 'memory': return {}
    default: return { projectId: currentProjectId.value, agentSlug: currentAgentSlug.value }
  }
})

function handleNewConversation() {
  convStore.reset()
  const id = projectStore.currentProject?.project_id
  if (id) router.push(`/projects/${id}/chat`)
}
</script>
