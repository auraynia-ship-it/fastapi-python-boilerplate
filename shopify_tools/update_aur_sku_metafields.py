import argparse
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path


SHOP = "ad1ec2-pb.myshopify.com"
API_VERSION = "2026-07"
STATE_PATH = Path("products/aur_sku_update_state.json")
SUFFIX = " - 18K Gold Plated"

METAOBJECTS = {
    "gold": "gid://shopify/Metaobject/255197839412",
    "black": "gid://shopify/Metaobject/286229266484",
    "silver": "gid://shopify/Metaobject/255368331316",
    "clear": "gid://shopify/Metaobject/255367610420",
    "pink": "gid://shopify/Metaobject/255369936948",
    "blue": "gid://shopify/Metaobject/337964466228",
    "multicolor": "gid://shopify/Metaobject/255369183284",
    "dark_green": "gid://shopify/Metaobject/337963876404",
    "stainless_steel": "gid://shopify/Metaobject/255363055668",
    "imitation_jewelry": "gid://shopify/Metaobject/255197610036",
    "bracelet_chain": "gid://shopify/Metaobject/255197806644",
    "bracelet_charm": "gid://shopify/Metaobject/255363186740",
    "bracelet_cuff": "gid://shopify/Metaobject/255363874868",
    "bracelet_bangle": "gid://shopify/Metaobject/255364661300",
    "earring_hoop": "gid://shopify/Metaobject/255365087284",
    "earring_dangle": "gid://shopify/Metaobject/261460885556",
    "ring_band": "gid://shopify/Metaobject/255368364084",
    "ring_solitaire": "gid://shopify/Metaobject/255394316340",
}

PRODUCT_FIELDS = {
    "AUR-001": ("bracelet", ["gold", "black"], ["bracelet_charm"]),
    "AUR-002": ("bracelet", ["gold"], ["bracelet_charm"]),
    "AUR-003": ("bracelet", ["gold", "clear"], ["bracelet_chain"]),
    "AUR-004": ("bracelet", ["gold"], ["bracelet_charm"]),
    "AUR-005": ("bracelet", ["gold", "pink"], ["bracelet_charm"]),
    "AUR-006": ("bracelet", ["gold", "clear"], ["bracelet_chain"]),
    "AUR-007": ("bracelet", ["gold", "clear"], ["bracelet_chain"]),
    "AUR-008": ("bracelet", ["gold", "multicolor"], ["bracelet_chain"]),
    "AUR-009": ("bracelet", ["gold", "blue"], ["bracelet_chain"]),
    "AUR-010": ("bracelet", ["gold", "clear"], ["bracelet_bangle"]),
    "AUR-011": ("bracelet", ["gold", "multicolor"], ["bracelet_cuff"]),
    "AUR-012": ("bracelet", ["gold"], ["bracelet_bangle"]),
    "AUR-013": ("bracelet", ["gold"], ["bracelet_bangle"]),
    "AUR-014": ("bracelet", ["gold"], ["bracelet_bangle"]),
    "AUR-015": ("bracelet", ["gold", "multicolor"], ["bracelet_cuff"]),
    "AUR-016": ("bracelet", ["gold", "clear"], ["bracelet_bangle"]),
    "AUR-017": ("bracelet", ["gold"], ["bracelet_bangle"]),
    "AUR-018": ("bracelet", ["gold", "clear"], ["bracelet_chain"]),
    "AUR-019": ("bracelet", ["gold"], ["bracelet_charm"]),
    "AUR-020": ("bracelet", ["gold"], ["bracelet_cuff"]),
    "AUR-021": ("earring", ["gold", "clear"], ["earring_hoop", "earring_dangle"]),
    "AUR-022": ("ring", ["gold", "silver"], ["ring_band"]),
    "AUR-023": ("ring", ["gold", "clear"], ["ring_solitaire"]),
    "AUR-024": ("ring", ["gold"], ["ring_band"]),
    "AUR-025": ("ring", ["gold", "dark_green"], ["ring_band"]),
}

CATEGORY_FIELDS = {
    "bracelet": "bracelet-design",
    "earring": "earring-design",
    "ring": "ring-design",
}


def graphql(query, token, variables=None):
    req = urllib.request.Request(
        f"https://{SHOP}/admin/api/{API_VERSION}/graphql.json",
        data=json.dumps({"query": query, "variables": variables or {}}).encode("utf-8"),
        headers={"X-Shopify-Access-Token": token, "Content-Type": "application/json"},
    )
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=90) as response:
                result = json.loads(response.read().decode("utf-8"))
            if result.get("errors"):
                raise RuntimeError(json.dumps(result["errors"]))
            return result["data"]
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 429 or 500 <= exc.code < 600:
                time.sleep(2**attempt)
                continue
            raise RuntimeError(f"Shopify API failed ({exc.code}): {body}") from exc


def metafield(namespace, key, gids):
    return {
        "namespace": namespace,
        "key": key,
        "type": "list.metaobject_reference",
        "value": json.dumps(gids),
    }


def product_metafields(sku):
    category, colors, designs = PRODUCT_FIELDS[sku]
    color_gids = [METAOBJECTS[name] for name in colors]
    design_gids = [METAOBJECTS[name] for name in designs]
    return [
        metafield("shopify", "color-pattern", color_gids),
        metafield("shopify", "jewelry-material", [METAOBJECTS["stainless_steel"]]),
        metafield("shopify", "jewelry-type", [METAOBJECTS["imitation_jewelry"]]),
        metafield("shopify", CATEGORY_FIELDS[category], design_gids),
        {
            "namespace": "mm-google-shopping",
            "key": "custom_product",
            "type": "boolean",
            "value": "true",
        },
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    token = os.environ.get("SHOPIFY_ACCESS_TOKEN")
    if not args.dry_run and not token:
        raise SystemExit("Set SHOPIFY_ACCESS_TOKEN before running.")

    search = " OR ".join(f"sku:AUR-{number:03d}" for number in range(1, 26))
    lookup_query = """
    query($search: String!) {
      productVariants(first: 100, query: $search) {
        nodes { sku product { id title productType category { id fullName } } }
      }
    }
    """
    if args.dry_run:
        print(f"DRY RUN: validate and update {len(PRODUCT_FIELDS)} products AUR-001 through AUR-025")
        return

    variants = graphql(lookup_query, token, {"search": search})["productVariants"]["nodes"]
    by_sku = {variant["sku"]: variant for variant in variants}
    expected = {f"AUR-{number:03d}" for number in range(1, 26)}
    if set(by_sku) != expected:
        missing = sorted(expected - set(by_sku))
        extra = sorted(set(by_sku) - expected)
        raise RuntimeError(f"SKU preflight failed. Missing: {missing}; unexpected: {extra}")

    expected_categories = {"bracelet": "aa-6-3", "earring": "aa-6-6", "ring": "aa-6-9"}
    for sku, variant in by_sku.items():
        category, _, _ = PRODUCT_FIELDS[sku]
        expected_id = f"gid://shopify/TaxonomyCategory/{expected_categories[category]}"
        if variant["product"]["category"]["id"] != expected_id:
            raise RuntimeError(f"Unexpected Shopify category for {sku}: {variant['product']['category']}")

    update_query = """
    mutation UpdateProduct($input: ProductInput!) {
      productUpdate(input: $input) {
        product { id title }
        userErrors { field message }
      }
    }
    """
    state = {"updated": []}
    for sku in sorted(expected):
        product = by_sku[sku]["product"]
        title = product["title"]
        if not title.endswith(SUFFIX):
            title += SUFFIX
        result = graphql(update_query, token, {"input": {
            "id": product["id"],
            "title": title,
            "metafields": product_metafields(sku),
        }})["productUpdate"]
        if result["userErrors"]:
            raise RuntimeError(f"Update failed for {sku}: {result['userErrors']}")
        state["updated"].append({"sku": sku, "id": product["id"], "title": title})
        STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
        print(f"UPDATED {sku} | {title}")

    verify_query = """
    query($id: ID!) {
      product(id: $id) {
        title
        metafields(first: 20, namespace: "shopify") { nodes { key value } }
        customProduct: metafield(namespace: "mm-google-shopping", key: "custom_product") { type value }
      }
    }
    """
    issues = []
    for sku in sorted(expected):
        product_id = by_sku[sku]["product"]["id"]
        actual = graphql(verify_query, token, {"id": product_id})["product"]
        if not actual["title"].endswith(SUFFIX):
            issues.append(f"{sku}: title suffix missing")
        fields = {item["key"]: item["value"] for item in actual["metafields"]["nodes"]}
        for field in ("color-pattern", "jewelry-material", "jewelry-type", CATEGORY_FIELDS[PRODUCT_FIELDS[sku][0]]):
            if field not in fields:
                issues.append(f"{sku}: missing {field}")
        if not actual["customProduct"] or actual["customProduct"]["value"] != "true":
            issues.append(f"{sku}: Google custom product is not true")

    print(json.dumps({"verified": len(expected) - len(issues), "total": len(expected), "issues": issues}, indent=2))
    if issues:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
