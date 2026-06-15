"""
メインパイプライン
商品発見 → 記事生成 → 投稿 の全自動フロー
"""

import json
import time
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.table import Table

from .product_finder import find_products, Product
from .article_generator import generate_article
from .poster import create_poster

console = Console()
LOG_FILE = Path("results.jsonl")


def run(config: dict) -> list[dict]:
    """
    パイプライン全体を実行する
    戻り値: 投稿結果のリスト
    """
    dry_run = config["pipeline"].get("dry_run", False)
    delay = config["pipeline"].get("delay_between_posts", 30)

    console.rule("[bold blue]AI アフィリエイトレビュー自動化 開始[/]")
    if dry_run:
        console.print("[yellow bold]★ DRY RUN モード: 記事は投稿されません[/]")

    # Step 1: 商品発見
    console.rule("[cyan]Step 1: 商品スキャン[/]")
    products = find_products(config)

    if not products:
        console.print("[red]対象商品が見つかりませんでした。フィルター条件を緩めてください。[/]")
        return []

    _print_product_table(products)

    # Step 2: 記事生成 → 投稿
    console.rule("[cyan]Step 2: 記事生成 & 投稿[/]")
    poster = None if dry_run else create_poster(config)
    results = []

    try:
        for i, product in enumerate(products):
            console.print(f"\n[bold]({i+1}/{len(products)}) {product.name[:60]}[/]")

            # 記事生成
            article = generate_article(product, config)

            if dry_run:
                _save_article_locally(article)
                results.append({"product": product.name, "status": "dry_run", "url": ""})
                continue

            # 投稿
            publish = config["poster"][config["poster"]["platform"]].get("publish", True)
            result = poster.post(
                title=article["title"],
                body=article["body"],
                tags=article["tags"],
                publish=publish,
            )

            entry = {
                "timestamp": datetime.now().isoformat(),
                "product": product.name,
                "asin": product.asin,
                "price": product.price,
                "affiliate_url": product.affiliate_url,
                "status": "success" if result["success"] else "failed",
                "url": result.get("url", ""),
                "error": result.get("error", ""),
            }
            results.append(entry)
            _append_log(entry)

            if result["success"]:
                console.print(f"  [green bold]投稿完了:[/] {result['url']}")
            else:
                console.print(f"  [red]投稿失敗:[/] {result.get('error', '')[:100]}")

            if i < len(products) - 1:
                console.print(f"  [dim]{delay}秒待機中...[/]")
                time.sleep(delay)

    finally:
        if poster:
            poster.close()

    # 結果サマリー
    console.rule("[bold green]完了[/]")
    success_count = sum(1 for r in results if r.get("status") == "success")
    console.print(f"成功: {success_count}/{len(results)} 件")
    for r in results:
        status_icon = "[green]✓[/]" if r.get("status") == "success" else "[red]✗[/]"
        console.print(f"  {status_icon} {r['product'][:50]}")
        if r.get("url"):
            console.print(f"      → {r['url']}")

    return results


def _print_product_table(products: list[Product]):
    table = Table(title=f"対象商品 ({len(products)}件)", show_lines=True)
    table.add_column("商品名", max_width=40)
    table.add_column("価格", justify="right")
    table.add_column("レビュー数", justify="right")
    table.add_column("カテゴリ")
    for p in products:
        table.add_row(p.name[:40], f"¥{p.price:,}", str(p.review_count), p.category)
    console.print(table)


def _save_article_locally(article: dict):
    """DRY RUNモード: 記事をローカルファイルに保存"""
    out_dir = Path("output")
    out_dir.mkdir(exist_ok=True)
    product = article["product"]
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in product.asin)
    out_path = out_dir / f"{safe_name}.md"
    content = f"---\ntitle: {article['title']}\ntags: {', '.join(article['tags'])}\n---\n\n{article['body']}"
    out_path.write_text(content, encoding="utf-8")
    console.print(f"  [dim]Saved to {out_path}[/]")


def _append_log(entry: dict):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
