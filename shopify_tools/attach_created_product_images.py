import argparse
import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


SHOP = "ad1ec2-pb.myshopify.com"
API_VERSION = "2026-07"
ROOT = Path(__file__).resolve().parents[1] / "products"
PRODUCTS = [
    {"folder": "Earrings/1", "sku": "AUR-048", "title": "Golden Crystal Ear Cuff & Stud Set - 18K Gold Plated"},
    {"folder": "necklaces/1", "sku": "AUR-049", "title": "Rice Bead Solitaire Necklace - 18K Gold Plated"},
    {"folder": "necklaces/2", "sku": "AUR-050", "title": "Pearl Satellite Heart Lock & Key Necklace - 18K Gold Plated"},
    {"folder": "necklaces/3", "sku": "AUR-051", "title": "Oval Solitaire Crystal Necklace - 18K Gold Plated"},
    {"folder": "necklaces/4", "sku": "AUR-052", "title": "Clover Drop Crystal Necklace - 18K Gold Plated"},
    {"folder": "necklaces/5", "sku": "AUR-053", "title": "Emerald Duo Solitaire Necklace - 18K Gold Plated"},
    {"folder": "necklaces/6", "sku": "AUR-054", "title": "Infinity Pendant Necklace - 18K Gold Plated"},
    {"folder": "necklaces/7", "sku": "AUR-055", "title": "Emerald Pair Pendant Necklace - 18K Gold Plated"},
]
PUBLICATION_IDS = [
    "gid://shopify/Publication/169362882612",  # Online Store
    "gid://shopify/Publication/169362948148",  # Point of Sale
    "gid://shopify/Publication/169897197620",  # Facebook & Instagram
    "gid://shopify/Publication/169911386164",  # Google & YouTube
    "gid://shopify/Publication/170252861492",  # Shopify Inbox
    "gid://shopify/Publication/171883757620",  # Pinterest
]
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif"}


def api_request(token, method, path, payload=None):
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


def graphql(token, query, variables=None):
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


def source_images(product):
    folder = ROOT / product["folder"]
    if not folder.is_dir():
        raise RuntimeError(f"Product folder not found: {folder}")
    images = sorted(
        (path for path in folder.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS),
        key=lambda path: path.name.casefold(),
    )
    if not images:
        raise RuntimeError(f"No supported image files in {folder}")
    return images


def actual_extension(path):
    header = path.read_bytes()[:16]
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return ".webp"
    if len(header) >= 12 and header[4:8] == b"ftyp" and header[8:12] in {b"avif", b"avis"}:
        return ".avif"
    if header.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    raise RuntimeError(f"Unrecognized image format: {path}")


def find_product(token, sku, expected_title):
    query = """
    query($search: String!) {
      products(first: 10, query: $search) {
        nodes { id title variants(first: 10) { nodes { sku } } }
      }
    }
    """
    data = graphql(token, query, {"search": f"sku:{sku}"})
    matches = [
        product for product in data["products"]["nodes"]
        if any(variant["sku"] == sku for variant in product["variants"]["nodes"])
    ]
    if len(matches) != 1 or matches[0]["title"] != expected_title:
        raise RuntimeError(f"Expected one exact Shopify match for {sku} / {expected_title}; found {len(matches)}")
    return matches[0]


def publish_all(token, product_id):
    mutation = """
    mutation Publish($id: ID!, $inputs: [PublicationInput!]!) {
      publishablePublish(id: $id, input: $inputs) {
        userErrors { field message }
      }
    }
    """
    data = graphql(token, mutation, {
        "id": product_id,
        "inputs": [{"publicationId": publication_id} for publication_id in PUBLICATION_IDS],
    })
    errors = data["publishablePublish"]["userErrors"]
    if errors:
        raise RuntimeError(f"Publishing failed for {product_id}: {errors}")

    verify = """
    query($id: ID!) {
      product(id: $id) {
        title
        resourcePublicationsV2(first: 20) {
          nodes { isPublished publication { id } }
        }
      }
    }
    """
    product = graphql(token, verify, {"id": product_id})["product"]
    published_ids = {
        item["publication"]["id"]
        for item in product["resourcePublicationsV2"]["nodes"]
        if item["isPublished"]
    }
    missing = sorted(set(PUBLICATION_IDS) - published_ids)
    if missing:
        raise RuntimeError(f"Not published to all six requested channels for {product['title']}: {missing}")


def main():
    parser = argparse.ArgumentParser(description="Attach images to the eight created Auraynia products and publish them.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    token = os.environ.get("SHOPIFY_ACCESS_TOKEN")
    if not args.dry_run and not token:
        raise SystemExit("Set SHOPIFY_ACCESS_TOKEN in this PowerShell session before running.")

    plan = []
    for product in PRODUCTS:
        images = source_images(product)
        plan.append((product, images))
        print(f"{'DRY ' if args.dry_run else ''}{product['sku']} | {product['title']} | {len(images)} image(s)")
        for image in images:
            print(f"  {image.relative_to(ROOT)} -> {actual_extension(image)}")
    if args.dry_run:
        print("Dry run only; no Shopify changes made.")
        return

    matches = {product["sku"]: find_product(token, product["sku"], product["title"]) for product, _ in plan}
    uploaded = {}
    for product, images in plan:
        shop_product = matches[product["sku"]]
        rest_id = shop_product["id"].rsplit("/", 1)[-1]
        existing = api_request(token, "GET", f"products/{rest_id}/images.json?limit=250").get("images", [])
        existing_names = {image.get("filename") for image in existing}
        attached = 0
        for index, image_path in enumerate(images, start=1):
            extension = actual_extension(image_path)
            filename = f"{product['sku'].lower()}-{index}{extension}"
            if filename in existing_names:
                continue
            payload = {"image": {
                "attachment": base64.b64encode(image_path.read_bytes()).decode("ascii"),
                "filename": filename,
                "alt": product["title"],
            }}
            api_request(token, "POST", f"products/{rest_id}/images.json", payload)
            attached += 1
            existing_names.add(filename)
            time.sleep(0.5)
        uploaded[product["sku"]] = attached
        print(f"IMAGES {product['sku']}: attached {attached}; {len(images)} expected")

    for product, _ in plan:
        publish_all(token, matches[product["sku"]]["id"])
        print(f"PUBLISHED {product['sku']}: six requested channels verified")
    print(json.dumps({"products": len(plan), "newImagesAttached": uploaded, "channelsPerProduct": 6}, indent=2))


if __name__ == "__main__":
    main()
