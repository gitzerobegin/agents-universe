import { defineStore } from 'pinia'
import { ref } from 'vue'
import type {
  Message,
  ToolCallRecord,
  ImageRecord,
  SelectionPrompt,
  AgentTask,
  ContextUsage,
  DbMessage,
  DbTask,
} from '@/types'

/**
 * Map tasks to the UI shape. Accepts both the DB row shape (`task_id`,
 * snake_case fields) and the live websocket event shape (`id`, camelCase)
 * emitted by `task_plan_created` — the live path previously lost every id,
 * so `updateTask` never matched and statuses never updated.
 */
export function mapDbTasks(tasks: DbTask[]): AgentTask[] {
  return tasks.map((t) => {
    const raw = t as DbTask & { id?: string }
    return {
      id: raw.task_id ?? raw.id ?? '',
      title: raw.title ?? '',
      status: (raw.status as AgentTask['status']) ?? 'pending',
      modelTier: raw.estimated_complexity ?? undefined,
      summary: raw.result_summary ?? undefined,
      currentStep: raw.current_step ?? undefined,
      nextStep: raw.next_step ?? undefined,
      progressCompleted: raw.progress_completed ?? undefined,
      progressTotal: raw.progress_total ?? undefined,
    }
  })
}

export const useConversationStore = defineStore('conversation', () => {
  const conversationId = ref<string | null>(null)
  const messages = ref<Message[]>([])
  const streamingContent = ref('')
  const isThinking = ref(false)
  const isStreaming = ref(false)
  const streamingStartTime = ref<number | null>(null)
  const tokensUsed = ref(0)
  const tokenBudget = ref(128000)
  const contextUsage = ref<ContextUsage | null>(null)
  const tasks = ref<AgentTask[]>([])
  const loadedKnowledge = ref<string[]>([])
  const activeToolCalls = ref<ToolCallRecord[]>([])
  const streamingImages = ref<ImageRecord[]>([])
  const currentModelTier = ref<string | null>(null)
  const currentModelName = ref<string | null>(null)
  const pendingPrompts = ref<SelectionPrompt[]>([])
  const pendingOnboardingMessage = ref<string | null>(null)

  function startThinking() {
    isThinking.value = true
  }

  function stopThinking() {
    isThinking.value = false
  }

  function stopStreaming() {
    isStreaming.value = false
    isThinking.value = false
    streamingStartTime.value = null
  }

  function setConversationId(id: string) {
    conversationId.value = id
    _saveConversationId(id)
  }

  function startConversation(id: string) {
    conversationId.value = id
    _saveConversationId(id)
    messages.value = []
    streamingContent.value = ''
    isThinking.value = false
    isStreaming.value = false
    streamingStartTime.value = null
    tasks.value = []
    activeToolCalls.value = []
    streamingImages.value = []
    pendingPrompts.value = []
    tokensUsed.value = 0
    tokenBudget.value = 128000
    contextUsage.value = null
    loadedKnowledge.value = []
    currentModelTier.value = null
    currentModelName.value = null
  }

  function _saveConversationId(id: string) {
    try {
      const projectId = localStorage.getItem('agents-universe:currentProjectId')
      if (projectId) {
        localStorage.setItem(`agents-universe:conv:${projectId}`, id)
      }
    } catch { /* ignore */ }
  }

  function _draftKey(id = conversationId.value) {
    return id ? `agents-universe:draft:${id}` : null
  }

  function _saveDraft() {
    const key = _draftKey()
    if (!key) return
    if (!activeToolCalls.value.length && !streamingContent.value && !streamingImages.value.length) return
    try {
      localStorage.setItem(key, JSON.stringify({
        activeToolCalls: activeToolCalls.value,
        streamingContent: streamingContent.value,
        streamingImages: streamingImages.value,
        tasks: tasks.value,
        savedAt: Date.now(),
      }))
    } catch { /* quota exceeded */ }
  }

  function _clearDraft() {
    const key = _draftKey()
    if (!key) return
    try { localStorage.removeItem(key) } catch { /* ignore */ }
  }

  function _applyDraft(targetId: string) {
    if (!targetId) return
    try {
      const raw = localStorage.getItem(`agents-universe:draft:${targetId}`)
      if (!raw) return
      const draft = JSON.parse(raw) as {
        activeToolCalls: ToolCallRecord[]
        streamingContent: string
        streamingImages: ImageRecord[]
        tasks: AgentTask[]
        savedAt: number
      }
      // Expire drafts older than 2 hours
      if (Date.now() - draft.savedAt > 2 * 60 * 60 * 1000) {
        localStorage.removeItem(`agents-universe:draft:${targetId}`)
        return
      }
      if (!draft.activeToolCalls?.length && !draft.streamingContent) return
      const recovered: Message = {
        id: `recovered-${targetId}`,
        role: 'assistant',
        content: draft.streamingContent || '',
        toolCalls: draft.activeToolCalls?.map((tc) => ({
          ...tc,
          status: (tc.status === 'running' || tc.status === 'preparing') ? 'error' as const : tc.status,
          output: (tc.status === 'running' || tc.status === 'preparing')
            ? { error: '页面刷新时执行中断，以下为中断前记录' }
            : tc.output,
        })),
        images: draft.streamingImages?.length ? draft.streamingImages : undefined,
        isError: true,
        timestamp: draft.savedAt,
      }
      messages.value = [...messages.value, recovered]
      if (draft.tasks?.length) tasks.value = draft.tasks
    } catch { /* ignore */ }
  }

  function getSavedConversationId(projectId: string): string | null {
    try {
      return localStorage.getItem(`agents-universe:conv:${projectId}`)
    } catch { return null }
  }

  function clearProjectStorage(projectId: string) {
    try {
      const savedId = getSavedConversationId(projectId)
      const knownIds = new Set([conversationId.value, savedId].filter((id): id is string => Boolean(id)))
      for (const id of knownIds) localStorage.removeItem(`agents-universe:draft:${id}`)
      localStorage.removeItem(`agents-universe:conv:${projectId}`)
    } catch { /* ignore storage failures */ }
  }

  function loadHistory(msgs: DbMessage[], targetConversationId = conversationId.value) {
    if (targetConversationId !== conversationId.value) return
    const history = msgs
      .filter((m) => m.role === 'user' || m.role === 'assistant')
      .map((m) => ({
        id: m.message_id,
        role: m.role as 'user' | 'assistant',
        content: m.content,
        toolCalls: (m.tool_calls ?? []).map((tc) => {
          const storedStatus = tc.status as ToolCallRecord['status']
          const status = (storedStatus === 'running' || storedStatus === 'preparing')
            ? 'error'
            : storedStatus ?? (tc.output?.error ? 'error' : 'done')
          const output = tc.output ?? (status === 'error' ? { error: '工具调用未正常结束' } : undefined)
          return {
            callId: tc.call_id,
            tool: tc.tool,
            input: tc.input,
            output,
            status,
            ...(tc.task_id ? { taskId: tc.task_id } : {}),
          }
        }),
        images: m.images?.length ? m.images.map((img) => ({
          ...img,
          id: img.id || img.url,
        })) : undefined,
        attachments: m.attachments?.length ? m.attachments : undefined,
        timestamp: new Date(m.created_at).getTime(),
      }))

    // Do not let a delayed history request erase the optimistic user message or
    // the in-flight assistant response for this same conversation.
    if (isThinking.value || isStreaming.value) {
      const persisted = new Set(history.map((message) => message.id))
      messages.value = [...history, ...messages.value.filter((message) => !persisted.has(message.id))]
      return
    }
    messages.value = history
    // Append any in-progress execution that was interrupted before DB persist
    if (targetConversationId) _applyDraft(targetConversationId)
  }

  function addMessage(msg: Message) {
    messages.value.push(msg)
  }

  function appendDelta(delta: string) {
    streamingContent.value += delta
    isStreaming.value = true
    if (!streamingStartTime.value) {
      streamingStartTime.value = Date.now()
    }
  }

  function clearStreamingState() {
    streamingContent.value = ''
    isStreaming.value = false
    isThinking.value = false
    streamingStartTime.value = null
    activeToolCalls.value = []
    streamingImages.value = []
    _clearDraft()
  }

  function pushStreamingMessage(messageId: string, content = streamingContent.value, isError = false) {
    const msg: Message = {
      id: messageId || `assistant-${Date.now()}`,
      role: 'assistant',
      content,
      toolCalls: activeToolCalls.value.length > 0 ? [...activeToolCalls.value] : undefined,
      images: streamingImages.value.length > 0 ? [...streamingImages.value] : undefined,
      modelTier: currentModelTier.value ?? undefined,
      modelName: currentModelName.value ?? undefined,
      isError: isError || undefined,
      timestamp: Date.now(),
    }
    messages.value.push(msg)
    clearStreamingState()
  }

  function finalizeStreaming(messageId: string) {
    pushStreamingMessage(messageId)
  }

  function failStreaming(messageId: string, errorMessage: string) {
    for (const tc of activeToolCalls.value) {
      if (tc.status === 'running' || tc.status === 'preparing') {
        tc.output = { error: errorMessage }
        tc.status = 'error'
      }
    }
    if (streamingContent.value || activeToolCalls.value.length > 0 || streamingImages.value.length > 0) {
      pushStreamingMessage(messageId, streamingContent.value || errorMessage, true)
    } else {
      messages.value.push({
        id: messageId || `err-${Date.now()}`,
        role: 'assistant',
        content: errorMessage,
        isError: true,
        timestamp: Date.now(),
      })
      stopStreaming()
    }
  }

  function abortStreaming(reason = '工具调用已停止') {
    for (const tc of activeToolCalls.value) {
      if (tc.status === 'running' || tc.status === 'preparing') {
        tc.output = { error: reason }
        tc.status = 'error'
      }
    }
    if (streamingContent.value || activeToolCalls.value.length > 0 || streamingImages.value.length > 0) {
      pushStreamingMessage(`abort-${Date.now()}`, streamingContent.value || reason, true)
    } else {
      stopStreaming()
    }
  }

  function addStreamingImages(images: ImageRecord[]) {
    streamingImages.value.push(...images)
  }

  function setTokens(used: number, budget: number) {
    tokensUsed.value = used
    tokenBudget.value = budget
  }

  function setContextUsage(usage: ContextUsage) {
    contextUsage.value = usage
  }

  function setTasks(rawTasks: unknown) {
    const list = Array.isArray(rawTasks) ? rawTasks : []
    tasks.value = mapDbTasks(list as DbTask[])
  }

  function updateTask(id: string, updates: Partial<AgentTask>) {
    const idx = tasks.value.findIndex((t) => t.id === id)
    if (idx >= 0) {
      tasks.value[idx] = { ...tasks.value[idx], ...updates }
    }
  }

  function setLoadedKnowledge(slugs: string[]) {
    loadedKnowledge.value = slugs
  }

  function addToolCall(call: ToolCallRecord) {
    if (!call.callId) return
    const existing = activeToolCalls.value.findIndex((c) => c.callId === call.callId)
    if (existing >= 0) {
      activeToolCalls.value[existing] = { ...activeToolCalls.value[existing], ...call }
    } else {
      activeToolCalls.value.push(call)
    }
    isStreaming.value = true
    _saveDraft()
  }

  function upgradeToolCall(
    callId: string,
    input: Record<string, unknown>,
    extra?: { taskId?: string; currentStep?: string; nextStep?: string },
  ) {
    const idx = activeToolCalls.value.findIndex((c) => c.callId === callId)
    if (idx >= 0) {
      activeToolCalls.value[idx] = {
        ...activeToolCalls.value[idx],
        input,
        status: 'running',
        ...(extra?.taskId !== undefined && { taskId: extra.taskId }),
        ...(extra?.currentStep !== undefined && { currentStep: extra.currentStep }),
        ...(extra?.nextStep !== undefined && { nextStep: extra.nextStep }),
      }
    } else {
      activeToolCalls.value.push({
        callId,
        tool: '',
        input,
        status: 'running',
        ...(extra?.taskId !== undefined && { taskId: extra.taskId }),
        ...(extra?.currentStep !== undefined && { currentStep: extra.currentStep }),
        ...(extra?.nextStep !== undefined && { nextStep: extra.nextStep }),
      })
    }
    _saveDraft()
  }

  function completeToolCall(callId: string, output: Record<string, unknown>, status: ToolCallRecord['status']) {
    const idx = activeToolCalls.value.findIndex((c) => c.callId === callId)
    if (idx >= 0) {
      activeToolCalls.value[idx] = { ...activeToolCalls.value[idx], output, status }
    }
    _saveDraft()
  }

  function setModelInfo(tier: string, modelName: string) {
    currentModelTier.value = tier
    currentModelName.value = modelName
  }

  function addPendingPrompt(prompt: SelectionPrompt) {
    pendingPrompts.value.push(prompt)
  }

  function resolvePrompt(promptId: string) {
    pendingPrompts.value = pendingPrompts.value.filter((p) => p.promptId !== promptId)
  }

  function reset() {
    conversationId.value = null
    messages.value = []
    streamingContent.value = ''
    isThinking.value = false
    isStreaming.value = false
    streamingStartTime.value = null
    tokensUsed.value = 0
    tokenBudget.value = 128000
    contextUsage.value = null
    tasks.value = []
    loadedKnowledge.value = []
    activeToolCalls.value = []
    streamingImages.value = []
    currentModelTier.value = null
    currentModelName.value = null
    pendingPrompts.value = []
    pendingOnboardingMessage.value = null
  }

  return {
    conversationId,
    messages,
    streamingContent,
    isThinking,
    isStreaming,
    streamingStartTime,
    tokensUsed,
    tokenBudget,
    contextUsage,
    tasks,
    loadedKnowledge,
    activeToolCalls,
    streamingImages,
    currentModelTier,
    currentModelName,
    pendingPrompts,
    pendingOnboardingMessage,
    startThinking,
    stopThinking,
    stopStreaming,
    clearStreamingState,
    pushStreamingMessage,
    failStreaming,
    abortStreaming,
    setConversationId,
    startConversation,
    loadHistory,
    addMessage,
    appendDelta,
    finalizeStreaming,
    addStreamingImages,
    setTokens,
    setContextUsage,
    setTasks,
    updateTask,
    setLoadedKnowledge,
    addToolCall,
    upgradeToolCall,
    completeToolCall,
    setModelInfo,
    addPendingPrompt,
    resolvePrompt,
    reset,
    getSavedConversationId,
    clearProjectStorage,
  }
})
