<?php
/**
 * Стекло камеры: из «Аксессуары» → «Камера» (parts-camera, 71).
 *
 * wp eval-file wp_recategorize_camera_glass.php --allow-root
 */

if (!defined('ABSPATH')) {
    fwrite(STDERR, "Run via wp eval-file --allow-root\n");
    exit(1);
}

$aks_id = 20;
$camera_id = 71;
$iphone_parts_parent = 16;
$zashchit_stekla_id = 32;

function dm_camera_glass_title($title) {
    $t = mb_strtolower((string) $title);
    return (bool) preg_match('/стекл.*камер|стекло\s+(основн|фронт|камер)/u', $t);
}

$dry = getenv('RECAT_DRY_RUN') === '1';

$q = new WP_Query([
    'post_type' => 'product',
    'post_status' => ['publish', 'draft', 'private'],
    'posts_per_page' => -1,
]);

$moved = 0;
$already = 0;

foreach ($q->posts as $post) {
    if (!dm_camera_glass_title($post->post_title)) {
        continue;
    }
    $terms = wp_get_post_terms($post->ID, 'product_cat', ['fields' => 'ids']);
    if (is_wp_error($terms)) {
        continue;
    }
    $terms = array_map('intval', $terms);
    $has_camera = in_array($camera_id, $terms, true);
    $has_aks = in_array($aks_id, $terms, true);
    if ($has_camera && !$has_aks) {
        $already++;
        continue;
    }
    $remove = array_values(array_filter([$aks_id, $zashchit_stekla_id]));
    $add = [$camera_id];
    $has_iphone_branch = false;
    foreach ($terms as $tid) {
        $term = get_term($tid, 'product_cat');
        if ($term && !is_wp_error($term)) {
            if ((int) $term->term_id === $iphone_parts_parent) {
                $has_iphone_branch = true;
                break;
            }
            $walk = $term;
            for ($i = 0; $i < 6 && $walk && !is_wp_error($walk); $i++) {
                if ((int) $walk->term_id === $iphone_parts_parent) {
                    $has_iphone_branch = true;
                    break 2;
                }
                if (!(int) $walk->parent) {
                    break;
                }
                $walk = get_term((int) $walk->parent, 'product_cat');
            }
        }
    }
    if (!$has_iphone_branch) {
        $add[] = $iphone_parts_parent;
    }
    $new = array_values(array_unique(array_merge(array_diff($terms, $remove), $add)));
    sort($new);
    $old_sorted = $terms;
    sort($old_sorted);
    if ($new === $old_sorted) {
        $already++;
        continue;
    }
    if (!$dry) {
        wp_set_post_terms($post->ID, $new, 'product_cat', false);
    }
    $moved++;
    echo ($dry ? 'DRY ' : '') . "OK #{$post->ID} {$post->post_title}\n";
}

echo "DONE moved=$moved already_ok=$already dry=" . ($dry ? '1' : '0') . "\n";