<?php
/**
 * Перенос заднего стекла / задней крышки из «Аксессуары» в «Корпус» (parts-body).
 * Для всех опубликованных товаров по заголовку, не только уже в кат. 20.
 *
 * wp eval-file wp_recategorize_back_glass.php --allow-root
 */

if (!defined('ABSPATH')) {
    fwrite(STDERR, "Run via wp eval-file --allow-root\n");
    exit(1);
}

$aks_id = 20;
$korpus_id = 70;
$kamera_id = 71;
$iphone_parts_parent = 16;
$zashchit_stekla_id = 32; // розничные защитные стёкла — не трогаем, если нет «задн» в названии

function dm_back_glass_title($title) {
    $t = mb_strtolower((string) $title);
  if (preg_match('/стекл.*камер|стекло\s+(основн|фронт|камер)/u', $t)) {
        return false;
    }
    if (preg_match('/проклейк|скотч/u', $t)) {
        return false;
    }
    if (preg_match('/задн\w*\s+стекл|задн\w*\s+крышк|крышк\w*\/\s*стекл|заднее\s+стекло/u', $t)) {
        return true;
    }
    if (preg_match('/^задняя\s+крышка/u', $t)) {
        return true;
    }
    return false;
}

$dry = getenv('RECAT_DRY_RUN') === '1';

$q = new WP_Query([
    'post_type' => 'product',
    'post_status' => ['publish', 'draft', 'private'],
    'posts_per_page' => -1,
]);

$moved = 0;
$already = 0;
$skipped = 0;

foreach ($q->posts as $post) {
    if (!dm_back_glass_title($post->post_title)) {
        continue;
    }
    $terms = wp_get_post_terms($post->ID, 'product_cat', ['fields' => 'ids']);
    if (is_wp_error($terms)) {
        $skipped++;
        continue;
    }
    $terms = array_map('intval', $terms);
    $has_body = in_array($korpus_id, $terms, true);
    $has_aks = in_array($aks_id, $terms, true);
    if ($has_body && !$has_aks) {
        $already++;
        continue;
    }
    $remove = array_values(array_filter([$aks_id, $zashchit_stekla_id]));
    $add = [$korpus_id];
    // если нет ни одной модели iPhone под запчастями — оставим родителя 16
    $has_iphone_branch = false;
    foreach ($terms as $tid) {
        $term = get_term($tid, 'product_cat');
        if ($term && !is_wp_error($term)) {
            if ((int) $term->parent === $iphone_parts_parent || (int) $term->term_id === $iphone_parts_parent) {
                $has_iphone_branch = true;
                break;
            }
            // walk up
            $walk = $term;
            for ($i = 0; $i < 5 && $walk && !is_wp_error($walk); $i++) {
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
    $new = array_values(array_unique(array_merge(
        array_diff($terms, $remove),
        $add
    )));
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

echo "DONE moved=$moved already_ok=$already skipped=$skipped dry=" . ($dry ? '1' : '0') . "\n";