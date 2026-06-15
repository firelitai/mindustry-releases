"""
Note.com / はてなブログへの記事投稿
Note.comは非公式APIエンドポイント、はてなはAtomPub APIを使用
"""

import base64
import json
import re
import time
from xml.etree import ElementTree as ET

import httpx
from rich.console import Console

console = Console()


# ─────────────────────────── Note.com ────────────────────────────

class NotePoster:
    BASE = "https://note.com"
    API = "https://note.com/api"

    def __init__(self, email: str, password: str):
        self._email = email
        self._password = password
        self._client = httpx.Client(
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "application/json, text/plain, */*",
                "Origin": "https://note.com",
                "Referer": "https://note.com/",
            },
            follow_redirects=True,
            timeout=30,
        )
        self._logged_in = False
        self._user_key = None

    def login(self) -> bool:
        """Note.comにログイン"""
        # まずCSRFトークンを取得
        resp = self._client.get(f"{self.BASE}/login")
        token = self._extract_csrf(resp.text)

        payload = {
            "login": self._email,
            "password": self._password,
        }
        if token:
            payload["authenticity_token"] = token

        resp = self._client.post(
            f"{self.API}/v1/sessions",
            json={"login": self._email, "password": self._password},
            headers={"Content-Type": "application/json"},
        )

        if resp.status_code in (200, 201):
            data = resp.json()
            self._user_key = data.get("data", {}).get("userKey") or data.get("data", {}).get("user_key")
            self._logged_in = True
            console.log("[green]Note.com: ログイン成功[/]")
            return True

        console.log(f"[red]Note.com: ログイン失敗 status={resp.status_code}[/]")
        console.log(f"  Response: {resp.text[:200]}")
        return False

    def _extract_csrf(self, html: str) -> str:
        m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
        return m.group(1) if m else ""

    def post(self, title: str, body: str, tags: list[str], publish: bool = True) -> dict:
        """
        テキストノートを投稿する
        戻り値: {"url": str, "id": str, "success": bool}
        """
        if not self._logged_in:
            if not self.login():
                return {"success": False, "error": "Login failed"}

        # Note.com APIへのリクエスト
        payload = {
            "name": title,
            "body": _markdown_to_note_body(body),
            "status": "published" if publish else "draft",
            "hashtag_list": tags,
        }

        resp = self._client.post(
            f"{self.API}/v2/text_notes",
            json=payload,
            headers={"Content-Type": "application/json"},
        )

        if resp.status_code in (200, 201):
            data = resp.json().get("data", {})
            note_key = data.get("key", "")
            user_key = self._user_key or data.get("user", {}).get("urlname", "")
            url = f"{self.BASE}/{user_key}/n/{note_key}" if note_key else ""
            console.log(f"[green]Note.com: 投稿完了[/] {url}")
            return {"success": True, "url": url, "id": note_key}

        console.log(f"[red]Note.com: 投稿失敗 status={resp.status_code}[/]")
        console.log(f"  Response: {resp.text[:300]}")
        return {"success": False, "error": resp.text}

    def close(self):
        self._client.close()


def _markdown_to_note_body(markdown: str) -> str:
    """
    MarkdownをNote.comが受け付けるHTMLに変換（簡易版）
    Note.comはリッチテキスト形式のJSONを使うが、
    APIではHTML文字列も受け付ける
    """
    html = markdown
    # H1 → 太字大見出し
    html = re.sub(r'^# (.+)$', r'<h1>\1</h1>', html, flags=re.MULTILINE)
    # H2 → 見出し
    html = re.sub(r'^## (.+)$', r'<h2>\1</h2>', html, flags=re.MULTILINE)
    # H3
    html = re.sub(r'^### (.+)$', r'<h3>\1</h3>', html, flags=re.MULTILINE)
    # 太字
    html = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', html)
    # リンク
    html = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', html)
    # 箇条書き
    html = re.sub(r'^[-*] (.+)$', r'<li>\1</li>', html, flags=re.MULTILINE)
    # 改行
    html = html.replace('\n\n', '</p><p>')
    return f"<p>{html}</p>"


# ─────────────────────────── はてなブログ ────────────────────────────

class HatenaPoster:
    """はてなブログ AtomPub API を使った投稿"""

    def __init__(self, hatena_id: str, blog_id: str, api_key: str):
        self._hatena_id = hatena_id
        self._blog_id = blog_id
        self._api_key = api_key
        token = base64.b64encode(f"{hatena_id}:{api_key}".encode()).decode()
        self._client = httpx.Client(
            headers={
                "Authorization": f"Basic {token}",
                "Content-Type": "application/atom+xml",
            },
            timeout=30,
        )

    @property
    def _endpoint(self) -> str:
        return f"https://blog.hatena.ne.jp/{self._hatena_id}/{self._blog_id}/atom/entry"

    def post(self, title: str, body: str, tags: list[str], publish: bool = True) -> dict:
        """
        はてなブログに投稿する
        戻り値: {"url": str, "id": str, "success": bool}
        """
        draft_flag = "no" if publish else "yes"

        categories_xml = "\n".join(
            f'<category term="{t}" />' for t in tags
        )

        body_html = _markdown_to_hatena_html(body)

        xml = f"""<?xml version="1.0" encoding="utf-8"?>
<entry xmlns="http://www.w3.org/2005/Atom"
       xmlns:app="http://www.w3.org/2007/app">
  <title>{_xml_escape(title)}</title>
  <content type="text/html">{_xml_escape(body_html)}</content>
  {categories_xml}
  <app:control>
    <app:draft>{draft_flag}</app:draft>
  </app:control>
</entry>"""

        resp = self._client.post(self._endpoint, content=xml.encode("utf-8"))

        if resp.status_code == 201:
            root = ET.fromstring(resp.text)
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            url = ""
            for link in root.findall("atom:link", ns):
                if link.get("rel") == "alternate":
                    url = link.get("href", "")
            entry_id = root.findtext("atom:id", "", ns)
            console.log(f"[green]はてな: 投稿完了[/] {url}")
            return {"success": True, "url": url, "id": entry_id}

        console.log(f"[red]はてな: 投稿失敗 status={resp.status_code}[/]")
        console.log(f"  Response: {resp.text[:300]}")
        return {"success": False, "error": resp.text}

    def close(self):
        self._client.close()


def _markdown_to_hatena_html(markdown: str) -> str:
    """Markdownをはてなブログ用HTMLに変換"""
    html = markdown
    html = re.sub(r'^# (.+)$', r'<h1>\1</h1>', html, flags=re.MULTILINE)
    html = re.sub(r'^## (.+)$', r'<h2>\1</h2>', html, flags=re.MULTILINE)
    html = re.sub(r'^### (.+)$', r'<h3>\1</h3>', html, flags=re.MULTILINE)
    html = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', html)
    html = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', html)
    html = re.sub(r'^[-*] (.+)$', r'<li>\1</li>', html, flags=re.MULTILINE)
    html = re.sub(r'(<li>.*?</li>\n?)+', lambda m: f'<ul>{m.group(0)}</ul>', html, flags=re.DOTALL)
    # テーブル（簡易）はそのまま通す（はてなMarkdown記法が有効な場合もある）
    html = re.sub(r'\n\n+', '</p><p>', html)
    return f"<p>{html}</p>"


def _xml_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def create_poster(config: dict):
    """設定に応じたPosterインスタンスを返す"""
    platform = config["poster"]["platform"]
    if platform == "note":
        cfg = config["poster"]["note"]
        return NotePoster(email=cfg["email"], password=cfg["password"])
    elif platform == "hatena":
        cfg = config["poster"]["hatena"]
        return HatenaPoster(
            hatena_id=cfg["hatena_id"],
            blog_id=cfg["blog_id"],
            api_key=cfg["api_key"],
        )
    else:
        raise ValueError(f"Unknown platform: {platform}")
