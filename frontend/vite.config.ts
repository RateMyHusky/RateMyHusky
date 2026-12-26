import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

// Puts the entry stylesheet inside index.html, so first paint doesn't wait on a second request.
// Lazy route chunks keep their own .css files.
const inlineEntryCss: Plugin = {
  name: 'inline-entry-css',
  apply: 'build',
  transformIndexHtml: {
    order: 'post',
    handler(html, { bundle }) {
      return html.replace(/<link rel="stylesheet"[^>]*href="\/([^"]+)"[^>]*>/, (_, file) => {
        const css = bundle![file]
        if (css.type !== 'asset') throw new Error(`${file} is not a stylesheet asset`)
        delete bundle![file]
        return `<style>${css.source}</style>`
      })
    },
  },
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react({
      babel: {
        plugins: [['babel-plugin-react-compiler']],
      },
    }),
    inlineEntryCss,
  ],
  server: {
    proxy: {
      '/api': {
        target: 'http://localhost:5001',
        changeOrigin: true,
      },
    },
  },
})
