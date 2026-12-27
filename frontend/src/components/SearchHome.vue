<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import type { RetrievalStrategy } from '../types'
import SearchBar from './SearchBar.vue'

const router = useRouter()
const strategy = ref<RetrievalStrategy>("hybrid")

function handleSearch(query: string) {
  router.push({ path: '/search', query: { q: query, strategy: strategy.value } })
}
</script>

<template>
  <div class="flex flex-col items-center justify-center min-h-[80vh] px-4">
    <div class="text-center mb-12">
      <div class="flex items-center justify-center gap-3 mb-4">
        <svg class="w-12 h-12 text-indigo-500" viewBox="0 0 32 32" fill="currentColor">
          <circle cx="16" cy="16" r="14" fill="#6366f1" />
          <text x="16" y="22" text-anchor="middle" fill="white" font-size="18" font-weight="bold">M</text>
        </svg>
      </div>
      <h1 class="text-5xl font-bold mb-3 bg-gradient-to-r from-indigo-400 via-purple-400 to-pink-400 bg-clip-text text-transparent">
        Me1ody
      </h1>
      <p class="text-lg text-gray-400">证据驱动的 AI 搜索 &middot; 比较混合检索与引用来源</p>
    </div>

    <SearchBar @search="handleSearch" />
    <div class="mt-4 inline-flex flex-wrap items-center justify-center gap-2 text-sm text-gray-400">
      <label for="home-retrieval-strategy">检索策略</label>
      <select id="home-retrieval-strategy" v-model="strategy"
        class="rounded-lg border border-gray-700 bg-gray-900 px-3 py-1.5 text-gray-200">
        <option value="hybrid">混合（推荐）</option>
        <option value="lexical">BM25 关键词</option>
        <option value="dense">向量检索</option>
      </select>
    </div>

    <div class="mt-10 flex flex-wrap gap-3 justify-center max-w-2xl">
      <button
        v-for="hint in [
          '什么是量子计算',
          'RAG 检索增强生成是什么',
          'Me1ody Demo 如何工作',
          'React Server Components 工作原理',
        ]"
        :key="hint"
        @click="handleSearch(hint)"
        class="px-4 py-2.5 rounded-full border border-gray-700/50 text-sm text-gray-400 hover:border-indigo-500/50 hover:text-indigo-400 hover:bg-indigo-500/5 transition-all"
      >
        {{ hint }}
      </button>
    </div>

    <div class="mt-16 text-center text-xs text-gray-600">
      <p>BM25 + 向量融合 · 正式模式使用 Tavily / DeepSeek；Demo 无外部 API</p>
    </div>
  </div>
</template>
