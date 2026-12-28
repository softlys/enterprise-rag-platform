# Web console implementation plan

## Boundaries

Expose a single same-origin web app. A thin Next.js route handler forwards a fixed set of browser requests to the configured API origin. The browser only sees an HttpOnly session cookie. FastAPI owns validation, authorization, knowledge base isolation, ingestion, retrieval and final answers. User documents and answers are always rendered as text.

## Work sequence

1. Set up Next.js, Tailwind, TypeScript, unit tests and the container build.
2. Build login and first administrator setup, knowledge base management, sharing and document workflows.
3. Add source-linked chat with streaming, retrieval diagnostics and experiment comparisons.
4. Test pure transformations, stream handling, authorization boundaries and a full Playwright journey with real uploads.
5. Check the production build and mobile layout and capture the documented views using the running API.
