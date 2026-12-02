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
    $models = wp_get_post_terms($id, 'pa_model', array('fields' => 'names'));
    $pa_model = '';
    if ($models && !is_wp_error($models)) {
        $pa_model = (string) $models[0];
    }
    $out[] = array(
        'id' => (int) $id,
        'name' => $product->get_name(),
        'sku' => $product->get_sku(),
        'price' => (int) $product->get_price(),
        'short_description' => $product->get_short_description(),
        'description' => $product->get_description(),
        'stock_status' => $product->get_stock_status(),
        'image_id' => (int) $product->get_image_id(),
        'gallery_image_ids' => array_map('intval', $product->get_gallery_image_ids()),
        'pa_model' => $pa_model,
    );
}

echo json_encode($out, JSON_UNESCAPED_UNICODE);
