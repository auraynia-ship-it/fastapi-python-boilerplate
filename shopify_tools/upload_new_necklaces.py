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
ROOT = Path("products/necklaces")
STATE_PATH = Path("products/shopify_new_necklaces_state.json")
CATEGORY_ID = "gid://shopify/TaxonomyCategory/aa-6-8"
PUBLICATION_NAMES = {
    "Online Store",
    "Point of Sale",
    "Facebook & Instagram",
    "Google & YouTube",
    "Inbox",
    "Pinterest",
}
VALUES = {
    "shopify.color-pattern": "gid://shopify/Metaobject/255197839412",
    "shopify.jewelry-material": "gid://shopify/Metaobject/255363055668",
    "shopify.jewelry-type": "gid://shopify/Metaobject/255197610036",
    "shopify.necklace-design": "gid://shopify/Metaobject/255197544500",
}
PRODUCTS = [
    {
        "title": "Heavenly Glow Charm Chain - 18K Gold Plated",
        "visual": "a gold-tone chain featuring sparkling crystal accents, a luminous pearl charm, and a turquoise-accented cross pendant",
        "detail": "Three decorative links gather the charms at the center, combining clear sparkle, a soft pearl-like accent, and a cross motif for a distinctive layered focal point.",
        "design": "Charm / Cross Pendant",
        "image": "Heavenly Glow Charm Chain - 18K Gold Plated.png",
    },
    {
        "title": "Wild Heart Necklace - 18K Gold Plated",
        "visual": "a gold-tone chain finished with a sculptural open double-heart pendant",
        "detail": "The intertwined heart outlines create a simple, romantic focal point, while the polished gold-tone finish keeps the look easy to style.",
        "design": "Heart Pendant",
        "image": "Wild Heart Necklace - 18K Gold Plated.JPG",
    },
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


def description(product):
    title = html.escape(product["title"])
    visual = html.escape(product["visual"])
    detail = html.escape(product["detail"])
    design = html.escape(product["design"])
    return "\n".join(
        [
            "<h3>Description</h3>",
            f"<p>Embrace everyday elegance with the <strong>{title}</strong>. Designed with {visual}, this necklace brings a distinctive yet refined touch to your jewellery collection.</p>",
            f"<p>{detail} Its versatile silhouette can be worn on its own or layered with other delicate chains.</p>",
            f"<p>Ideal for everyday styling, celebrations, or thoughtful gifting, the <strong>{title}</strong> is a polished addition to any jewellery collection.</p>",
            "<h3>Specifications</h3>",
            "<table><tbody>",
            "<tr><td><strong>Material</strong></td><td>Stainless steel</td></tr>",
            "<tr><td><strong>Plating</strong></td><td>18K Gold Plated</td></tr>",
            "<tr><td><strong>Jewellery Type</strong></td><td>Necklace</td></tr>",
            f"<tr><td><strong>Design</strong></td><td>{design}</td></tr>",
            "<tr><td><strong>Net Quantity</strong></td><td>1</td></tr>",
            "</tbody></table>",
            "<h3>Care for Your Jewelry</h3>",
            f"<p>To keep your <strong>{title}</strong> looking beautiful, store it in a soft pouch or jewellery box when not in use. Avoid direct contact with perfumes, lotions, cosmetics, harsh chemicals, and excessive moisture.</p>",
            "<p>After wearing, gently wipe the necklace with a soft, dry cloth. Store it separately from other jewellery to help prevent scratches and tangling.</p>",
            "<h3>Customer Satisfaction Guaranteed</h3>",
            f"<p>We take pride in offering thoughtfully designed jewellery that adds elegance to your everyday style. We want you to love your <strong>{title}</strong>, and our customer service team is here to assist with any questions.</p>",
            f"<h3>Order Your {title} Today!</h3>",
            f"<p>Add the <strong>{title}</strong> to your collection for a graceful accent that works from day to evening. Whether treating yourself or choosing a meaningful gift, this necklace is a lovely choice. <strong>Add to Cart today and let your style shine.</strong></p>",
            f"<h2>{title}: A Distinctive Touch of Elegance</h2>",
            f"<p>Introducing the <strong>{title}</strong>, a thoughtfully styled necklace with a {design.lower()} design. Finished in an 18K gold tone, it adds a polished detail to casual and occasion looks alike.</p>",
        ]
    )


def metafield_inputs():
    result = [
        {
            "namespace": namespace,
            "key": key,
            "type": "list.metaobject_reference",
            "value": json.dumps([gid]),
        }
        for full_key, gid in VALUES.items()
        for namespace, key in [full_key.split(".", 1)]
    ]
    result.append(
        {
            "namespace": "mm-google-shopping",
            "key": "custom_product",
            "type": "boolean",
            "value": "true",
        }
    )
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--no-publish",
        action="store_true",
        help="Do not publish products to sales channels (does not unpublish existing products).",
    )
    args = parser.parse_args()
    token = os.environ.get("SHOPIFY_ACCESS_TOKEN")
    if not args.dry_run and not token:
        raise SystemExit("Set SHOPIFY_ACCESS_TOKEN in the environment before running.")

    state = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else {"products": {}}
    for product in PRODUCTS:
        path = ROOT / product["title"] / product["image"]
        if not path.is_file():
            raise RuntimeError(f"Missing expected product image: {path}")

    if args.dry_run:
        for product in PRODUCTS:
            publication_plan = "no sales channels" if args.no_publish else "all six sales channels"
            print(f"DRY CREATE {product['title']} | INR 999 | 1 image | publish: {publication_plan}")
        return

    publication_ids = []
    if not args.no_publish:
        pubs = graphql(
            "query { publications(first: 50) { nodes { id name } } }", token
        )["publications"]["nodes"]
        publication_map = {p["name"]: p["id"] for p in pubs}
        missing = sorted(PUBLICATION_NAMES - publication_map.keys())
        if missing:
            raise RuntimeError(f"Missing expected Shopify publications: {missing}")
        publication_ids = [publication_map[name] for name in sorted(PUBLICATION_NAMES)]

    existing = request("GET", "products.json?limit=250&status=any", token).get("products", [])
    existing_by_title = {p["title"].strip().casefold(): p for p in existing}
    state.setdefault("products", {})

    for product in PRODUCTS:
        key = product["title"].casefold()
        record = state["products"].get(key)
        found = existing_by_title.get(key)
        if found:
            product_id = found["id"]
            print(f"RESUME existing product: {product['title']}")
        else:
            path = ROOT / product["title"] / product["image"]
            image_data = base64.b64encode(path.read_bytes()).decode("ascii")
            mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
            payload = {
                "product": {
                    "title": product["title"],
                    "body_html": description(product),
                    "vendor": "Auraynia",
                    "product_type": "Necklaces",
                    "status": "active",
                    "template_suffix": "necklace-products",
                    "handle": "-".join(product["title"].lower().replace("-", " ").split()).replace(" ", "-"),
                    "tags": f"Auraynia, Necklaces, {product['design']}, 18K Gold Plated",
                    "variants": [
                        {
                            "price": "999",
                            "compare_at_price": "1999",
                            "inventory_management": "shopify",
                            "inventory_quantity": 500,
                            "sku": "AUR-" + "".join(c for c in product["title"].upper() if c.isalnum())[:35],
                            "taxable": True,
                            "requires_shipping": True,
                        }
                    ],
                    "images": [
                        {
                            "attachment": image_data,
                            "filename": path.name,
                            "alt": product["title"],
                            "content_type": mime,
                        }
                    ],
                }
            }
            created = request("POST", "products.json", token, payload)["product"]
            product_id = created["id"]
            existing_by_title[key] = created
            print(f"CREATED {product['title']} | product {product_id}")

        update = """
        mutation UpdateProduct($input: ProductInput!) {
          productUpdate(input: $input) {
            product { id category { fullName } }
            userErrors { field message }
          }
        }
        """
        data = graphql(update, token, {"input": {
            "id": f"gid://shopify/Product/{product_id}",
            "category": CATEGORY_ID,
            "metafields": metafield_inputs(),
        }})["productUpdate"]
        if data["userErrors"]:
            raise RuntimeError(f"Metafield/category update failed for {product['title']}: {data['userErrors']}")

        active_publications = set()
        if not args.no_publish:
            publish = """
            mutation Publish($id: ID!, $inputs: [PublicationInput!]!) {
              publishablePublish(id: $id, input: $inputs) {
                publishable { resourcePublicationsV2(first: 20) { nodes { isPublished publication { id name } } } }
                userErrors { field message }
              }
            }
            """
            published = graphql(publish, token, {
                "id": f"gid://shopify/Product/{product_id}",
                "inputs": [{"publicationId": pub_id} for pub_id in publication_ids],
            })["publishablePublish"]
            if published["userErrors"]:
                raise RuntimeError(f"Channel publishing failed for {product['title']}: {published['userErrors']}")

            active_publications = {
                item["publication"]["name"]
                for item in published["publishable"]["resourcePublicationsV2"]["nodes"]
                if item["isPublished"]
            }
            absent = sorted(PUBLICATION_NAMES - active_publications)
            if absent:
                raise RuntimeError(f"Not published to all channels for {product['title']}: {absent}")

        state["products"][key] = {
            "id": product_id,
            "title": product["title"],
            "category": data["product"]["category"]["fullName"],
            "channels": sorted(active_publications),
            "publication_skipped": args.no_publish,
            "metafields": {
                "Color": "Gold",
                "Jewelry material": "Stainless steel",
                "Jewelry type": "Imitation jewelry",
                "Google: Custom Product": True,
            },
        }
        STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
        if args.no_publish:
            print(f"CONFIGURED {product['title']} | channel publishing skipped | category metafields + Google custom product")
        else:
            print(f"CONFIGURED {product['title']} | {len(active_publications)} channels | category metafields + Google custom product")

    print(f"Done. State saved to {STATE_PATH}")


if __name__ == "__main__":
    main()
