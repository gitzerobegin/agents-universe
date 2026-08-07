<template>
  <div class="composer">
    <!-- Model pills -->
    <div class="composer-providers" v-if="modelOptions.length">
      <button
        v-for="opt in modelOptions"
        :key="opt.id"
        class="provider-pill"
        :class="{ active: selectedConfigId === opt.id }"
        @click="selectConfig(opt.id)"
      >{{ opt.label }}</button>
    </div>

    <!-- Editor -->
    <div class="composer-editor" ref="editorWrap" />

    <!-- Popups -->
    <MentionPopup v-if="showMention" @select="insertMention" @close="showMention = false" />
    <SlashPopup v-if="showSlash" @select="insertSlash" @close="showSlash = false" />

    <!-- Actions -->
    <div class="composer-toolbar">
      <button class="composer-attach" type="button" title="附件功能暂未实现" disabled>
        <Paperclip :size="16" />
      </button>
      <button
        v-if="isStreaming"
        class="submit-btn abort"
        @click="emit('abort')"
        title="停止"
      >
        <Square :size="14" />
      </button>
      <button
        v-else
        class="submit-btn"
        :disabled="isEmpty"
        @click="submit"
        title="发送 (Enter)"
      >
        <Send :size="14" />
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { Send, Square, Paperclip } from 'lucide-vue-next'
import { EditorView, keymap } from '@codemirror/view'
import { EditorState } from '@codemirror/state'
import { defaultKeymap, history, historyKeymap } from '@codemirror/commands'
import { markdown } from '@codemirror/lang-markdown'
import { oneDark } from '@codemirror/theme-one-dark'
import { useAgentStore } from '@/stores/agent'
import MentionPopup from './MentionPopup.vue'
import SlashPopup from './SlashPopup.vue'

const props = defineProps<{
  isStreaming: boolean
  agentSlug?: string
  wsStatus?: string
}>()

const emit = defineEmits<{
  submit: [{ content: string; config_id?: string }]
  abort: []
}>()

const agentStore = useAgentStore()
const editorWrap = ref<HTMLElement | null>(null)
const showMention = ref(false)
const showSlash = ref(false)
const isEmpty = ref(true)
let view: EditorView | null = null

const selectedConfigId = ref<string | null>(null)

const modelOptions = computed(() =>
  agentStore.modelConfigs.map(c => ({
    id: c.config_id,
    label: c.is_system ? `${c.model_id} Default` : c.model_id,
  }))
)

watch(
  [() => agentStore.selectedConfigId, modelOptions],
  ([storeConfigId, opts]) => {
    if (!opts.length) {
      selectedConfigId.value = null
      return
    }
    if (storeConfigId && opts.some((opt) => opt.id === storeConfigId)) {
      selectedConfigId.value = storeConfigId
    } else if (!selectedConfigId.value || !opts.some((opt) => opt.id === selectedConfigId.value)) {
      selectConfig(opts[0].id)
    }
  },
  { immediate: true },
)

onMounted(() => {
  agentStore.fetchModelConfigs()

  const submitKeymap = keymap.of([
    {
      key: 'Enter',
      run: () => {
        if (showMention.value || showSlash.value) return false
        submit()
        return true
      },
    },
    {
      key: 'Ctrl-Enter',
      run: () => { submit(); return true },
    },
    {
      key: 'Mod-Enter',
      run: () => { submit(); return true },
    },
  ])

  const updateListener = EditorView.updateListener.of((update) => {
    if (!update.docChanged) return
    const text = update.state.doc.toString()
    isEmpty.value = !text.trim()

    const lastChar = text[update.state.selection.main.head - 1]
    if (lastChar === '@') { showMention.value = true; showSlash.value = false }
    else if (lastChar === '/' && text.trim() === '/') { showSlash.value = true; showMention.value = false }
  })

  if (!editorWrap.value) return
  view = new EditorView({
    state: EditorState.create({
      extensions: [
        submitKeymap,
        history(),
        keymap.of([...defaultKeymap, ...historyKeymap]),
        markdown(),
        oneDark,
        updateListener,
        EditorView.lineWrapping,
        EditorView.theme({
          '&': { background: 'transparent', fontSize: '14px' },
          '.cm-focused': { outline: 'none' },
          '.cm-scroller': { fontFamily: 'inherit' },
        }),
      ],
    }),
    parent: editorWrap.value,
  })
})

onBeforeUnmount(() => view?.destroy())

function selectConfig(configId: string) {
  selectedConfigId.value = configId
  agentStore.setSelectedConfigId(configId)
}

function submit() {
  if (props.isStreaming || !view) return
  const content = view.state.doc.toString().trim()
  if (!content) return

  view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: '' } })
  isEmpty.value = true

  emit('submit', { content, config_id: selectedConfigId.value ?? undefined })
}

function insertMention(slug: string) {
  if (!view) return
  const pos = view.state.selection.main.head
  // Replace the trailing '@' + insert slug
  view.dispatch({
    changes: { from: pos - 1, to: pos, insert: `@${slug} ` },
    selection: { anchor: pos + slug.length + 1 },
  })
  showMention.value = false
  view.focus()
}

function insertSlash(cmd: string) {
  if (!view) return
  const pos = view.state.selection.main.head
  view.dispatch({
    changes: { from: 0, to: pos, insert: `/${cmd} ` },
    selection: { anchor: cmd.length + 2 },
  })
  showSlash.value = false
  view.focus()
}

</script>
