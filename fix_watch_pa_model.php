<?php
/**
 * Normalize Apple Watch pa_model to line-level terms and assign product_cat children.
 */
if (!defined('ABSPATH')) {
    exit(1);
}

function dm_watch_line_model_key(string $name): string {
    $t = strtolower($name);

    if (preg_match('/ultra\s*(\d+)/', $t, $match)) {
        return 'apple watch ultra ' . $match[1];
    }

    if (preg_match('/\bse\b/', $t)) {
        if (preg_match('/\b2024\b/', $t) && !preg_match('/se\s*[23]\b/', $t)) {
            return 'apple watch se 2';
        }
        if (preg_match('/se\s*(\d+)/', $t, $match)) {
            if (in_array($match[1], array('40', '44'), true)) {
                return 'apple watch se 2';
            }
            return 'apple watch se ' . $match[1];
        }
        return 'apple watch se';
    }

    if (preg_match('/series\s*(\d+)/', $t, $match)) {
        return 'apple watch series ' . $match[1];
    }

    return trim($t);
}

function dm_watch_line_model_label(string $key): string {
    $parts = preg_split('/\s+/', trim($key)) ?: array();
    $out   = array();

    foreach ($parts as $part) {
        if ($part === 'se') {
            $out[] = 'SE';
        } elseif (ctype_digit($part)) {
            $out[] = $part;
        } else {
            $out[] = ucfirst($part);
        }
    }

    return implode(' ', $out);
}

function dm_watch_chip_slug_for_key(string $key): string {
    if (strpos($key, 'ultra') !== false) {
        return 'watch-ultra';
    }
    if (preg_match('/series\s*11/', $key)) {
        return 'watch-series-11';
    }
    if (preg_match('/series\s*10/', $key)) {
        return 'watch-series-10';
    }
    if (strpos($key, 'se') !== false) {
        return 'watch-se';
    }

    return '';
}

function dm_ensure_pa_model_term(string $label): int {
    $term = term_exists($label, 'pa_model');
    if (is_array($term)) {
        return (int) $term['term_id'];
    }

    $created = wp_insert_term($label, 'pa_model');
    if (is_wp_error($created)) {
        throw new RuntimeException($created->get_error_message());
    }

    return (int) $created['term_id'];
}

$aw = get_term_by('slug', 'aw', 'product_cat');
if (!$aw) {
    echo json_encode(array('error' => 'aw category missing'));
    return;
}

$chip_terms = array();
foreach (array('watch-series-11', 'watch-series-10', 'watch-ultra', 'watch-se') as $slug) {
    $term = get_term_by('slug', $slug, 'product_cat');
    if ($term && !is_wp_error($term)) {
        $chip_terms[$slug] = (int) $term->term_id;
    }
}

$product_ids = get_posts(
    array(
        'post_type'      => 'product',
        'post_status'    => 'publish',
        'posts_per_page' => -1,
        'fields'         => 'ids',
        'tax_query'      => array(
            array(
                'taxonomy'         => 'product_cat',
                'field'            => 'term_id',
                'terms'            => (int) $aw->term_id,
                'include_children' => true,
            ),
        ),
    )
);

$updated = 0;
$by_model = array();

foreach ($product_ids as $product_id) {
    $title = get_the_title($product_id);
    $key   = dm_watch_line_model_key($title);
    $label = dm_watch_line_model_label($key);
    $by_model[$label] = ($by_model[$label] ?? 0) + 1;

    $model_term_id = dm_ensure_pa_model_term($label);
    wp_set_object_terms($product_id, array($model_term_id), 'pa_model', false);

    $cats = array((int) $aw->term_id);
    $chip = dm_watch_chip_slug_for_key($key);
    if ($chip && isset($chip_terms[$chip])) {
        $cats[] = $chip_terms[$chip];
    }
    $cats = array_values(array_unique($cats));
    wp_set_object_terms($product_id, $cats, 'product_cat', false);

    $updated++;
}

wp_update_term_count_now(array_values($chip_terms), 'product_cat');

echo wp_json_encode(
    array(
        'updated'  => $updated,
        'by_model' => $by_model,
        'chips'    => array_map(
            static function ($term_id) {
                $term = get_term($term_id, 'product_cat');
                return $term && !is_wp_error($term)
                    ? array('slug' => $term->slug, 'count' => (int) $term->count)
                    : null;
            },
            $chip_terms
        ),
    ),
    JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT
);
