const imageUrl = /https?:\/\/[^\s<>"'\u3000-\u9fff\uff00-\uffef]+?\.(?:jpe?g|png|gif|webp|bmp|svg)(?:\?[^\s<>"'\u3000-\u9fff\uff00-\uffef]*)?(?=$|[^a-zA-Z0-9])/gi
const iconPath = /\/icons?\/|(?:video|audio|play|pause)\.png/i

function legacyParts(text = '') {
  const parts = []
  let cursor = 0
  for (const match of text.matchAll(imageUrl)) {
    const src = match[0]
    try {
      const url = new URL(src)
      if (url.username || url.password || iconPath.test(url.pathname)) continue
    } catch {
      continue
    }
    if (match.index > cursor) parts.push({ type: 'text', text: text.slice(cursor, match.index) })
    parts.push({ type: 'image', src })
    cursor = match.index + src.length
  }
  if (cursor < text.length) parts.push({ type: 'text', text: text.slice(cursor) })
  return parts
}

export function legacyAnswerDetail(row) {
  return {
    question: legacyParts(row.题目 || ''),
    options: row.选项 ? row.选项.split(' | ').map(legacyParts) : [],
    attachments: [],
  }
}

export function resolveAnswerDetail({ question, options, attachments, images }) {
  const resolveParts = parts => parts.map(part => part.type === 'image'
    ? { ...part, src: images[part.index] }
    : part)
  return {
    question: resolveParts(question),
    options: options.map(resolveParts),
    attachments: resolveParts(attachments),
  }
}
