#!/usr/bin/env python3
"""
AI アフィリエイトレビュー自動化エージェント
使い方: python main.py [--config config.yaml] [--dry-run]
"""

import os
import re
import sys
from pathlib import Path

import click
import yaml
from dotenv import load_dotenv
from rich.console import Console

load_dotenv()
console = Console()


def _expand_env_vars(obj):
    """設定値の ${VAR} を環境変数で再帰的に置換する"""
    if isinstance(obj, str):
        return re.sub(r'\$\{(\w+)\}', lambda m: os.environ.get(m.group(1), m.group(0)), obj)
    if isinstance(obj, dict):
        return {k: _expand_env_vars(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_expand_env_vars(i) for i in obj]
    return obj


@click.command()
@click.option("--config", "-c", default="config.yaml", help="設定ファイルパス")
@click.option("--dry-run", is_flag=True, help="投稿せずに記事生成のみ（outputフォルダに保存）")
@click.option("--product-url", "-p", default=None, help="特定のAmazon商品URLを直接指定して記事生成")
def main(config: str, dry_run: bool, product_url: str | None):
    """
    Amazon新着商品を自動発見してレビュー記事を生成・投稿するエージェント
    """
    cfg_path = Path(config)
    if not cfg_path.exists():
        console.print(f"[red]設定ファイルが見つかりません: {config}[/]")
        console.print("config.example.yaml をコピーして config.yaml を作成してください。")
        sys.exit(1)

    with open(cfg_path, encoding="utf-8") as f:
        cfg = _expand_env_vars(yaml.safe_load(f))

    if dry_run:
        cfg["pipeline"]["dry_run"] = True

    # 特定商品を直接指定した場合
    if product_url:
        _run_single_product(product_url, cfg)
        return

    # 通常の全自動フロー
    from src.pipeline import run
    run(cfg)


def _run_single_product(url: str, cfg: dict):
    """特定のAmazon URLを指定して記事を1件生成・投稿"""
    import httpx
    from bs4 import BeautifulSoup
    from src.product_finder import _fetch_product_detail
    from src.article_generator import generate_article
    from src.poster import create_poster
    from src.pipeline import _save_article_locally

    associate_tag = cfg["amazon"]["associate_tag"]

    console.print(f"[cyan]商品ページを取得中:[/] {url}")
    with httpx.Client() as client:
        product = _fetch_product_detail(url, client, associate_tag, "指定商品")

    if not product:
        console.print("[red]商品情報の取得に失敗しました[/]")
        return

    console.print(f"[green]✓[/] {product.name} ¥{product.price:,}")
    article = generate_article(product, cfg)

    if cfg["pipeline"].get("dry_run"):
        _save_article_locally(article)
        console.print(f"[dim]output/ フォルダに保存しました[/]")
        return

    poster = create_poster(cfg)
    platform_cfg = cfg["poster"][cfg["poster"]["platform"]]
    result = poster.post(
        title=article["title"],
        body=article["body"],
        tags=article["tags"],
        publish=platform_cfg.get("publish", True),
    )
    poster.close()

    if result["success"]:
        console.print(f"[bold green]投稿完了:[/] {result['url']}")
    else:
        console.print(f"[red]投稿失敗:[/] {result.get('error', '')}")


if __name__ == "__main__":
    main()
