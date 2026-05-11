<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'

const STORAGE_KEY = 'localClipboard:lastToken'
const SEND_DELAY_MS = 180
const INACTIVITY_TIMEOUT_MS = 8 * 60 * 60 * 1000
const ACTIVITY_EVENTS = [
  'keydown',
  'mousedown',
  'mousemove',
  'pointerdown',
  'touchstart',
  'input',
  'wheel',
]

const tokenInput = ref(localStorage.getItem(STORAGE_KEY) || '')
const activeToken = ref('')
const content = ref('')
const connected = ref(false)
const connectionLabel = ref('未连接')
const errorMessage = ref('')
const textareaRef = ref(null)

let socket = null
let sendTimer = null
let reconnectTimer = null
let inactivityTimer = null
let activityTracking = false
let lastActivityAt = 0
let reconnectAttempts = 0
let applyingRemoteSnapshot = false
let manualDisconnect = false

const isClipboardOpen = computed(() => activeToken.value.length > 0)
const canEnter = computed(() => tokenInput.value.trim().length > 0)

function apiBase() {
  const configuredBase = import.meta.env.VITE_API_BASE
  if (configuredBase) {
    return configuredBase.replace(/\/$/, '')
  }

  if (import.meta.env.DEV) {
    return ''
  }

  return window.location.origin
}

function websocketUrl(token) {
  const base = apiBase()

  if (!base) {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    return `${protocol}//${window.location.host}/ws/${encodeURIComponent(token)}`
  }

  const url = new URL(base)
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  url.pathname = `/ws/${encodeURIComponent(token)}`
  url.search = ''
  url.hash = ''
  return url.toString()
}

function enterClipboard() {
  const nextToken = tokenInput.value.trim()
  if (!nextToken) {
    return
  }

  localStorage.setItem(STORAGE_KEY, nextToken)
  activeToken.value = nextToken
  content.value = ''
  errorMessage.value = ''
  reconnectAttempts = 0
  manualDisconnect = false
  startInactivityTracking()
  openSocket()

  nextTick(() => textareaRef.value?.focus())
}

function leaveClipboard() {
  manualDisconnect = true
  activeToken.value = ''
  content.value = ''
  connected.value = false
  connectionLabel.value = '未连接'
  errorMessage.value = ''
  clearTimeout(sendTimer)
  clearTimeout(reconnectTimer)
  stopInactivityTracking()
  sendTimer = null
  reconnectTimer = null

  if (socket) {
    socket.close()
    socket = null
  }
}

function startInactivityTracking() {
  if (!activityTracking) {
    for (const eventName of ACTIVITY_EVENTS) {
      window.addEventListener(eventName, noteActivity, { passive: true })
    }
    activityTracking = true
  }

  lastActivityAt = 0
  resetInactivityTimer()
}

function stopInactivityTracking() {
  clearTimeout(inactivityTimer)
  inactivityTimer = null

  if (!activityTracking) {
    return
  }

  for (const eventName of ACTIVITY_EVENTS) {
    window.removeEventListener(eventName, noteActivity)
  }
  activityTracking = false
}

function noteActivity() {
  if (!activeToken.value) {
    return
  }

  const now = Date.now()
  if (now - lastActivityAt < 1000) {
    return
  }

  lastActivityAt = now
  resetInactivityTimer()
}

function resetInactivityTimer() {
  clearTimeout(inactivityTimer)

  if (!activeToken.value) {
    inactivityTimer = null
    return
  }

  inactivityTimer = setTimeout(() => {
    leaveClipboard()
  }, INACTIVITY_TIMEOUT_MS)
}

function openSocket() {
  if (!activeToken.value) {
    return
  }

  clearTimeout(reconnectTimer)

  if (socket) {
    socket.close()
    socket = null
  }

  connectionLabel.value = '连接中'
  connected.value = false
  const ws = new WebSocket(websocketUrl(activeToken.value))
  socket = ws

  ws.addEventListener('open', () => {
    reconnectAttempts = 0
    connected.value = true
    connectionLabel.value = '已连接'
    errorMessage.value = ''
  })

  ws.addEventListener('message', (event) => {
    try {
      const payload = JSON.parse(event.data)
      if (payload.type === 'snapshot' && typeof payload.content === 'string') {
        applyingRemoteSnapshot = true
        content.value = payload.content
        nextTick(() => {
          applyingRemoteSnapshot = false
        })
      }
    } catch {
      // Ignore malformed messages from unexpected clients.
    }
  })

  ws.addEventListener('close', () => {
    if (socket === ws) {
      socket = null
    }

    connected.value = false

    if (manualDisconnect || !activeToken.value) {
      connectionLabel.value = '未连接'
      return
    }

    connectionLabel.value = '重连中'
    scheduleReconnect()
  })

  ws.addEventListener('error', () => {
    errorMessage.value = '连接失败，请确认后端服务已启动。'
    ws.close()
  })
}

function scheduleReconnect() {
  clearTimeout(reconnectTimer)
  const delay = Math.min(1000 * 2 ** reconnectAttempts, 8000)
  reconnectAttempts += 1
  reconnectTimer = setTimeout(openSocket, delay)
}

function sendContent() {
  if (!socket || socket.readyState !== WebSocket.OPEN) {
    return
  }

  socket.send(
    JSON.stringify({
      type: 'update',
      content: content.value,
    }),
  )
}

watch(content, () => {
  if (!activeToken.value || applyingRemoteSnapshot) {
    return
  }

  clearTimeout(sendTimer)
  sendTimer = setTimeout(sendContent, SEND_DELAY_MS)
})

onBeforeUnmount(() => {
  leaveClipboard()
})
</script>

<template>
  <main class="shell">
    <section v-if="!isClipboardOpen" class="entry">
      <form class="entry-panel" @submit.prevent="enterClipboard">
        <div>
          <p class="eyebrow">LocalClipboard</p>
          <h1>输入 Token</h1>
        </div>

        <label class="token-field">
          <span>Token</span>
          <input
            v-model="tokenInput"
            autocomplete="off"
            autofocus
            placeholder="例如：office"
            type="text"
          />
        </label>

        <button :disabled="!canEnter" type="submit">进入剪贴板</button>
      </form>
    </section>

    <section v-else class="clipboard">
      <header class="toolbar">
        <div class="room">
          <span class="room-label">Token</span>
          <strong>{{ activeToken }}</strong>
        </div>

        <div class="actions">
          <span :class="['status', connected ? 'online' : 'offline']">
            {{ connectionLabel }}
          </span>
          <button type="button" @click="leaveClipboard">退出</button>
        </div>
      </header>

      <p v-if="errorMessage" class="error">{{ errorMessage }}</p>

      <div class="editor">
        <textarea
          ref="textareaRef"
          v-model="content"
          class="clipboard-text"
          placeholder="在这里粘贴或输入纯文本。同一 Token 的其他设备会自动同步。"
          spellcheck="false"
        />
      </div>
    </section>
  </main>
</template>
