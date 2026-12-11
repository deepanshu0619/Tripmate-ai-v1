/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_URL?: string;
  readonly VITE_PLANNER_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

declare module "world-atlas/land-110m.json" {
  const value: any;
  export default value;
}
