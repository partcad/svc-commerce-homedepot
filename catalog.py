#
# svc-commerce-homedepot, 2026
#
# Licensed under Apache License, Version 2.0.
#
"""Home Depot's categories as PartCAD packages: in each, its products of brands PartCAD has the parts of.

A PartCAD 'basic' repository plugin. Each top-level department Home Depot
files such products under is a dependency of //pub/svc/commerce/homedepot -
``building-materials``, ``hardware``, ... - served by an enrich of this
plugin that names it ('department'), and its child packages are Home Depot's
categories below it, as the website has them:

    //pub/svc/commerce/homedepot/building-materials/building-hardware/joist-hangers:lus26z

A category with no narrower one lists the products homedepot.com lists in it,
of every brand there is a mapping for (catalog/<brand>.json), as they are
listed today - asked of homedepot.com and kept for a day - and each one is a
part of type 'alias' of the brand's own part of it, with the SKU Home Depot
sells it under (its item ID) and as many to the SKU as its title says:

    lus26z -> //pub/svc/commerce/simpson-strong-tie/us:LUS26

so that 'pc supply quote' of the brand's part finds Home Depot as a place to
buy it. A product of no such brand, or one that is not one of the brand's
parts, is not listed. Naming a product (its model number, as a part's name:
``lus26z``) and searching ask homedepot.com's own search.

What is kept here is what does not change from one day to the next: the
categories (catalog/categories.json) and which of a brand's parts each of its
model numbers is (catalog/<brand>.json); catalog/update.py writes both.

PartCAD runs this script once per key (via runpy), with the key in
``request["key"]``; the answer goes in ``output``.
"""

import glob
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request

# When this plugin's answers stopped meaning what they meant before. PartCAD
# keys everything it keeps of this package's answers on it, so raise it with
# any change to what is answered - here or in catalog/.
#
# v1: Home Depot's categories, its Simpson Strong-Tie products as aliases.
CACHE_VERSION = 1

HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or "."))
CATALOG = os.path.join(HERE, "catalog")
SITE = "https://www.homedepot.com"
USER_AGENT = "Mozilla/5.0 (compatible; PartCAD-homedepot/%d; +https://github.com/partcad/svc-commerce-homedepot)" % (
    CACHE_VERSION
)
PROVIDER = "//pub/svc/commerce/homedepot:homedepot"
VENDOR = "homedepot"
# How many products of one listing Home Depot shows, a little under; and to a page.
CAP = 348
PAGE = 12
DAY = 24 * 3600
DEFAULT_LIMIT = 20
MAX_LIMIT = 100

PACK_LABEL = re.compile(r"\((\d[\d,]*)[- ](?:Qty|Pack|Count|Piece|Pieces|Box|Pk)\)", re.IGNORECASE)
PACK_WORDS = re.compile(r"(\d[\d,]*)[- ](?:Pack|Count|Pieces)\b", re.IGNORECASE)
PACK_MODEL = re.compile(r"-?R(\d+)E?$", re.IGNORECASE)
# What a product sold under a code of the store's own is of the brand's part.
WHAT_IT_IS = {
    "pack": "a pack",
    "finish": "another finish",
    "pack+finish": "a pack in another finish",
}

if "request" not in globals():
    request = {"api": "caps"}


class NotFound(Exception):
    pass


# --- what is kept here ----------------------------------------------------------------


def read(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def brands():
    """The brands there is a mapping for: [{brand, id, path, source, models}]."""
    found = []
    for path in sorted(glob.glob(os.path.join(CATALOG, "*.json"))):
        if os.path.basename(path) != "categories.json":
            found.append(read(path))
    return found


def department(name):
    """The department a dependency serves, as categories.json has it."""
    for node in read(os.path.join(CATALOG, "categories.json"))["departments"]:
        if node["slug"] == name:
            return node
    raise NotFound("homedepot: Home Depot has no department '%s' here" % name)


def category(root, subfolder):
    """The category at 'subfolder' below a department, and the names above it."""
    node, names = root, [root["name"]]
    for slug in [s for s in subfolder.split("/") if s]:
        for child in node["children"]:
            if child["slug"] == slug:
                node = child
                names.append(child["name"])
                break
        else:
            raise NotFound("homedepot: Home Depot has no category '%s' in %s" % (slug, " > ".join(names)))
    return node, names


def slug(model):
    """A part's name for a model number: 'PSCL 7/16-R50' -> 'pscl-7-16-r50'."""
    return re.sub(r"[^a-z0-9-]+", "-", model.strip().lower().replace("/", "-").replace(".", "-")).strip("-")


# --- homedepot.com ----------------------------------------------------------------------


def cache_dir():
    base = os.environ.get("PARTCAD_HOMEDEPOT_CACHE")
    if not base:
        base = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "partcad-homedepot")
    return base


def fetch(path):
    """The page at 'path' on homedepot.com, from a cache of a day."""
    url = SITE + path
    cached = os.path.join(cache_dir(), "pages", hashlib.sha256(url.encode("utf-8")).hexdigest())
    if os.path.exists(cached) and time.time() - os.path.getmtime(cached) < DAY:
        with open(cached, "r", encoding="utf-8") as f:
            return f.read()
    html = None
    for attempt in range(3):
        try:
            answer = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=60)
            with answer:
                html = answer.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise NotFound("homedepot: %s: HTTP %d" % (url, e.code))
        except Exception:  # a reset, a timeout: try again
            pass
        time.sleep(1 + attempt)
    if html is None:
        raise NotFound("homedepot: %s could not be fetched" % url)
    try:
        os.makedirs(os.path.dirname(cached), exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=os.path.dirname(cached))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(html)
        os.replace(temporary, cached)
    except OSError:
        pass  # a cache that cannot be written costs a request, not the answer
    return html


def products_of(html):
    """[identifiers] of the products on a page of homedepot.com, and how many its listing has."""
    found, seen = [], set()
    for match in re.finditer(r'"identifiers":\{"__typename":"Identifiers",(.*?)\}', html):
        try:
            product = json.loads("{" + match.group(1) + "}")
        except ValueError:
            continue
        if product.get("itemId") and product["itemId"] not in seen:
            seen.add(product["itemId"])
            found.append(product)
    total = re.search(r'"totalProducts":(\d+)', html)
    return found, int(total.group(1)) if total else len(found)


def listing(node, brand):
    """A brand's products in a category, as homedepot.com lists them."""
    address = "/b/%s/%s/N-5yc1vZ%sZ%s" % (node["path"], brand["path"], node["id"], brand["id"])
    found, total = products_of(fetch(address))
    for offset in range(PAGE, min(total, CAP + PAGE), PAGE):
        found.extend(products_of(fetch("%s?Nao=%d" % (address, offset)))[0])
    return found


def searched(text):
    """The products homedepot.com's search finds for 'text'."""
    return products_of(fetch("/s/%s?NCNI-5" % urllib.parse.quote(text, safe="")))[0]


# --- what PartCAD is answered -----------------------------------------------------------


def count_of(label, model):
    for pattern in (PACK_LABEL, PACK_WORDS):
        match = pattern.search(label or "")
        if match:
            return int(match.group(1).replace(",", ""))
    match = PACK_MODEL.search(model or "")
    return int(match.group(1)) if match and int(match.group(1)) > 1 else 1


def parts_of(products, every):
    """{part name: alias} of the products that are a brand's parts."""
    by_brand = {b["brand"]: b for b in every}
    parts = {}
    for product in products:
        brand = by_brand.get(product.get("brandName"))
        model = (product.get("modelNumber") or "").strip()
        known = (brand or {}).get("models", {}).get(model)
        if not known:
            continue
        label = product.get("productLabel") or model
        desc = label if brand["brand"].lower() in label.lower() else "%s %s" % (brand["brand"], label)
        if known.get("as") in WHAT_IT_IS:
            desc += " (drawn as %s, of which it is %s)" % (known["code"], WHAT_IT_IS[known["as"]])
        config = {
            "type": "alias",
            "source": "%s:%s" % (brand["source"], known["code"]),
            "desc": desc,
            "vendor": VENDOR,
            "sku": str(product["itemId"]),
            "count_per_sku": count_of(label, model),
        }
        if product.get("canonicalUrl"):
            config["url"] = SITE + product["canonicalUrl"]
        parts.setdefault(slug(model), config)
    return parts


def meta(root, node, names, subfolder):
    return {
        "desc": "Home Depot's %s: %s"
        % (
            " > ".join(names),
            (
                "its products of %s, each an alias of the brand's own part" % ", ".join(b["brand"] for b in brands())
                if not node["children"]
                else "its categories " + ", ".join(c["slug"] for c in node["children"])
            ),
        ),
        "url": "%s/b/%s/N-5yc1vZ%s" % (SITE, node["path"], node["id"]),
        "manufacturable": False,
        "objectKinds": ["part"],
        "searchKinds": ["part"],
        # A search here answers for every package below: it is one search of
        # homedepot.com.
        "searchScope": "tree",
        "suppliers": {PROVIDER: {}},
    }


def named(name, every):
    """The part a name is: the model number it is a slug of, found by homedepot.com's search."""
    for brand in every:
        for model in brand["models"]:
            if slug(model) == name:
                for product in searched(model):
                    if (product.get("modelNumber") or "").strip() == model and product.get("brandName") == brand[
                        "brand"
                    ]:
                        return parts_of([product], every).get(name)
                raise NotFound("homedepot: homedepot.com does not sell %s %s now" % (brand["brand"], model))
    raise NotFound("homedepot: '%s' is no product of a brand PartCAD has the parts of" % name)


def found(text, limit, every):
    """A search answered: homedepot.com's search for the brands' products, a part per product that is one."""
    parts = {}
    for brand in every:
        parts.update(parts_of(searched("%s %s" % (brand["brand"], text)), every))
        if len(parts) >= limit:
            break
    return dict(list(parts.items())[:limit])


def query_of(key):
    """The key taken apart, for a PartCAD that sends the key alone."""
    path, _, query = key.partition("?")
    parts = path.split("/")
    if parts[0] in ("meta", "deps"):
        return {"what": parts[0]}
    if parts[0] == "objects" and len(parts) == 2:
        return {"what": "objects", "kind": parts[1]}
    if parts[0] == "objects" and len(parts) >= 3:
        return {"what": "object", "kind": parts[1], "name": "/".join(parts[2:]).split(";")[0]}
    if parts[0] == "search" and len(parts) == 2:
        params = urllib.parse.parse_qs(query)
        limit = params.get("limit", [None])[0]
        return {"what": "search", "kind": parts[1], "text": params.get("q", [""])[0], "limit": int(limit or 0)}
    return {"what": None}


def answer(request):
    key = request.get("key") or ""
    query = request.get("query")
    root = department(str((request.get("parameters") or {}).get("department") or ""))
    if isinstance(query, dict) and "what" in query:
        subfolder = str(query.get("subfolder") or "").strip("/")
    else:
        # A PartCAD that sends the key alone: a child package's keys come
        # prefixed with its subfolder, which is the categories' slugs.
        node, steps = root, key.split("/")
        while steps and any(child["slug"] == steps[0] for child in node["children"]):
            node = next(child for child in node["children"] if child["slug"] == steps[0])
            steps = steps[1:]
        subfolder = key[: len(key) - len("/".join(steps))].strip("/")
        query = query_of("/".join(steps))
    node, names = category(root, subfolder)
    what = query.get("what")
    every = brands()
    if what == "meta":
        return meta(root, node, names, subfolder)
    if what == "deps":
        return [child["slug"] for child in node["children"]]
    if what == "objects":
        if query.get("kind") != "part" or node["children"]:
            return {}
        parts = {}
        for brand in every:
            parts.update(parts_of(listing(node, brand), every))
        return parts
    if what == "object":
        return named(str(query.get("name") or ""), every) if query.get("kind") == "part" else None
    if what == "search":
        text = str(query.get("text") or "").strip()
        if query.get("kind") != "part" or not text:
            return {}
        return found(text, min(int(query.get("limit") or DEFAULT_LIMIT), MAX_LIMIT), every)
    return None


if __name__ == "get":
    try:
        output = {"result": answer(request)}
    except NotFound as e:
        print(str(e), file=sys.stderr)
        output = {"result": None}

elif __name__ == "caps":
    output = {}

elif __name__ != "__main__":
    raise Exception("Unknown API: {}".format(__name__))
