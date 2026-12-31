/** Lightweight Web Audio API engine for instant studio playback and live playhead tracking. */

export class StudioAudioPlayer {
  private ctx: AudioContext | null = null
  private source: AudioBufferSourceNode | null = null
  private buffer: AudioBuffer | null = null
  private startTime = 0
  private playing = false
  private looping = false
  private rafId: number | null = null
  private onProgress?: (progress: number, isPlaying: boolean) => void

  private ensureContext(): AudioContext {
    if (!this.ctx) {
      this.ctx = new AudioContext()
    }
    if (this.ctx.state === 'suspended') {
      void this.ctx.resume()
    }
    return this.ctx
  }

  async playUrl(
    url: string,
    loop = false,
    onProgress?: (progress: number, isPlaying: boolean) => void,
  ): Promise<void> {
    this.stop()
    const ctx = this.ensureContext()
    const resp = await fetch(url)
    const arrBuf = await resp.arrayBuffer()
    this.buffer = await ctx.decodeAudioData(arrBuf)
    this.looping = loop
    this.onProgress = onProgress

    const src = ctx.createBufferSource()
    src.buffer = this.buffer
    src.loop = loop
    src.connect(ctx.destination)

    this.source = src
    this.startTime = ctx.currentTime
    this.playing = true

    src.onended = () => {
      if (this.source === src) {
        this.playing = false
        this.source = null
        if (this.rafId !== null) {
          cancelAnimationFrame(this.rafId)
          this.rafId = null
        }
        this.onProgress?.(0, false)
      }
    }

    src.start(0)
    this.tick()
  }

  private tick = () => {
    if (!this.playing || !this.ctx || !this.buffer) return
    const dur = Math.max(0.001, this.buffer.duration)
    const elapsed = this.ctx.currentTime - this.startTime
    const prog = this.looping ? (elapsed % dur) / dur : Math.min(1, elapsed / dur)
    this.onProgress?.(prog, true)
    this.rafId = requestAnimationFrame(this.tick)
  }

  stop(): void {
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId)
      this.rafId = null
    }
    if (this.source) {
      try {
        this.source.onended = null
        this.source.stop()
      } catch {
        // ignore
      }
      this.source.disconnect()
      this.source = null
    }
    this.playing = false
    this.onProgress?.(0, false)
  }
}
