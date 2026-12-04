import { katex } from '@mdit/plugin-katex'
import DOMPurify from 'dompurify'
import MarkdownIt from 'markdown-it'

const markdown = new MarkdownIt({ html: false, linkify: false })
  .disable('image')
  .use(katex, {
    output: 'mathml',
    trust: false,
    throwOnError: false,
    maxExpand: 100,
    maxSize: 20,
    logger: () => 'error' as const,
  })

markdown.validateLink = url => /^(?:https?:\/\/|mailto:|#)/i.test(url)
const defaultLink = markdown.renderer.rules.link_open
markdown.renderer.rules.link_open = (tokens, index, options, env, renderer) => {
  tokens[index]?.attrSet('rel', 'noopener noreferrer')
  return defaultLink?.(tokens, index, options, env, renderer) ?? renderer.renderToken(tokens, index, options)
}

export function renderMarkdown(value: string, inline: boolean, allowLinks = true) {
  const markup = inline ? markdown.renderInline(value) : markdown.render(value)
  return DOMPurify.sanitize(markup, {
    USE_PROFILES: { html: true, mathMl: true },
    FORBID_TAGS: ['img', 'video', 'audio', 'source', 'form', 'input', ...(inline || !allowLinks ? ['a'] : [])],
    FORBID_ATTR: ['style', 'src', 'srcset', 'xlink:href'],
  })
}
