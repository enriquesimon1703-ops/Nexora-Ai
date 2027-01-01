"""Explicit, bounded public-web search and page reading for NEXORA.

No API key, cloud LLM, browser automation, or third-party Python package is used.
Network access happens only when the user explicitly enables web search or reads a URL.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from html.parser import HTMLParser
from urllib.error import URLError
from urllib.parse import parse_qs, quote_plus, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

TIMEOUT_SECONDS = 12
MAX_RESPONSE_BYTES = 1_000_000
MAX_TEXT_CHARS = 12_000
USER_AGENT = "NEXORA-Web/1.0 (+local user-requested search)"


class WebSearchError(ValueError):
    """A safe, user-displayable web lookup error."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _validate_public_url(url: str) -> str:
    if not isinstance(url, str) or len(url) > 2048:
        raise WebSearchError("La dirección web no es válida.")
    try:
        parsed = urlparse(url.strip())
        port = parsed.port
    except ValueError:
        raise WebSearchError("La dirección web no es válida.") from None
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password
            or (port is not None and port not in (80, 443))):
        raise WebSearchError("Solo se permiten direcciones HTTP/HTTPS públicas.")
    host = parsed.hostname.rstrip(".")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)}
    except OSError:
        raise WebSearchError("No se pudo resolver el dominio solicitado.") from None
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise WebSearchError("Por seguridad, NEXORA bloqueó una dirección de red privada o no pública.")
    return parsed.geturl()


def _request(url: str, accept: str = "text/html, text/plain") -> tuple[bytes, str]:
    safe_url = _validate_public_url(url)
    request = Request(safe_url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    opener = build_opener(_NoRedirect())
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            content_type = response.headers.get_content_type().lower()
            if content_type not in {"text/html", "text/plain", "application/xhtml+xml"}:
                raise WebSearchError("La página no devolvió contenido HTML o texto.")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise WebSearchError("La página supera el límite de lectura de NEXORA.")
            return raw, response.headers.get_content_charset() or "utf-8"
    except WebSearchError:
        raise
    except (OSError, URLError, TimeoutError):
        raise WebSearchError("No se pudo acceder a esa página. Puede estar bloqueada o no responder.") from None


class _SearchParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.current = None
        self.capture_snippet = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get("class") or "").split())
        if tag == "a" and "result__a" in classes and len(self.items) < 8:
            self.current = {"title": "", "url": attrs.get("href", ""), "snippet": ""}
        elif self.current is not None and "result__snippet" in classes:
            self.capture_snippet = True

    def handle_data(self, data):
        if self.current is None:
            return
        if self.capture_snippet:
            self.current["snippet"] += data
        elif self.current["url"]:
            self.current["title"] += data

    def handle_endtag(self, tag):
        if self.current is not None and tag == "a":
            self.current["title"] = " ".join(self.current["title"].split())
            self.items.append(self.current)
            self.current = None
        if tag in {"a", "div"}:
            self.capture_snippet = False


class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.title = []
        self.in_title = False
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = True
        if tag in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1
        if tag in {"p", "br", "div", "li", "h1", "h2", "h3", "section"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag in {"script", "style", "noscript", "svg"} and self.skip_depth:
            self.skip_depth -= 1
        if tag in {"p", "br", "div", "li", "h1", "h2", "h3", "section"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
        if not self.skip_depth:
            self.parts.append(data)


def search_web(query: str, limit: int = 5) -> list[dict[str, str]]:
    if not isinstance(query, str) or not query.strip() or len(query) > 500:
        raise WebSearchError("La búsqueda debe tener entre 1 y 500 caracteres.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 5:
        raise WebSearchError("El número de resultados no es válido.")
    raw, charset = _request("https://html.duckduckgo.com/html/?q=" + quote_plus(query.strip()))
    parser = _SearchParser()
    parser.feed(raw.decode(charset, errors="replace"))
    results = []
    for item in parser.items:
        href = item["url"]
        if href.startswith("//"):
            href = "https:" + href
        parsed = urlparse(href)
        if parsed.hostname and parsed.hostname.endswith("duckduckgo.com") and parsed.path == "/l/":
            href = parse_qs(parsed.query).get("uddg", [""])[0]
        try:
            href = _validate_public_url(href)
        except WebSearchError:
            continue
        if item["title"]:
            results.append({"title": item["title"][:240], "url": href,
                            "snippet": " ".join(item["snippet"].split())[:600]})
        if len(results) >= limit:
            break
    return results


def read_webpage(url: str) -> dict[str, str]:
    raw, charset = _request(_validate_public_url(url))
    parser = _TextParser()
    parser.feed(raw.decode(charset, errors="replace"))
    title = " ".join(" ".join(parser.title).split())[:240]
    text = re.sub(r"[ \t]+", " ", "".join(parser.parts))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return {"title": title, "url": url, "text": text[:MAX_TEXT_CHARS],
            "truncated": "true" if len(text) > MAX_TEXT_CHARS else "false"}
