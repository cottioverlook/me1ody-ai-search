import { ref } from 'vue'
import type { CitationAudit, PipelineStage, PipelineStep, RetrievalReport, RetrievalStrategy, Source } from '../types'
import { apiHeaders, apiUrl } from '../services/api'
import { SseParser, type SseFrame } from '../services/sse'

const DEFAULT_STEPS: PipelineStep[] = [
  { stage: 'search', label: 'Tavily 搜索召回', status: 'pending' },
  { stage: 'process', label: '结果清洗与质量评分', status: 'pending' },
  { stage: 'rag', label: '混合检索与重排序', status: 'pending' },
  { stage: 'answer', label: 'DeepSeek 综合生成', status: 'pending' },
  { stage: 'audit', label: '引用审计', status: 'pending' },
]

function createDefaultSteps(): PipelineStep[] {
  return DEFAULT_STEPS.map((step) => ({ ...step }))
}

export function useSearch() {
  const answer = ref('')
  const sources = ref<Source[]>([])
  const followUps = ref<string[]>([])
  const citationAudit = ref<CitationAudit | null>(null)
  const retrieval = ref<RetrievalReport | null>(null)
  const pipelineSteps = ref<PipelineStep[]>(createDefaultSteps())
  const isStreaming = ref(false)
  const isWaiting = ref(false)
  const conversationId = ref<string | null>(null)
  const error = ref('')
  let controller: AbortController | null = null

  function updateStage(
    stage: PipelineStage,
    status: PipelineStep['status'],
    label?: string,
    durationMs?: number,
  ) {
    pipelineSteps.value = pipelineSteps.value.map((step) => {
      if (step.stage === stage) {
        return { ...step, status, label: label || step.label, duration_ms: durationMs ?? step.duration_ms }
      }
      return step
    })
  }

  async function search(query: string, convId?: string | null, strategy: RetrievalStrategy = "hybrid") {
    answer.value = ''
    sources.value = []
    followUps.value = []
    citationAudit.value = null
    retrieval.value = null
    conversationId.value = convId || null
    pipelineSteps.value = createDefaultSteps()
    isStreaming.value = true
    isWaiting.value = true
    error.value = ''
    controller?.abort()
    const active = new AbortController()
    controller = active

    try {
      const response = await fetch(apiUrl('/api/search'), {
        method: 'POST',
        credentials: 'include',
        headers: apiHeaders({ 'Content-Type': 'application/json' }),
        signal: active.signal,
        body: JSON.stringify({
          query,
          conversation_id: convId || undefined,
          retrieval_strategy: strategy,
        }),
      })

      if (!response.ok) {
        let detail = ''
        try {
          const errorBody = await response.clone().json()
          detail = errorBody.detail ? `：${errorBody.detail}` : ''
        } catch {
          // ignore non-JSON error responses
        }
        if (response.status === 401) {
          throw new Error('测试密码不正确或未填写，请点击右上角钥匙图标设置。')
        }
        if (response.status === 429) {
          throw new Error('请求过于频繁，请稍后再试。')
        }
        throw new Error(`Search failed: ${response.status}${detail}`)
      }

      const reader = response.body!.getReader()
      const decoder = new TextDecoder()
      const parser = new SseParser()
      let completed = false
      const handleFrame = (frame: SseFrame) => {
        let data: any
        try { data = JSON.parse(frame.data) } catch { return }
        if (frame.event === 'sources') sources.value = data.sources
        else if (frame.event === 'token') answer.value += data.text
        else if (frame.event === 'stage') updateStage(data.stage, data.status, data.label, data.duration_ms)
        else if (frame.event === 'citation_audit') citationAudit.value = data
        else if (frame.event === 'retrieval') retrieval.value = data
        else if (frame.event === 'followup') followUps.value = data.questions
        else if (frame.event === 'error') throw new Error(data.message || '检索中断，请重试')
        else if (frame.event === 'done') {
          if (!data.conversation_id) throw new Error('回答未保存，请重试')
          conversationId.value = data.conversation_id
          completed = true
        }
      }
      while (true) {
        const { done, value } = await reader.read()
        if (controller !== active) { await reader.cancel(); return }
        if (done) break
        isWaiting.value = false
        for (const frame of parser.feed(decoder.decode(value, { stream: true }))) handleFrame(frame)
      }
      for (const frame of parser.feed(decoder.decode())) handleFrame(frame)
      if (!completed) throw new Error('回答流提前中断，未确认保存；请重试')
    } catch (e) {
      if (controller !== active) return
      if (e instanceof DOMException && e.name === 'AbortError') {
        error.value = '搜索已停止'
      } else {
        error.value = e instanceof Error ? e.message : 'Unknown error'
      }
    } finally {
      if (controller === active) {
        isStreaming.value = false
        isWaiting.value = false
        controller = null
      }
    }
  }

  function abortSearch() {
    controller?.abort()
  }

  return {
    answer,
    sources,
    followUps,
    citationAudit,
    retrieval,
    pipelineSteps,
    isStreaming,
    isWaiting,
    conversationId,
    error,
    search,
    abortSearch,
  }
}
