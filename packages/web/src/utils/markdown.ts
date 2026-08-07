import MarkdownIt from 'markdown-it'
import hljs from 'markdown-it-highlightjs'

const md = new MarkdownIt({ html: false, linkify: true, typographer: true })
  .use(hljs, { auto: true })

const mdKnowledge = new MarkdownIt({ html: false, linkify: true, typographer: true, breaks: true })
  .use(hljs, { auto: true })

// Mark mermaid blocks in knowledge renderer too
const defaultFenceKnowledge = mdKnowledge.renderer.rules.fence!
mdKnowledge.renderer.rules.fence = (tokens, idx, options, env, self) => {
  const token = tokens[idx]
  if (token.info.trim() === 'mermaid') {
    const code = token.content.trim()
    return `<pre class="mermaid-block" data-code="${encodeURIComponent(code)}"></pre>`
  }
  return defaultFenceKnowledge(tokens, idx, options, env, self)
}

// Mark mermaid blocks for the MessageBubble component to detect
const defaultFence = md.renderer.rules.fence!
md.renderer.rules.fence = (tokens, idx, options, env, self) => {
  const token = tokens[idx]
  if (token.info.trim() === 'mermaid') {
    const code = token.content.trim()
    return `<pre class="mermaid-block" data-code="${encodeURIComponent(code)}"></pre>`
  }
  return defaultFence(tokens, idx, options, env, self)
}

export function renderMarkdown(src: string): string {
  return md.render(src)
}

// Render [[slug]] cross-links
export function renderKnowledgeMarkdown(src: string, onSlugClick?: (slug: string) => void): string {
  // Unescape literal escape sequences that may come from serialized strings
  const unescaped = src
    .replace(/\\n/g, '\n')
    .replace(/\\t/g, '\t')
    .replace(/\\\\/g, '\\')

  function escapeAttr(s: string): string {
    return s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  }
  const withLinks = unescaped.replace(/\[\[([^\]]+)\]\]/g, (_, slug: string) =>
    `<a class="knowledge-link" data-slug="${escapeAttr(slug)}" href="#">${escapeAttr(slug)}</a>`,
  )
  void onSlugClick // handled by click delegation in component
  return mdKnowledge.render(withLinks)
}
