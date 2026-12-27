<script setup lang="ts">
import { computed, watch, nextTick, ref } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import hljs from 'highlight.js/lib/core'
import bash from 'highlight.js/lib/languages/bash'
import css from 'highlight.js/lib/languages/css'
import java from 'highlight.js/lib/languages/java'
import javascript from 'highlight.js/lib/languages/javascript'
import json from 'highlight.js/lib/languages/json'
import python from 'highlight.js/lib/languages/python'
import sql from 'highlight.js/lib/languages/sql'
import typescript from 'highlight.js/lib/languages/typescript'
import xml from 'highlight.js/lib/languages/xml'
import type { Source } from '../types'

hljs.registerLanguage('bash', bash)
hljs.registerLanguage('css', css)
hljs.registerLanguage('java', java)
hljs.registerLanguage('javascript', javascript)
hljs.registerLanguage('json', json)
hljs.registerLanguage('python', python)
hljs.registerLanguage('sql', sql)
hljs.registerLanguage('typescript', typescript)
hljs.registerLanguage('xml', xml)

const props = defineProps<{
  content: string
  sources: Source[]
  isStreaming: boolean
}>()

const containerRef = ref<HTMLElement | null>(null)

const renderedHtml = computed(() => {
  if (!props.content) return ''
  const raw = marked.parse(props.content, { gfm: true, breaks: true }) as string
  return DOMPurify.sanitize(raw)
})

function safeCitationUrl(value: string): string {
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) ? url.toString() : '#'
  } catch {
    return '#'
  }
}

const processedHtml = computed(() => {
  if (!renderedHtml.value || !props.sources.length) return renderedHtml.value
  const doc = new DOMParser().parseFromString(renderedHtml.value, 'text/html')
  const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT)
  const eligible: Text[] = []
  while (walker.nextNode()) {
    const node = walker.currentNode as Text
    if (!node.parentElement?.closest('a, pre, code') && /\[\d{1,6}\]/.test(node.data)) eligible.push(node)
  }
  for (const node of eligible) {
    const fragment = doc.createDocumentFragment()
    let position = 0
    for (const match of node.data.matchAll(/\[(\d{1,6})\]/g)) {
      const index = match.index!
      fragment.append(doc.createTextNode(node.data.slice(position, index)))
      const source = props.sources[Number(match[1]) - 1]
      const link = doc.createElement(source ? 'a' : 'span')
      link.className = 'citation-link'
      link.textContent = match[0]
      if (source && link instanceof HTMLAnchorElement) {
        link.href = safeCitationUrl(source.url)
        link.target = '_blank'
        link.rel = 'noopener noreferrer'
        link.title = source.title
      }
      fragment.append(link)
      position = index + match[0].length
    }
    fragment.append(doc.createTextNode(node.data.slice(position)))
    node.parentNode?.replaceChild(fragment, node)
  }
  return DOMPurify.sanitize(doc.body.innerHTML)
})

watch(processedHtml, () => {
  nextTick(() => {
    if (containerRef.value) {
      containerRef.value.querySelectorAll('pre code').forEach((block) => {
        hljs.highlightElement(block as HTMLElement)
      })
    }
  })
})
</script>

<template>
  <div ref="containerRef" class="prose-answer" :class="{ 'streaming-cursor': isStreaming }">
    <div v-html="processedHtml"></div>
  </div>
</template>
