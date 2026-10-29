import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { BootLoader } from './components/shared/BootLoader'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
    {/* Startup screen over the first render; it removes itself once the app is ready */}
    <BootLoader />
  </StrictMode>,
)
