import { defineConfig } from '@playwright/test'

const baseURL='http://127.0.0.1:18721'
const python = process.env.BTL_PYTHON || 'python'

export default defineConfig({
  testDir:'./e2e',
  workers:1,
  timeout:45000,
  expect:{timeout:15000},
  reporter:'list',
  use:{
    browserName:'chromium',
    viewport:{width:1440,height:980},
    locale:'zh-CN',
    reducedMotion:'reduce',
    baseURL,
    launchOptions:process.env.BTL_CHROME ? {executablePath:process.env.BTL_CHROME} : {},
    screenshot:'only-on-failure',
    trace:'retain-on-failure',
  },
  webServer:{
    command:'"'+python+'" scripts/ui_server.py',
    cwd:'..',
    url:baseURL+'/api/health',
    reuseExistingServer:false,
    timeout:60000,
    gracefulShutdown:{signal:'SIGINT',timeout:5000},
  },
})
