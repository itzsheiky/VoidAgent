from __future__ import annotations

import concurrent.futures
import base64
import ipaddress
import os
import re
import socket
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlsplit

from voidagent.permissions.policy import PermissionDenied


class BrowserRuntime:
    """One isolated browser session, serialized on its own worker thread."""

    def __init__(self, workspace: Path):
        self.workspace = workspace
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="voidagent-browser")
        self.playwright = self.browser = self.context = self.page = None

    def _call(self, method, *args):
        return self.executor.submit(method, *args).result(timeout=45)

    @staticmethod
    def _public_url(url: str):
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            raise ValueError("Browser navigation supports only HTTP and HTTPS URLs")
        host = parts.hostname.casefold()
        if host in {"localhost", "localhost.localdomain"}:
            raise PermissionDenied("Loopback browser navigation is disabled")
        try:
            addresses = {ipaddress.ip_address(host)} if all(ch.isdigit() or ch == "." for ch in host) else {
                ipaddress.ip_address(row[4][0]) for row in socket.getaddrinfo(host, None)
            }
        except (ValueError, OSError) as exc:
            raise ValueError("Could not resolve a public web host") from exc
        if not addresses or any(not address.is_global for address in addresses):
            raise PermissionDenied("Browser navigation to private or local network addresses is blocked")
        return url

    def _ensure(self):
        if self.page is not None:
            return
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError("Browser tools require the optional dependency: pip install -e '.[browser]'") from exc
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(self.workspace.parent / "browsers"))
        self.playwright = sync_playwright().start()
        try:
            browser_path = os.getenv("VOIDAGENT_BROWSER")
            if browser_path:
                self.browser = self.playwright.chromium.launch(headless=True, executable_path=browser_path)
            elif os.name == "nt":
                self.browser = self.playwright.chromium.launch(channel="msedge", headless=False)
            else:
                self.browser = self.playwright.chromium.launch(headless=True)
        except Exception as exc:
            self.playwright.stop()
            self.playwright = None
            raise RuntimeError(f"Unable to launch browser. On Linux run `playwright install chromium`: {exc}") from exc
        self.context = self.browser.new_context(accept_downloads=False, service_workers="block")
        self.page = self.context.new_page()
        self.page.set_default_timeout(8000)
        self.page.set_default_navigation_timeout(20000)
        self.page.route("**/*", self._route)

    def _route(self, route):
        try:
            self._public_url(route.request.url)
            route.continue_()
        except Exception:
            route.abort("blockedbyclient")

    def _navigate(self, url):
        self._ensure()
        url = self._public_url(url)
        response = self.page.goto(url, wait_until="domcontentloaded")
        return {"url": self.page.url, "title": self.page.title(),
                "http_status": response.status if response else None}

    def navigate(self, url):
        return self._call(self._navigate, url)

    def _search(self, query):
        self._ensure()
        search_query = query
        url = "https://www.bing.com/search?q=" + quote_plus(search_query)
        self.page.goto(self._public_url(url), wait_until="domcontentloaded")
        results = self.page.locator("li.b_algo").all()[:10]
        rows = []
        for item in results:
            try:
                row = item.evaluate("""e => ({
                    title: e.querySelector('h2 a')?.innerText || e.querySelector('h2 a')?.textContent || '',
                    url: e.querySelector('h2 a')?.href || '',
                    snippet: e.querySelector('.b_caption')?.innerText || e.querySelector('.b_caption')?.textContent || ''
                })""")
                parts = urlsplit(row["url"])
                query_params = parse_qs(parts.query)
                encoded = query_params.get("u", [""])[0]
                if encoded.startswith("a1"):
                    try:
                        decoded = base64.urlsafe_b64decode(encoded[2:] + "===" ).decode("utf-8")
                        if decoded.startswith(("https://", "http://")):
                            row["url"] = decoded
                    except (ValueError, UnicodeError):
                        pass
                rows.append({"title": row["title"].strip(), "url": row["url"],
                             "snippet": row["snippet"].strip()[:1200]})
            except Exception:
                continue
        return {"query": search_query, "search_url": self.page.url, "results": rows}

    def search(self, query):
        return self._call(self._search, query)

    def _first_video(self, query):
        """Open the first relevant visible video result, then observe playback."""
        self._ensure()
        search_url = self._public_url('https://duckduckgo.com/?ia=videos&iax=videos&q=' + quote_plus(query))
        self.page.goto(search_url, wait_until='domcontentloaded')
        try:
            self.page.locator('a[href*="youtube.com/watch"] article').first.wait_for(state='visible', timeout=12000)
        except Exception as exc:
            raise RuntimeError('No visible video result was found; nothing was opened') from exc
        rows = self.page.locator('a[href*="youtube.com/watch"]:has(article)').evaluate_all('''nodes => nodes
            .filter(n => n.getClientRects().length).map(n => ({
                title:(n.querySelector('h2')?.getAttribute('title')||n.querySelector('h2')?.textContent||'').trim(),
                url:n.href}))''')
        if not rows:
            raise RuntimeError('No organic video result was found; nothing was opened')
        terms = [term for term in re.findall(r'[a-z0-9]{3,}', query.lower()) if term not in {'the','and','for','with','video'}]
        def relevant(row):
            title = row['title'].lower()
            matches = sum(term in title for term in terms)
            return matches >= (1 if len(terms) <= 1 else 2)
        first = next((row for row in rows if row['title'] and relevant(row)
                      and urlsplit(row['url']).hostname in {'youtube.com', 'www.youtube.com'}
                      and urlsplit(row['url']).path == '/watch'
                      and parse_qs(urlsplit(row['url']).query).get('v')), None)
        if not first:
            raise RuntimeError('No relevant actual YouTube video URL was found in visible results')
        parsed = urlsplit(first['url'])
        response = self.page.goto(self._public_url(first['url']), wait_until='domcontentloaded')
        actual = self.page.url
        if parse_qs(urlsplit(actual).query).get('v') != parse_qs(parsed.query).get('v'):
            raise RuntimeError('Opened page did not retain the selected video ID')
        try:
            self.page.locator('video').first.wait_for(state='attached', timeout=8000)
            # YouTube often starts paused in a fresh browser context. Make an
            # actual player interaction before measuring playback progress.
            play_button = self.page.locator('.ytp-large-play-button').first
            if play_button.is_visible():
                try:
                    play_button.click(timeout=2000)
                except Exception:
                    # The overlay can disappear while YouTube initializes.
                    # The media.play() fallback below still gets a chance.
                    pass
            media = self.page.evaluate('''async () => {const v=document.querySelector('video');
                if(!v)return {verified:false,error:'No video element'};
                let playError='';
                if(v.paused)try{await v.play()}catch(e){playError=e.message}
                const before=v.currentTime;await new Promise(r=>setTimeout(r,2200));
                return {verified:true,playing:!v.paused&&v.currentTime>before,
                    paused:v.paused,currentTime:v.currentTime,play_error:playError,
                    title:document.title,url:location.href}}''')
        except Exception as exc:
            media = {'verified': False, 'error': str(exc)}
        return {'query': query, 'search_url': search_url, 'result_title': first['title'],
                'result_url': first['url'], 'opened_url': actual, 'page_title': self.page.title(),
                'http_status': response.status if response else None, 'playback': media,
                'video_open_verified': bool(response and response.status < 400),
                'playback_verified': bool(media.get('playing') and media.get('verified'))}

    def first_video(self, query):
        return self.executor.submit(self._first_video, query).result(timeout=65)

    def search_relevant(self, query):
        # Research models sometimes turn a short topic into a long keyword dump.
        # Search the topic words, not the added source-type and methodology terms.
        stop = {"what", "when", "where", "which", "with", "from", "about", "official", "research",
                "primary", "sources", "source", "institutions", "institution", "organizations",
                "organization", "technical", "three", "reliable", "prefer", "preferring", "report",
                "reports", "latest", "recent", "current", "find", "search", "results", "papers",
                "paper", "studies", "study", "documents", "document", "articles", "article",
                "specifications", "specification", "2024", "2025", "2026"}
        terms = list(dict.fromkeys(word.casefold() for word in re.findall(r"[a-zA-Z0-9]{3,}", query)
                                   if word.casefold() not in stop))[:2]
        if not terms:
            raise ValueError("Search needs at least one topic word")
        search_query = " ".join(terms)
        result = self.search(search_query)
        rows = []
        for item in result["results"]:
            text = re.sub(r"[^a-z0-9]+", " ",
                          (item.get("title", "") + " " + item.get("snippet", "")).casefold())
            words = set(text.split())
            matched = sum(1 for term in terms if term in words)
            needed = 1 if len(terms) == 1 else 2
            if matched >= needed:
                rows.append(item)
        if not rows:
            raise RuntimeError("The search engine returned results that did not match the query. Refine the query; no sources were accepted.")
        return {**result, "original_query": query, "query": search_query,
                "results": rows, "raw_result_count": len(result["results"]),
                "relevant_result_count": len(rows)}

    def _read(self):
        self._ensure()
        text = ""
        for selector in ("article", '[role="main"]', "main"):
            try:
                locator = self.page.locator(selector).first
                if locator.count():
                    candidate = locator.inner_text(timeout=5000).strip()
                    if len(candidate) > 250:
                        text = candidate
                        break
            except Exception:
                continue
        if not text:
            text = self.page.locator("body").inner_text(timeout=5000)
        return {"url": self.page.url, "title": self.page.title(),
                "text": text[:20_000]}

    def read(self):
        return self._call(self._read)

    def _open_tab(self, url):
        self._ensure()
        url = self._public_url(url)
        if len(self.context.pages) >= 10:
            raise ValueError("Browser tab limit (10) reached")
        self.page = self.context.new_page()
        response = self.page.goto(url, wait_until="domcontentloaded")
        return {"url": self.page.url, "title": self.page.title(),
                "http_status": response.status if response else None,
                "tab_index": self.context.pages.index(self.page)}

    def open_tab(self, url):
        return self._call(self._open_tab, url)

    def _tabs(self):
        self._ensure()
        rows = []
        for index, page in enumerate(self.context.pages):
            try:
                rows.append({"index": index, "url": page.url, "title": page.title(), "active": page is self.page})
            except Exception:
                rows.append({"index": index, "url": page.url, "title": "", "active": page is self.page})
        return {"tabs": rows}

    def tabs(self):
        return self._call(self._tabs)

    def _activate_tab(self, index):
        self._ensure()
        pages = self.context.pages
        if index >= len(pages):
            raise ValueError("Tab index does not exist")
        self.page = pages[index]
        self.page.bring_to_front()
        return {"active_tab": index, "url": self.page.url, "title": self.page.title()}

    def activate_tab(self, index):
        return self._call(self._activate_tab, index)

    def _extract_tables(self):
        self._ensure()
        tables = self.page.locator("table").all()[:20]
        output = []
        for table in tables:
            rows = table.locator("tr").all()[:100]
            output.append([[cell.inner_text(timeout=1000).strip()[:500]
                            for cell in row.locator("th,td").all()[:30]] for row in rows])
        return {"url": self.page.url, "tables": output}

    def extract_tables(self):
        return self._call(self._extract_tables)

    def compare_sources(self, urls):
        normalized = [url.strip() for url in urls]
        if len(set(normalized)) != len(normalized):
            raise ValueError("Research sources must use distinct URLs")
        reports = []
        for url in normalized:
            try:
                opened = self.navigate(url)
                page = self.read()
                reports.append({"source_url": opened["url"], "title": opened["title"],
                                "http_status": opened["http_status"], "excerpt": page["text"][:1800]})
            except Exception as exc:
                reports.append({"source_url": url, "error": f"{type(exc).__name__}: {exc}"})
        if not any("excerpt" in source for source in reports):
            raise RuntimeError("None of the requested sources could be retrieved")
        return {"sources": reports}

    def _click(self, role, name):
        self._ensure()
        allowed = {"button", "link", "checkbox", "radio", "tab", "menuitem"}
        if role not in allowed:
            raise ValueError(f"Supported accessible roles: {', '.join(sorted(allowed))}")
        locator = self.page.get_by_role(role, name=name, exact=False).first
        locator.click(timeout=5000)
        return {"clicked_role": role, "name": name, "url": self.page.url, "title": self.page.title()}

    def click(self, role, name):
        return self._call(self._click, role, name)

    def _fill(self, label, value):
        self._ensure()
        locator = self.page.get_by_label(label, exact=False).first
        locator.fill(value, timeout=5000)
        return {"filled_label": label, "character_count": len(value), "url": self.page.url}

    def fill(self, label, value):
        return self._call(self._fill, label, value)

    def _scroll(self, amount):
        self._ensure()
        position = self.page.evaluate("""amount => {
            const root = document.scrollingElement;
            if (!root) return {before: 0, after: 0};
            const before = root.scrollTop;
            root.scrollTop = Math.max(0, Math.min(root.scrollHeight - root.clientHeight, before + amount));
            return {before, after: root.scrollTop};
        }""", amount)
        return {"url": self.page.url, "scroll_delta": position["after"] - position["before"],
                "scroll_position": position["after"], "performed": position["after"] != position["before"]}

    def scroll(self, amount):
        return self._call(self._scroll, amount)

    def _screenshot(self, path):
        self._ensure()
        target = self.workspace / Path(path)
        target = target.resolve(strict=False)
        try:
            target.relative_to(self.workspace.resolve())
        except ValueError as exc:
            raise PermissionDenied("Screenshot path is outside the workspace") from exc
        target.parent.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(target), full_page=True, animations="disabled")
        return {"path": str(target), "url": self.page.url, "bytes": target.stat().st_size}

    def screenshot(self, path):
        return self._call(self._screenshot, path)

    def _close(self):
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()
        self.browser = self.playwright = self.context = self.page = None
        return {"closed": True}

    def close(self):
        return self._call(self._close)

    def elements(self):
        def inspect():
            self._ensure()
            return {"url": self.page.url, "elements": self.page.locator("a,button,input,select,textarea").evaluate_all(
                "els => els.filter(e=>e.getClientRects().length).slice(0,100).map(e=>({tag:e.tagName,role:e.getAttribute('role'),name:e.getAttribute('aria-label')||e.innerText||e.getAttribute('placeholder'),type:e.getAttribute('type')}))")}
        return self._call(inspect)

    def close_tab(self, index):
        def close_one():
            self._ensure()
            pages = self.context.pages
            if index >= len(pages):
                raise ValueError("Tab does not exist")
            pages[index].close()
            self.page = self.context.pages[-1] if self.context.pages else self.context.new_page()
            self.page.route("**/*", self._route)
            return {"closed_index": index, "remaining_tabs": len(self.context.pages)}
        return self._call(close_one)

    def media(self, action):
        def control():
            self._ensure()
            try:
                self.page.locator('video,audio').first.wait_for(state='attached', timeout=10000)
            except Exception:
                return {'verified': False, 'error': 'No HTML media player became available within 10 seconds'}
            return self.page.evaluate('''async action => {
                const media = [...document.querySelectorAll('audio,video')].find(e=>e.duration>0 || e.readyState>0);
                if(!media) return {verified:false,error:'No ready HTML media player on this tab. Login, advertisement or page loading may prevent playback.'};
                const before=media.currentTime;
                try {
                    if(['play','resume'].includes(action)) await media.play();
                    if(action==='pause') media.pause();
                    if(action==='mute') media.muted=true;
                    if(action==='unmute') media.muted=false;
                    if(action==='volume_up') media.volume=Math.min(1,media.volume+.1);
                    if(action==='volume_down') media.volume=Math.max(0,media.volume-.1);
                    if(action==='next') {const b=document.querySelector('.ytp-next-button');if(!b)return {verified:false,error:'Next-track control unavailable'};b.click();return {verified:false,error:'Next requested; new playback has not been verified'};}
                    await new Promise(r=>setTimeout(r,900));
                    const playing=!media.paused && media.currentTime>before;
                    const verified=action==='pause'?media.paused:['play','resume'].includes(action)?playing:action==='mute'?media.muted:action==='unmute'?!media.muted:true;
                    return {verified,title:document.title,url:location.href,paused:media.paused,playing,currentTime:media.currentTime,volume:media.volume,muted:media.muted};
                } catch(e) {return {verified:false,error:e.message,paused:media.paused};}
            }''', action)
        return self._call(control)

    def history_action(self,action):
        def change():
            self._ensure()
            before=self.page.url
            response=self.page.go_back(wait_until='domcontentloaded') if action=='back' else self.page.go_forward(wait_until='domcontentloaded') if action=='forward' else self.page.reload(wait_until='domcontentloaded')
            return {'url':self.page.url,'title':self.page.title(),'action':action,
                    'performed':response is not None or self.page.url!=before,
                    'http_status':response.status if response else None}
        return self._call(change)
