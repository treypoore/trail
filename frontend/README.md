# Trail frontend

React 19 + Vite + TypeScript (strict), Tailwind v4, shadcn/ui, TanStack Query, React Router.

```bash
npm install
npm start            # alias for `vite` (dev server on :5173)
npm run build        # type-check (tsc -b) + production build
npm run lint         # eslint (bans dangerouslySetInnerHTML / innerHTML)
npm run typecheck    # tsc -b across app, tests and node configs
npm test             # vitest run
npm run e2e          # playwright (chromium) at 1280px and 390px; needs the API on :8000
npm run gen:api      # regenerate src/api/schema.d.ts from the running API's /openapi.json
```

Config: only `VITE_*` values reach the bundle, and they are public by design. Put them in
`frontend/.env.local` (names are listed in the root `.env.example`). API types are generated, never
hand-written. Tailwind v4 is configured in `src/index.css` (`@theme`), so there's no
`tailwind.config.ts`.
