/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Public address of the AMDA API, e.g. https://amda-api.onrender.com/api/v1 (unset in local development) */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
