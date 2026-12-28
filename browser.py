import json
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

from store import config

BASE = "https://www.facebook.com"
ARTICLE = "[role=feed] > [role=article], [role=feed] > div [role=article]:not([role=article] [role=article]), main article"
TEXT = "[data-ad-preview=message], [data-ad-comet-preview=message], [data-testid=post_message]"
READ_TEXT = TEXT + ',[data-ad-rendering-role="story_message"]'
AUTHOR = "h2 a, h3 a, strong a"
BOX = "[contenteditable=true][role=textbox], textarea"
ALARM = re.compile(
    r"captcha|confirm (?:it.s|your identity)|temporarily blocked|action blocked|couldn.t post|try again later|we restrict|unable to post|log in to facebook|inicia sesión en facebook|confirma tu identidad|bloqueado temporalmente|acción bloqueada|no se pudo publicar|pending admin approval|declined your request",
    re.I,
)


class Danger(Exception):
    pass


class Layout(Exception):
    pass


class MissingBody(Layout):
    def __init__(self, author):
        super().__init__("no parent message element")
        self.author = author


class Questions(Exception):
    pass


def canonical(url, post=False):
    u = urlsplit(urljoin(BASE, url))
    if u.scheme != "https" or u.netloc not in [
        "www.facebook.com",
        "facebook.com",
        "m.facebook.com",
    ]:
        raise Layout("host")
    path = u.path.rstrip("/")
    if (
        not re.fullmatch(
            r"/groups/[A-Za-z0-9._-]+"
            + (r"/(?:posts|permalink)/[0-9A-Za-z]+" if post else ""),
            path,
        )
        or ".." in path
        or path.split("/")[2].lower()
        in {"feed", "discover", "joins", "search", "create", "suggested", "categories"}
    ):
        raise Layout("url")
    return BASE + path.replace("/permalink/", "/posts/")


def unique(loc):
    if loc.count() != 1 or not loc.is_visible():
        raise Layout("ambiguous element")
    return loc


def button(root, label):
    return root.get_by_role("button", name=re.compile(label, re.I))


def warning_text(page):
    # Only explicitly marked user text is exempt. System notices take precedence.
    authored = (TEXT + ',[data-testid="comment_body"],[data-testid="group_rules"],'
                '[role="article"][aria-label^="Comment by " i],'
                '[role="article"][aria-label^="Comentario de " i],'
                '[aria-label="Group rules" i],[aria-label="Reglas del grupo" i]')
    notices = ('dialog,header,[role="alert"],[role="alertdialog"],[role="dialog"],'
               '[role="banner"],[role="status"],[aria-live="assertive"]')
    return page.locator("body").evaluate(r"""(body, [authored, notices]) => {
        const copy = body.cloneNode(true);
        const warnings = Array.from(copy.querySelectorAll(notices),
            el => [el.textContent, el.getAttribute('aria-label')].join(' '));
        copy.querySelectorAll(authored + ',script,style,noscript').forEach(n => n.remove());
        const walker = document.createTreeWalker(copy, NodeFilter.SHOW_TEXT);
        const parts = [];
        while (walker.nextNode()) parts.push(walker.currentNode.nodeValue);
        return [copy.textContent, parts.join(' '), ...warnings].join(' ').replace(/\s+/g, ' ');
    }""", [authored, notices], timeout=4000)


def check(page):
    if (
        re.search(
            r"/(login|checkpoint|captcha|recover|challenge|two_step_verification)",
            page.url,
        )
        or page.locator('input[type=password],iframe[src*="captcha" i],iframe[title*="captcha" i]').count()
        or ALARM.search(warning_text(page))
        or button(page, "^(Log in|Iniciar sesión)$").count()
    ):
        raise Danger("account check or rejection")


def number(text, unit):
    m = re.search(r"(\d[\d.,]*)\s*([km])?\s*(?:" + unit + r")\b", text, re.I)
    if not m:
        return 0
    raw, s = m.groups()
    return (
        int(float(raw.replace(",", ".")) * dict(k=1000, m=1000000)[s.lower()])
        if s
        else int(re.sub(r"\D", "", raw))
    )


def post_time(link, now):
    return parse_stamp(link.evaluate(STAMP), now)


STAMP = """node => {
    const time = node.matches('time[datetime],[data-utime]') ? node :
        node.querySelector('time[datetime],[data-utime]');
    return [time?.getAttribute('data-utime'), time?.getAttribute('datetime'),
            node.getAttribute('aria-label'), node.title, node.innerText];
}"""


def parse_stamp(fields, now):
    epoch, iso, *labels = fields
    try:
        if epoch and epoch.isascii() and epoch.isdigit() and len(epoch) <= 10:
            return int(epoch)
        if iso:
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo:
                return dt.timestamp()
    except (ValueError, OverflowError):
        return None
    for value in labels:
        if not value:
            continue
        label = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069]", "", value)
        label = " ".join(label.split()).casefold().strip(" ·.")
        if label in ("just now", "ahora", "ahora mismo", "hace un momento"):
            return now - 60
        match = re.fullmatch(
            r"(?:hace\s+)?(\d{1,4})\s*(s|secs?|seconds?|segundos?|m|mins?|minutes?|minutos?|h|hrs?|hours?|horas?|d|days?|días?|w|weeks?|semanas?)(?:\s+ago)?",
            label)
        if match:
            unit = match[2]
            seconds = (604800 if unit.startswith(("w", "semana")) else
                       {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit[0]])
            return now - (int(match[1]) + 1) * seconds
    return None


def parent_time(message, url, now):
    """Only trust the parent header before the body, never a reply or shared link."""
    candidates = message.evaluate("""(body, [path, selector]) => {
        const stamp = """ + STAMP + """;
        const root = body.closest('[role=feed] > div, [role=feed] > article, [role=article], main article');
        if (!root) return [];
        const group = path.split('/posts/')[0];
        const fields = [];
        for (const node of root.querySelectorAll('a[href],time,abbr,[data-utime],[aria-label],[title]')) {
            if (!(node.compareDocumentPosition(body) & Node.DOCUMENT_POSITION_FOLLOWING)) break;
            if (node.contains(body) || node.closest(selector + ',[hidden],[aria-hidden=true],h2,h3,h4,[role=heading]'))
                continue;
            if (node.closest('[role=article],article') !== body.closest('[role=article],article')) continue;
            const link = node.closest('a[href]');
            if (link) {
                let target;
                try { target = new URL(link.getAttribute('href'), 'https://www.facebook.com'); }
                catch { continue; }
                if (!['https://www.facebook.com','https://facebook.com','https://m.facebook.com'].includes(target.origin)
                    || [...target.searchParams.keys()].some(k => k.endsWith('comment_id'))) continue;
                const dest = target.pathname.replace(/[/]$/, '').replace('/permalink/', '/posts/');
                if (dest !== path && dest !== group) continue;
            } else if (!node.matches('time,abbr,[data-utime],[role=link][aria-label]')) continue;
            if (node.closest('[role=button],button,[data-testid=comment_body]')) continue;
            fields.push(stamp(node));
            if (fields.length > 24) return [];
        }
        return fields;
    }""", [urlsplit(url).path, TEXT])
    times = {parse_stamp(fields, now) for fields in candidates}
    times.discard(None)
    return times.pop() if len(times) == 1 else None


def pilot_source(card, group):
    """Resolve one parent post per feed card. Comment links supply only a parent ID."""
    links = card.locator('a[href*="/posts/"],a[href*="/permalink/"]')
    targets = {}
    if links.count() > 30:
        raise Layout("too many links to verify parent")
    for link in links.all():
        href = link.get_attribute("href", timeout=1200)
        if not href:
            continue
        try:
            url = canonical(href, True)
        except Layout:
            continue
        if url.startswith(group + "/posts/"):
            targets.setdefault(url, None)
            if "comment_id=" not in href and targets[url] is None:
                targets[url] = link
    if len(targets) > 1:
        raise Layout("multiple post links in one card")
    path = urlsplit(group).path
    stamp = card.locator(
        ",".join(f'a[href{op}"{base}{suffix}"]' for base in (path, group)
                 for op, suffix in (("=", ""), ("=", "/"), ("^=", "?"), ("^=", "/?")))
    ).first
    if not targets and stamp.count() and stamp.is_visible():
        stamp.hover(timeout=1500)
        href = stamp.get_attribute("href", timeout=1500)
        if href:
            url = canonical(href, True)
            if url.startswith(group + "/posts/"):
                return url, stamp
    if not targets:
        raise Layout("no group post links")
    url, primary = next(iter(targets.items()))
    if primary is None and not stamp.count():
        # Only the ID is usable. extract() still requires independent parent fields.
        return url, None
    return url, primary if primary is not None else stamp


def comment_count(card):
    # Never join a relative time such as "4m" to a Comment button.
    text, replies = card.evaluate("""(root, message) => {
        const copy = root.cloneNode(true);
        const replies = !!copy.querySelector(
            '[role=article],article,a[href*="comment_id="],[data-testid*=comment_body]');
        copy.querySelectorAll(message + ',h2,h3,h4,[role=heading],time,[data-utime],' +
            'a[href*="/posts/"],a[href*="/permalink/"],[role=article],article').forEach(n => n.remove());
        copy.querySelectorAll('button,[role=button]').forEach(n => {
            if (/^(comment|comentar)$/i.test(n.textContent.trim())) n.textContent = '';
        });
        const labels = Array.from(copy.querySelectorAll('[aria-label],[title]'),
            n => [n.getAttribute('aria-label'), n.title].join(' '));
        const walker = document.createTreeWalker(copy, NodeFilter.SHOW_TEXT);
        const parts = [];
        while (walker.nextNode()) parts.push(walker.currentNode.nodeValue);
        return [[parts.join(' '), ...labels].join(' | '), replies];
    }""", READ_TEXT)
    unit = r"comments?|comentarios?"
    counts = re.findall(r"(?<![\w.,])\d+(?:[.,]\d+)?\s*[km]?\s*(?:comments?|comentarios?)\b", text, re.I)
    if counts:
        values = {number(value, unit) for value in counts}
        if len(values) == 1 and (not replies or 0 not in values):
            return values.pop()
        return None
    if replies or re.search(r"\d|\b(?:comments|comentarios|replies|reply|respuestas?|responder)\b", text, re.I):
        return None
    controls = button(card, r"^(Comment|Comentar)$")
    if controls.count() == 1 and controls.is_visible():
        return 0
    return None


def parent_message(card):
    # Nested wrappers describe one body. Independent bodies remain ambiguous.
    excluded = (
        '[data-testid="comment_body"],[data-ad-rendering-role="shared_story"],'
        '[data-ad-rendering-role="comment"],[role="textbox"],[contenteditable=true],'
        '[role="article"][aria-label^="Comment" i],[role="article"][aria-label^="Reply" i],'
        '[role="article"][aria-label^="Comentario" i],[role="article"][aria-label^="Respuesta" i],'
        '[role="article"] [role="article"],article article,'
        '[role="article"]:not(:has(h2,h3,h4,[role="heading"])):has(a[href*="comment_id="])'
    )
    return card.locator(
        f':is({READ_TEXT}):not(:is({excluded})):not(:is({excluded}) *)'
        f':not(:has(:is({READ_TEXT}))):not(:has([role=article],article,[data-testid=comment_body],'
        '[data-ad-rendering-role="shared_story"],[role=textbox],[contenteditable=true]))'
    )


def extract(a, allow_partial=False, source=None):
    if source is None:
        link = a.locator('a[href*="/posts/"],a[href*="/permalink/"]').first
        url = canonical(link.get_attribute("href", timeout=1000), True)
    else:
        url, link = source
    ts = post_time(link, time.time()) if not allow_partial and link is not None else None
    if ts is None and not allow_partial:
        raise Layout("unsupported post time")
    author_link = a.locator(AUTHOR).first
    message = a.locator(TEXT)
    if allow_partial:
        # Exclude reply subtrees from both the author and body lookup.
        outside_replies = a.locator(
            ':not([role="article"][aria-label^="Comment" i] *,'
            '[role="article"][aria-label^="Respuesta" i] *,'
            '[role="article"][aria-label^="Comentario" i] *,'
            '[role="article"] [role="article"] *,'
            '[role="article"][aria-label^="Reply" i] *,'
            '[role="article"]:not(:has(h2,h3,h4,[role="heading"])):has(a[href*="comment_id="]) *)'
        )
        author_link = a.locator(
            'h2 a,h3 a,h4 a,[role="heading"] a[href*="/user/"],[role="heading"] a[href*="profile.php"]'
        ).and_(outside_replies).first
        message = parent_message(a)
        if link is None:
            # A reply can have a heading too. Require a separate parent profile.
            if not author_link.count() or not re.search(
                r"/user/|/profile\.php", author_link.get_attribute("href") or ""
            ):
                raise Layout("unverified parent author")
            if author_link.evaluate("""node => {
                const article = node.closest('[role="article"]');
                return !!article && (/^(comment|reply|respuesta)/i.test(article.ariaLabel || "")
                    || !article.querySelector('[role="article"]') &&
                       !!article.querySelector('a[href*="comment_id="]'));
            }"""):
                raise Layout("ambiguous parent header")
    if not author_link.count():
        raise Layout("missing author link")
    author = author_link.inner_text(timeout=1500).strip()
    if allow_partial and not message.count():
        raise MissingBody(author)
    if message.count() != 1 or not message.is_visible():
        raise Layout("missing or ambiguous post text")
    if allow_partial:
        author_node = author_link.element_handle(timeout=1200)
        try:
            # A reply can be an unlabeled article. Match the author's own article,
            # even when the feed card itself is the enclosing article.
            if not message.evaluate("""(body, author) => {
                const scope = '[role=article],article';
                return body.closest(scope) === author.closest(scope) &&
                    !body.closest('[data-testid=comment_body],[data-ad-rendering-role=shared_story]');
            }""", author_node):
                raise Layout("unverified parent message scope")
        finally:
            author_node.dispose()
        ts = parent_time(message, url, time.time())
    text = message.inner_text(timeout=1500).strip()
    if not author or not text or re.search("anonymous|anónimo", author, re.I):
        raise Layout("missing author or post text")
    if button(message if allow_partial else a, "^(See more|Ver más)$").count():
        raise Layout("truncated post")
    comments = comment_count(a)
    if comments is None and not allow_partial:
        raise Layout("missing comment count")
    return dict(
        url=url,
        author_name=author,
        text=text,
        posted_at=ts,
        comments=comments,
    )


class Browser:
    def __init__(self, page, db):
        self.p = page
        self.db = db
        page.set_default_timeout(6500)

    def shot(self):
        path = Path("state/shots") / f"{time.time_ns()}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.p.screenshot(path=path, timeout=5000)
        return str(path)

    def go(self, url):
        self.db.log("page " + url, None, "navigation", "start")
        if self.db.get("stop") or self.db.get("pause", 0) > self.db.now():
            raise Danger("paused before navigation")
        self.p.goto(url, wait_until="domcontentloaded", timeout=35000)
        self.p.wait_for_timeout(2500)
        check(self.p)
        u = urlsplit(self.p.url)
        if u.netloc != "www.facebook.com" or u.path.rstrip("/") != urlsplit(
            url
        ).path.rstrip("/"):
            raise Danger("unexpected destination")
        self.db.set("navigation_at", self.db.now())
        self.db.log("page " + url, None, "navigation", "ok")

    def search(self, query):
        self.go(BASE + "/search/groups/?q=" + quote(query))
        results = []
        for a in self.p.locator('[role=main] a[href*="/groups/"]').all():
            try:
                url = canonical(a.get_attribute("href"))
            except Layout:
                continue
            if url not in results and url.split("/")[-1] not in [
                "feed",
                "discover",
                "joins",
            ]:
                results.append(url)
        if not results:
            raise Layout("search")
        return results

    def about(self, url):
        self.go(canonical(url) + "/about")
        root = unique(self.p.locator("[role=main],main"))
        text = root.inner_text()
        name = unique(root.locator("h1")).inner_text()
        if not re.search("About|Información|Rules|Reglas", text, re.I):
            raise Layout("about")
        if len(text) > 12000 or button(root, "^(See more|Ver más)$").count():
            raise Layout("group rules incomplete")
        return dict(
            name=name,
            url=url,
            members=number(text, "members|miembros"),
            activity=number(text, "posts? a day|posts? per day|publicaciones al día"),
            privacy="private"
            if re.search("private group|grupo privado", text, re.I)
            else "public"
            if re.search("public group|grupo público", text, re.I)
            else "unknown",
            rules=text[:12000],
        )

    def feed(self, g, diagnostic=False, *, pilot=False):
        self.go(canonical(g["url"]))
        from playwright.sync_api import TimeoutError as FieldTimeout

        partial = pilot or not diagnostic
        limit = self.db.l["max_posts_per_visit"]
        if diagnostic:
            limit = min(5, limit)
        result = {}
        self.skipped = 0
        parsed = set()
        pending = {}
        issues = []
        for viewport in range(2):
            if viewport:
                # One extra viewport for a short, readable pilot sample, or a
                # worker screen containing only known posts. Doctor stays strict.
                if self.skipped:
                    if not (pilot and diagnostic and len(pending) == self.skipped < limit
                            and not result and not self.db.get("phase", 0)):
                        break
                    if (self.p.url.rstrip("/") != g["url"].rstrip("/") or not self.p.locator(
                        '[role=navigation],[aria-label="Account"],[aria-label="Cuenta"]'
                    ).count()):
                        raise Danger("Unverified session on unreadable feed")
                elif not parsed:
                    break
                if diagnostic:
                    if not pilot or len(result) >= limit:
                        break
                elif result:
                    break
                if self.db.get("stop") or self.db.now() < self.db.get("pause", 0):
                    raise Danger("interrupted before scroll")
                check(self.p)
                self.p.mouse.wheel(0, 650)
                self.p.wait_for_timeout(1300)
                check(self.p)
            articles = []
            if partial:
                articles = self.p.locator('[role="feed"] > div, [role="feed"] > article').filter(
                    has=self.p.locator('h2 a,h3 a,h4 a,[role="heading"] a,' + TEXT)
                ).all()
            if not articles:
                articles = self.p.locator(ARTICLE).all()
            if not articles:
                raise Layout("no articles")
            for index, card in enumerate(articles):
                if len(result) >= limit or (diagnostic and (
                    len(result) + self.skipped >= limit or index >= limit
                )):
                    break
                if self.db.get("stop") or self.db.now() < self.db.get("pause", 0):
                    raise Danger("interrupted during feed read")
                source = None
                try:
                    source = pilot_source(card, g["url"]) if partial else None
                    if source and source[0] in parsed:
                        continue
                    if source and source[0] in pending:
                        if not viewport or not parent_message(card).count():
                            continue
                        self.skipped -= 1
                        issues.remove("no parent message element")
                    post = extract(card, allow_partial=partial, source=source)
                    url = post["url"]
                    if not url.startswith(g["url"] + "/posts/"):
                        raise Layout("different group")
                    if source and (source[0] != url or pilot_source(card, g["url"])[0] != url):
                        raise Layout("post changed during read")
                    if url in pending:
                        if pending.pop(url) != post["author_name"]:
                            raise Danger("parent author changed during delayed read")
                        self.db.log("Delayed parent text loaded", g.get("id"), "feed_card", "recovered")
                    parsed.add(url)
                    if diagnostic or not self.db.count("posts", "url=?", url):
                        result[url] = post
                except (Layout, FieldTimeout) as exc:
                    if isinstance(exc, FieldTimeout) and not partial:
                        raise
                    reason = "post field timed out" if isinstance(exc, FieldTimeout) else str(exc)
                    if (isinstance(exc, MissingBody) and source and exc.author and not viewport
                            and pilot and diagnostic and not self.db.get("phase", 0)):
                        pending[source[0]] = exc.author
                    self.skipped += 1
                    issues.append(reason)
                    self.db.log(reason, g.get("id"), "feed_card", "skipped", "warning")
            check(self.p)
        if not parsed:
            raise Layout(", ".join(dict.fromkeys(issues)) or "no group post links")
        return list(result.values())

    def prepare(self, a, g, p):
        kind = a["type"]
        self.go(canonical(p["url"], True) if p else canonical(g["url"]))
        if kind == "join":
            return unique(
                button(self.p, "^(Join group|Unirte al grupo|Unirme al grupo)$")
            )
        if kind == "comment":
            article = unique(
                self.p.locator(ARTICLE).filter(
                    has=self.p.locator(
                        'a[href*="/posts/' + p["url"].split("/")[-1] + '"]'
                    )
                )
            )
            current = extract(article)
            if (
                any(current[k] != p[k] for k in ("author_name", "url", "text"))
                or current["comments"] >= self.db.l["max_comments"]
            ):
                raise Danger("post changed")
            box = unique(article.locator(BOX))
        else:
            unique(button(self.p, r"^(Write something|Escribe algo)")).click()
            check(self.p)
            box = unique(self.p.get_by_role("dialog").locator(BOX))
        box.fill(a["final_text"])
        check(self.p)
        return box

    def submit(self, a, g, box):
        kind = a["type"]
        check(self.p)
        if kind == "comment":
            box.press("Enter")
        if kind == "post":
            unique(button(self.p.get_by_role("dialog"), "^(Post|Publicar)$")).click()
        if kind == "join":
            a["submitted_text"] = "No questions shown"
            box.click()
            self.p.wait_for_timeout(1800)
            check(self.p)
            dlg = self.p.get_by_role("dialog")
            if dlg.count():
                configured = config("answers").get(g["language"], {})
                bank = json.loads(a["final_text"]) if "final_text" in a else configured
                if any(configured.get(k) != v for k, v in bank.items()):
                    raise Danger("answer bank changed")
                fields = dlg.locator("textarea,input[type=text],[role=textbox]").all()
                labels = [f.get_attribute("aria-label") for f in fields]
                if (
                    not fields
                    or dlg.locator(
                        "select,[role=radio],[role=checkbox],input:not([type=text])"
                    ).count()
                    or any(not bank.get(k) for k in labels)
                ):
                    raise Questions(
                        "Join needs owner • "
                        + g["url"]
                        + " • "
                        + str(labels)
                        + " • "
                        + dlg.inner_text()[:100]
                    )
                a["submitted_text"] = json.dumps(
                    {k: bank[k] for k in labels}, ensure_ascii=False
                )
                for field, label in zip(fields, labels):
                    field.fill(bank[label])
                check(self.p)
                unique(button(dlg, "^(Submit|Enviar)$")).click()
        self.p.wait_for_timeout(3000)
        check(self.p)
        if kind == "join":
            if not button(
                self.p,
                "^(Pending|Cancel request|Joined|Pendiente|Cancelar solicitud|Miembro)$",
            ).count():
                raise Danger("join unconfirmed")
        else:
            match = self.p.get_by_text(a["final_text"], exact=True)
            if not any(
                m.is_visible()
                and not m.locator(
                    'xpath=ancestor-or-self::*[@contenteditable="true" or @role="dialog"]'
                ).count()
                for m in match.all()
            ):
                raise Danger("publication unconfirmed")
        return self.shot()
