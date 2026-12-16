# //pub/svc/commerce/homedepot

The Home Depot online store.

This package can be used for cost estimates for assemblies that use Homedepot parts.
Placing orders is not implemented yet.

## Dimensional lumber

Lumber and plywood are published as aliases of the sizes the standard names in
[`//pub/std/imperial/dimensional-lumber/stock`](https://github.com/partcad/partcad-standard-imperial-dimensional-lumber),
each with the SKU it is sold under. The geometry is the standard's, in its frame
(width along X, length along Y, thickness along Z).

| Part                        | Product                                                   | Standard size      | SKU         |
|-----------------------------|-----------------------------------------------------------|--------------------|-------------|
| `lumber/2x4x8`              | 2 in. x 4 in. x 8 ft. #2 Premium Grade Fir                | `lumber/2x4x8`     | 202094172   |
| `lumber/2x4x20`             | 2 in. x 4 in. x 20 ft. #2 Premium Grade Hem-Fir           | `lumber/2x4x20`    | 202083072   |
| `lumber/2x6x8`              | 2 in. x 6 in. x 8 ft. #2 Premium Grade Fir                | `lumber/2x6x8`     | 100026460   |
| `lumber/4x4x8`              | 4 in. x 4 in. x 8 ft. #2 Premium Grade Fir                | `lumber/4x4x8`     | 202094374   |
| `plywood/23-32x4x8`         | 23/32 in. x 4 ft. x 8 ft. BC Sanded Pine Plywood          | `plywood/3-4x4x8`  | 100061386   |

A part cut to size names the standard size as its stock, and lists this store
among its package's `suppliers:`. Being an alias of that size is what makes this
store a place to buy it, and any other store that publishes an alias of the same
size is one too (Lowe's does), so the part is bought from whichever of them is
asked:

```yaml
manufacturing:
  method: subtractive
  source: //pub/std/imperial/dimensional-lumber/stock:lumber/4x4x8
  cut:
    cuts:
      - along: +Y
        length: $length in
```

Naming the product here instead (`//pub/svc/commerce/homedepot:lumber/4x4x8`)
still works, and buys it here first. Being bought through an alias needs PartCAD
0.10.8 or later.

The generic templates `dimensional-lumber` and `plywood` are still here: the
store's products of any size, with the vendor and **no SKU**, since there is
nothing to order until a size is chosen.


## Screws for wood

Screws are declared the way the lumber is: one generic template, `wood-screw`,
drawn by `hardware/fasteners/screws/wood_screw.py` from the sizes a product page
gives (in inches), with the vendor and **no SKU**; and each product an `enrich`
of it at its sizes, with the SKU it is sold under and as many to the SKU as come
in the box.

| Part                  | Product                                                                                         | SKU       | In a box |
|-----------------------|-------------------------------------------------------------------------------------------------|-----------|----------|
| `screws/sdws22600db`  | Simpson Strong-Tie 0.220 in. x 6 in. T40 Washer Head Strong-Drive SDWS Timber Screw, Exterior Grade | 321563353 | 12       |
| `screws/spax-8x2`     | SPAX #8 x 2 in. T-Star Plus Drive Flat-Head Partial Thread Yellow Zinc Coated Multi-Material Screw | 202040969 | 161      |

A screw is drawn along Z, point down, with z = 0 the plane that is flush with
the surface once it is driven home. Its `tip` port is what is put against the
place it goes in, with +Z up the shank, and a connection's `drive` takes it in
that far -- which is what the ports of
[`//pub/std/imperial/dimensional-lumber`](https://github.com/partcad/partcad-standard-imperial-dimensional-lumber)
take, in from an edge (`fromEdge`) and into the board (`drive`):

```yaml
- part: //pub/svc/commerce/homedepot:screws/sdws22600db
  connect:
    name: apron
    to: //pub/std/imperial/dimensional-lumber:cuboid
    toPort: y0-x0
    toParams: { fromEdge: 25.4, drive: 63.5 }
    withPort: tip
    how: { selfScrew: true }
```


## Simpson Strong-Tie

`//pub/svc/commerce/homedepot/simpson-strong-tie` is Home Depot's Simpson Strong-Tie products, 686
of them, as aliases of Simpson Strong-Tie's own parts in
[`//pub/svc/commerce/simpson-strong-tie/us`](https://github.com/partcad/svc-commerce-simpson-strong-tie):
its American range, a part per product code built from the product's own 3D
model (IFC). Each alias is the SKU Home Depot sells it under, with as many to the
SKU as its listing says; a product sold under a code of Home Depot's own is the part
of the code it is a pack of (`SDWS22600DB-R50`, fifty `SDWS22600DB`) or another
finish of (`LUS26Z`, the ZMAX finish of `LUS26`), and says so.

Being an alias of Simpson Strong-Tie's part is what makes Home Depot a place to buy
it: an assembly names the part itself, and `pc supply find` and
`pc supply quote` find Home Depot with nothing more to declare:

```shell
$ pc supply find //pub/svc/commerce/simpson-strong-tie/us:LUS26
...
INFO:partcad://pub/svc/commerce/simpson-strong-tie/us:LUS26#1:
		//pub/svc/commerce/homedepot:homedepot
		//pub/svc/commerce/lowes:lowes
```

Simpson Strong-Tie's American range is served to users in the United States
only, so these aliases are too. They are written by `simpson-strong-tie/update.py`, from
homedepot.com's listings of the brand and the range's index; run it again to
bring them up to date.

## Usage
Get an estimate for a hex nut:

```shell
$ pc supply quote --provider homedepot hardware/fasteners/nuts/hex_nuts/4_mm_0_7_zinc_plated_metric_hex_nut_2_piece
...
INFO:  The following quotes are received:
INFO:           //pub/svc/commerce/homedepot:homedepot: HB100174664951: $1.44
INFO:                   hardware/fasteners/nuts/hex_nuts/4_mm_0_7_zinc_plated_metric_hex_nut_2_piece#1
...
```


<br/><br/>

*Generated by [PartCAD](https://partcad.org/)*
