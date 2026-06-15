"""
Amazon新着商品スクレイパー
高単価・レビュー少なめの商品を発見してアフィリエイト対象として返す
"""

import re
import time
import random
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urljoin, urlparse, parse_qs

import httpx
from bs4 import BeautifulSoup
from tenacity import retry, stop_after_attempt, wait_exponential
from rich.console import Console

console = Console()

# Amazonのbot検知を避けるためのUser-Agent一覧
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
]


@dataclass
class Product:
    name: str
    asin: str
    price: int                        # 円
    url: str
    affiliate_url: str
    category: str
    image_url: str = ""
    description: str = ""
    specs: dict = field(default_factory=dict)
    review_count: int = 0
    rating: float = 0.0
    brand: str = ""


def _make_headers() -> dict:
    return {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept-Language": "ja-JP,ja;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "DNT": "1",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    }


def _extract_asin_from_url(url: str) -> Optional[str]:
    """URLからASINを抽出する"""
    patterns = [
        r"/dp/([A-Z0-9]{10})",
        r"/gp/product/([A-Z0-9]{10})",
        r"/ASIN/([A-Z0-9]{10})",
    ]
    for pattern in patterns:
        m = re.search(pattern, url)
        if m:
            return m.group(1)
    return None


def _parse_price(price_str: str) -> int:
    """価格文字列を整数（円）に変換"""
    cleaned = re.sub(r"[^\d]", "", price_str)
    return int(cleaned) if cleaned else 0


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def _fetch_page(url: str, client: httpx.Client) -> BeautifulSoup:
    time.sleep(random.uniform(1.5, 3.5))
    resp = client.get(url, headers=_make_headers(), follow_redirects=True, timeout=15)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "lxml")


def _make_affiliate_url(asin: str, associate_tag: str) -> str:
    return f"https://www.amazon.co.jp/dp/{asin}?tag={associate_tag}"


def scrape_new_releases(
    category_url: str,
    category_name: str,
    associate_tag: str,
    min_price: int = 20000,
    max_price: int = 500000,
    max_reviews: int = 100,
    max_products: int = 10,
) -> list[Product]:
    """
    Amazonの新着商品ページから条件に合う商品リストを返す
    """
    products: list[Product] = []

    with httpx.Client() as client:
        console.log(f"[bold cyan]Scanning:[/] {category_name} ({category_url})")
        try:
            soup = _fetch_page(category_url, client)
        except Exception as e:
            console.log(f"[red]Failed to fetch category page:[/] {e}")
            return products

        # 新着商品一覧のリンクを収集
        items = soup.select("li.zg-item-immersion") or soup.select("div.zg-grid-general-faceout")
        if not items:
            # レイアウト違いに対応
            items = soup.select("div[data-component-type='s-search-result']")

        console.log(f"  Found {len(items)} items on listing page")

        for item in items[:max_products * 3]:  # フィルタで減るので多めに取得
            link_tag = item.select_one("a.a-link-normal[href*='/dp/']") or item.select_one("a[href*='/dp/']")
            if not link_tag:
                continue

            href = link_tag.get("href", "")
            asin = _extract_asin_from_url(href)
            if not asin:
                continue

            product_url = f"https://www.amazon.co.jp/dp/{asin}"

            # 価格チェック（リスト上でできる場合）
            price_tag = item.select_one(".a-price-whole") or item.select_one(".p13n-sc-price")
            if price_tag:
                price = _parse_price(price_tag.get_text())
                if price and (price < min_price or price > max_price):
                    continue

            # 商品詳細ページを取得
            try:
                detail = _fetch_product_detail(product_url, client, associate_tag, category_name)
            except Exception as e:
                console.log(f"  [yellow]Skip {asin}:[/] {e}")
                continue

            if not detail:
                continue

            # フィルタリング
            if detail.price < min_price or detail.price > max_price:
                console.log(f"  [dim]Price filter: {detail.name[:30]} ¥{detail.price:,}[/]")
                continue
            if detail.review_count > max_reviews:
                console.log(f"  [dim]Review filter: {detail.name[:30]} ({detail.review_count} reviews)[/]")
                continue

            console.log(f"  [green]✓[/] {detail.name[:50]} ¥{detail.price:,} ({detail.review_count} reviews)")
            products.append(detail)

            if len(products) >= max_products:
                break

    return products


def _fetch_product_detail(
    url: str,
    client: httpx.Client,
    associate_tag: str,
    category: str,
) -> Optional[Product]:
    """Amazon商品詳細ページから情報を抽出"""
    soup = _fetch_page(url, client)
    asin = _extract_asin_from_url(url)
    if not asin:
        return None

    # 商品名
    name_tag = soup.select_one("#productTitle")
    if not name_tag:
        return None
    name = name_tag.get_text(strip=True)

    # 価格
    price = 0
    for selector in ["#priceblock_ourprice", "#priceblock_dealprice", ".a-price .a-offscreen", "#price_inside_buybox"]:
        tag = soup.select_one(selector)
        if tag:
            price = _parse_price(tag.get_text())
            if price:
                break

    # レビュー数
    review_count = 0
    review_tag = soup.select_one("#acrCustomerReviewText")
    if review_tag:
        m = re.search(r"[\d,]+", review_tag.get_text())
        if m:
            review_count = int(m.group().replace(",", ""))

    # 評価
    rating = 0.0
    rating_tag = soup.select_one("span.reviewCountTextLinkedHistogram")
    if rating_tag:
        m = re.search(r"([\d.]+)", rating_tag.get("title", ""))
        if m:
            rating = float(m.group(1))

    # ブランド
    brand = ""
    brand_tag = soup.select_one("#bylineInfo") or soup.select_one(".po-brand .po-break-word")
    if brand_tag:
        brand = brand_tag.get_text(strip=True).replace("ブランド: ", "").replace("Visit the ", "").split(" Store")[0]

    # 説明文
    description = ""
    desc_tag = soup.select_one("#feature-bullets")
    if desc_tag:
        bullets = [li.get_text(strip=True) for li in desc_tag.select("li span.a-list-item")]
        description = "\n".join(f"• {b}" for b in bullets if b)

    # スペック表
    specs: dict = {}
    for row in soup.select("#productDetails_techSpec_section_1 tr, #productDetails_db_sections tr"):
        cells = row.select("th, td")
        if len(cells) == 2:
            key = cells[0].get_text(strip=True)
            val = cells[1].get_text(strip=True)
            if key and val:
                specs[key] = val

    # 商品画像
    image_url = ""
    img_tag = soup.select_one("#landingImage") or soup.select_one("#imgBlkFront")
    if img_tag:
        image_url = img_tag.get("src", "") or img_tag.get("data-old-hires", "")

    return Product(
        name=name,
        asin=asin,
        price=price,
        url=url,
        affiliate_url=_make_affiliate_url(asin, associate_tag),
        category=category,
        image_url=image_url,
        description=description,
        specs=specs,
        review_count=review_count,
        rating=rating,
        brand=brand,
    )


def find_products(config: dict) -> list[Product]:
    """設定ファイルに従い全カテゴリをスキャンして商品リストを返す"""
    associate_tag = config["amazon"]["associate_tag"]
    pf = config.get("product_filter", {})
    min_price = pf.get("min_price", 20000)
    max_price = pf.get("max_price", 500000)
    max_reviews = pf.get("max_reviews", 100)
    max_per_run = config["pipeline"].get("max_products_per_run", 5)

    all_products: list[Product] = []

    for cat in config["amazon"]["categories"]:
        if len(all_products) >= max_per_run:
            break
        products = scrape_new_releases(
            category_url=cat["url"],
            category_name=cat["name"],
            associate_tag=associate_tag,
            min_price=min_price,
            max_price=max_price,
            max_reviews=max_reviews,
            max_products=max_per_run - len(all_products),
        )
        all_products.extend(products)

    return all_products[:max_per_run]
