/// <reference types="vite/client" />

// Only VITE_* values reach the bundle, and all of them are public by design (ARCHITECTURE §8).
interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
  readonly VITE_SUPABASE_URL?: string
  readonly VITE_SUPABASE_ANON_KEY?: string
  readonly VITE_ENABLE_GOOGLE?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
