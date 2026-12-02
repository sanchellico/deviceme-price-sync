<?php
$q = new WP_Query(array(
    'post_type' => 'product',
    'post_status' => 'publish',
    'posts_per_page' => -1,
    'fields' => 'ids',
    'tax_query' => array(array(
        'taxonomy' => 'product_cat',
        'field' => 'slug',
        'terms' => array('airpods'),
        'include_children' => true,
    )),
));
$out = array();
foreach ($q->posts as $id) {
    $product = wc_get_product($id);
    if (!$product) {
        continue;
    }
    $out[] = array(
        'id' => (int) $id,
        'name' => $product->get_name(),
        'sku' => $product->get_sku(),
        'price' => (int) $product->get_price(),
        'stock_status' => $product->get_stock_status(),
        'stock_quantity' => $product->get_stock_quantity(),
    );
}
echo json_encode($out, JSON_UNESCAPED_UNICODE);
