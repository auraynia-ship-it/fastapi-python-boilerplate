import argparse
import base64
import html
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path


SHOP = "ad1ec2-pb.myshopify.com"
API_VERSION = "2026-07"
TITLE = "KitKat Delights & Gold Heart Necklace Gift Combo"
ROOT = Path("products/gift_boxes") / TITLE
STATE_PATH = Path("products/shopify_kitkat_heart_gift_combo_state.json")
CATEGORY_ID = "gid://shopify/TaxonomyCategory/aa-6-8"
DESIGN_METAOBJECT = "gid://shopify/Metaobject/255197544500"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def slug(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def graphql(token, query, variables=None):
    request = urllib.request.Request(
        f"https://{SHOP}/admin/api/{API_VERSION}/graphql.json",
        data=json.dumps({"query": query, "variables": variables or {}}).encode("utf-8"),
        headers={"X-Shopify-Access-Token": token, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        result = json.loads(response.read().decode("utf-8"))
    if result.get("errors"):
        raise RuntimeError(json.dumps(result["errors"]))
    return result["data"]


def rest(token, method, path, payload=None):
    request = urllib.request.Request(
        f"https://{SHOP}/admin/api/{API_VERSION}/{path}",
        data=json.dumps(payload).encode("utf-8") if payload is not None else None,
        headers={
            "X-Shopify-Access-Token": token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method=method,
    )
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", errors="replace")
            if error.code == 429 or 500 <= error.code < 600:
                time.sleep(2**attempt)
                continue
            raise RuntimeError(f"{method} {path} failed ({error.code}): {body}") from error
        except urllib.error.URLError:
            if attempt == 4:
                raise
            time.sleep(2**attempt)


def description():
    safe_title = html.escape(TITLE)
    return "\n".join([
        "<h3>Details</h3>",
        f"<p>A sweet surprise that sparkles. The <strong>{safe_title}</strong> pairs a <strong>KitKat Delights Rich</strong> chocolate bar with a <strong>gold-tone stainless steel heart necklace</strong>: a delicate snake chain with an open heart pendant, presented on a gift card with a heartfelt message.</p>",
        "<ul>",
        "<li>1 x KitKat Delights Rich chocolate bar</li>",
        "<li>1 x Gold-tone heart pendant necklace (stainless steel)</li>",
        "<li>Anti-tarnish, waterproof and skin-friendly jewellery</li>",
        "<li>Perfect for birthdays, anniversaries, best friends and just-because surprises</li>",
        "</ul>",
    ])


def metafields():
    values = [
        ("shopify", "color-pattern", "list.metaobject_reference", ["gid://shopify/Metaobject/255197839412"]),
        ("shopify", "jewelry-material", "list.metaobject_reference", ["gid://shopify/Metaobject/255363055668"]),
        ("shopify", "jewelry-type", "list.metaobject_reference", ["gid://shopify/Metaobject/255197610036"]),
        ("shopify", "necklace-design", "list.metaobject_reference", [DESIGN_METAOBJECT]),
        ("mm-google-shopping", "custom_product", "boolean", "true"),
    ]
    return [
        {"namespace": namespace, "key": key, "type": field_type, "value": json.dumps(value) if isinstance(value, list) else value}
        for namespace, key, field_type, value in values
    ]


def main():
    parser = argparse.ArgumentParser(description="Create the KitKat heart necklace combo without channel publishing.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-publish", action="store_true", help="Required for live creation; do not publish to sales channels.")
    args = parser.parse_args()
    if not args.dry_run and not args.no_publish:
        parser.error("pass --no-publish to confirm that this product must remain unpublished")

    images = sorted((path for path in ROOT.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS), key=lambda path: path.name.casefold())
    if not images:
        raise RuntimeError(f"No supported product images found in {ROOT}")
    if args.dry_run:
        print(f"DRY CREATE {TITLE} | INR 999 | {len(images)} images | Necklace category | gift-box template | publish: no channels")
        for path in images:
            print(f"IMAGE {path.name}")
        return

    token = os.environ.get("SHOPIFY_ACCESS_TOKEN")
    if not token:
        raise SystemExit("Set SHOPIFY_ACCESS_TOKEN in the environment before running.")

    state = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else {}
    product_id = state.get("product", {}).get("id")
    if not product_id:
        products = rest(token, "GET", "products.json?limit=250&status=any").get("products", [])
        match = next((product for product in products if product["title"].strip().casefold() == TITLE.casefold()), None)
        if match:
            product_id = match["id"]
            print(f"RESUME existing title: {TITLE}")
        else:
            encoded_images = []
            for path in images:
                mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
                encoded_images.append({
                    "attachment": base64.b64encode(path.read_bytes()).decode("ascii"),
                    "filename": path.name,
                    "alt": TITLE,
                    "content_type": mime,
                })
            created = rest(token, "POST", "products.json", {"product": {
                "title": TITLE,
                "body_html": description(),
                "vendor": "Auraynia",
                "product_type": "Necklaces",
                "status": "active",
                "published": False,
                "template_suffix": "gift-box",
                "handle": slug(TITLE),
                "tags": "Auraynia, Gift Combo, Necklace, Chocolate, Gift Box",
                "variants": [{
                    "price": "999",
                    "compare_at_price": "1999",
                    "inventory_management": "shopify",
                    "inventory_quantity": 500,
                    "taxable": True,
                    "requires_shipping": True,
                }],
                "images": encoded_images,
            }})["product"]
            product_id = created["id"]
            state["product"] = {"id": product_id, "title": TITLE}
            STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
            print(f"CREATED {TITLE} | {len(created.get('images', []))} images | channel publishing disabled")

    update = graphql(token, """
    mutation UpdateGiftCombo($identifier: ProductUpdateIdentifiers!, $product: ProductUpdateInput!) {
      productUpdate(identifier: $identifier, product: $product) {
        product { id title status templateSuffix category { fullName } }
        userErrors { field message }
      }
    }
    """, {
        "identifier": {"id": f"gid://shopify/Product/{product_id}"},
        "product": {
            "category": CATEGORY_ID,
            "productType": "Necklaces",
            "templateSuffix": "gift-box",
            "status": "ACTIVE",
            "metafields": metafields(),
        },
    })["productUpdate"]
    if update["userErrors"]:
        raise RuntimeError(f"Product category/metafield update failed: {update['userErrors']}")

    verified = graphql(token, """
    query VerifyGiftCombo($id: ID!) {
      product(id: $id) {
        title status templateSuffix vendor productType bodyHtml category { fullName }
        media(first: 20) { nodes { ... on MediaImage { id image { url altText } } } }
        variants(first: 2) { nodes { price compareAtPrice inventoryQuantity } }
        resourcePublicationsV2(first: 30) { nodes { isPublished publication { id name } } }
        color: metafield(namespace: "shopify", key: "color-pattern") { value }
        material: metafield(namespace: "shopify", key: "jewelry-material") { value }
        jewelryType: metafield(namespace: "shopify", key: "jewelry-type") { value }
        design: metafield(namespace: "shopify", key: "necklace-design") { value }
        googleCustom: metafield(namespace: "mm-google-shopping", key: "custom_product") { type value }
      }
    }
    """, {"id": f"gid://shopify/Product/{product_id}"})["product"]
    if not verified:
        raise RuntimeError("Product was not returned during verification.")
    variant = verified["variants"]["nodes"][0] if verified["variants"]["nodes"] else {}
    expected_values = {
        "color": ["gid://shopify/Metaobject/255197839412"],
        "material": ["gid://shopify/Metaobject/255363055668"],
        "jewelryType": ["gid://shopify/Metaobject/255197610036"],
        "design": [DESIGN_METAOBJECT],
    }
    for key, expected in expected_values.items():
        actual = verified.get(key)
        if not actual or json.loads(actual["value"]) != expected:
            raise RuntimeError(f"Unexpected or missing category metafield: {key}")
    if verified["title"] != TITLE or verified["status"] != "ACTIVE" or verified["templateSuffix"] != "gift-box":
        raise RuntimeError("Title, active status, or gift-box template did not match the requested configuration.")
    if verified["vendor"] != "Auraynia" or verified["productType"] != "Necklaces":
        raise RuntimeError("Vendor or product type did not match the upload configuration.")
    if (verified["category"] or {}).get("fullName") != "Apparel & Accessories > Jewelry > Necklaces":
        raise RuntimeError(f"Unexpected product category: {verified['category']}")
    if variant.get("price") != "999.00" or variant.get("compareAtPrice") != "1999.00" or variant.get("inventoryQuantity") != 500:
        raise RuntimeError(f"Unexpected variant pricing or inventory: {variant}")
    if "KitKat Delights Rich" not in verified["bodyHtml"] or "open heart pendant" not in verified["bodyHtml"]:
        raise RuntimeError("Product description did not match the supplied gift-combo details.")
    active_publications = [item for item in verified["resourcePublicationsV2"]["nodes"] if item["isPublished"]]
    if active_publications:
        unpublished = graphql(token, """
        mutation UnpublishGiftCombo($id: ID!, $inputs: [PublicationInput!]!) {
          publishableUnpublish(id: $id, input: $inputs) {
            userErrors { field message }
          }
        }
        """, {
            "id": f"gid://shopify/Product/{product_id}",
            "inputs": [{"publicationId": item["publication"]["id"]} for item in active_publications],
        })["publishableUnpublish"]
        if unpublished["userErrors"]:
            raise RuntimeError(f"Could not remove channel publications: {unpublished['userErrors']}")
        remaining = graphql(token, """
        query VerifyGiftComboChannels($id: ID!) {
          product(id: $id) {
            resourcePublicationsV2(first: 30) { nodes { isPublished publication { id name } } }
          }
        }
        """, {"id": f"gid://shopify/Product/{product_id}"})["product"]
        verified["resourcePublicationsV2"] = remaining["resourcePublicationsV2"]
    channels = [item["publication"]["name"] for item in verified["resourcePublicationsV2"]["nodes"] if item["isPublished"]]
    if channels:
        raise RuntimeError(f"Unexpected channel publications remain: {channels}")
    image_count = len(verified["media"]["nodes"])
    if image_count < len(images):
        raise RuntimeError(f"Only {image_count} images are attached; expected {len(images)}.")
    required_fields = [verified.get("color"), verified.get("material"), verified.get("jewelryType"), verified.get("design")]
    if any(field is None for field in required_fields):
        raise RuntimeError("One or more necklace category metafields are missing.")
    if not verified.get("googleCustom") or verified["googleCustom"].get("value") != "true":
        raise RuntimeError("Google: Custom Product metafield is not true.")

    state["product"] = {
        "id": product_id,
        "title": verified["title"],
        "category": verified["category"]["fullName"],
        "template": verified["templateSuffix"],
        "images": image_count,
        "published_channels": channels,
        "google_custom_product": True,
    }
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"VERIFIED {verified['title']} | {image_count} images | {verified['category']['fullName']} | template {verified['templateSuffix']} | Google Custom Product true | 0 published channels")


if __name__ == "__main__":
    main()
