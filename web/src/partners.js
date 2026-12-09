// How each made-up partner looks on the page, and the fields a visitor can edit in "Try to break it".
// `path` is the partner's own field name: the point of the demo is that every partner names things differently.
export const PARTNERS = {
  spice_route: {
    title: 'Spice Route',
    kind: 'Restaurant',
    emoji: '🍛',
    color: 'var(--tomato)',
    format: 'CSV',
    blurb: 'Sends a spreadsheet export from its billing machine.',
    fields: [
      { path: 'SKU', label: 'SKU', value: 'SR-101' },
      { path: 'Item Name', label: 'Item Name', value: 'Paneer Tikka' },
      { path: 'Category', label: 'Category', value: 'Starters', category: true },
      { path: 'Price (INR)', label: 'Price (INR)', value: '₹ 249.00' },
      { path: 'In Stock', label: 'In Stock', value: 'yes' },
      { path: 'Add-ons', label: 'Add-ons', value: 'Extra cheese:30; Mint chutney:0' },
    ],
    breaks: [
      { label: 'Delete the price', path: 'Price (INR)', value: '' },
      { label: 'Price "12,50"', path: 'Price (INR)', value: '12,50' },
      { label: 'In stock "maybe"', path: 'In Stock', value: 'maybe' },
      { label: 'Add-on without price', path: 'Add-ons', value: 'Extra cheese' },
      { label: 'Category "Main c"', path: 'Category', value: 'Main c' },
    ],
  },
  freshmart: {
    title: 'FreshMart',
    kind: 'Supermarket',
    emoji: '🛒',
    color: 'var(--mint)',
    format: 'JSON',
    blurb: 'Sends nested JSON with prices in paise (27500 = ₹275).',
    fields: [
      { path: 'productId', label: 'productId', value: '50101' },
      { path: 'title', label: 'title', value: 'Amul Butter 500g' },
      { path: 'price.amount_minor', label: 'price.amount_minor', value: '27500' },
      { path: 'price.currency', label: 'price.currency', value: 'INR' },
      { path: 'dept.l1', label: 'dept.l1', value: 'Dairy', category: true },
      { path: 'stock_status', label: 'stock_status', value: 'LOW_STOCK' },
    ],
    breaks: [
      { label: 'Currency USD', path: 'price.currency', value: 'USD' },
      { label: 'Half a paisa', path: 'price.amount_minor', value: '27500.5' },
      { label: 'Stock "BACKORDER"', path: 'stock_status', value: 'BACKORDER' },
      { label: 'No title', path: 'title', value: '' },
      { label: 'Dept "Dairy & Eggs"', path: 'dept.l1', value: 'Dairy & Eggs' },
    ],
  },
  wellcare: {
    title: 'WellCare',
    kind: 'Pharmacy',
    emoji: '💊',
    color: 'var(--sky)',
    format: 'XML',
    blurb: 'Sends an XML feed; the item id is an attribute.',
    fields: [
      { path: '@sku', label: 'sku="…" (attribute)', value: 'WC-2001' },
      { path: 'name', label: '<name>', value: 'Paracetamol 500mg' },
      { path: 'mrp', label: '<mrp>', value: '30.50' },
      { path: 'category', label: '<category>', value: 'Pain Relief', category: true },
      { path: 'status', label: '<status>', value: 'active' },
    ],
    breaks: [
      { label: 'MRP "N/A"', path: 'mrp', value: 'N/A' },
      { label: '3 decimals', path: 'mrp', value: '250.999' },
      { label: 'Status "on hold"', path: 'status', value: 'on hold' },
      { label: 'No sku', path: '@sku', value: '' },
      { label: 'Category "Painkillers"', path: 'category', value: 'Painkillers' },
    ],
  },
}

// What partner fields that didn't fit the catalog mean, in plain words (see docs/catalog-model-gaps.md).
export const GAP_NOTES = {
  'Veg/Non-Veg': 'dietary label',
  'Spice Level': 'spice level',
  'dept.l2': 'sub-category',
  pack_size: 'pack size',
  unit: 'price per kg / dozen',
  sold_by_weight: 'sold by weight',
  barcode: 'barcode',
  bundle_items: 'combo of other items',
  variants: 'sizes with own prices',
  mrp_minor: 'MRP vs selling price',
  discount_price: 'discounted price',
  rx_required: 'needs a prescription',
  storage: 'keep refrigerated',
  age_restricted: 'age restriction',
}

export function buildRecord(fields, values) {
  // "price.amount_minor" -> {price: {amount_minor: ...}}; keys with "@" or spaces stay flat.
  const out = {}
  fields.forEach((f, i) => {
    const v = values[i]
    if (v === '') return
    const parts = f.path.includes('.') && !f.path.includes(' ') ? f.path.split('.') : [f.path]
    let cur = out
    parts.slice(0, -1).forEach((p) => { cur[p] = cur[p] || {}; cur = cur[p] })
    cur[parts[parts.length - 1]] = v
  })
  return out
}

// One-click edits for "Be the partner". `match` finds the first row whose field equals the value.
export const IDEAS = {
  spice_route: [
    { label: '🍨 Kulfi back in stock', op: 'set', match: ['Item Name', 'Kulfi'], field: 'In Stock', value: 'yes' },
    { label: '💸 Paneer Tikka now ₹259', op: 'set', match: ['SKU', 'SR-001'], field: 'Price (INR)', value: '259' },
    { label: '➕ New dish: Rasmalai', op: 'add', row: { SKU: 'SR-030', 'Item Name': 'Rasmalai', Category: 'Desserts', 'Price (INR)': '139', 'In Stock': 'yes', 'Add-ons': '' } },
    { label: '🗑️ Stop selling Chicken Biryani', op: 'remove', match: ['Item Name', 'Chicken Biryani'] },
    { label: '💥 Typo: Masala Dosa "12O"', op: 'set', match: ['Item Name', 'Masala Dosa'], field: 'Price (INR)', value: '12O' },
  ],
  freshmart: [
    { label: '🍚 Basmati rice back in stock', op: 'set', match: ['productId', '50016'], field: 'stock_status', value: 'IN_STOCK' },
    { label: '🥚 Eggs: BACKORDER → LOW_STOCK', op: 'set', match: ['productId', '50022'], field: 'stock_status', value: 'LOW_STOCK' },
    { label: '🍅 Tomato now ₹55', op: 'set', match: ['productId', '50013'], field: 'price.amount_minor', value: '5500' },
    { label: '➕ New: Amul Paneer 200g', op: 'add', row: { productId: '50030', title: 'Amul Paneer 200g', 'price.amount_minor': '9000', 'price.currency': 'INR', 'dept.l1': 'Dairy', stock_status: 'IN_STOCK', options: '' } },
    { label: '🗑️ Stop selling Coca-Cola', op: 'remove', match: ['productId', '50023'] },
  ],
  wellcare: [
    { label: '🧃 ORS back in stock', op: 'set', match: ['@sku', 'WC-1007'], field: 'status', value: 'active' },
    { label: '🩹 Cough syrup off hold', op: 'set', match: ['@sku', 'WC-1012'], field: 'status', value: 'active' },
    { label: '💊 Paracetamol now ₹32', op: 'set', match: ['@sku', 'WC-1001'], field: 'mrp', value: '32.00' },
    { label: '➕ New: Vitamin D3', op: 'add', row: { '@sku': 'WC-1020', name: 'Vitamin D3 60K (Strip of 4)', mrp: '145', category: 'Vitamins', status: 'active' } },
    { label: '🗑️ Stop selling sunscreen', op: 'remove', match: ['@sku', 'WC-1014'] },
  ],
}
