<?php
/**
 * One-off: assign all Series 12 / S12 watches to watch-series-12 + pa_model.
 * Run: wp eval-file fix_watch_s12_catalog.php --allow-root
 */

if (!function_exists('wc_get_product')) {
    fwrite(STDERR, "WooCommerce required\n");
    exit(1);
}

$cat_slug   = 'watch-series-12';
$model_name = 'Apple Watch Series 12';

$cat = get_term_by('slug', $cat_slug, 'product_cat');
if (!$cat || is_wp_error($cat)) {
    fwrite(STDERR, "Missing category {$cat_slug}\n");
    exit(1);
}

$model_term = get_term_by('name', $model_name, 'pa_model');
if (!$model_term || is_wp_error($model_term)) {
    fwrite(STDERR, "Missing pa_model {$model_name}\n");
    exit(1);
}

$parent_aw = get_term_by('slug', 'aw', 'product_cat');
$parent_id = $parent_aw && !is_wp_error($parent_aw) ? (int) $parent_aw->term_id : 0;

$q = new WP_Query(
    array(
        'post_type'      => 'product',
        'post_status'    => 'publish',
        'posts_per_page' => -1,
        'fields'         => 'ids',
    )
);

$fixed_model = 0;
$fixed_cat   = 0;
$fixed_order = 0;

foreach ($q->posts as $post_id) {
    $title = get_post_field('post_title', $post_id);
  if (!preg_match('/series\s*12|\bwatch\s+s12\b|\bs12\b/i', $title)) {
        continue;
    }

    $model_ids = wp_get_object_terms($post_id, 'pa_model', array('fields' => 'ids'));
    if (is_wp_error($model_ids)) {
        $model_ids = array();
    }
    if (!in_array((int) $model_term->term_id, array_map('intval', $model_ids), true)) {
        $model_ids[] = (int) $model_term->term_id;
        wp_set_object_terms($post_id, $model_ids, 'pa_model');
        $fixed_model++;
    }

    $cat_ids = wp_get_object_terms($post_id, 'product_cat', array('fields' => 'ids'));
    if (is_wp_error($cat_ids)) {
        $cat_ids = array();
    }
    $cat_ids = array_map('intval', $cat_ids);
    if ($parent_id && !in_array($parent_id, $cat_ids, true)) {
        $cat_ids[] = $parent_id;
    }
    if (!in_array((int) $cat->term_id, $cat_ids, true)) {
        $cat_ids[] = (int) $cat->term_id;
        wp_set_object_terms($post_id, $cat_ids, 'product_cat');
        $fixed_cat++;
    }

    $order = (int) get_post_field('menu_order', $post_id);
    if ($order < 1) {
        wp_update_post(array('ID' => $post_id, 'menu_order' => 20));
        $fixed_order++;
    }
}

wp_cache_flush();
if (function_exists('wc_delete_product_transients')) {
    wc_delete_product_transients();
}

echo "watch-s12-fix model={$fixed_model} cat={$fixed_cat} menu_order={$fixed_order}\n";