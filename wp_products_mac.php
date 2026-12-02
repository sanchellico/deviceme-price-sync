<?php
/**
 * Mac catalog products + Magic Mouse from Accessories (channel stays in Mac post,
 * site card lives under Аксессуары).
 */
function dm_mac_product_row($id, $product) {
    return array(
        'id' => (int) $id,
        'name' => $product->get_name(),
        'price' => (int) $product->get_price(),
        'stock_status' => $product->get_stock_status(),
        'short_description' => $product->get_short_description(),
        'description' => $product->get_description(),
        'image_id' => (int) $product->get_image_id(),
        'gallery_image_ids' => array_map('intval', $product->get_gallery_image_ids()),
        'pa_model' => (string) (
            ($models = wp_get_post_terms($id, 'pa_model', array('fields' => 'names')))
            && !is_wp_error($models) && $models
            ? $models[0]
            : ''
        ),
    );
}

$ids = wc_get_products(array(
    'limit'  => -1,
    'status' => 'publish',
    'return' => 'ids',
    'category' => array('mac'),
));
$out = array();
$seen = array();
foreach ($ids as $id) {
    $product = wc_get_product($id);
    if (!$product) {
        continue;
    }
    $out[] = dm_mac_product_row($id, $product);
    $seen[(int) $id] = true;
}

$acc_ids = wc_get_products(array(
    'limit'  => -1,
    'status' => 'publish',
    'return' => 'ids',
    'category' => array('accessories'),
));
foreach ($acc_ids as $id) {
    $id = (int) $id;
    if (isset($seen[$id])) {
        continue;
    }
    $product = wc_get_product($id);
    if (!$product) {
        continue;
    }
    if (stripos($product->get_name(), 'Magic Mouse') === false) {
        continue;
    }
    $out[] = dm_mac_product_row($id, $product);
    $seen[$id] = true;
}

echo json_encode($out, JSON_UNESCAPED_UNICODE);
