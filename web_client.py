"""Lit les pages publiques et les résultats HTML des moteurs de recherche."""

import asyncio
import base64
import binascii
import codecs
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

import httpx


_HEADERS = {
    "User-Agent": "Anna (local desktop assistant)",
    "Accept": "text/html, application/xhtml+xml, text/plain",
    "Accept-Encoding": "identity",
}
_MAX_BYTES = 2 * 1024 * 1024
_MAX_REDIRECTS = 4
_TIMEOUT_SECONDS = 8
_CONTENT_TYPES = {"text/html", "application/xhtml+xml", "text/plain"}
_DDG_URL = "https://html.duckduckgo.com/html/"
_BING_URL = "https://www.bing.com/search"


class WebReadError(Exception):
    """Erreur de lecture pouvant être expliquée à l'utilisateur."""


@dataclass(frozen=True)
class SearchHit:
    title: str
    url: str
    snippet: str


@dataclass(frozen=True)
class WebPage:
    title: str
    url: str
    text: str
    truncated: bool


def web_url(value: str) -> httpx.URL:
    """Normalise une adresse HTTP(S) et rejette les URL à identifiants ou ports atypiques."""
    if value.lower().startswith("www."):
        value = "https://" + value
    if len(value) > 2048 or "\\" in value or any(ch.isspace() or ord(ch) < 32 for ch in value):
        raise WebReadError("L'adresse web est invalide.")
    try:
        parts = urlsplit(value)
        default_port = {"http": 80, "https": 443}.get(parts.scheme)
        if (not default_port or not parts.hostname or parts.username is not None
                or parts.port not in (None, default_port)):
            raise WebReadError("Anna peut lire les adresses publiques HTTP et HTTPS sans identifiants.")
        return httpx.URL(value).copy_with(fragment=None)
    except (ValueError, httpx.InvalidURL) as exc:
        raise WebReadError("L'adresse web est invalide.") from exc


async def _public_addresses(url: httpx.URL) -> list[str]:
    host = url.raw_host.decode("ascii")
    port = url.port or (443 if url.scheme == "https" else 80)
    try:
        records = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebReadError("Le domaine de la page est introuvable.") from exc
    addresses = {ipaddress.ip_address(record[4][0]) for record in records}
    if not addresses or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in addresses):
        raise WebReadError("Cette adresse se trouve hors du Web public.")
    return [str(ip) for ip in sorted(addresses, key=lambda ip: (ip.version, int(ip)))]


@dataclass(frozen=True)
class _Document:
    url: httpx.URL
    content: bytes
    content_type: str
    encoding: str | None
    truncated: bool


class WebClient:
    def __init__(self, client: httpx.AsyncClient):
        self._client = client

    async def _send(self, url: httpx.URL, form: dict[str, str] | None) -> httpx.Response:
        # Chaque connexion utilise l'IP vérifiée, avec le nom original pour le certificat TLS.
        for address in await _public_addresses(url):
            request = httpx.Request(
                "POST" if form is not None else "GET", url.copy_with(host=address), data=form,
                headers={**_HEADERS, "Host": url.netloc.decode("ascii")},
                extensions={"sni_hostname": url.raw_host.decode("ascii")},
            )
            try:
                return await self._client.send(request, stream=True, follow_redirects=False)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                continue
        raise WebReadError("Impossible de joindre le site.")

    async def _download(self, url: httpx.URL, form: dict[str, str] | None) -> _Document:
        for _ in range(_MAX_REDIRECTS + 1):
            response = await self._send(url, form)
            try:
                if response.has_redirect_location:
                    # Ne transfère jamais le formulaire de recherche à une autre adresse.
                    url = web_url(str(url.join(response.headers["location"])))
                    form = None
                    continue
                if not response.is_success:
                    raise WebReadError(f"Le site a répondu avec le statut HTTP {response.status_code}.")
                content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if content_type not in _CONTENT_TYPES:
                    raise WebReadError("Cette adresse ne fournit pas une page HTML ou du texte brut.")
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise WebReadError("Le site a envoyé un format de compression non pris en charge.")
                content = bytearray()
                truncated = False
                async for chunk in response.aiter_bytes(chunk_size=16384):
                    remaining = _MAX_BYTES - len(content)
                    content.extend(chunk[:remaining])
                    if len(chunk) > remaining:
                        truncated = True
                        break
                encoding = response.charset_encoding
                if encoding:
                    try:
                        codecs.lookup(encoding)
                    except LookupError:
                        encoding = None
                return _Document(url, bytes(content), content_type, encoding, truncated)
            finally:
                await response.aclose()
        raise WebReadError("Le site redirige vers trop d'adresses différentes.")

    async def _get(self, url: str, form: dict[str, str] | None = None) -> _Document:
        try:
            return await asyncio.wait_for(self._download(web_url(url), form), timeout=_TIMEOUT_SECONDS)
        except (asyncio.TimeoutError, httpx.TimeoutException) as exc:
            raise WebReadError("Le site met trop de temps à répondre.") from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise WebReadError("Impossible de lire la réponse du site.") from exc

    async def read(self, url: str, max_chars: int) -> WebPage:
        """Extrait le texte visible avec une limite de taille et sans exécuter de scripts."""
        document = await self._get(url)
        title = document.url.host
        if document.content_type == "text/plain":
            text = document.content.decode(document.encoding or "utf-8", errors="replace").strip()
        else:
            soup = _parse_html(document)
            if soup.title:
                title = soup.title.get_text(" ", strip=True) or title
            for node in soup.select(
                "script, style, nav, footer, aside, form, noscript, svg, template, iframe, "
                "[hidden], [aria-hidden=true]",
            ):
                if node.parent is not None:
                    node.decompose()
            main = soup.select_one("main, [role=main]") or soup.find("article") or soup.body or soup
            for node in main.select("p, h1, h2, h3, h4, li, pre, br, tr"):
                node.append("\n")
            text = "\n".join(line for row in main.get_text(" ").splitlines() if (line := " ".join(row.split())))
        if not text:
            raise WebReadError("Aucun texte accessible sur cette page.")
        return WebPage(title[:200], str(document.url), text[:max_chars], document.truncated or len(text) > max_chars)

    async def search(self, query: str) -> list[SearchHit]:
        """Envoie les mots-clés aux formulaires publics, puis extrait jusqu'à cinq résultats."""
        try:
            document = await self._get(_DDG_URL, {"q": query})
            hits = _search_hits(document, "ddg")
            if hits:
                return hits
        except WebReadError:
            pass
        try:
            url = str(httpx.URL(_BING_URL, params={"q": query}))
            return _search_hits(await self._get(url), "bing")
        except WebReadError as exc:
            raise WebReadError("Les moteurs de recherche sont temporairement inaccessibles.") from exc


def _parse_html(document: _Document):
    from bs4 import BeautifulSoup, ParserRejectedMarkup

    try:
        return BeautifulSoup(document.content, "html.parser", from_encoding=document.encoding)
    except ParserRejectedMarkup as exc:
        raise WebReadError("Le HTML de la page ne peut pas être analysé.") from exc


def _result_url(href: str, base_url: httpx.URL, engine: str) -> str:
    url = base_url.join(href)
    parts = urlsplit(str(url))
    redirect = parse_qs(parts.query)
    if engine == "ddg" and url.host.endswith(".duckduckgo.com") and parts.path.rstrip("/") == "/l":
        url = redirect.get("uddg", [""])[0]
    elif engine == "bing" and url.host == "www.bing.com" and parts.path.startswith("/ck/"):
        encoded = redirect.get("u", [""])[0]
        if not encoded.startswith("a1"):
            raise WebReadError("Lien Bing illisible.")
        encoded = encoded[2:]
        url = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode("utf-8")
    return str(web_url(str(url)))


def _search_hits(document: _Document, engine: str) -> list[SearchHit]:
    if document.content_type not in {"text/html", "application/xhtml+xml"}:
        return []
    soup = _parse_html(document)
    if engine == "ddg":
        rows = soup.select(".result:not(.result--ad)")
        link_selector, snippet_selector = "a.result__a", ".result__snippet"
    else:
        rows = soup.select("li.b_algo")
        link_selector, snippet_selector = "h2 a", ".b_caption p, p"
    hits = {}
    for row in rows:
        link = row.select_one(link_selector)
        if not link or not link.get("href"):
            continue
        title = link.get_text(" ", strip=True)
        try:
            url = _result_url(link["href"], document.url, engine)
        except (WebReadError, httpx.InvalidURL, ValueError, binascii.Error):
            continue
        if title and url not in hits:
            snippet = row.select_one(snippet_selector)
            hits[url] = SearchHit(title[:200], url, snippet.get_text(" ", strip=True)[:360] if snippet else "")
            if len(hits) == 5:
                break
    return list(hits.values())
