# Catalog model gaps

The catalog model (`catalog_ingest/schema.py`) has: item id, name, price with currency, category, availability
(yes/no) and a flat list of modifiers. Running the three partner feeds through it showed data that doesn't fit.

Everything below comes from the pipeline's own output on the fixtures: the `unmapped_fields` counts each run records
(fields a partner sent that no catalog field takes), and rejections caused by the model rather than by bad data.
Counts include every record read, including ones later rejected. The partners are made up, so this is a list of
**kinds** of gaps; the frequencies in real feeds would decide the order.

## 1. Data that was dropped (unmapped fields)

| Partner | Field | Rows | What it means | What's lost today |
|---|---|---|---|---|
| Spice Route (CSV) | `Veg/Non-Veg` | 24 | dietary label | can't filter or show a veg mark |
| Spice Route (CSV) | `Spice Level` | 24 | spice level | shown nowhere |
| FreshMart (JSON) | `dept.l2` | 15 | sub-category ("Dairy › Butter") | only the top level is kept |
| FreshMart (JSON) | `pack_size` | 5 | net quantity ("500 g", "1 L") | can't compare or show pack sizes |
| FreshMart (JSON) | `unit`, `sold_by_weight` | 2 | price is per kg / per dozen | **₹40 per kg tomatoes are stored as a flat ₹40 item** |
| FreshMart (JSON) | `variants` | 1 | sizes with their own prices (750 ml ₹40, 2 L ₹95) | only one size and price survive |
| FreshMart (JSON) | `bundle_items` | 1 | a combo made of other items | the combo is an ordinary item; its parts aren't linked |
| FreshMart (JSON) | `mrp_minor` | 1 | MRP (list price) vs selling price | the discount can't be shown |
| FreshMart (JSON) | `barcode` | 1 | GTIN / EAN | no cross-partner matching of the same product |
| WellCare (XML) | `rx_required` | 6 | needs a prescription | **prescription-only medicine looks like any other item** |
| WellCare (XML) | `discount_price` | 1 | sale price | same as MRP above |
| WellCare (XML) | `storage` | 1 | must be refrigerated | couriers can't be told |
| WellCare (XML) | `age_restricted` | 1 | age check needed | no age-gating possible |

## 2. Rows rejected because of the model, not the partner

| Partner | Row | Rejection | Why it's a model gap |
|---|---|---|---|
| FreshMart | `data.products[11]`, stock `BACKORDER` | `invalid_availability` | availability is yes/no; real stock states include backorder, low stock, discontinued |
| WellCare | `<item> #13`, status `on hold` | `invalid_availability` | same |
| Spice Route | line 20, "Fish Curry (Market Price)", price `MRP` | `invalid_price` | the model requires a fixed price; "market price" items can't be listed at all |

The modifiers in Spice Route's `Fresh Lime Soda` (`Sweet:0|Salted:0`) were accepted, but they're really a required
choice of one, and the model stores them as optional add-ons. Nothing in the feed says "pick exactly one", so the
pipeline can't tell; the model has no way to express it either.

## 3. What I would change, in order

Ordered by the harm of getting it wrong, not by effort:

1. **Price per unit of measure.** Add `price_unit` (`each`, `kg`, `100 g`, `dozen`, `litre`) next to `price`.
   Storing a per-kg price as a per-item price charges customers the wrong amount. Until this exists, I'd reject
   rows with `sold_by_weight: true` instead of accepting them silently, which the pipeline does not do yet.
2. **Regulated-item flags.** `requires_prescription: bool`, `min_age: int | None`, `storage: ambient | chilled | frozen`.
   These carry legal and safety obligations, so they should be first-class and validated, not free-form tags.
3. **Availability as a state.** Replace `available: bool` with an enum (`in_stock`, `low_stock`, `out_of_stock`,
   `backorder`, `discontinued`) plus an optional quantity. The two rejections in section 2 would then be accepted.
4. **Variants.** An item with variants, each with its own id, size and price, so "Coca-Cola 750 ml / 2 L" is one
   item with two choices rather than two unrelated items or one item missing a price.
5. **Modifier groups.** Group modifiers with `min`/`max` selections ("choose 1 sweetness"), so required choices
   aren't shown as optional extras.
6. **Price detail.** `list_price` (MRP) alongside the selling price; a `price_type` that allows "market price" items
   with no fixed price.
7. **Descriptive attributes.** `dietary` as an enum (veg, non-veg, egg, vegan), `category_path` as a list for
   sub-categories, `net_quantity` with a unit, and `gtin` for barcodes.
8. **Bundles.** `components: list[item_id]` for combos, validated against items in the same feed.

Each change also needs a mapping in `sources.toml` and a fixture row exercising it, the same way the current fields do.
