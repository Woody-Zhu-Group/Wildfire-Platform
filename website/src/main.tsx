import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import './index.css'
import { applyTheme, readStoredTheme } from './theme.ts'

applyTheme(readStoredTheme())

const root = ReactDOM.createRoot(document.getElementById('root')!)
// GitHub Pages cannot send a frame-ancestors response header.
if (import.meta.env.VITE_PAGES_GATEWAY && window.top !== window.self) throw new Error("Open Wildfire directly")
if (import.meta.env.VITE_ACCOUNTS === 'on') {
  import('./access/accountsApi.ts').then(api => api.finishPagesLogin()).then(() => import('./access/AccountsRoot.tsx')).then(({ AccountsRoot }) => root.render(
    <React.StrictMode>
      <AccountsRoot />
    </React.StrictMode>,
  ))
} else {
  root.render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  )
}
