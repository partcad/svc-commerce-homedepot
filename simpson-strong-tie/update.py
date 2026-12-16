#!/usr/bin/env python3
#
# svc-commerce-homedepot, 2026
#
# Licensed under Apache License, Version 2.0.
#
"""Rewrite simpson-strong-tie/partcad.yaml from Home Depot's listings and Simpson Strong-Tie's US index.

    python3 simpson-strong-tie/update.py [<us.json>]

<us.json> is the index of Simpson Strong-Tie's American range, from the
package //pub/svc/commerce/simpson-strong-tie (github.com/partcad/
svc-commerce-simpson-strong-tie); by default the one in a checkout of it beside
this one. Home Depot's listings of the brand are read with this script's own
User-Agent, a page a second: down the listing's category facet until a listing
is short enough to be read to its end (Home Depot shows about 370 products of
one listing, however many it has).

A product is made an alias of the code its model number is, or, failing that,
of the code it is a pack of ('-R50', 'R100': as many as its title says) or
another finish of ('Z', 'SS', 'HDG', 'PC'), as long as the sizes its title
states are the part's. Everything else is left out, and listed on stderr.
"""

import json
import os
import re
import sys
import textwrap
import time
import urllib.request
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = "https://www.homedepot.com"
BRAND = "/b/Simpson-Strong-Tie/N-5yc1vZ615"
USER_AGENT = "Mozilla/5.0 (compatible; PartCAD-homedepot; +https://github.com/partcad/svc-commerce-homedepot)"
SOURCE = "//pub/svc/commerce/simpson-strong-tie/us"
# How many products of one listing Home Depot shows, a little under.
CAP = 348
PAGE = 12

FINISHES = ("Z", "SS", "HDG", "PC")
PACKS = (r"-R\d*E?$", r"R\d+$", r"-RP\d+$", r"-KT\d*$")
PACK_LABEL = re.compile(r"\((\d[\d,]*)[- ](?:Qty|Pack|Count|Piece|Pieces|Box|Pk)\)", re.IGNORECASE)
PACK_WORDS = re.compile(r"(\d[\d,]*)[- ](?:Pack|Count|Pieces)\b", re.IGNORECASE)
PACK_MODEL = re.compile(r"-?R(\d+)E?$", re.IGNORECASE)
SIZE = re.compile(r"(\d+(?:[-\s]\d+/\d+|/\d+|\.\d+)?)\s*(in\.|ft\.|-in\b|-ft\b)", re.IGNORECASE)
WHY = {
    "pack": "a pack of %s",
    "finish": "%s in another finish (the same shape)",
    "pack+finish": "a pack of %s in another finish (the same shape)",
    "sold with": "%s, which is sold with its fasteners",
}


# --- Home Depot's listings ------------------------------------------------------


def fetch(path):
    for attempt in range(3):
        try:
            request = urllib.request.Request(SITE + path, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=60) as answer:
                return answer.read().decode("utf-8", "replace")
        except Exception as e:  # a reset, a timeout: try again, then give up on the page
            print("%s: %s" % (path, e), file=sys.stderr)
            time.sleep(5 * (attempt + 1))
        finally:
            time.sleep(1)
    return ""


def products_of(html):
    """{item ID: identifiers} of the products on a listing page, and how many the listing has."""
    found = {}
    for match in re.finditer(r'"identifiers":\{"__typename":"Identifiers",(.*?)\}', html):
        try:
            product = json.loads("{" + match.group(1) + "}")
        except ValueError:
            continue
        if product.get("brandName") == "Simpson Strong-Tie" and product.get("itemId"):
            found[product["itemId"]] = product
    total = re.search(r'"totalProducts":(\d+)', html)
    return found, int(total.group(1)) if total else 0


def categories_of(html):
    """[(label, count, path)] of a listing page's category facet."""
    start = html.find('"dimensions":[')
    if start < 0:
        return []
    start += len('"dimensions":')
    depth = 0
    for end in range(start, len(html)):
        depth += {"[": 1, "]": -1}.get(html[end], 0)
        if depth == 0:
            break
    try:
        dimensions = json.loads(html[start : end + 1])
    except ValueError:
        return []
    for dimension in dimensions:
        if dimension.get("label") == "Category":
            return [(r["label"], int(r["recordCount"]), r["url"].split("?")[0]) for r in dimension["refinements"]]
    return []


def crawl(path, found, seen):
    if path in seen:
        return
    seen.add(path)
    html = fetch(path)
    products, total = products_of(html)
    narrower = [c for c in categories_of(html) if c[2] not in seen]
    if total > CAP and narrower:
        for _, _, sub in narrower:
            crawl(sub, found, seen)
        return
    found.update(products)
    for offset in range(PAGE, min(total, CAP + PAGE), PAGE):
        found.update(products_of(fetch("%s?Nao=%d" % (path, offset)))[0])
    print("%s: %d products, %d in all" % (path, total, len(found)), file=sys.stderr)


# --- what a product is -----------------------------------------------------------


def number(text):
    whole, _, fraction = text.replace(" ", "-").partition("-")
    if "/" in whole:
        whole, fraction = "0", whole
    value = float(whole)
    if fraction:
        top, _, bottom = fraction.partition("/")
        value += float(top) / float(bottom)
    return value


def sizes(text):
    found = {}
    for n, unit in SIZE.findall(text or ""):
        found.setdefault(unit.strip(".-").lower(), []).append(number(n))
    return found


def agrees(label, title):
    """Whether two titles state no size the other contradicts, to 3%."""
    ours, theirs = sizes(label), sizes(title)
    for unit in set(ours) & set(theirs):
        short, long_ = sorted((ours[unit], theirs[unit]), key=len)
        if not all(any(abs(a - b) <= 0.03 * max(a, b) for b in long_) for a in short):
            return False
    return True


def code_of(model, label, parts):
    """(the index's code a model number is, how), or None."""
    folded = {code.casefold(): code for code in parts}
    tried = []

    def add(text, how):
        code = folded.get(text.casefold())
        if code and code not in [c for c, _ in tried]:
            tried.append((code, how))

    add(model, "the same code")
    bases = [(model, False)]
    for pattern in PACKS:
        stripped = re.sub(pattern, "", model, flags=re.IGNORECASE)
        if stripped and stripped != model:
            bases.append((stripped, True))
            add(stripped, "pack")
    for base, pack in bases:
        for finish in FINISHES:
            if base.upper().endswith(finish) and len(base) > len(finish) + 1:
                add(base[: -len(finish)], "pack+finish" if pack else "finish")
        add(base + "Z", "pack+finish" if pack else "finish")
    for code, how in tried:
        if how == "the same code" or agrees(label, parts[code].get("title")):
            return code, how
    longer = [code for code in parts if code.casefold().startswith(model.casefold() + "-")]
    return (longer[0], "sold with") if len(longer) == 1 and not tried else None


def count_of(label, model):
    for pattern in (PACK_LABEL, PACK_WORDS):
        match = pattern.search(label or "")
        if match:
            return int(match.group(1).replace(",", ""))
    match = PACK_MODEL.search(model or "")
    return int(match.group(1)) if match and int(match.group(1)) > 1 else 1


def slug(model):
    return re.sub(r"[^a-z0-9-]+", "-", model.strip().lower().replace("/", "-").replace(".", "-")).strip("-")


# --- the package -------------------------------------------------------------------


HEADER = """\
# Home Depot's Simpson Strong-Tie products, as aliases of Simpson Strong-Tie's own
# parts: //pub/svc/commerce/simpson-strong-tie/us, its American range, a part
# per product code built from the product's own 3D model (IFC). Each alias is
# what Home Depot sells under its own SKU, with as many to the SKU as its
# listing says; being an alias of Simpson Strong-Tie's part is what makes
# Home Depot a place to buy that product, for any assembly that names it.
#
# A product Home Depot sells under a code of its own is the part of the code it
# is made from: a pack ('SDWS22600DB-R50', fifty SDWS22600DB) or another
# finish of the same shape ('LUS26Z', the ZMAX finish of LUS26) - each says
# so. A product whose stated size differs from the part's (a 25 ft. coil of
# a strap sold in 150 ft. ones) is left out, and so is one Simpson
# Strong-Tie has no 3D model of.
#
%s
#
# Simpson Strong-Tie's American range is served to users in the United States
# only (see its package), so these aliases are too: elsewhere, the part they
# name is not there.

desc: Home Depot's Simpson Strong-Tie products, as aliases of Simpson Strong-Tie's own parts (in the United States)

# The first PartCAD that reads IFC files, which Simpson Strong-Tie's parts are.
partcad: ">=0.10.97"

suppliers:
  - //pub/svc/commerce/homedepot:homedepot

parts:
"""


def written(products, parts):
    entries, left = {}, []
    for item, product in products.items():
        model = (product.get("modelNumber") or "").strip()
        label = product.get("productLabel") or model
        found = code_of(model, label, parts) if model else None
        if found is None:
            left.append("%s %s: %s" % (item, model or "(no model number)", label))
            continue
        name = slug(model) or item
        if name in entries:
            name = "%s-%s" % (name, item)
        entries[name] = (model, item, label, found, product.get("canonicalUrl") or "/p/%s" % item)
    lines = []
    for name in sorted(entries):
        model, item, label, (code, how), url = entries[name]
        desc = label if "simpson" in label.lower() else "Simpson Strong-Tie " + label
        lines.append("  %s:" % name)
        lines.append("    desc: %s" % json.dumps(desc, ensure_ascii=False))
        if how in WHY:
            lines.append("    # %s is %s." % (model, WHY[how] % code))
        lines.append("    type: alias")
        lines.append("    source: %s:%s" % (SOURCE, json.dumps(code) if re.search(r"[\s#:]", code) else code))
        lines.append("    url: %s%s" % (SITE, url))
        lines.append("    vendor: homedepot")
        lines.append('    sku: "%s"' % item)
        lines.append("    count_per_sku: %d" % count_of(label, model))
        lines.append("")
    said = "%d products, read from homedepot.com's listings of Simpson Strong-Tie on %s." % (
        len(entries),
        date.today().isoformat(),
    )
    header = HEADER % "\n".join("# " + line for line in textwrap.wrap(said, 76))
    return header + "\n".join(lines).rstrip() + "\n", left


def main(argv):
    index = argv[1] if len(argv) > 1 else os.path.join(HERE, "..", "..", "svc-commerce-simpson-strong-tie", "us.json")
    with open(index, "r", encoding="utf-8") as f:
        parts = json.load(f)["parts"]
    products = {}
    crawl(BRAND, products, set())
    text, left = written(products, parts)
    with open(os.path.join(HERE, "partcad.yaml"), "w", encoding="utf-8") as f:
        f.write(text)
    for line in sorted(left):
        print("left out: " + line, file=sys.stderr)
    print("%d of %d products are aliases" % (len(products) - len(left), len(products)), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
