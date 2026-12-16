# Frontend README

The frontend is a Next.js 14 application that provides the chat and document workspace for the RAG Intelligence System. It lets users authenticate, upload PDFs, ask questions, select reasoning modes, inspect sources, manage notes, generate reports, view PDFs, and monitor metrics.

## Tech Stack

| Tool | Use |
| --- | --- |
| Next.js 14 | App Router, local development server, API rewrites. |
| React 18 | UI components and stateful interactions. |
| TypeScript | Typed API payloads, state, and components. |
| Tailwind CSS | Styling and design tokens. |
| Zustand | Global app state for user, chats, settings, files, notes, panels. |
| Axios | Backend API client. |
| React Dropzone | PDF drag-and-drop upload. |
| React Markdown + remark-gfm | Markdown answer/report rendering. |
| Lucide React | Icons. |
| Framer Motion | UI animation helpers. |
| React Hot Toast | Toast notifications. |

## Main Screens and Features

- Login/register gate before using the app.
- Main chat screen at `/`.
- Profile and RAG metrics page at `/profile`.
- Infrastructure monitoring hub at `/monitoring` (Grafana, Prometheus, MLflow links + Redis log viewer).
- Footer links on main chat and profile pages for external monitoring tools.
- Left sidebar with chat history, PDF upload, source list, upload progress, and document opening.
- Right panel with mode selector, metrics/explainability summary, source chunks, reasoning steps, notes, and report workspace access.
- Chat input with text, voice recording/transcription, PDF drop upload, suggestions, and ingestion blocking state.
- Document manager modal with uploaded file metadata, PDF view/download/delete, and tabbed PDF viewer.
- Notes modal and inline note creation.
- Reports and summaries workspace with PDF download.
- Settings, help, profile, and auth modals.
- English/French labels through `lib/i18n.ts`.

## Project Structure

| Path | Purpose |
| --- | --- |
| `app/layout.tsx` | Root document shell, global CSS, toast provider, metadata. |
| `app/page.tsx` | Main authenticated chat workspace. |
| `app/profile/page.tsx` | Profile stats and RAG metrics dashboard. |
| `app/monitoring/page.tsx` | External monitoring links and Redis log viewer. |
| `components/layout/MonitoringLinks.tsx` | Footer links to Grafana, Prometheus, MLflow, and Redis logs. |
| `components/chat/` | Chat input, message bubble, image strip. |
| `components/layout/` | Top navigation, left sidebar, right panel. |
| `components/panels/` | Document manager, metrics dashboard, report panel, session log viewer. |
| `components/ui/` | Auth, settings, help, notes, profile modals. |
| `lib/api.ts` | Typed Axios API client and backend endpoint wrappers. |
| `lib/store.ts` | Zustand store for user, chats, files, notes, modes, UI panels. |
| `lib/session.ts` | Session token storage and the session-expired event. |
| `lib/upload.ts` | Upload and ingestion tracking shared by the sidebar and chat input. |
| `lib/i18n.ts` | English/French translation dictionary and hook. |
| `styles/globals.css` | Tailwind layers and global styles. |
| `tailwind.config.js` | Theme tokens, colors, fonts, animations. |
| `next.config.js` | `/api/backend/:path*` rewrite to the FastAPI backend. |

## Environment

Create `frontend/.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
```

When set, `lib/api.ts` uses:

```text
${NEXT_PUBLIC_API_URL}/api/v1
```

When not set, it uses:

```text
/api/backend
```

`next.config.js` rewrites `/api/backend/:path*` to:

```text
http://localhost:8000/api/v1/:path*
```

This means local development works either through an explicit backend URL or through the Next.js proxy.

## Installation

From `frontend/`:

```powershell
npm install
```

Start the development server:

```powershell
npm run dev
```

Build for production:

```powershell
npm run build
```

Start a production build:

```powershell
npm run start
```

Default local URL:

```text
http://localhost:3000
```

## API Client

`lib/api.ts` centralizes all backend calls. It creates one Axios instance with:

- `baseURL` from `NEXT_PUBLIC_API_URL` or `/api/backend`.
- A 2-minute default timeout: 10 minutes for queries, 30 minutes for uploads.
- `Authorization: Bearer <token>`, using the session token returned by login/register (`rag_token` in `localStorage`, see `lib/session.ts`).
- A `401` from any endpoint except login ends the session and shows the login modal.
- Responses that arrive after the session changed are discarded.

Main API groups:

| Group | Functions |
| --- | --- |
| Query | `queryAPI` |
| Uploads | `uploadPDF`, `getUploadStatus`, `getAllUploadStates` |
| Files | `getFiles`, `deleteFile`, `fetchPdfBlobUrl`, `downloadAuthenticatedPdf` |
| Images | `getPdfImages`, `fetchImageBlobUrl` |
| Sources | `getSources`, `deleteSource` |
| Auth | `registerUser`, `loginUser`, `logoutUser`, `getProfile`, `updateProfile`, `changePassword` |
| Chats | `createChatBackend`, `getChats`, `getChatMessages`, `deleteChatBackend`, `clearSession` |
| Notes | `getNotes`, `createNote`, `updateNote`, `deleteNoteAPI` |
| Reports | `getReports` |
| Metrics | `getStats`, `getMetrics`, `getMetricsHistory`, `getSessionsHistory`, `explainWithLime` |
| Voice | `speechToText`, `textToSpeech` |
| Translation | `translateText` |
| Help | `getHelpOverview`, `submitTicket`, `getTickets` |

## State Management

`lib/store.ts` stores:

- Current user and persisted login profile.
- Chat list, active chat id, message history, and backend chat sync.
- Mode settings: `classic`, `agentic`, `auto`, `fast`, `research`, `analysis`, `cegid`.
- Language settings: `en` and `fr`.
- Source list and active source.
- Uploaded file metadata.
- Upload progress by filename.
- Notes.
- UI panel/modal state.
- Active PDF being viewed.

Important behavior:

- `login` stores the token and profile. `logout` revokes the token on the server and clears all user data.
- A stored profile without a token counts as signed out.
- `loadUserChats` loads backend chats after login.
- `createChat` creates local state immediately and then attempts backend creation.
- `setActiveChat` switches chat and fetches backend messages.
- Upload state blocks querying while files are uploading or processing.

## User Flow

1. User opens `/`.
2. If no user is stored, `AuthModal` is shown and cannot be closed.
3. Login/register stores the returned user profile in Zustand and `localStorage`.
4. App loads chats and sources for the user.
5. User uploads PDFs from the sidebar or chat input.
6. Frontend shows upload/processing progress and refreshes files/sources.
7. User asks a question.
8. `queryAPI` sends the query, selected mode, and active chat id as `session_id`.
9. Assistant response is added to chat with chunks, steps, metrics, request id, and latency metadata.
10. Follow-up suggestions are requested and displayed.

## Query Modes in the UI

| UI label | Backend mode | Description |
| --- | --- | --- |
| Auto | `auto` | Backend selects the best route. |
| Fast | `fast` | Lower-latency classic answer. |
| Accurate | `classic` | Balanced retrieve/rerank/generate flow. |
| Cegid Expert | `cegid` | Optional fine-tuned Cegid route. |
| Deep Think | `agentic` | Multi-step reasoning. |
| Research | `research` | Exhaustive multi-query search. |
| Analysis | `analysis` | Cross-document synthesis. |

## Styling

Styling is Tailwind-based:

- Global styles live in `styles/globals.css`.
- Theme values live in `tailwind.config.js`.
- Components mostly use utility classes.
- Icons are from `lucide-react`.
- Toast styling is configured in `app/layout.tsx`.

The UI is optimized as a document/chat workspace rather than a landing page: dense sidebars, compact panels, and quick access to sources, metrics, notes, and reports.

## PDF Handling

The document panel cannot directly iframe protected backend URLs because the iframe cannot send auth headers. Instead:

1. `fetchPdfBlobUrl(filename)` downloads the PDF through Axios with auth.
2. The frontend creates a browser `blob:` URL.
3. The iframe displays the blob URL.
4. The URL is revoked when the viewed PDF changes or the panel closes.

Downloads use the same authenticated Axios flow through `downloadAuthenticatedPdf`. Extracted images also require auth: use `components/ui/AuthImage.tsx`, not a plain `<img>`.

## Scripts

| Script | Command | Description |
| --- | --- | --- |
| `dev` | `next dev -p 3000` | Start local dev server. |
| `build` | `next build` | Create production build. |
| `start` | `next start` | Serve production build. |

There is currently no dedicated lint or test script in `package.json`.

## Troubleshooting

| Problem | Check |
| --- | --- |
| Login works but later requests get `401` | The session expired or was revoked. Log in again. |
| App cannot reach backend | Confirm backend is running at `http://localhost:8000` and `NEXT_PUBLIC_API_URL` matches. |
| Upload progress never completes | Check backend ingestion logs and `/api/v1/upload/status/{filename}`. |
| PDF viewer is blank | Confirm the file exists, the user owns it, and the authenticated blob request succeeds. |
| Query button is disabled | A file is still uploading or processing. Wait for upload progress to clear. |
| Voice transcription fails | Browser microphone permission may be denied, or backend `OPENAI_API_KEY` may be missing. |
| Metrics page is empty | Ask a few questions first; metrics are generated by backend query execution. |

## Production Notes

- The session token is in `localStorage`, readable by any script on the page. Prefer an `HttpOnly` cookie for a public deployment.
- `npm run dev` and `npm run start` listen on `127.0.0.1` only, because Next.js 14 has unpatched advisories. Upgrade to a supported major version before exposing the app.
- Configure CORS and `NEXT_PUBLIC_API_URL` for the deployed domains.
- Serve over HTTPS if microphone, auth, or sensitive documents are used.
- Add frontend tests for login, upload, chat, document manager, and report flows.
- Consider adding a lint script to `package.json` for CI.


## Scripts

| Command | What it does |
| --- | --- |
| `npm run dev` / `npm start` | Dev or production server on `127.0.0.1:3000` |
| `npm run build` | Production build (Next.js 16, Turbopack) |
| `npm run typecheck` | Generates route types (`next typegen`), then `tsc --noEmit` |
| `npm run lint` | ESLint 9 flat config (`eslint.config.mjs`); fails on errors only |
| `npm test` | Vitest + Testing Library (`tests/`) |

## Streaming answers

Answers stream from `POST /api/v1/query/stream` (server-sent events read with
`fetch`, see `lib/stream.ts`). If that endpoint is missing (404/405) or the
stream fails before the first token, the app falls back to `POST /query`.
**Stop** (or Esc in the question box) cancels an answer in progress.

Through the Next.js proxy (`/api/backend`, used when `NEXT_PUBLIC_API_URL` is
not set), `next start` gzips responses and gzip buffers the whole stream. The
backend must therefore send `Cache-Control: no-cache, no-transform` on the
event stream; with it, tokens pass through as they are generated. Setting
`NEXT_PUBLIC_API_URL` makes the browser call the backend directly instead.
