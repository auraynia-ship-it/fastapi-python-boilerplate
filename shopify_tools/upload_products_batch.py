import argparse
import base64
import html
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


ROOT = Path("products")
STATE_PATH = ROOT / "shopify_batch_upload_state.json"
API_VERSION = "2026-07"
SHOP = "ad1ec2-pb.myshopify.com"

CATEGORY_BY_TYPE = {
    "Necklaces": "gid://shopify/TaxonomyCategory/aa-6-8",
    "Earrings": "gid://shopify/TaxonomyCategory/aa-6-6",
}

PRODUCTS = [
    {"title": "Horizon Solitaire Necklace - 18K Gold Plated", "folder": "necklaces/Horizon Solitaire Necklace - 18K Gold Plated", "kind": "Necklaces", "price": 1399, "visual": "a fine gold-tone chain with a brilliant oval-cut solitaire pendant", "detail": "The clear, faceted center stone is held in a polished gold-tone setting, creating a bright focal point against the delicate chain.", "design": "Solitaire / Minimal", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 necklace"},
    {"title": "Mermaid Shimmer Necklace", "folder": "necklaces/Mermaid Shimmer Necklace", "kind": "Necklaces", "price": 1199, "visual": "a delicate gold-tone necklace with a clear crystal pendant shaped like a mermaid tail", "detail": "The two marquise-like stones form a shimmering tail-inspired silhouette that brings a playful coastal touch to the fine chain.", "design": "Mermaid Tail / Crystal", "finish": "18K Gold Plated (per supplied price list)", "closure": "Not specified", "qty": "1 necklace"},
    {"title": "Sunlit Rose Necklace - 18K Gold Plated", "folder": "necklaces/Sunlit Rose Necklace - 18K Gold Plated", "kind": "Necklaces", "price": 999, "visual": "a polished gold-tone chain with a round bezel-set crystal pendant", "detail": "The smooth circular frame surrounds a bright faceted stone, giving this simple necklace a clean, luminous finish.", "design": "Solitaire / Minimal", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 necklace"},
    {"title": "Aura Orbit Necklace - 18K Gold Plated", "folder": "necklaces/Aura Orbit Necklace - 18K Gold Plated", "kind": "Necklaces", "price": 899, "visual": "a layered gold-tone lariat necklace with round bezel-set crystal accents", "detail": "Two fine chain layers meet in a long drop, finished with sparkling round stones for a softly elegant statement.", "design": "Layered / Lariat", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 necklace"},
    {"title": "The Lyra Pendant Necklace - 18K Gold Plated", "folder": "necklaces/The Lyra Pendant Necklace - 18K Gold Plated", "kind": "Necklaces", "price": 999, "visual": "a delicate gold-tone necklace with a cluster of tiny floral and heart charms", "detail": "The petite charms gather at the center of the chain, creating a playful layered look with fine, polished detail.", "design": "Charm / Floral", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 necklace"},
    {"title": "The Siren Lariat Chain - 18K Gold Plated", "folder": "necklaces/The Siren Lariat Chain - 18K Gold Plated-20261031T182512Z-1-001/The Siren Lariat Chain - 18K Gold Plated", "kind": "Necklaces", "price": 1119, "visual": "a layered gold-tone Y necklace with an elegant long lariat drop", "detail": "Fine layered chains frame the neckline before falling into a sleek vertical drop, making this piece easy to wear alone or over a simple neckline.", "design": "Layered / Lariat", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 necklace"},
    {"title": "Audrey Drop Earrings - 18K Gold Plated", "folder": "Earrings/Audrey Drop Earrings - 18K Gold Plated", "kind": "Earrings", "price": 1199, "visual": "gold-tone drop earrings with a sparkling round crystal framed by a delicate setting", "detail": "A bright round stone hangs below a fine connector, bringing a graceful touch of movement and shine.", "design": "Crystal / Drop", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 pair"},
    {"title": "Daily Dazzle Earring - 18K Gold Plated", "folder": "Earrings/Daily Dazzle Earring - 18K Gold Plated", "kind": "Earrings", "price": 1199, "visual": "gold-tone hoop earrings with a sparkling decorative drop", "detail": "The polished hoop shape and small crystal accent offer an easy-to-style look that moves comfortably from daytime outfits to evening plans.", "design": "Hoop / Crystal", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 pair"},
    {"title": "Darling Bow Huggies - 18K Gold Plated", "folder": "Earrings/Darling Bow Huggies - 18K Gold Plated", "kind": "Earrings", "price": 999, "visual": "gold-tone huggie earrings with a delicate bow-inspired detail", "detail": "A softly sculpted silhouette and polished finish give these compact earrings a charming accent for everyday styling.", "design": "Bow / Huggie", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 pair"},
    {"title": "Everyday Glow Huggies - 18K Gold Plated", "folder": "Earrings/Everyday Glow Huggies - 18K Gold Plated", "kind": "Earrings", "price": 1199, "visual": "gold-tone huggie hoops with a bright crystal-set accent", "detail": "The close-fitting hoop profile keeps the look refined, while the sparkling detail adds a subtle lift to everyday outfits.", "design": "Huggie / Crystal", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 pair"},
    {"title": "Ledina Drop Earrings - 18K Gold Plated", "folder": "Earrings/Ledina Drop Earrings - 18K Gold Plated", "kind": "Earrings", "price": 1499, "visual": "gold-tone drop earrings with layered clear stones and a faceted teardrop finish", "detail": "A sequence of sparkling shapes leads to a bold teardrop stone, creating an elegant statement with graceful movement.", "design": "Teardrop / Crystal", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 pair"},
    {"title": "Lucky Spiral Bloom Earring - 18K Gold Plated", "folder": "Earrings/Lucky Spiral Bloom Earring - 18K Gold Plated", "kind": "Earrings", "price": 1199, "visual": "gold-tone earrings with a sculptural spiral bloom motif", "detail": "The curved floral form creates a dimensional focal point, bringing a playful, polished accent to a simple outfit.", "design": "Spiral / Floral", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 pair"},
    {"title": "Petal Bloom Earrings - 18K Gold Plated", "folder": "Earrings/Petal Bloom Earrings - 18K Gold Plated", "kind": "Earrings", "price": 1199, "visual": "gold-tone floral earrings with petal-shaped crystal details", "detail": "The flower-inspired silhouette brings a soft, feminine sparkle, with faceted petal accents that catch the light.", "design": "Floral / Crystal", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 pair"},
    {"title": "Starlight Earcuff", "folder": "Earrings/Starlight Earcuff", "kind": "Earrings", "price": 799, "visual": "a silver-tone ear cuff with a sparkling accent", "detail": "The curved cuff design offers a modern ear-styling option, with a bright stone detail that adds a subtle glint.", "design": "Earcuff / Minimal", "finish": "Silver Tone (as pictured)", "closure": "Slip-on cuff", "qty": "1 piece"},
    {"title": "The Clara Huggies - 18K Gold Plated", "folder": "Earrings/The Clara Huggies - 18K Gold Plated", "kind": "Earrings", "price": 1199, "visual": "gold-tone huggie earrings with a polished, softly rounded profile", "detail": "Their compact shape and smooth finish make these huggies an easy choice for daily wear, whether styled alone or paired with other earrings.", "design": "Huggie / Classic", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 pair"},
    {"title": "Three Wishes Heart Earring - 18K Gold Plated", "folder": "Earrings/Three Wishes Heart Earring - 18K Gold Plated", "kind": "Earrings", "price": 1499, "visual": "gold-tone heart earrings with a colorful assortment of dangling charm details", "detail": "Layered heart shapes and jewel-toned accents create a playful statement, with each drop adding color and movement.", "design": "Heart / Charm", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 pair"},
    {"title": "Wavy Star Hoops - 18K Gold Plated", "folder": "Earrings/Wavy Star Hoops - 18K Gold Plated", "kind": "Earrings", "price": 499, "visual": "gold-tone open hoops shaped with a softly wavy star outline", "detail": "The sculptural star-inspired curves give a familiar hoop silhouette a playful update with a polished golden finish.", "design": "Star / Hoop", "finish": "18K Gold Plated", "closure": "Not specified", "qty": "1 pair"},
    {"title": "Whimsy Charm Earset - 18K Gold Plated", "folder": "Earrings/Whimsy Charm Earset - 18K Gold Plated", "kind": "Earrings", "price": 999, "visual": "a mix-and-match earset of gold-tone hoops and playful miniature charms", "detail": "The assortment includes colorful and symbolic motifs, so the pieces can be combined for a lively look or worn individually for a subtler accent.", "design": "Charm / Mix-and-match", "finish": "18K Gold Plated", "closure": "Hoop style; fastening not specified", "qty": "1 earset"},
]


def slug(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:240]


def description_html(product):
    title = html.escape(product["title"])
    visual = html.escape(product["visual"])
    detail = html.escape(product["detail"])
    finish = html.escape(product["finish"])
    design = html.escape(product["design"])
    kind = "pendant necklace" if product["kind"] == "Necklaces" else "pair of earrings" if product["qty"] == "1 pair" else "earring"
    opener = "jewellery collection" if product["kind"] == "Necklaces" else "earring collection"
    return "\n".join([
        "<h3>Description</h3>",
        f"<p>Add a graceful finishing touch to your {opener} with the <strong>{title}</strong>. Designed as {visual}, this piece brings polished detail and an elegant feel to everyday styling.</p>",
        f"<p>{detail} Its versatile silhouette pairs easily with casual looks, occasion outfits, or other favourite pieces.</p>",
        f"<p>Made for everyday wear, celebrations, and thoughtful gifting, the <strong>{title}</strong> is a lovely addition to any jewellery collection.</p>",
        "<h3>Specifications</h3>",
        "<table><tbody>",
        f"<tr><td><strong>Jewellery Type</strong></td><td>{html.escape(product['kind'])}</td></tr>",
        f"<tr><td><strong>Design</strong></td><td>{design}</td></tr>",
        f"<tr><td><strong>Finish</strong></td><td>{finish}</td></tr>",
        f"<tr><td><strong>Closure</strong></td><td>{html.escape(product['closure'])}</td></tr>",
        f"<tr><td><strong>Net Quantity</strong></td><td>{html.escape(product['qty'])}</td></tr>",
        "</tbody></table>",
        "<h3>Care for Your Jewelry</h3>",
        f"<p>To keep your <strong>{title}</strong> looking beautiful, store it in a soft pouch or jewellery box when not in use. Avoid direct contact with perfumes, lotions, cosmetics, harsh chemicals, and excessive moisture.</p>",
        "<p>After wearing, gently wipe the piece with a soft, dry cloth. Store it separately from other jewellery to help prevent scratches and tangling.</p>",
        "<h3>Customer Satisfaction Guaranteed</h3>",
        f"<p>We take pride in offering thoughtfully designed jewellery for everyday style and special moments. We want you to love your <strong>{title}</strong>, and our customer service team is here to help with any questions.</p>",
        f"<h3>Order Your {title} Today!</h3>",
        f"<p>Add the <strong>{title}</strong> to your collection for a polished accent that works from day to evening. Whether you are treating yourself or choosing a meaningful gift, this {kind} is a beautiful choice. <strong>Add to Cart today and complete your look with effortless shine.</strong></p>",
        f"<h2>{title}: A Polished Finishing Touch</h2>",
        f"<p>Introducing the <strong>{title}</strong>, a thoughtfully styled design with a {design.lower()} look. Finished in {finish.lower()}, it adds a considered detail to both simple and dressier outfits.</p>",
    ])


def image_files(product):
    folder = ROOT / product["folder"]
    allowed = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
    return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in allowed), key=lambda p: p.name.lower())


def request(shop, token, method, path, payload=None):
    url = f"https://{shop}/admin/api/{API_VERSION}/{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={
        "X-Shopify-Access-Token": token,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }, method=method)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            if exc.code == 429 or 500 <= exc.code < 600:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"{method} {path} failed with HTTP {exc.code}: {raw}") from exc
        except urllib.error.URLError:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)


def graphql(shop, token, query, variables=None):
    req = urllib.request.Request(
        f"https://{shop}/admin/api/{API_VERSION}/graphql.json",
        data=json.dumps({"query": query, "variables": variables or {}}).encode("utf-8"),
        headers={"X-Shopify-Access-Token": token, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def read_state():
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    return {"products": {}}


def save_state(state):
    STATE_PATH.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    token = os.environ.get("SHOPIFY_ACCESS_TOKEN")
    if not args.dry_run and not token:
        raise SystemExit("Set SHOPIFY_ACCESS_TOKEN before running.")
    state = read_state()
    if args.verify:
        query = """
        query($id: ID!) {
          product(id: $id) {
            title vendor productType status templateSuffix
            category { fullName }
            media(first: 25) { nodes { id } }
            variants(first: 5) { nodes { price compareAtPrice inventoryQuantity } }
          }
        }
        """
        issues = []
        checked = 0
        for index, product in enumerate(PRODUCTS, start=1):
            saved = state["products"].get(str(index))
            if not saved:
                issues.append(f"Missing local state: {product['title']}")
                continue
            result = graphql(SHOP, token, query, {"id": f"gid://shopify/Product/{saved['id']}"})
            if result.get("errors"):
                issues.append(f"GraphQL error for {product['title']}: {result['errors']}")
                continue
            actual = result["data"]["product"]
            if not actual:
                issues.append(f"Product not found: {product['title']}")
                continue
            variant = actual["variants"]["nodes"][0] if actual["variants"]["nodes"] else {}
            checks = {
                "title": actual["title"] == product["title"],
                "vendor": actual["vendor"] == "Auraynia",
                "type": actual["productType"] == product["kind"],
                "active": actual["status"] == "ACTIVE",
                "template": actual["templateSuffix"] == ("necklace-products" if product["kind"] == "Necklaces" else "earrings-product"),
                "category": (actual["category"] or {}).get("fullName") == f"Apparel & Accessories > Jewelry > {product['kind']}",
                "price": variant.get("price") == f"{product['price']}.00",
                "compare price": variant.get("compareAtPrice") == "1999.00",
                "inventory": variant.get("inventoryQuantity") == 500,
                "images": len(actual["media"]["nodes"]) == len(image_files(product)) == len(saved["images"]),
            }
            failed = [name for name, okay in checks.items() if not okay]
            if failed:
                issues.append(f"{product['title']}: {', '.join(failed)}")
            checked += 1
        print(json.dumps({"checked": checked, "issues": issues}, indent=2))
        return
    existing = [] if args.dry_run else request(SHOP, token, "GET", "products.json?limit=250&status=any").get("products", [])
    by_title = {p["title"].strip().casefold(): p for p in existing}
    for index, product in enumerate(PRODUCTS, start=1):
        key = product["title"].casefold()
        files = image_files(product)
        if not files:
            raise RuntimeError(f"No product images found for {product['title']}")
        if key in by_title:
            print(f"SKIP existing title: {product['title']}")
            continue
        if str(index) in state["products"]:
            print(f"SKIP uploaded state: {product['title']}")
            continue
        print(f"{'DRY ' if args.dry_run else ''}CREATE {product['title']} | {product['price']} | {len(files)} images")
        if args.dry_run:
            continue
        payload = {"product": {
            "title": product["title"],
            "body_html": description_html(product),
            "vendor": "Auraynia",
            "product_type": product["kind"],
            "status": "active",
            "handle": slug(product["title"]),
            "template_suffix": "necklace-products" if product["kind"] == "Necklaces" else "earrings-product",
            "tags": f"Auraynia, {product['kind']}, {product['design'].split(' / ')[0]}, {product['finish']}",
            "variants": [{
                "price": str(product["price"]),
                "compare_at_price": "1999",
                "inventory_management": "shopify",
                "inventory_quantity": 500,
                "sku": f"AUR-BATCH-{slug(product['title'])[:40]}",
                "taxable": True,
                "requires_shipping": True,
            }],
        }}
        created = request(SHOP, token, "POST", "products.json", payload)["product"]
        product_id = created["id"]
        uploaded_images = []
        for image_index, path in enumerate(files, start=1):
            mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
            payload = {"image": {
                "attachment": base64.b64encode(path.read_bytes()).decode("ascii"),
                "filename": f"{slug(product['title'])}-{image_index}{path.suffix.lower()}",
                "alt": product["title"],
            }}
            image = request(SHOP, token, "POST", f"products/{product_id}/images.json", payload)["image"]
            uploaded_images.append(image["id"])
            time.sleep(0.5)
        mutation = """
        mutation($input: ProductInput!) {
          productUpdate(input: $input) {
            product { id category { fullName } }
            userErrors { field message }
          }
        }
        """
        result = graphql(SHOP, token, mutation, {"input": {
            "id": f"gid://shopify/Product/{product_id}",
            "category": CATEGORY_BY_TYPE[product["kind"]],
        }})
        response = result.get("data", {}).get("productUpdate", {})
        if result.get("errors") or response.get("userErrors"):
            raise RuntimeError(f"Category update failed for {product['title']}: {result.get('errors') or response.get('userErrors')}")
        state["products"][str(index)] = {
            "id": product_id,
            "title": product["title"],
            "price": product["price"],
            "images": uploaded_images,
            "category": response["product"]["category"]["fullName"],
        }
        save_state(state)
        print(f"CREATED {product['title']} | {len(uploaded_images)} images | {state['products'][str(index)]['category']}")
        time.sleep(0.5)

    print(f"Done. Local state: {STATE_PATH.resolve()}")


if __name__ == "__main__":
    main()
