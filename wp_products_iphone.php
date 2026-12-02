<?php
/**
 * Export iPhone category products for enrichment scripts.
 */
$ids = wc_get_products(array(
    'limit'  => -1,
    'status' => 'publish',
    'return' => 'ids',
    'category' => array('iphone'),
));

$out = array();
foreach ($ids as $id) {
    $product = wc_get_product($id);
    if (!$product) {
        continue;
    }
    $out[] = array(
        'id' => (int) $id,
        'name' => $product->get_name(),
        'sku' => $product->get_sku(),
        'price' => (int) $product->get_price(),
        'short_description' => $product->get_short_description(),
        'description' => $product->get_description(),
        'stock_status' => $product->get_stock_status(),
    );
}

echo json_encode($out, JSON_UNESCAPED_UNICODE);
