/** Fixed-time capture of the production scene, streamed to FFmpeg without playback. */
import { chromium } from '@playwright/test'
import { createServer } from 'node:http'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { resolve, extname, sep, dirname } from 'node:path'
import { spawn } from 'node:child_process'
import { once } from 'node:events'

const input = JSON.parse(await readFile(process.argv[2], 'utf8'))
const dist = resolve(input.dist)
const mime = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf', '.svg': 'image/svg+xml' }
const server = createServer(async (req, res) => {
  try {
    const path = resolve(dist, '.' + decodeURIComponent(new URL(req.url, 'http://localhost').pathname))
    if (path !== dist && !path.startsWith(dist + sep)) { res.writeHead(403).end(); return }
    const file = path === dist || path === dist + sep ? resolve(dist, 'index.html') : path
    res.setHeader('Content-Type', mime[extname(file)] || 'application/octet-stream')
    res.end(await readFile(file))
  } catch { res.writeHead(404).end() }
})
server.listen(0, '127.0.0.1')
await once(server, 'listening')
const origin = `http://127.0.0.1:${server.address().port}`
let browser, encoder
try {
  // Use the installed desktop Chrome if Chromium has not been installed separately.
  const candidates = [process.env.TLDR_CHROMIUM_PATH, 'C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].filter(Boolean)
  const executablePath = candidates.find(path => existsSync(path))
  browser = await chromium.launch({ headless: true, ...(executablePath ? { executablePath } : {}) })
  const context = await browser.newContext({ viewport: { width: input.width, height: input.height }, deviceScaleFactor: 1, serviceWorkers: 'block' })
  await context.route('**/*', route => route.request().url().startsWith(origin + '/') ? route.continue() : route.abort())
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto(origin + '/?render=1')
  await page.waitForFunction(() => typeof window.tldrRender === 'function')
  await page.evaluate(() => document.fonts.ready)
  encoder = spawn(input.ffmpeg, ['-y', '-v', 'error', '-f', 'image2pipe', '-framerate', String(input.fps), '-i', 'pipe:0', '-i', input.audio, '-i', input.captions,
    '-map', '0:v', '-map', '1:a', '-map', '2:s', '-c:v', 'libx264', '-preset', 'fast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-c:s', 'mov_text',
    '-t', String(input.manifest.duration_seconds), '-movflags', '+faststart', input.output], { stdio: ['pipe', 'ignore', 'pipe'], windowsHide: true })
  let encoderError = ''
  encoder.stderr.on('data', data => { encoderError = (encoderError + data).slice(-6000) })
  const exit = once(encoder, 'exit')
  encoder.stdin.on('error', () => {})
  const count = Math.ceil(input.manifest.duration_seconds * input.fps)
  const evidence = []
  const frameFolder = resolve(dirname(input.evidence), 'frames')
  await mkdir(frameFolder, { recursive: true })
  for (let frame = 0; frame < count; frame++) {
    const time = frame / input.fps
    const state = await page.evaluate(payload => window.tldrRender(payload), frame === 0 ? { definition: input.definition, manifest: input.manifest, time } : { time })
    const checkpoint = frame === 0 || frame === count - 1 || input.manifest.segments.some(segment => Math.abs(segment.start_seconds - time) < 1 / input.fps)
    if (checkpoint) evidence.push({ frame, time, state })
    const pixels = await page.screenshot({ type: 'png' })
    if (checkpoint) await writeFile(resolve(frameFolder, `frame-${String(frame).padStart(5, '0')}.png`), pixels)
    if (frame % 300 === 0) await writeFile(resolve(dirname(input.evidence), 'progress.json'), JSON.stringify({ frame, total: count }))
    if (!encoder.stdin.write(pixels)) await once(encoder.stdin, 'drain')
    if (errors.length) throw new Error(errors.join('\n'))
  }
  encoder.stdin.end()
  const [code] = await exit
  if (code !== 0) throw new Error('FFmpeg capture failed: ' + encoderError)
  await writeFile(input.evidence, JSON.stringify({ frames: count, fps: input.fps, browser: browser.version(), node: process.version, external_resources: 'blocked', evidence }, null, 2))
  process.stdout.write(JSON.stringify({ frames: count, output: input.output }) + '\n')
} finally {
  encoder?.stdin.destroy()
  if (encoder && encoder.exitCode === null) encoder.kill()
  await browser?.close()
  server.close()
}
