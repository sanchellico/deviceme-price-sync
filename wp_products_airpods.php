<?php
$ids = wc_get_products(array(
    'limit'  => -1,
    'status' => 'publish',
    'return' => 'ids',
    'category' => array('airpods'),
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
        'price' => (int) $product->get_price(),
        'stock_status' => $product->get_stock_status(),
        'short_description' => $product->get_short_description(),
        'description' => $product->get_description(),
    );
}
echo json_encode($out, JSON_UNESCAPED_UNICODE);
