export interface Source {
  title: string
  url: string
  snippet: string
  score?: number
  source_score?: number
  quality_score?: number
  quality_label?: 'high' | 'medium' | 'low'
  source_type?: string
  source_type_label?: string
  citation_index?: number
  retrieval_method?: RetrievalStrategy | null
  lexical_score?: number | null
  dense_score?: number | null
  fusion_score?: number | null
}

export interface CitationAudit {
  has_citations: boolean
  invalid_citations: number[]
  valid: boolean
  source_count: number
  cited_source_ids?: number[]
  coverage_units?: number
  covered_units?: number
}

export type RetrievalStrategy = 'hybrid' | 'lexical' | 'dense'

export interface RetrievalReport {
  strategy: RetrievalStrategy
  chunk_count: number
  lexical_count: number
  dense_count: number
  candidate_count: number
  source_count: number
  dense_unavailable: boolean
  hash_guard?: boolean
  reranked: boolean
}

export type PipelineStage = 'search' | 'process' | 'rag' | 'answer' | 'audit'
export type PipelineStatus = 'pending' | 'running' | 'done'

export interface PipelineStep {
  stage: PipelineStage
  label: string
  status: PipelineStatus
  duration_ms?: number
}

export interface Message {
  role: 'user' | 'assistant'
  content: string
  sources?: Source[]
  followUps?: string[]
  diagnostics?: { retrieval?: RetrievalReport; citation_audit?: CitationAudit; refusal?: boolean } | null
}

export interface Conversation {
  id: string
  share_id: string
  title: string
  created_at: string
  is_favorite: boolean
  messages?: Message[]
}

export interface SearchRequest {
  query: string
  conversation_id?: string
  retrieval_strategy?: RetrievalStrategy
}
