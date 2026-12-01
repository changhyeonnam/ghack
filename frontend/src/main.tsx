import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import './styles.css'
import './print.css'
import App from './App.tsx'
import { ToastProvider } from './components/Toast.tsx'
import { adoptSharedWorkspace } from './api'
import { signOut } from './session'

// A shared demo link switches workspace; a session signed in to the previous one must not carry over.
if (adoptSharedWorkspace()) signOut()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <ToastProvider>
        <App />
      </ToastProvider>
    </BrowserRouter>
  </StrictMode>,
)
