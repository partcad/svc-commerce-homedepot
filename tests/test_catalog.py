#
# svc-commerce-homedepot, 2026
#
# Licensed under Apache License, Version 2.0.
#
"""Tests of catalog.py: Home Depot's categories, and its products of a brand PartCAD has the parts of.

homedepot.com is a fake here, answering pages in the shape homedepot.com does
- the product data in them, and how many a listing has - so nothing is asked
of homedepot.com. The categories and the brand's mapping are small ones in the
shape catalog/update.py writes, beside a copy of the script.
"""

import io
import json
import pathlib
import re
import runpy
import shutil
import urllib.error
import urllib.parse
import urllib.request

import pytest

PACKAGE = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = PACKAGE / "catalog.py"

CATEGORIES = {
    "departments": [
        {
            "name": "Building Materials",
            "slug": "building-materials",
            "path": "Building-Materials",
            "id": "aqns",
            "children": [
                {
                    "name": "Building Hardware",
                    "slug": "building-hardware",
                    "path": "Building-Materials-Building-Hardware",
                    "id": "aqzs",
                    "children": [
                        {
                            "name": "Joist Hangers",
                            "slug": "joist-hangers",
                            "path": "Building-Materials-Building-Hardware-Joist-Hangers",
                            "id": "aqxb",
                            "children": [],
                        }
                    ],
                }
            ],
        },
        {"name": "Hardware", "slug": "hardware", "path": "Hardware", "id": "c21m", "children": []},
    ]
}
BRAND = {
    "brand": "Simpson Strong-Tie",
    "id": "615",
    "path": "Simpson-Strong-Tie",
    "source": "//pub/svc/commerce/simpson-strong-tie/us",
    "models": {
        "LUS26": {"code": "LUS26"},
        "LUS26Z": {"code": "LUS26", "as": "finish"},
        "SDWS22600DB-R50": {"code": "SDWS22600DB", "as": "pack"},
        "PSCL 7/16-R50": {"code": "PSCL 7/16", "as": "pack"},
    },
}


def product(item, model, label, brand="Simpson Strong-Tie"):
    identifiers = {
        "__typename": "Identifiers",
        "brandName": brand,
        "itemId": item,
        "productLabel": label,
        "modelNumber": model,
        "canonicalUrl": "/p/%s/%s" % (re.sub(r"[^A-Za-z0-9]+", "-", label), item),
    }
    return '"base-searchNav-%s":{"identifiers":%s,"media":{}}' % (item, json.dumps(identifiers, separators=(",", ":")))


HANGERS = [
    ("100374889", "LUS26", "LUS Galvanized Face-Mount Joist Hanger for 2x6 Nominal Lumber"),
    ("100375105", "LUS26Z", "LUS ZMAX Galvanized Face-Mount Joist Hanger for 2x6 Nominal Lumber"),
    ("100375082", "PSCL 7/16-R50", "PSCL 7/16 in. 20-Gauge Galvanized Panel Sheathing Clip (50-Qty)"),
    # Not one of Simpson Strong-Tie's parts.
    ("100000001", "APHH46", "Outdoor Accents ZMAX, Black Concealed-Flange Heavy Joist Hanger"),
]


class FakeHomeDepot:
    def __init__(self):
        self.pages = {}
        self.requested = []
        self.user_agents = set()
        listing = "/b/Building-Materials-Building-Hardware-Joist-Hangers/Simpson-Strong-Tie/N-5yc1vZaqxbZ615"
        hangers = [product(*h) for h in HANGERS]
        # Another brand's product on the same page is not this brand's.
        hangers.append(product("200000002", "LUS26", "A hanger of another brand", brand="Other"))
        # Twelve to a page: the second page is asked for with 'Nao'.
        filler = [product("3%08d" % n, "NOTAPART%d" % n, "Something else %d" % n) for n in range(10)]
        first, second = (hangers + filler)[:12], (hangers + filler)[12:]
        self.pages[listing] = self.page(first, total=15)
        self.pages[listing + "?Nao=12"] = self.page(second, total=15)
        self.pages["/s/LUS26Z?NCNI-5"] = self.page([product(*HANGERS[1])], total=None)
        self.pages["/s/Simpson%20Strong-Tie%20joist%20hanger?NCNI-5"] = self.page(
            [product(*h) for h in HANGERS], total=4
        )
        self.pages["/s/SDWS22600DB-R50?NCNI-5"] = self.page([], total=0)

    @staticmethod
    def page(products, total):
        text = "<html><script>window.__APOLLO_STATE__={%s}" % ",".join(products)
        if total is not None:
            text += ',"searchReport":{"totalProducts":%d}' % total
        return text + "</script></html>"

    def urlopen(self, request, timeout=None):
        url = request.full_url
        self.requested.append(url)
        self.user_agents.add(request.get_header("User-agent"))
        path = url[len("https://www.homedepot.com") :]
        if path not in self.pages:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b""))
        return io.BytesIO(self.pages[path].encode("utf-8"))


@pytest.fixture
def site(monkeypatch, tmp_path):
    fake = FakeHomeDepot()
    monkeypatch.setenv("PARTCAD_HOMEDEPOT_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(urllib.request, "urlopen", fake.urlopen)
    return fake


@pytest.fixture
def ask(tmp_path, site):
    folder = tmp_path / "package"
    (folder / "catalog").mkdir(parents=True)
    shutil.copy(SCRIPT, folder / "catalog.py")
    (folder / "catalog" / "categories.json").write_text(json.dumps(CATEGORIES), encoding="utf-8")
    (folder / "catalog" / "simpson-strong-tie.json").write_text(json.dumps(BRAND), encoding="utf-8")

    def ask(key, subfolder="", department="building-materials", send_query=True):
        request = {"key": "%s/%s" % (subfolder, key) if subfolder else key, "parameters": {"department": department}}
        if send_query:
            request["query"] = dict(query_of(key), subfolder=subfolder)
        return runpy.run_path(str(folder / "catalog.py"), init_globals={"request": request}, run_name="get")["output"][
            "result"
        ]

    return ask


def query_of(key):
    return runpy.run_path(str(SCRIPT), run_name="__main__")["query_of"](key)


HANGERS_PATH = "building-hardware/joist-hangers"


def test_a_department_s_categories_are_the_website_s(ask):
    assert ask("deps") == ["building-hardware"]
    assert ask("deps", "building-hardware") == ["joist-hangers"]
    assert ask("deps", HANGERS_PATH) == []
    assert ask("deps", department="hardware") == []


def test_meta(ask):
    meta = ask("meta", HANGERS_PATH)
    assert meta["url"] == "https://www.homedepot.com/b/Building-Materials-Building-Hardware-Joist-Hangers/N-5yc1vZaqxb"
    assert meta["desc"].startswith("Home Depot's Building Materials > Building Hardware > Joist Hangers: its products")
    assert meta["suppliers"] == {"//pub/svc/commerce/homedepot:homedepot": {}}
    assert ask("meta")["desc"] == "Home Depot's Building Materials: its categories building-hardware"


def test_a_category_lists_the_brand_s_products_that_are_its_parts(ask, site):
    parts = ask("objects/part", HANGERS_PATH)
    assert list(parts) == ["lus26", "lus26z", "pscl-7-16-r50"]
    lus = parts["lus26"]
    assert lus == {
        "type": "alias",
        "source": "//pub/svc/commerce/simpson-strong-tie/us:LUS26",
        "desc": "Simpson Strong-Tie LUS Galvanized Face-Mount Joist Hanger for 2x6 Nominal Lumber",
        "vendor": "homedepot",
        "sku": "100374889",
        "count_per_sku": 1,
        "url": "https://www.homedepot.com/p/LUS-Galvanized-Face-Mount-Joist-Hanger-for-2x6-Nominal-Lumber/100374889",
    }
    assert parts["lus26z"]["source"].endswith(":LUS26")
    assert parts["lus26z"]["desc"].endswith("(drawn as LUS26, of which it is another finish)")
    clip = parts["pscl-7-16-r50"]
    assert clip["source"] == "//pub/svc/commerce/simpson-strong-tie/us:PSCL 7/16" and clip["count_per_sku"] == 50
    # Both pages of the listing were read, and nothing else.
    assert [urllib.parse.urlsplit(u).query for u in site.requested] == ["", "Nao=12"]


def test_what_was_listed_is_kept_for_a_day(ask, site):
    ask("objects/part", HANGERS_PATH)
    asked = len(site.requested)
    ask("objects/part", HANGERS_PATH)
    assert len(site.requested) == asked


def test_a_category_with_narrower_ones_lists_nothing(ask, site):
    assert ask("objects/part", "building-hardware") == {}
    assert site.requested == []


def test_naming_a_product(ask):
    lus = ask("objects/part/lus26z")
    assert lus["sku"] == "100375105" and lus["source"].endswith(":LUS26")


def test_naming_what_home_depot_does_not_sell_now(ask, capsys):
    assert ask("objects/part/sdws22600db-r50") is None
    assert "does not sell Simpson Strong-Tie SDWS22600DB-R50 now" in capsys.readouterr().err
    assert ask("objects/part/nosuchthing") is None


def test_search(ask):
    found = ask("search/part?q=joist hanger&limit=2", HANGERS_PATH)
    assert list(found) == ["lus26", "lus26z"]


def test_no_such_category_or_department(ask, capsys):
    assert ask("deps", "building-hardware/nothing") is None
    assert "no category 'nothing' in Building Materials > Building Hardware" in capsys.readouterr().err
    assert ask("deps", department="kitchen") is None


def test_a_partcad_that_sends_the_key_alone(ask):
    assert list(ask("objects/part", HANGERS_PATH, send_query=False)) == ["lus26", "lus26z", "pscl-7-16-r50"]
    assert ask("deps", "building-hardware", send_query=False) == ["joist-hangers"]


def test_it_says_who_it_is(ask, site):
    ask("objects/part", HANGERS_PATH)
    assert site.user_agents == {
        "Mozilla/5.0 (compatible; PartCAD-homedepot/1; +https://github.com/partcad/svc-commerce-homedepot)"
    }


def test_caps():
    assert runpy.run_path(str(SCRIPT), init_globals={"request": {}}, run_name="caps")["output"] == {}


# --- catalog/update.py: what it keeps of the brand's index ------------------------------------


def test_a_part_the_brand_s_index_refuses_is_no_part_to_alias(tmp_path, capsys):
    """The brand's catalogue leaves it out - its model is not what PartCAD takes as a part - so no alias names it."""
    folder = tmp_path / "catalog"
    folder.mkdir()
    shutil.copy(PACKAGE / "catalog" / "update.py", folder / "update.py")
    mapping = dict(
        BRAND,
        models={
            "CBGT7-7.5": {"code": "CBGT7-7.5"},
            "CBGT7-7.5Z": {"code": "CBGT7-7.5", "as": "finish"},
            "LUS26": {"code": "LUS26"},
        },
    )
    (folder / "simpson-strong-tie.json").write_text(json.dumps(mapping), encoding="utf-8")
    index = {
        "parts": {"CBGT7-7.5": {}, "LUS26": {}},
        "refused": {"CBGT7-7.5": {"reason": "its model is 4 solids, and a part is one", "checked": "2026-12-16"}},
    }
    (tmp_path / "us.json").write_text(json.dumps(index), encoding="utf-8")
    update = runpy.run_path(str(folder / "update.py"), run_name="update")
    assert update["parts_in"](index) == {"LUS26": {}}
    assert update["main"](["update.py", "prune", "simpson-strong-tie", str(tmp_path / "us.json")]) == 0
    kept = json.loads((folder / "simpson-strong-tie.json").read_text(encoding="utf-8"))
    assert kept["models"] == {"LUS26": {"code": "LUS26"}} and kept["source"] == mapping["source"]
    err = capsys.readouterr().err
    assert "left out: CBGT7-7.5Z, drawn as CBGT7-7.5: its model is 4 solids, and a part is one" in err
    assert "2 models left out of" in err
