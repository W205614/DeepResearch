<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, useId, watch } from 'vue'

// The parent supplies the existing sanitized report. Only reading aids are added;
// report text, citations and the exported Markdown remain untouched.
import type { ClaimLink, Source } from './api'

const props = defineProps<{ html: string; sources:Source[]; claims?:ClaimLink[] }>()
const emit = defineEmits<{ inspect: [id: string]; claim: [id:string] }>()
const prefix = useId().replace(/[^a-zA-Z0-9-]/g, '')
const contents = ref<HTMLDetailsElement | null>(null)
const reader = ref<HTMLElement | null>(null)
let resizeObserver: ResizeObserver | undefined
const documentView = computed(() => {
  const template = document.createElement('template')
  template.innerHTML = props.html
  const headings = Array.from(template.content.querySelectorAll('h2, h3')).map((heading, index) => {
    if (!heading.id) heading.id = `report-${prefix}-${index}`
    heading.setAttribute('tabindex', '-1')
    return { id: heading.id, text: heading.textContent || '', nested: heading.tagName === 'H3' }
  })
  const claims = new Map(props.claims?.map(claim => [claim.text.replace(/\s+/g, ' ').trim(), claim.id]))
  for (const paragraph of template.content.querySelectorAll('p')) {
    const text = (paragraph.textContent || '').replace(/(?:\s*\[[WLI]-[^\]]+\])+\s*$/, '').replace(/\s+/g, ' ').trim()
    const id = claims.get(text)
    if (!id) continue
    paragraph.dataset.verifiedClaim = id
    paragraph.tabIndex = -1
    const button = document.createElement('button')
    button.className = 'text-button claim-source-button'
    button.type = 'button'
    button.dataset.claimSource = id
    button.textContent = '核对这条结论'
    paragraph.append(' ', button)
  }
  const sources = new Map(props.sources.map(item => [item.id, item.title]))
  const walker = document.createTreeWalker(template.content, NodeFilter.SHOW_TEXT)
  const markers: Text[] = []
  while (walker.nextNode()) {
    const node = walker.currentNode as Text
    if (node.data.includes('[') && !node.parentElement?.closest('a,button,pre,code')) markers.push(node)
  }
  for (const node of markers) {
    const parts = document.createDocumentFragment()
    let offset = 0
    for (const match of node.data.matchAll(/\[([WLI]-[a-f0-9]+)\]/g)) {
      const id = match[1]
      if (!sources.has(id)) continue
      const button = document.createElement('button')
      button.type = 'button'
      button.className = 'citation'
      button.dataset.citation = id
      button.textContent = match[0]
      button.title = '查看原文 · ' + sources.get(id)
      parts.append(node.data.slice(offset, match.index), button)
      offset = match.index + match[0].length
    }
    if (offset) {
      parts.append(node.data.slice(offset))
      node.replaceWith(parts)
    }
  }
  template.content.querySelectorAll('table').forEach(table => {
    const wrapper = document.createElement('div')
    wrapper.className = 'report-table'
    wrapper.tabIndex = 0
    wrapper.setAttribute('role', 'region')
    wrapper.setAttribute('aria-label', '报告表格，可横向滚动')
    table.replaceWith(wrapper)
    wrapper.append(table)
  })
  template.content.querySelectorAll('pre').forEach(block => {
    block.tabIndex = 0
    block.setAttribute('aria-label', '代码或原文，可横向滚动')
  })
  return { html: template.innerHTML, headings }
})

function markWideTables() {
  reader.value?.querySelectorAll<HTMLElement>('.report-table').forEach(table => {
    table.classList.toggle('is-wide', table.scrollWidth > table.clientWidth)
  })
}
onMounted(() => {
  resizeObserver = new ResizeObserver(markWideTables)
  if (reader.value) resizeObserver.observe(reader.value)
  markWideTables()
})
watch(documentView, markWideTables, { flush: 'post' })
onUnmounted(() => resizeObserver?.disconnect())

function focusClaim(id:string) {
  const paragraph = Array.from(reader.value?.querySelectorAll<HTMLElement>('[data-verified-claim]') || [])
    .find(element => element.dataset.verifiedClaim === id)
  if (!paragraph) return false
  paragraph.focus({ preventScroll: true })
  paragraph.scrollIntoView({ block: 'center' })
  return true
}
defineExpose({ focusClaim })

function inspect(event:MouseEvent) {
  const button = (event.target as HTMLElement).closest<HTMLElement>('button')
  if (button?.dataset.claimSource) emit('claim', button.dataset.claimSource)
  else if (button?.dataset.citation) emit('inspect', button.dataset.citation)
}

function jump(index: number) {
  // Scope by position so pre-existing or repeated author IDs cannot send the
  // reader to a different report. Preserve author IDs for existing report links.
  const heading = reader.value?.querySelectorAll<HTMLElement>('.markdown h2, .markdown h3')[index]
  if (!heading) return
  if (contents.value) contents.value.open = false
  heading.focus({ preventScroll: true })
  heading.scrollIntoView({ block: 'start' })
}
</script>

<template>
  <div ref="reader" class="report-reader">
    <details v-if="documentView.headings.length >= 3" ref="contents" class="report-contents">
      <summary>报告目录 <span>{{ documentView.headings.length }} 节 · 跳转阅读</span></summary>
      <nav aria-label="报告目录">
        <a v-for="(heading, index) in documentView.headings" :key="`${heading.id}-${index}`" :href="`#${encodeURIComponent(heading.id)}`"
          :class="{ nested: heading.nested }" @click.prevent="jump(index)">{{ heading.text }}</a>
      </nav>
    </details>
    <div class="markdown" v-html="documentView.html" @click="inspect"></div>
  </div>
</template>
