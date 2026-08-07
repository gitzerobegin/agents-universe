<template>
  <div class="script-executor-page">
    <div class="script-executor-header">
      <h2 class="page-title">脚本执行器</h2>
    </div>

    <div class="script-executor-body">
      <div class="script-list">
        <div
          v-for="script in scripts"
          :key="script.script_id"
          class="script-item"
          :class="{ active: activeRunId === script.run_id }"
          @click="script.run_id ? connectToRun(script.run_id) : runScript(script.script_id)"
        >
          <span class="script-name">{{ script.name }}</span>
          <span class="script-type">{{ script.script_type }}</span>
          <span class="script-status" :class="script.status">{{ script.status }}</span>
        </div>
        <div v-if="!scripts.length" class="script-list-empty">暂无脚本</div>
      </div>

      <div class="script-log-panel">
        <div v-if="!activeRunId" class="script-log-empty">请选择脚本</div>
        <div v-else class="script-log-output">
          <div
            v-for="(line, i) in logs"
            :key="i"
            class="script-log-line"
            :class="line.level"
          >{{ line.text }}</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { useProjectStore } from '@/stores/project'
import { apiFetch } from '@/api/client'
import { apiBase } from '@/utils/basePath'

interface ScriptItem { script_id: string; run_id?: string; name: string; status: string; script_type: string }
interface LogLine { text: string; level: string }
const scripts = ref<ScriptItem[]>([])
const activeRunId = ref<string | null>(null)
const logs = ref<LogLine[]>([])
let ws: WebSocket | null = null
const mounted = ref(true)
const projectStore = useProjectStore()

async function loadScripts() {
  const pid = projectStore.currentProject?.project_id
  if (!pid) return
  try {
    const data = await apiFetch<{ script_id: string; name: string; script_type: string }[]>(
      `/api/projects/${pid}/scripts`
    )
    scripts.value = data.map((s) => ({ ...s, status: 'idle' }))
  } catch {
    // non-critical
  }
}

async function runScript(scriptId: string) {
  try {
    const result = await apiFetch<{ run_id: string; status: string }>(
      `/api/scripts/${scriptId}/run`,
      { method: 'POST' }
    )
    const script = scripts.value.find((s) => s.script_id === scriptId)
    if (script) {
      script.run_id = result.run_id
      script.status = result.status
    }
    connectToRun(result.run_id)
  } catch {
    // non-critical
  }
}

onMounted(loadScripts)

function connectToRun(runId: string) {
  if (ws) { ws.close(); ws = null }
  activeRunId.value = runId
  logs.value = []

  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  ws = new WebSocket(`${proto}://${location.host}${apiBase}/ws/script-runs/${runId}`)
  ws.onmessage = (e) => {
    if (!mounted.value) return
    const msg = JSON.parse(e.data as string) as { level?: string; text?: string }
    logs.value.push({ text: msg.text ?? String(e.data), level: msg.level ?? 'info' })
  }
  ws.onclose = () => {
    const script = scripts.value.find((s) => s.run_id === runId)
    if (script && mounted.value) script.status = 'completed'
  }
}

onBeforeUnmount(() => {
  mounted.value = false
  ws?.close()
})
</script>
