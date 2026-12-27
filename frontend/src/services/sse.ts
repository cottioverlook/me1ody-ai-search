export interface SseFrame {
  event: string
  data: string
}

/**
 * Parse SSE incrementally. Event and data lines may arrive in different
 * network reads, CRLF may be split across packets, and UTF-8 is decoded by
 * the caller's streaming TextDecoder.
 */
export class SseParser {
  private buffer = ''
  private event = ''
  private data: string[] = []

  feed(chunk: string): SseFrame[] {
    this.buffer += chunk
    const frames: SseFrame[] = []
    let newline = this.buffer.indexOf('\n')
    while (newline !== -1) {
      const line = this.buffer.slice(0, newline).replace(/\r$/, '')
      this.buffer = this.buffer.slice(newline + 1)
      if (!line) {
        if (this.data.length) frames.push({ event: this.event || 'message', data: this.data.join('\n') })
        this.event = ''
        this.data = []
      } else if (!line.startsWith(':')) {
        const colon = line.indexOf(':')
        const field = colon < 0 ? line : line.slice(0, colon)
        const value = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
        if (field === 'event') this.event = value
        else if (field === 'data') this.data.push(value)
      }
      newline = this.buffer.indexOf('\n')
    }
    return frames
  }
}
