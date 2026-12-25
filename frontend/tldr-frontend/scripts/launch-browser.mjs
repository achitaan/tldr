import { chromium } from '@playwright/test'
import { existsSync } from 'node:fs'

const installed = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome',
  '/usr/bin/google-chrome-stable',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
]

/** Launch the configured browser, an installed one, or Playwright's own Chromium. */
export async function launchBrowser() {
  const executablePath = [process.env.TLDR_CHROMIUM_PATH, ...installed].filter(Boolean).find(path => existsSync(path))
  if (!executablePath && !existsSync(chromium.executablePath())) throw new Error('TLDR_NO_BROWSER')
  return chromium.launch({ headless: true, ...(executablePath ? { executablePath } : {}) })
}
