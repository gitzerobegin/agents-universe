<template>
  <div class="mention-popup" ref="popupEl">
    <input
      v-model="query"
      class="mention-search"
      placeholder="搜索知识/记忆…"
      autofocus
      @keydown.esc="emit('close')"
      @keydown.enter="selectCurrent"
      @keydown.arrow-down.prevent="moveDown"
      @keydown.arrow-up.prevent="moveUp"
    />
    <div class="mention-list">
      <div
        v-for="(item, i) in filtered"
        :key="item.slug"
        class="mention-item"
        :class="{ active: i === cursor }"
        @click="emit('select', item.slug)"
      >
        <span class="mention-icon">{{ item.type === 'knowledge' ? '📄' : '🧠' }}</span>
        <span class="mention-slug">{{ item.slug }}</span>
        <span class="mention-title">{{ item.title }}</span>
      </div>
      <div v-if="!filtered.length" class="mention-empty">无结果</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useKnowledgeStore } from '@/stores/knowledge'
import { useMemoryStore } from '@/stores/memory'

const emit = defineEmits<{ select: [slug: string]; close: [] }>()

const knowledgeStore = useKnowledgeStore()
const memoryStore = useMemoryStore()
const query = ref('')
const cursor = ref(0)
const popupEl = ref<HTMLElement | null>(null)

const allItems = computed(() => [
  ...knowledgeStore.items.map((k) => ({ slug: k.slug, title: k.title, type: 'knowledge' as const })),
  ...memoryStore.personalMemories.map((m) => ({
    slug: m.memory_id,
    title: m.content.slice(0, 60),
    type: 'memory' as const,
  })),
])

const filtered = computed(() => {
  const q = query.value.toLowerCase()
  return q ? allItems.value.filter((i) => i.slug.includes(q) || i.title.toLowerCase().includes(q)) : allItems.value.slice(0, 20)
})

function moveDown() { if (filtered.value.length) cursor.value = (cursor.value + 1) % filtered.value.length }
function moveUp() { if (filtered.value.length) cursor.value = (cursor.value - 1 + filtered.value.length) % filtered.value.length }
function selectCurrent() {
  if (filtered.value[cursor.value]) emit('select', filtered.value[cursor.value].slug)
}

function handleClickOutside(e: MouseEvent) {
  if (popupEl.value && !popupEl.value.contains(e.target as Node)) emit('close')
}
onMounted(() => document.addEventListener('mousedown', handleClickOutside))
onUnmounted(() => document.removeEventListener('mousedown', handleClickOutside))
</script>
