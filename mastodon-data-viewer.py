import html
import http.server
import json
import os
import re
import socketserver
import urllib.parse
from datetime import datetime

PORT = 8000
POSTS_PER_PAGE = 50


def load_archive():
    print("Lade Mastodon-Archiv (outbox.json)...")
    if not os.path.exists("outbox.json"):
        raise FileNotFoundError(
            "outbox.json nicht gefunden! Bitte im Archiv-Ordner ausführen."
        )

    with open("outbox.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    items = data.get("orderedItems", [])
    posts = []

    for item in items:
        if item.get("type") != "Create":
            continue
        obj = item.get("object", {})
        if not isinstance(obj, dict) or obj.get("type") != "Note":
            continue

        published = obj.get("published", "")
        content = obj.get("content", "")
        summary = obj.get("summary")  # Content Warning (CW)
        attachments = obj.get("attachment", [])

        # Medienpfade bereinigen
        media = []
        for att in attachments:
            url = att.get("url", "").lstrip("/")
            mtype = att.get("mediaType", "")
            alt = att.get("name", "")
            if url:
                media.append({"url": url, "type": mtype, "alt": alt})

        # Klartext für die Suche extrahieren
        plain_text = re.sub(r"<[^>]+>", " ", f"{summary or ''} {content}").lower()

        posts.append({
            "date": published[:19].replace("T", " "),
            "month": published[:7],
            "content": content,
            "summary": summary,
            "media": media,
            "search_text": plain_text,
        })

    # Neueste zuerst
    posts.sort(key=lambda x: x["date"], reverse=True)
    print(f"{len(posts)} Beiträge erfolgreich geladen.")
    return posts


ALL_POSTS = load_archive()


class ArchiveHandler(http.server.SimpleHTTPRequestHandler):

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)

        # Statische Mediendateien (Bilder, Videos, Audio) direkt ausliefern
        if parsed.path != "/" and not parsed.path.startswith("/?"):
            return super().do_GET()

        params = urllib.parse.parse_qs(parsed.query)
        query = params.get("q", [""])[0].strip().lower()
        dark = params.get("dark", ["0"])[0] == "1"
        try:
            page = max(1, int(params.get("page", ["1"])[0]))
        except ValueError:
            page = 1

        # Filtern nach Suchbegriff
        if query:
            filtered = [p for p in ALL_POSTS if query in p["search_text"]]
        else:
            filtered = ALL_POSTS

        total = len(filtered)
        total_pages = max(1, (total + POSTS_PER_PAGE - 1) // POSTS_PER_PAGE)
        page = min(page, total_pages)
        start = (page - 1) * POSTS_PER_PAGE
        page_posts = filtered[start : start + POSTS_PER_PAGE]

        self.send_response(200)
        self.send_header("Content-type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            self.render_html(page_posts, query, page, total_pages, total, dark).encode(
                "utf-8"
            )
        )

    def render_html(self, posts, query, page, total_pages, total, dark):
        theme_class = "dark" if dark else ""
        toggle_dark = "0" if dark else "1"
        q_encoded = urllib.parse.quote(query)

        cards = []
        for p in posts:
            cw_html = (
                f"<div class='cw'>CW: {html.escape(p['summary'])}</div>"
                if p["summary"]
                else ""
            )
            media_html = ""
            for m in p["media"]:
                alt = html.escape(m["alt"] or "")
                url = html.escape(m["url"])
                if m["type"].startswith("image/"):
                    media_html += f"<img src='{url}' alt='{alt}' title='{alt}' loading='lazy'>"
                elif m["type"].startswith("video/"):
                    media_html += f"<video src='{url}' controls preload='metadata'></video>"
                elif m["type"].startswith("audio/"):
                    media_html += f"<audio src='{url}' controls></audio>"

            cards.append(f"""
            <article class="post">
                <div class="meta">{html.escape(p['date'])} UTC</div>
                {cw_html}
                <div class="content">{p['content']}</div>
                <div class="media">{media_html}</div>
            </article>
            """)

        nav = f"""
        <nav class="pagination">
            {'<a href="/?page=' + str(page-1) + '&q=' + q_encoded + '&dark=' + ('1' if dark else '0') + '">← Zurück</a>' if page > 1 else '<span></span>'}
            <span>Seite {page} von {total_pages} ({total} Treffer)</span>
            {'<a href="/?page=' + str(page+1) + '&q=' + q_encoded + '&dark=' + ('1' if dark else '0') + '">Weiter →</a>' if page < total_pages else '<span></span>'}
        </nav>
        """

        return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mastodon Archiv Viewer</title>
<style>
    :root {{ --bg: #f4f5f7; --card: #ffffff; --text: #1c1e21; --muted: #606770; --border: #dce0e5; --accent: #595aff; }}
    body.dark {{ --bg: #191b22; --card: #282c37; --text: #e6e8ec; --muted: #9baec8; --border: #393f4f; --accent: #6364ff; }}
    body {{ font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); max-width: 720px; margin: 0 auto; padding: 1rem; line-height: 1.5; }}
    header {{ display: flex; gap: 0.5rem; margin-bottom: 1.5rem; flex-wrap: wrap; }}
    input[type="text"] {{ flex: 1; padding: 0.6rem; border: 1px solid var(--border); border-radius: 6px; background: var(--card); color: var(--text); font-size: 1rem; }}
    button, .btn {{ padding: 0.6rem 1rem; background: var(--accent); color: #fff; border: none; border-radius: 6px; cursor: pointer; text-decoration: none; font-size: 0.95rem; }}
    .post {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 1rem; margin-bottom: 1rem; overflow-wrap: break-word; }}
    .meta {{ font-size: 0.85rem; color: var(--muted); margin-bottom: 0.5rem; }}
    .cw {{ background: rgba(255, 193, 7, 0.15); border-left: 3px solid #ffc107; padding: 0.4rem 0.6rem; margin-bottom: 0.6rem; font-weight: 600; }}
    .content a {{ color: var(--accent); }}
    .media img, .media video {{ max-width: 100%; border-radius: 6px; margin-top: 0.6rem; display: block; }}
    .pagination {{ display: flex; justify-content: space-between; align-items: center; margin: 1.5rem 0; }}
    .pagination a {{ color: var(--accent); text-decoration: none; font-weight: 600; }}
</style>
</head>
<body class="{theme_class}">
    <header>
        <form method="get" action="/" style="display:flex; flex:1; gap:0.5rem;">
            <input type="text" name="q" value="{html.escape(query)}" placeholder="Archiv durchsuchen...">
            <input type="hidden" name="dark" value="{'1' if dark else '0'}">
            <button type="submit">Suchen</button>
        </form>
        <a class="btn" href="/?page={page}&q={q_encoded}&dark={toggle_dark}">🌓 Theme</a>
    </header>
    {nav}
    <main>{''.join(cards) if cards else '<p>Keine Beiträge gefunden.</p>'}</main>
    {nav}
</body>
</html>"""


if __name__ == "__main__":
    with socketserver.ThreadingTCPServer(("127.0.0.1", PORT), ArchiveHandler) as httpd:
        print(f"Server läuft unter: http://localhost:{PORT}")
        print("Beenden mit Strg+C")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nServer beendet.")
