<?php
/**
 * Unified WooCommerce product sync: categories, attributes, menu_order.
 * Env: SYNC_PAYLOAD_FILE, SYNC_DRY_RUN=1
 */
$path = getenv('SYNC_PAYLOAD_FILE') ?: '/tmp/sync_payload.json';
$dry_run = getenv('SYNC_DRY_RUN') === '1';

if (!file_exists($path)) {
    echo json_encode(array('error' => 'payload not found'));
    return;
}

$payload = json_decode(file_get_contents($path), true);
if (!$payload) {
    echo json_encode(array('error' => 'invalid json'));
    return;
}

$default_cat = isset($payload['category_id']) ? (int) $payload['category_id'] : 0;
$result = array(
    'dry_run' => $dry_run,
    'created' => 0,
    'updated' => 0,
    'outofstock' => 0,
    'created_ids' => array(),
    'errors' => array(),
);

function dm_apply_categories($product, $item, $default_cat) {
    if (!empty($item['category_ids']) && is_array($item['category_ids'])) {
        $product->set_category_ids(array_map('intval', $item['category_ids']));
        return;
    }
    if ($default_cat) {
        $product->set_category_ids(array($default_cat));
    }
}

function dm_apply_attributes($product, $item) {
    if (empty($item['attributes']) || !is_array($item['attributes'])) {
        return;
    }
    $pid = $product->get_id();
    $wc_attrs = $product->get_attributes();
    if (!is_array($wc_attrs)) {
        $wc_attrs = array();
    }
    foreach ($item['attributes'] as $slug => $value) {
        if ($value === '' || $value === null) {
            continue;
        }
        $taxonomy = strpos($slug, 'pa_') === 0 ? $slug : 'pa_' . $slug;
        if (!taxonomy_exists($taxonomy)) {
            continue;
        }
        $term = term_exists($value, $taxonomy);
        if (!$term) {
            $term = wp_insert_term($value, $taxonomy);
        }
        if (is_wp_error($term)) {
            continue;
        }
        $term_id = is_array($term) ? (int) $term['term_id'] : (int) $term;
        wp_set_object_terms($pid, array($term_id), $taxonomy, false);
        $wc_attrs[$taxonomy] = array(
            'name' => $taxonomy,
            'value' => '',
            'position' => 0,
            'is_visible' => 1,
            'is_variation' => 0,
            'is_taxonomy' => 1,
        );
    }
    $product->set_attributes($wc_attrs);
}

function dm_apply_images($product, $item) {
    if (!empty($item['image_id'])) {
        $product->set_image_id((int) $item['image_id']);
    }
    if (isset($item['gallery_image_ids']) && is_array($item['gallery_image_ids'])) {
        $product->set_gallery_image_ids(array_map('intval', $item['gallery_image_ids']));
    }
}

function dm_apply_common_fields($product, $item) {
    if (!empty($item['sku'])) {
        $product->set_sku($item['sku']);
    }
    if (!empty($item['price'])) {
        $product->set_regular_price((string) $item['price']);
        $product->set_price((string) $item['price']);
    }
    if (!empty($item['short_description'])) {
        $product->set_short_description($item['short_description']);
    }
    if (!empty($item['description'])) {
        $product->set_description($item['description']);
    }
    if (isset($item['menu_order'])) {
        $product->set_menu_order((int) $item['menu_order']);
    }
    // Only touch stock when commerce fields / explicit stock_status present
    // (image-only updates must not restock OOS products).
    $touch_stock = !empty($item['price']) || isset($item['stock_status']) || !empty($item['restock']) || isset($item['stock_quantity']);
    if ($touch_stock) {
        $status = isset($item['stock_status']) ? $item['stock_status'] : 'instock';
        if (isset($item['stock_quantity']) || !empty($item['manage_stock'])) {
            $product->set_manage_stock(true);
            if (isset($item['stock_quantity'])) {
                $product->set_stock_quantity((int) $item['stock_quantity']);
            }
        } elseif ($status === 'instock') {
            $product->set_manage_stock(false);
            $product->set_stock_quantity('');
        }
        $product->set_stock_status($status);
    }
}

$create = isset($payload['create']) ? $payload['create'] : array();
$update = isset($payload['update']) ? $payload['update'] : array();
$outofstock = isset($payload['outofstock']) ? $payload['outofstock'] : array();

if ($dry_run) {
    $result['created'] = count($create);
    $result['updated'] = count($update);
    $result['outofstock'] = count($outofstock);
    echo json_encode($result);
    return;
}

foreach ($create as $item) {
    try {
        $product = new WC_Product_Simple();
        $product->set_name($item['name']);
        dm_apply_common_fields($product, $item);
        dm_apply_images($product, $item);
        $product->set_status('publish');
        $product->set_catalog_visibility('visible');
        if (!isset($item['stock_quantity']) && empty($item['manage_stock'])) {
            $product->set_manage_stock(false);
        }
        dm_apply_categories($product, $item, $default_cat);
        $pid = $product->save();
        dm_apply_attributes($product, $item);
        $product->save();
        $result['created']++;
        $result['created_ids'][] = $pid;
    } catch (Exception $e) {
        $result['errors'][] = 'create ' . ($item['sku'] ?? '') . ': ' . $e->getMessage();
    }
}

foreach ($update as $item) {
    try {
        $product = wc_get_product((int) $item['id']);
        if (!$product) {
            $result['errors'][] = 'missing product ' . $item['id'];
            continue;
        }
        if (!empty($item['name'])) {
            $product->set_name($item['name']);
        }
        dm_apply_common_fields($product, $item);
        dm_apply_images($product, $item);
        dm_apply_categories($product, $item, $default_cat);
        dm_apply_attributes($product, $item);
        $product->save();
        $result['updated']++;
    } catch (Exception $e) {
        $result['errors'][] = 'update ' . $item['id'] . ': ' . $e->getMessage();
    }
}

foreach ($outofstock as $pid) {
    try {
        $product = wc_get_product((int) $pid);
        if (!$product) {
            continue;
        }
        // Qty 0 + outofstock = «временно нет в наличии» on site.
        $product->set_manage_stock(true);
        $product->set_stock_quantity(0);
        $product->set_stock_status('outofstock');
        $product->save();
        $result['outofstock']++;
    } catch (Exception $e) {
        $result['errors'][] = 'outofstock ' . $pid . ': ' . $e->getMessage();
    }
}

echo json_encode($result);
