#!/usr/bin/env python3
#
# svc-commerce-homedepot, 2026
#
# Licensed under Apache License, Version 2.0.
#
"""Rewrite catalog/categories.json and a brand's mapping from homedepot.com and the brand's own index.

    python3 catalog/update.py simpson-strong-tie [<index.json>]
    python3 catalog/update.py prune simpson-strong-tie [<index.json>]

What catalog.py serves is Home Depot's categories, as the website has them,
and in each of them the products Home Depot lists there of a brand whose own
parts PartCAD has - each an alias of the brand's part. The products are asked
of homedepot.com when a category is listed; what is kept here is what does not
change from one day to the next, and is nobody's business but this script's:

- catalog/categories.json: the categories that hold the brands' products, down
  to the ones with no narrower category, each with Home Depot's id for it and
  the words of its address - the category facet of homedepot.com's listing of
  the brand, read down from the top;
- catalog/<brand>.json: the brand's id at homedepot.com, the package its parts
  are in, and which of its parts each model number Home Depot sells is: the
  part of the same code, or failing that the part of the code it is a pack of
  ('-R50', 'R100') or another finish of ('Z', 'SS', 'HDG', 'PC') whose sizes
  are the ones its title states.

<index.json> is the brand's index of parts: for Simpson Strong-Tie, its
American range's (catalogs/us.json of github.com/partcad/
svc-commerce-simpson-strong-tie), by default from a checkout of it beside this
one. A part the index refuses - its model is not what PartCAD takes as a part,
and the brand's catalogue leaves it out - is no part to alias, and the products
that would be it are left out too; 'prune' leaves them out of the mapping there
is, and asks homedepot.com nothing.
homedepot.com is asked with this script's own User-Agent, a page a second.
"""

import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = "https://www.homedepot.com"
USER_AGENT = "Mozilla/5.0 (compatible; PartCAD-homedepot; +https://github.com/partcad/svc-commerce-homedepot)"
# How many products of one listing Home Depot shows, a little under.
CAP = 348
PAGE = 12

BRANDS = {
    "simpson-strong-tie": {
        "brand": "Simpson Strong-Tie",
        "id": "615",
        "path": "Simpson-Strong-Tie",
        "source": "//pub/svc/commerce/simpson-strong-tie/us",
        "index": os.path.join(HERE, "..", "..", "svc-commerce-simpson-strong-tie", "catalogs", "us.json"),
    },
}

FINISHES = ("Z", "SS", "HDG", "PC")
PACKS = (r"-R\d*E?$", r"R\d+$", r"-RP\d+$", r"-KT\d*$")
SIZE = re.compile(r"(\d+(?:[-\s]\d+/\d+|/\d+|\.\d+)?)\s*(in\.|ft\.|-in\b|-ft\b)", re.IGNORECASE)


# --- homedepot.com ----------------------------------------------------------------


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


def products_of(html, brand):
    """{item ID: identifiers} of a brand's products on a listing page, and how many the listing has."""
    found = {}
    for match in re.finditer(r'"identifiers":\{"__typename":"Identifiers",(.*?)\}', html):
        try:
            product = json.loads("{" + match.group(1) + "}")
        except ValueError:
            continue
        if product.get("brandName") == brand and product.get("itemId"):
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


ADDRESS = re.compile(r"^/b/(?P<path>.+)/(?P<brand>[^/]+)/N-5yc1v(?P<ids>(?:Z[0-9a-z]+)+)$")


def category_of(address, brand_id):
    """(the words of a category's address, its id) from a brand's listing of it."""
    match = ADDRESS.match(address)
    if not match:
        return None
    ids = [i for i in match.group("ids").split("Z") if i and i != brand_id]
    return (match.group("path"), ids[-1]) if len(ids) == 1 else None


def slug_of(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("&", " ")).strip("-")


def tree(brand, seen, address, depth=0):
    """The categories below a brand's listing at 'address', each {name, slug, path, id, children}, and its products."""
    html = fetch(address)
    narrower = [c for c in categories_of(html) if c[2] not in seen]
    nodes, products = [], {}
    for label, count, sub in narrower:
        seen.add(sub)
        found = category_of(sub, brand["id"])
        if found is None:
            continue
        node = {"name": label, "slug": slug_of(label), "path": found[0], "id": found[1], "children": []}
        print("%s%s (%d)" % ("  " * depth, label, count), file=sys.stderr)
        node["children"], below = tree(brand, seen, sub, depth + 1)
        if not node["children"]:
            below = listing(brand, sub)
        node["products"] = sorted(below)
        products.update(below)
        nodes.append(node)
    return nodes, products


def listing(brand, address):
    found, total = products_of(fetch(address), brand["brand"])
    for offset in range(PAGE, min(total, CAP + PAGE), PAGE):
        found.update(products_of(fetch("%s?Nao=%d" % (address, offset)), brand["brand"])[0])
    return found


# --- which part a product is --------------------------------------------------------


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

    add(model, "same")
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
        if how == "same" or agrees(label, parts[code].get("title")):
            return code, how
    longer = [code for code in parts if code.casefold().startswith(model.casefold() + "-")]
    return (longer[0], "kit") if len(longer) == 1 and not tried else None


# --- the files ----------------------------------------------------------------------


def pruned(nodes, mapped):
    """The categories that hold a product of the mapping, without what is only the crawl's."""
    kept = []
    for node in nodes:
        node["children"] = pruned(node["children"], mapped)
        holds = any(item in mapped for item in node.pop("products", []))
        if node["children"] or holds:
            kept.append(node)
    return kept


def merged(old, new):
    """Categories of every brand: 'new' (this brand's) added to 'old'."""
    by_id = {node["id"]: node for node in old}
    for node in new:
        if node["id"] in by_id:
            by_id[node["id"]]["children"] = merged(by_id[node["id"]]["children"], node["children"])
        else:
            old.append(node)
    old.sort(key=lambda node: node["name"])
    return old


def parts_in(index):
    """{code: part} of a brand's index, without the parts it refuses: the brand's catalogue does not serve them."""
    refused = index.get("refused") or {}
    return {code: part for code, part in index["parts"].items() if code not in refused}


def write_mapping(name, mapping):
    with open(os.path.join(HERE, "%s.json" % name), "w", encoding="utf-8") as f:
        json.dump(mapping, f, indent=1, ensure_ascii=False)
        f.write("\n")


def prune(name, brand, index):
    """Leave out of a brand's mapping the models that are parts its index refuses."""
    with open(os.path.join(HERE, "%s.json" % name), "r", encoding="utf-8") as f:
        mapping = json.load(f)
    parts = parts_in(index)
    gone = sorted(model for model, known in mapping["models"].items() if known["code"] not in parts)
    for model in gone:
        print(
            "left out: %s, drawn as %s: %s" % (model, mapping["models"][model]["code"], refusal(index, model, mapping)),
            file=sys.stderr,
        )
        del mapping["models"][model]
    write_mapping(name, mapping)
    print("%d models left out of %s" % (len(gone), brand["source"]), file=sys.stderr)
    return 0


def refusal(index, model, mapping):
    code = mapping["models"][model]["code"]
    entry = (index.get("refused") or {}).get(code)
    if entry is None:
        return "the index has no such part"
    return entry.get("reason") if isinstance(entry, dict) else entry


def main(argv):
    pruning = len(argv) > 1 and argv[1] == "prune"
    if pruning:
        argv = argv[:1] + argv[2:]
    if len(argv) < 2 or argv[1] not in BRANDS:
        print(__doc__, file=sys.stderr)
        return 2
    name, brand = argv[1], BRANDS[argv[1]]
    with open(argv[2] if len(argv) > 2 else brand["index"], "r", encoding="utf-8") as f:
        index = json.load(f)
    if pruning:
        return prune(name, brand, index)
    parts = parts_in(index)
    nodes, products = tree(brand, set(), "/b/%s/N-5yc1vZ%s" % (brand["path"], brand["id"]))
    models, items, left = {}, set(), []
    for item, product in sorted(products.items()):
        model = (product.get("modelNumber") or "").strip()
        found = code_of(model, product.get("productLabel"), parts) if model else None
        if found is None:
            left.append("%s %s: %s" % (item, model or "(no model number)", product.get("productLabel")))
            continue
        models[model] = {"code": found[0]} if found[1] == "same" else {"code": found[0], "as": found[1]}
        items.add(item)
    categories_path = os.path.join(HERE, "categories.json")
    old = []
    if os.path.exists(categories_path):
        with open(categories_path, "r", encoding="utf-8") as f:
            old = json.load(f)["departments"]
    departments = merged(old, pruned(nodes, items))
    with open(categories_path, "w", encoding="utf-8") as f:
        json.dump({"departments": departments}, f, indent=1, ensure_ascii=False)
        f.write("\n")
    mapping = {k: brand[k] for k in ("brand", "id", "path", "source")}
    mapping["models"] = dict(sorted(models.items()))
    write_mapping(name, mapping)
    for line in left:
        print("left out: " + line, file=sys.stderr)
    print("%d of %d products are parts of %s" % (len(items), len(products), brand["source"]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
