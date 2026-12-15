import test from 'node:test'
import assert from 'node:assert/strict'
import { renderMarkdown } from '../web/markdown.js'
import { isImageAttachment, outcomeBadge } from '../web/ui.js'

test('renderMarkdown supports headings, formatting, lists, code blocks, quotes, and tables', () => {
  const input = [
    '# 实验对比',
    '',
    '加入 **校历** 后，使用 `seed=42` 测得 *明显* 改善，旧方案 ~~废弃~~。',
    '',
    '| 模型 | MAE (kWh) |',
    '| --- | --- |',
    '| 基线 | 100 |',
    '| 校历 | **94** |',
    '',
    '- 假期有效',
    '- 调休需复核',
    '',
    '1. 固定划分',
    '2. 跨年验证',
    '',
    '> 注意发布时间',
    '',
    '```python',
    'x = "**literal**" < 10',
    '```',
  ].join('\n')
  const html = renderMarkdown(input)
  assert.match(html, /<h3>实验对比<\/h3>/)
  assert.match(html, /<strong>校历<\/strong>/)
  assert.match(html, /<code>seed=42<\/code>/)
  assert.match(html, /<em>明显<\/em>/)
  assert.match(html, /<del>废弃<\/del>/)
  assert.match(html, /<div class="md-table"><table><thead><tr><th>模型<\/th><th>MAE \(kWh\)<\/th><\/tr><\/thead>/)
  assert.match(html, /<td><strong>94<\/strong><\/td>/)
  assert.match(html, /<ul><li>假期有效<\/li><li>调休需复核<\/li><\/ul>/)
  assert.match(html, /<ol><li>固定划分<\/li><li>跨年验证<\/li><\/ol>/)
  assert.match(html, /<blockquote>注意发布时间<\/blockquote>/)
  assert.match(html, /<pre><code>x = &quot;\*\*literal\*\*&quot; &lt; 10<\/code><\/pre>/)
})

test('renderMarkdown neutralizes HTML injection and unsafe link protocols', () => {
  const html = renderMarkdown('<script>alert(1)</script> [bad](javascript:alert(1)) [ok](https://example.org/a)')
  assert.doesNotMatch(html, /<script>|href\s*=\s*["']?javascript:/i)
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/)
  assert.match(html, /\[bad\]\(javascript:alert\(1\)\)/)
  assert.match(html, /<a href="https:\/\/example\.org\/a" target="_blank" rel="noopener noreferrer">ok<\/a>/)
})

test('isImageAttachment only allows local raster attachments and outcomeBadge hides empty', () => {
  const hash = 'a'.repeat(64)
  assert.equal(isImageAttachment({ url: `/api/files/${hash}`, filename: 'loss.png' }), true)
  assert.equal(isImageAttachment({ url: `/api/files/${hash}`, filename: 'plot.WEBP' }), true)
  assert.equal(isImageAttachment({ url: `/api/files/${hash}`, filename: 'bad.svg' }), false)
  assert.equal(isImageAttachment({ url: 'https://example.org/x.png', filename: 'x.png' }), false)
  assert.equal(outcomeBadge(''), '')
  assert.match(outcomeBadge('支持假设'), /支持假设/)
})
