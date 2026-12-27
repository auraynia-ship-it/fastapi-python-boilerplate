import csv
import html
import json
import os
import random
import re
import urllib.request
from datetime import date, timedelta
from itertools import product
from pathlib import Path


SHOP = "ad1ec2-pb.myshopify.com"
API_VERSION = "2026-07"
OUTPUT = Path("products/reviews/aur-synthetic-reviews.csv")
DATA_TYPE = "SYNTHETIC_TEST_DATA_NOT_REAL_CUSTOMER_FEEDBACK"
RNG = random.Random(20261101)

FIRST_NAMES = """
Aarohi Aadhya Aanya Aditi Advika Ahana Akanksha Amara Amaya Ananya Anika Anvi Aradhya Avani Bhavya Chaitali Charvi Damini Diya Eesha Eshani Gauri Gayatri Hema Isha Ishani Jhanvi Juhi Kavya Kiara Kriti Lavanya Mahi Meera Mira Naina Nandini Navya Neha Niharika Nitya Noor Pallavi Pari Pihu Prisha Radhika Rhea Riddhi Saanvi Sakshi Samaira Sanjana Shanaya Shreya Sia Siya Sneha Suhani Tanvi Tara Trisha Vaani Vaishnavi Vedika Yashika Zoya Aishwarya Alisha Anushka Bhumika Chandni Devika Elina Farah Harini Inaya Jaya Keya Mallika Nisha Pooja Ritu Saloni Tanishka Urvashi Vidhi Yamini Zainab
""".split()
LAST_NAMES = """
Mehta Khanna Joshi Rao Banerjee Oberoi Siddiqui Kulkarni Hussain Rastogi Krishnan Iyer Nair Kapoor Shah Desai Malhotra Menon Bhatia Sethi Chawla Mukherjee Das Roy Sen Bose Ghosh Pillai Reddy Naidu Patil Jindal Arora Bansal Chopra Ahuja Gill Sood Walia Anand Bhalla Dutta Sinha Verma Sharma Agarwal Jain Kaur Thakur Yadav Mishra Pandey Tiwari Dubey Saxena Chatterjee Lahiri Fernandes Dsouza Dsilva Thomas Mathew George Kurian Borkar Shetty Gowda Hegde Purohit Trivedi Vyas Parekh Modi Contractor Merchant Gandhi Luthra Khatri Bedi Kohli Wadhwa Bajaj Puri Grover Suri Singhania Raval Parmar Rathore Solanki Bhonsle Naik More Gokhale Deshmukh Soman Apte
""".split()

ENGLISH = [
    "The {feature} detail gives this piece a lovely focal point. It would pair well with a simple outfit.",
    "I like the balance of the {feature} design. It feels distinctive without looking too busy.",
    "The {feature} is what drew my eye, and the overall shape still feels easy to style.",
    "A neat design with a clear point of interest in the {feature}. Nice for dressing up a plain look.",
    "The {feature} gives it a little character. I would reach for this when an outfit needs one polished detail.",
    "There is a pretty finish to the {feature} design. It feels more special than a basic everyday piece.",
    "I appreciate that the {feature} stands out without taking over the whole look.",
    "The {feature} gives this accessory a thoughtful look. It can work with both casual and dressier clothes.",
    "A simple outfit feels more finished with the {feature} detail. The design is easy to understand and style.",
    "The {feature} has a nice amount of detail. It looks polished but not overly formal.",
    "What I like most is the {feature} motif. It adds interest while keeping the piece wearable.",
    "The overall design feels graceful, especially the {feature}. A lovely accent for an occasion outfit.",
    "The {feature} look is understated enough for repeat wear, with just enough detail to be noticed.",
    "I would style the {feature} design with a clean neckline or simple sleeves so it gets its moment.",
    "This has a well-considered look. The {feature} detail makes it feel different from a plain accessory.",
    "The {feature} brings a nice pop of detail. It is a charming option for a small celebration or dinner.",
]

HINGLISH = [
    "{feature} detail kaafi pretty hai; simple outfit ke saath bhi easily style ho jayega.",
    "Mujhe iska {feature} look pasand aaya. Festive wear ke saath bhi nice lagega.",
    "Design subtle hai, but {feature} ki wajah se piece noticeable lagta hai.",
    "{feature} ke saath overall look balanced lagta hai, overdone bilkul nahi.",
    "Simple kurti ya dress ke saath {feature} detail achhi lagegi. Nice everyday-to-occasion style.",
    "Honestly, {feature} is the standout. Baaki outfit simple rakho toh look aur bhi achha aayega.",
    "Iska {feature} design kaafi graceful lagta hai; gifting ke liye bhi sweet choice ho sakti hai.",
    "Mere hisaab se {feature} detail is piece ko thoda special banati hai, without looking too heavy.",
    "{feature} motif cute hai aur styling easy lagti hai. Plain top ke saath bhi achha finish milega.",
    "Look polished hai, aur {feature} ka touch outfit ko zyada loud kiye bina elevate karta hai.",
    "I like the {feature} detail; daily look se festive outfit tak style karna easy rahega.",
    "{feature} wala design kaafi elegant hai. Minimal jewellery look ke saath bhi suit karega.",
    "Isme {feature} detail achhi tarah se pop karti hai; simple styling mein best lagega.",
    "Thoda different design chahiye ho toh {feature} is a nice pick. Overall look classy hai.",
    "{feature} detail ke saath piece festive lagta hai, but styling simple rakho toh everyday bhi chalega.",
    "Mujhe iska clean finish aur {feature} combination pasand aaya. Easy to pair with neutral colours.",
]

HINDI = [
    "इसका {feature} वाला डिज़ाइन बहुत सुंदर है। सादे कपड़ों के साथ भी अच्छा लगेगा।",
    "{feature} की बारीकी इसे खास बनाती है। त्योहार या छोटी-सी पार्टी के लिए प्यारा विकल्प है।",
    "डिज़ाइन ज़्यादा भरा हुआ नहीं लगता, और {feature} इसकी अच्छी खासियत है।",
    "मुझे इसका {feature} वाला अंदाज़ पसंद आया। रोज़मर्रा के लुक में भी आसानी से शामिल हो सकता है।",
    "इस पीस में {feature} का टच अच्छा लगता है। किसी साधारण आउटफिट को थोड़ा निखार देगा।",
    "{feature} की वजह से इसका लुक अलग है। इसे हल्के और सादे कपड़ों के साथ पहनना अच्छा रहेगा।",
    "कुल मिलाकर डिज़ाइन आकर्षक है; {feature} इसे एक सुंदर सा फिनिश देता है।",
    "इसका {feature} वाला स्टाइल पसंद आया। खास मौके पर पहनने के लिए अच्छा लगेगा।",
]


def graphql(query, token, variables=None):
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


def clean_title(title):
    value = re.sub(r"\s+-\s+18K\s+Gold\s+(?:Plated|Tone)$", "", title, flags=re.I)
    value = re.sub(r"\s+18K\s+Gold\s+(?:Plated|Tone)$", "", value, flags=re.I)
    return value.strip()


def design_feature(title, description):
    short = clean_title(title)
    short = re.sub(
        r"\s+(?:Open\s+)?(?:Cuff\s+)?Bracelet$|\s+Bangle$|\s+Hoop\s+Earrings$|\s+Drop\s+Earrings$|\s+Stud\s+Earrings$|\s+Earrings$|\s+Earring$|\s+Necklace$|\s+Ring$|\s+Earcuff$|\s+Earset$",
        "",
        short,
        flags=re.I,
    ).strip()
    if short:
        return re.sub(r"^(?:the|a|an)\s+", "", short, flags=re.I).lower()

    text = html.unescape(re.sub(r"<[^>]+>", " ", description or ""))
    match = re.search(r"Designed as\s+(.+?)(?:, this (?:piece|necklace|bracelet|ring|pair)|\.)", text, re.I)
    return match.group(1).strip(" ,.").lower() if match else "polished design"


def get_products(token):
    query = """
    query($after: String) {
      productVariants(first: 250, after: $after, query: "sku:AUR*") {
        nodes { sku product { title productType descriptionHtml } }
        pageInfo { hasNextPage endCursor }
      }
    }
    """
    products = []
    cursor = None
    while True:
        page = graphql(query, token, {"after": cursor})["productVariants"]
        for variant in page["nodes"]:
            sku = variant.get("sku") or ""
            if sku.startswith("AUR"):
                product = variant["product"]
                products.append({
                    "sku": sku,
                    "title": product["title"],
                    "type": product["productType"],
                    "description": product.get("descriptionHtml") or "",
                })
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    unique = {item["sku"]: item for item in products}
    return [unique[key] for key in sorted(unique)]


def make_names(count):
    options = list(product(FIRST_NAMES, LAST_NAMES))
    RNG.shuffle(options)
    return [f"{first} {last}" for first, last in options[:count]]


def build_rows(products):
    counts = [RNG.randint(5, 8) for _ in products]
    names = iter(make_names(sum(counts)))
    rows = []
    start = date.today() - timedelta(days=29)
    date_span = (date.today() - start).days

    for item, count in zip(products, counts):
        selected_names = [next(names) for _ in range(count)]
        languages = ["en", "en", "hinglish", "hinglish", "hi"]
        while len(languages) < count:
            languages.append(RNG.choice(["en", "hinglish", "hi"]))
        RNG.shuffle(languages)

        feature = design_feature(item["title"], item["description"])
        templates_by_language = {"en": ENGLISH, "hinglish": HINGLISH, "hi": HINDI}
        templates_used = {language: set() for language in templates_by_language}
        for name, language in zip(selected_names, languages):
            templates = templates_by_language[language]
            available = [i for i in range(len(templates)) if i not in templates_used[language]]
            template_index = RNG.choice(available or list(range(len(templates))))
            templates_used[language].add(template_index)
            rows.append({
                "sku_id": item["sku"],
                "reviewer_name": name,
                "rating": RNG.choices([3, 4, 5], weights=[1, 3, 6], k=1)[0],
                "review_body": templates[template_index].format(feature=feature),
                "review_date": (start + timedelta(days=RNG.randint(0, date_span))).isoformat(),
                "data_type": DATA_TYPE,
            })
    RNG.shuffle(rows)
    return rows


def main():
    token = os.environ.get("SHOPIFY_ACCESS_TOKEN")
    if not token:
        raise SystemExit("Set SHOPIFY_ACCESS_TOKEN before running.")

    products = get_products(token)
    if not products:
        raise RuntimeError("No AUR-prefixed SKUs were found.")
    rows = build_rows(products)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=["sku_id", "reviewer_name", "rating", "review_body", "review_date", "data_type"],
        )
        writer.writeheader()
        writer.writerows(rows)

    counts = {}
    for row in rows:
        counts[row["sku_id"]] = counts.get(row["sku_id"], 0) + 1
    if len(counts) != len(products) or min(counts.values()) < 5 or max(counts.values()) > 15:
        raise RuntimeError("Generated rows failed the per-SKU count check.")
    if len({row["reviewer_name"] for row in rows}) != len(rows):
        raise RuntimeError("Generated reviewer names are not unique.")
    if len({row["review_body"] for row in rows}) != len(rows):
        raise RuntimeError("Generated review bodies are not unique.")
    if any(row["data_type"] != DATA_TYPE for row in rows):
        raise RuntimeError("A review row is missing its synthetic-data label.")

    print(json.dumps({
        "products": len(products),
        "reviews": len(rows),
        "minimumPerSku": min(counts.values()),
        "maximumPerSku": max(counts.values()),
        "dateRange": [min(row["review_date"] for row in rows), max(row["review_date"] for row in rows)],
        "dataType": DATA_TYPE,
        "output": str(OUTPUT.resolve()),
    }, indent=2))


if __name__ == "__main__":
    main()
