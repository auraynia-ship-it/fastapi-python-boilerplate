import argparse
import base64
import html
import json
import mimetypes
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


SHOP = "ad1ec2-pb.myshopify.com"
API_VERSION = "2026-07"
ROOT = Path("products/gift_boxes/Trendy Bubble wand Automatic Machine")
STATE_PATH = Path("products/shopify_gift_boxes_state.json")
CATEGORY_ID = "gid://shopify/TaxonomyCategory/tg-5-1-4-3"
IMAGE_NAMES = [
    "WhatsAppImage2026-11-27at1.41.27PM.jpeg",
    "WhatsAppImage2026-11-27at1.41.28PM.jpeg",
    "D9E6D2DB-3382-414A-8AC0-9ACF1D584540.jpeg",
]


def request(method, path, token, payload=None):
    url = f"https://{SHOP}/admin/api/{API_VERSION}/{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "X-Shopify-Access-Token": token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method=method,
    )
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 429 or 500 <= exc.code < 600:
                time.sleep(2**attempt)
                continue
            raise RuntimeError(f"{method} {path} failed ({exc.code}): {body}") from exc
        except urllib.error.URLError:
            if attempt == 4:
                raise
            time.sleep(2**attempt)


def graphql(query, token, variables=None):
    req = urllib.request.Request(
        f"https://{SHOP}/admin/api/{API_VERSION}/graphql.json",
        data=json.dumps({"query": query, "variables": variables or {}}).encode("utf-8"),
        headers={"X-Shopify-Access-Token": token, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=90) as response:
        result = json.loads(response.read().decode("utf-8"))
    if result.get("errors"):
        raise RuntimeError(json.dumps(result["errors"]))
    return result["data"]


def description(title):
    safe_title = html.escape(title)
    return "\n".join([
        "<h3>Description</h3>",
        f"<p>Bring a little extra magic to playtime with the <strong>{safe_title}</strong>. Shaped like a blooming lotus, this automatic bubble wand pairs a cheerful flower design with colourful LED lights for an eye-catching bubble display.</p>",
        "<p>The multi-hole bubble head is designed to release plenty of bubbles at once, while the easy-to-hold handle makes it simple to enjoy at home or outdoors. The set includes the bubble wand and one bottle of bubble solution.</p>",
        "<p>A fun pick for birthdays, garden play, park visits, parties, and gifting, this light-up bubble maker is suitable for children aged 4 and up, as shown on the product packaging.</p>",
        "<h3>Specifications</h3>",
        "<table><tbody>",
        "<tr><td><strong>Product Type</strong></td><td>Automatic bubble wand</td></tr>",
        "<tr><td><strong>Design</strong></td><td>Blooming lotus flower</td></tr>",
        "<tr><td><strong>Bubble Outlets</strong></td><td>10 holes</td></tr>",
        "<tr><td><strong>Lighting</strong></td><td>Multicolour LED lights</td></tr>",
        "<tr><td><strong>Included</strong></td><td>1 bubble wand, 1 bottle of bubble solution</td></tr>",
        "<tr><td><strong>Recommended Age</strong></td><td>4 years and up</td></tr>",
        "<tr><td><strong>Net Quantity</strong></td><td>1 set</td></tr>",
        "</tbody></table>",
        "<h3>Care and Use</h3>",
        "<p>Use on a level surface and follow the instructions supplied with the product. Keep the bubble solution closed when not in use, and store the wand in a dry place away from direct heat. Adult supervision is recommended for young children.</p>",
        "<h3>Customer Satisfaction Guaranteed</h3>",
        f"<p>We want you to enjoy the <strong>{safe_title}</strong>. If you have any questions about your order, our customer service team is here to help.</p>",
        f"<h3>Order Your {safe_title} Today!</h3>",
        f"<p>Make birthdays, outdoor adventures, and everyday play more memorable with the <strong>{safe_title}</strong>. Add this colourful bubble-making set to your cart and let the fun begin.</p>",
        f"<h2>{safe_title}: Lotus-Inspired Light-Up Bubble Fun</h2>",
        f"<p>The <strong>{safe_title}</strong> features a bright blue handle, a lotus-style flower head, and a 10-hole bubble outlet. Multicolour lights add a playful glow as bubbles fill the air, and the included solution means the set is ready for bubble-filled fun.</p>",
    ])


def main():
    parser = argparse.ArgumentParser(description="Upload the bubble wand product without publishing it to any channel.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--no-publish",
        action="store_true",
        help="Required for a live run; create the product without publishing to any sales channel.",
    )
    args = parser.parse_args()
    if not args.dry_run and not args.no_publish:
        parser.error("pass --no-publish to confirm the product must remain off all sales channels")

    title = ROOT.name
    images = [ROOT / name for name in IMAGE_NAMES]
    for image_path in images:
        if not image_path.is_file():
            raise RuntimeError(f"Missing expected product image: {image_path}")

    if args.dry_run:
        print(f"DRY CREATE {title} | INR 999 | 3 images | category: Bubble Machines | template: gift-box | publish: no channels")
        return

    token = os.environ.get("SHOPIFY_ACCESS_TOKEN")
    if not token:
        raise SystemExit("Set SHOPIFY_ACCESS_TOKEN in the same terminal before running.")

    state = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else {}
    record = state.get("product")
    product_id = record.get("id") if record else None
    if not product_id:
        existing = request("GET", "products.json?limit=250&status=any", token).get("products", [])
        match = next((p for p in existing if p["title"].strip().casefold() == title.casefold()), None)
        if match:
            product_id = match["id"]
            print(f"RESUME existing product: {title} | {product_id}")
        else:
            encoded_images = []
            for image_path in images:
                mime = mimetypes.guess_type(image_path.name)[0] or "image/jpeg"
                encoded_images.append({
                    "attachment": base64.b64encode(image_path.read_bytes()).decode("ascii"),
                    "filename": image_path.name,
                    "alt": title,
                    "content_type": mime,
                })
            payload = {
                "product": {
                    "title": title,
                    "body_html": description(title),
                    "vendor": "Auraynia",
                    "product_type": "Toys",
                    "status": "active",
                    "published": False,
                    "template_suffix": "gift-box",
                    "handle": "trendy-bubble-wand-automatic-machine",
                    "tags": "Auraynia, Toys, Bubble Wand, Bubble Machine, Gift Box",
                    "variants": [{
                        "price": "999",
                        "compare_at_price": "1999",
                        "inventory_management": "shopify",
                        "inventory_quantity": 500,
                        "taxable": True,
                        "requires_shipping": True,
                    }],
                    "images": encoded_images,
                }
            }
            created = request("POST", "products.json", token, payload)["product"]
            product_id = created["id"]
            state["product"] = {"id": product_id, "title": title}
            STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
            STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
            print(f"CREATED {title} with {len(created.get('images', []))} images | unpublished")

    update = """
    mutation UpdateGiftBox($identifier: ProductUpdateIdentifiers!, $product: ProductUpdateInput!) {
      productUpdate(identifier: $identifier, product: $product) {
        product { id title status templateSuffix category { fullName } }
        userErrors { field message }
      }
    }
    """
    result = graphql(update, token, {
        "identifier": {"id": f"gid://shopify/Product/{product_id}"},
        "product": {
            "category": CATEGORY_ID,
            "productType": "Toys",
            "templateSuffix": "gift-box",
            "status": "ACTIVE",
        },
    })["productUpdate"]
    if result["userErrors"]:
        raise RuntimeError(f"Category/template update failed: {result['userErrors']}")

    check = graphql("""
    query VerifyGiftBox($id: ID!) {
      product(id: $id) {
        title status templateSuffix category { fullName }
        resourcePublicationsV2(first: 20) { nodes { isPublished publication { name } } }
      }
    }
    """, token, {"id": f"gid://shopify/Product/{product_id}"})["product"]
    published_channels = [
        item["publication"]["name"]
        for item in check["resourcePublicationsV2"]["nodes"]
        if item["isPublished"]
    ]
    state["product"] = {
        "id": product_id,
        "title": title,
        "category": check["category"]["fullName"],
        "template": check["templateSuffix"],
        "published_channels": published_channels,
    }
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    if published_channels:
        raise RuntimeError(f"Product is published to channels unexpectedly: {published_channels}. It was not unpublished automatically.")
    print(f"VERIFIED {title} | {check['category']['fullName']} | template {check['templateSuffix']} | 0 published channels")


if __name__ == "__main__":
    main()
