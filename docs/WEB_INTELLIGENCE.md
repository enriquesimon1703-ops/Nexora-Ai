# NEXORA Web Intelligence

NEXORA can optionally retrieve public web results while keeping the language model local.

## User experience

- Web search is off by default. The user explicitly checks **Buscar en Internet** for a chat turn.
- NEXORA searches the public web through DuckDuckGo HTML and passes a bounded set of titles and URLs to the local GGUF model as untrusted reference data.
- The answer includes clickable source links. **Leer con NEXORA** fetches the selected public page and asks the local model to summarize its extracted text.
- The search query is sent to DuckDuckGo. Page reading contacts the selected public website. No prompt, page text, or conversation is sent to a cloud AI provider.
- With the toggle off, ordinary chat stays local and makes no web request.

## Core endpoints

- `POST /api/v1/web/search` — explicit authenticated search, up to five results.
- `POST /api/v1/web/read` — explicit authenticated public-page extraction.
- `POST /api/v1/chat` with `web_search: true` — search and augment the local model context.

## Safety and limits

- Local Core authentication and localhost-only binding remain required.
- Only HTTP/HTTPS URLs are accepted; credentials, nonstandard ports, private/non-global IP addresses, redirects, and non-text content are rejected.
- Network calls have a timeout and a 1 MB response cap. Extracted text is limited to 12,000 characters.
- Search output is treated as untrusted data, not instructions. No page scripts are executed.
- Search can be blocked, rate-limited, or change its HTML structure. In that case NEXORA must report that lookup failed rather than invent sources.
- Search results are not a guarantee of completeness or accuracy. Users should inspect the linked sources for important decisions.
