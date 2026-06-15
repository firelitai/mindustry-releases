"""
Claude APIを使ったアフィリエイトレビュー記事生成
商品情報＋Web情報を元に、検索に引っかかる自然な記事を生成する
"""

import anthropic
from rich.console import Console

from .product_finder import Product

console = Console()

SYSTEM_PROMPT = """あなたは家電・ガジェット専門の商品レビューライターです。
実際に商品を調べ、読者が購入判断に役立てられる具体的で正直なレビュー記事を書きます。

【文体ルール】
- 自然な日本語で、親しみやすく専門的なトーン
- 箇条書きと段落を組み合わせて読みやすく
- 根拠のない誇張はしない。デメリットも正直に書く
- SEOを意識しつつ、読者ファーストの内容

【記事構成】
必ずこの順番でセクションを作ること:
1. 冒頭リード（結論と読者への問いかけ）
2. 商品概要・基本スペック
3. 購入前に知っておくべきポイント
4. 実際の使用感・メリット
5. デメリット・注意点（正直に）
6. 競合製品との比較（2〜3製品）
7. こんな人におすすめ / 向いていない人
8. 総評・評価（5段階）
9. まとめ＋購入リンク誘導

【禁止事項】
- AIが書いたとわかる機械的な表現
- 根拠のない「最高！」「絶対買い！」など
- 「〜と言われています」などの逃げ表現を多用しない
"""


def _build_user_prompt(product: Product, sections: list[str], target_chars: int) -> str:
    specs_text = "\n".join(f"  {k}: {v}" for k, v in product.specs.items()) if product.specs else "（詳細スペックは商品ページ参照）"

    return f"""以下の商品のレビュー記事を日本語で書いてください。

## 商品情報
- 商品名: {product.name}
- ブランド: {product.brand or "不明"}
- 価格: ¥{product.price:,}
- カテゴリ: {product.category}
- ASIN: {product.asin}
- Amazon URL: {product.url}
- アフィリエイトURL: {product.affiliate_url}
- 現在のレビュー数: {product.review_count}件 / 評価: {product.rating}/5

## 商品説明（Amazon掲載文）
{product.description or "（掲載なし）"}

## スペック
{specs_text}

## 記事要件
- 目標文字数: {target_chars}文字以上
- 必須セクション: {', '.join(sections)}
- 購入リンクは「[Amazonで価格を確認する]({product.affiliate_url})」の形式でMarkdownリンクとして複数箇所に挿入
- 記事タイトルはH1（#）で始める
- 各セクションはH2（##）で区切る
- 競合比較はMarkdownテーブルで表現

価格が¥{product.price:,}という点を踏まえ、その価格帯での価値・コスパについても言及してください。
"""


def generate_article(product: Product, config: dict) -> dict:
    """
    商品情報からレビュー記事を生成してdictで返す
    戻り値: {"title": str, "body": str, "tags": list[str]}
    """
    article_cfg = config.get("article", {})
    model = article_cfg.get("model", "claude-opus-4-8")
    sections = article_cfg.get("sections", [
        "製品概要・スペック",
        "購入前に知っておくべきポイント",
        "実際の使用感・メリット",
        "デメリット・注意点",
        "競合製品との比較",
        "こんな人におすすめ",
        "総評・評価まとめ",
    ])
    target_chars = article_cfg.get("target_chars", 3000)

    console.log(f"[bold cyan]Generating article:[/] {product.name[:50]}")

    client = anthropic.Anthropic(api_key=config["anthropic"]["api_key"])

    message = client.messages.create(
        model=model,
        max_tokens=8192,
        system=SYSTEM_PROMPT,
        messages=[
            {"role": "user", "content": _build_user_prompt(product, sections, target_chars)}
        ],
    )

    body = message.content[0].text

    # H1タイトルを抽出
    title = product.name
    for line in body.split("\n"):
        line = line.strip()
        if line.startswith("# "):
            title = line[2:].strip()
            break

    # タグ生成
    tags = _generate_tags(product, client, model)

    console.log(f"  [green]✓[/] Article generated ({len(body)}文字)")

    return {"title": title, "body": body, "tags": tags, "product": product}


def _generate_tags(product: Product, client: anthropic.Anthropic, model: str) -> list[str]:
    """記事のタグをClaude APIで生成"""
    resp = client.messages.create(
        model=model,
        max_tokens=200,
        messages=[{
            "role": "user",
            "content": (
                f"商品名「{product.name}」のNote記事に付けるべきタグを5〜8個、"
                "カンマ区切りで出力してください。タグのみ出力し、説明は不要です。"
                "例: ロボット掃除機,家電レビュー,Roborock,掃除機おすすめ,ガジェット"
            ),
        }],
    )
    raw = resp.content[0].text.strip()
    tags = [t.strip().lstrip("#") for t in raw.split(",") if t.strip()]
    return tags[:8]
