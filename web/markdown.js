import { escape as e } from './ui.js'

function inline(raw) {
  const codes = []
  let text = e(raw).replace(/`([^`\n]+)`/g, (_, code) => {
    const idx = codes.length
    codes.push(`<code>${code}</code>`)
    return `\u0000C${idx}\u0000`
  })
  text = text.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g,
    (_, label, url) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`)
  text = text.replace(/\*\*([^*\n]+?)\*\*/g, '<strong>$1</strong>')
  text = text.replace(/~~([^~\n]+?)~~/g, '<del>$1</del>')
  text = text.replace(/(^|[\s(（【])\*([^\s*\n](?:[^*\n]*?[^\s*\n])?)\*(?=$|[\s.,!?;:）)】])/g, '$1<em>$2</em>')
  return text.replace(/\u0000C(\d+)\u0000/g, (_, idx) => codes[Number(idx)])
}

function splitRow(line) {
  let trimmed = line.trim()
  if (trimmed.startsWith('|')) trimmed = trimmed.slice(1)
  if (trimmed.endsWith('|')) trimmed = trimmed.slice(0, -1)
  return trimmed.split('|').map(cell => cell.trim())
}

function isTableSep(line) {
  const cells = splitRow(line)
  return cells.length >= 2 && cells.every(c => /^:?-{3,}:?$/.test(c))
}

/**
 * Render a safe Markdown subset (headings, lists, tables, code blocks, quotes,
 * bold/italic/code/http links). Raw HTML is always escaped before formatting.
 */
export function renderMarkdown(source) {
  const lines = String(source ?? '').replace(/\r\n?/g, '\n').split('\n')
  const out = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    if (!line.trim()) {
      i++
      continue
    }

    // Fenced code block
    if (/^```/.test(line.trim())) {
      const buf = []
      i++
      while (i < lines.length && !/^```\s*$/.test(lines[i].trim())) {
        buf.push(e(lines[i]))
        i++
      }
      if (i < lines.length) i++
      out.push(`<pre><code>${buf.join('\n')}</code></pre>`)
      continue
    }

    // GFM table
    if (line.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      const headers = splitRow(line)
      i += 2
      const rows = []
      while (i < lines.length && lines[i].trim() && lines[i].includes('|')) {
        rows.push(splitRow(lines[i]))
        i++
      }
      const head = headers.map(cell => `<th>${inline(cell)}</th>`).join('')
      const body = rows.map(row =>
        `<tr>${headers.map((_, col) => `<td>${inline(row[col] ?? '')}</td>`).join('')}</tr>`
      ).join('')
      out.push(`<div class="md-table"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`)
      continue
    }

    // Heading (# -> h3, ## -> h4, ###/#### -> h5 so document h1/h2 stay top-level)
    const heading = line.match(/^(#{1,4})\s+(.+)$/)
    if (heading) {
      const level = Math.min(5, heading[1].length + 2)
      out.push(`<h${level}>${inline(heading[2].trim())}</h${level}>`)
      i++
      continue
    }

    // Horizontal rule
    if (/^\s*(?:---+|\*\*\*+)\s*$/.test(line)) {
      out.push('<hr>')
      i++
      continue
    }

    // Blockquote
    if (/^\s*>\s?/.test(line)) {
      const buf = []
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        buf.push(inline(lines[i].replace(/^\s*>\s?/, '')))
        i++
      }
      out.push(`<blockquote>${buf.join('<br>')}</blockquote>`)
      continue
    }

    // Unordered list
    if (/^\s*[-*+]\s+/.test(line)) {
      const items = []
      while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
        items.push(`<li>${inline(lines[i].replace(/^\s*[-*+]\s+/, ''))}</li>`)
        i++
      }
      out.push(`<ul>${items.join('')}</ul>`)
      continue
    }

    // Ordered list
    if (/^\s*\d+\.\s+/.test(line)) {
      const items = []
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(`<li>${inline(lines[i].replace(/^\s*\d+\.\s+/, ''))}</li>`)
        i++
      }
      out.push(`<ol>${items.join('')}</ol>`)
      continue
    }

    // Paragraph (preserve soft line breaks inside a paragraph block)
    const para = []
    while (i < lines.length && lines[i].trim() &&
      !/^```/.test(lines[i].trim()) &&
      !/^#{1,4}\s+/.test(lines[i]) &&
      !/^\s*(?:---+|\*\*\*+)\s*$/.test(lines[i]) &&
      !/^\s*>\s?/.test(lines[i]) &&
      !/^\s*[-*+]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i]) &&
      !(lines[i].includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1]))) {
      para.push(inline(lines[i]))
      i++
    }
    out.push(`<p>${para.join('<br>')}</p>`)
  }
  return out.join('')
}
