<?php
/**
 * Fix products stuck on parent «Запчасти iPhone» (16) without model child:
 * re-home accessories / Watch / iPad, assign iPhone model + type where possible.
 *
 * wp eval-file wp_fix_iphone_orphan_cats.php --allow-root
 * RECAT_DRY_RUN=1 wp eval-file ...  — preview only
 */

if (!defined('ABSPATH')) {
    fwrite(STDERR, "Run via wp eval-file --allow-root\n");
    exit(1);
}

$iphone_parent = 16;
$ipad_parent   = 17;
$watch_parent  = 19;
$aks_parent    = 20;
$jcid_cat      = 56;
$parts_battery = 73;
$parts_body    = 70;
$parts_camera  = 71;
$parts_flex    = 72;
$parts_board   = 74;
$parts_display = 69;

$dry = getenv('RECAT_DRY_RUN') === '1';

/**
 * @return array{0: string, 1: string} bucket, slug
 */
function dm_orphan_bucket(string $title): array
{
    $t = mb_strtolower($title);

    if (preg_match('/роутер|4g\s*lte|маршрутизатор/u', $t)) {
        return ['accessory', 'aksessuary'];
    }
    if (preg_match('/air\s*pods|airpods|кейс\s+для/u', $t)) {
        return ['accessory', 'aksessuary'];
    }
    if (preg_match('/usb\s*c|usb-c|провод|кабель|адаптер|charger|зарядн\w*\s+блок/u', $t)
        && !preg_match('/шлейф|разъ[её]м|коннектор|нижн\w*\s+шлейф/u', $t)) {
        return ['accessory', 'aksessuary'];
    }
    if (preg_match('/плоттер|для\s+плотт|гибридн\w*\s+стекл.*7|антибактер/u', $t)) {
        return ['accessory', 'aksessuary'];
    }
    if (preg_match('/чехол|аксессуар/u', $t)) {
        return ['accessory', 'aksessuary'];
    }

    if (preg_match('/apple\s*watch|\baw\s*[0-9]|\baw\s*[0-9]{2}mm/u', $t)) {
        return ['watch', 'zapchasti-watch'];
    }

    if (preg_match('/\bipad\b/u', $t)) {
        return ['ipad', 'zapchasti-ipad'];
    }

    return ['iphone', 'zapchasti-iphone'];
}

/**
 * @return string slug or ''
 */
function dm_orphan_iphone_model_slug(string $title): string
{
    $t = mb_strtolower($title);
    $t = preg_replace('/iphone\s*/u', ' ', $t);
    $t = preg_replace('/\s+/u', ' ', trim($t));

    $models = [
        ['/(?:^|\s)17\s*pro\s*max|(?:^|\s)17\s*pm\b/u', 'iphone-17-pro-max'],
        ['/(?:^|\s)17\s*pro\b/u', 'iphone-17-pro'],
        ['/(?:^|\s)17\s*air\b/u', 'iphone-17-air'],
        ['/(?:^|\s)17e\b/u', 'iphone-17e'],
        ['/(?:^|\s)17\b/u', 'iphone-17'],
        ['/(?:^|\s)16\s*pro\s*max|(?:^|\s)16\s*pm\b/u', 'iphone-16-pro-max'],
        ['/(?:^|\s)16\s*pro\b/u', 'iphone-16-pro'],
        ['/(?:^|\s)16e\b/u', 'iphone-16e'],
        ['/(?:^|\s)16\s*plus\b/u', 'iphone-16-plus'],
        ['/(?:^|\s)16\b/u', 'iphone-16'],
        ['/(?:^|\s)15\s*pro\s*max|(?:^|\s)15\s*pm\b/u', 'iphone-15-pro-max'],
        ['/(?:^|\s)15\s*pro\b/u', 'iphone-15-pro'],
        ['/(?:^|\s)15\s*plus\b/u', 'iphone-15-plus'],
        ['/(?:^|\s)15\b/u', 'iphone-15'],
        ['/(?:^|\s)14\s*pro\s*max|(?:^|\s)14\s*pm\b/u', 'iphone-14-pro-max'],
        ['/(?:^|\s)14\s*pro\b/u', 'iphone-14-pro'],
        ['/(?:^|\s)14\s*plus\b/u', 'iphone-14-plus'],
        ['/(?:^|\s)14\b/u', 'iphone-14'],
        ['/(?:^|\s)13\s*pro\s*max|(?:^|\s)13\s*pm\b/u', 'iphone-13-pro-max'],
        ['/(?:^|\s)13\s*pro\b/u', 'iphone-13-pro'],
        ['/(?:^|\s)13\s*mini\b/u', 'iphone-13-mini'],
        ['/(?:^|\s)13\b/u', 'iphone-13'],
        ['/(?:^|\s)12\s*pro\s*max|(?:^|\s)12\s*pm\b/u', 'iphone-12-pro-max'],
        ['/(?:^|\s)12\s*pro\b/u', 'iphone-12-pro'],
        ['/(?:^|\s)12\s*mini\b/u', 'iphone-12-mini'],
        ['/(?:^|\s)12\s*линейк/u', 'iphone-12'],
        ['/(?:^|\s)12\b/u', 'iphone-12'],
        ['/(?:^|\s)11\s*pro\s*max|(?:^|\s)11\s*pm\b/u', 'iphone-11-pro-max'],
        ['/(?:^|\s)11\s*pro\b/u', 'iphone-11-pro'],
        ['/(?:^|\s)11\b/u', 'iphone-11'],
        ['/(?:^|\s)xs\s*max|xsmax\b/u', 'iphone-xs-max'],
        ['/(?:^|\s)xs\b/u', 'iphone-xs'],
        ['/(?:^|\s)xr\b/u', 'iphone-xr'],
        ['/(?:^|\s)x\b|\bх\b/u', 'iphone-x'],
        ['/(?:^|\s)se\s*3|se3\b/u', 'iphone-se-2020-2022'],
        ['/(?:^|\s)se\b/u', 'iphone-se-2020-2022'],
        ['/(?:^|\s)8\s*plus\b/u', 'iphone-8-plus'],
        ['/(?:^|\s)8\b/u', 'iphone-8'],
        ['/(?:^|\s)7\s*plus\b/u', 'iphone-7-plus'],
        ['/(?:^|\s)7\b/u', 'iphone-7'],
        ['/(?:^|\s)6s\b/u', 'iphone-6s'],
        ['/(?:^|\s)6\s*plus\b/u', 'iphone-6-plus'],
        ['/(?:^|\s)6\b/u', 'iphone-6'],
    ];

    $hay = ' ' . $t . ' ';
  if (preg_match('/\biphone\s+(\d)/iu', $title)) {
        $hay = ' ' . mb_strtolower($title) . ' ';
    }

    foreach ($models as [$re, $slug]) {
        if (preg_match($re, $hay)) {
            return $slug;
        }
    }

    if (preg_match('/\b(?:iphone\s+)?(\d{1,2})\s*pro\s*max\b/iu', $title, $m)) {
        return 'iphone-' . $m[1] . '-pro-max';
    }
    if (preg_match('/\b(?:iphone\s+)?(\d{1,2})\s*pro\b/iu', $title, $m)) {
        return 'iphone-' . $m[1] . '-pro';
    }

    return '';
}

/**
 * @return int[] extra type category ids
 */
function dm_orphan_part_types(string $title): array
{
    $t = mb_strtolower($title);
    $out = [];

    if (preg_match('/jcid|программатор|face\s*id|плашк/u', $t)) {
        $out[] = 56;
        return $out;
    }

    if (preg_match('/стекл.*камер|стекло\s+(основн|фронт|камер)/u', $t)) {
        $out[] = 71;
        return $out;
    }

    if (preg_match('/задн\w*\s+стекл|задн\w*\s+крышк|крышк\w*\/\s*стекл|заднее\s+стекло|^задняя\s+крышка|корпус/u', $t)) {
        $out[] = 70;
    } elseif (preg_match('/аккумулятор|акб|батар/u', $t)) {
        $out[] = 73;
    } elseif (preg_match('/шлейф|разъ[её]м|коннектор/u', $t)) {
        $out[] = 72;
    } elseif (preg_match('/плат/u', $t)) {
        $out[] = 74;
    } elseif (preg_match('/камер/u', $t)) {
        $out[] = 71;
    } elseif (preg_match('/диспле|экран/u', $t)) {
        $out[] = 69;
    }

    return $out;
}

function dm_has_iphone_model_child(array $term_ids, int $iphone_parent): bool
{
    foreach ($term_ids as $tid) {
        $term = get_term((int) $tid, 'product_cat');
        if (!$term || is_wp_error($term)) {
            continue;
        }
        if ((int) $term->parent === $iphone_parent) {
            return true;
        }
    }
    return false;
}

$orphan_ids = get_posts([
    'post_type'      => 'product',
    'post_status'    => 'publish',
    'posts_per_page' => -1,
    'fields'         => 'ids',
    'tax_query'      => [
        [
            'taxonomy'         => 'product_cat',
            'field'            => 'term_id',
            'terms'            => [$iphone_parent],
            'include_children' => false,
        ],
    ],
]);

$moved = 0;
$unchanged = 0;

foreach ($orphan_ids as $pid) {
    $title = get_the_title($pid);
    $terms = wp_get_post_terms($pid, 'product_cat', ['fields' => 'ids']);
    if (is_wp_error($terms)) {
        continue;
    }
    $terms = array_map('intval', $terms);

    [$bucket] = dm_orphan_bucket($title);
    $new = array_diff($terms, [$iphone_parent]);

    if ($bucket === 'accessory') {
        $new[] = $aks_parent;
        $new = array_values(array_unique($new));
        sort($new);
        sort($terms);
        if ($new === $terms) {
            $unchanged++;
            continue;
        }
        if (!$dry) {
            wp_set_post_terms($pid, $new, 'product_cat', false);
        }
        echo ($dry ? 'DRY ' : '') . "AKS #$pid $title\n";
        $moved++;
        continue;
    }

    if ($bucket === 'watch') {
        $new[] = $watch_parent;
        $new = array_values(array_unique($new));
        sort($new);
        sort($terms);
        if ($new === $terms) {
            $unchanged++;
            continue;
        }
        if (!$dry) {
            wp_set_post_terms($pid, $new, 'product_cat', false);
        }
        echo ($dry ? 'DRY ' : '') . "WATCH #$pid $title\n";
        $moved++;
        continue;
    }

    if ($bucket === 'ipad') {
        $new = array_diff($new, [$watch_parent]);
        $new[] = $ipad_parent;
        $new = array_values(array_unique($new));
        sort($new);
        sort($terms);
        if ($new === $terms) {
            $unchanged++;
            continue;
        }
        if (!$dry) {
            wp_set_post_terms($pid, $new, 'product_cat', false);
        }
        echo ($dry ? 'DRY ' : '') . "IPAD #$pid $title\n";
        $moved++;
        continue;
    }

    // iPhone part: model child + types, drop bare parent 16
    $slug = dm_orphan_iphone_model_slug($title);
    $add = dm_orphan_part_types($title);

    if ($slug !== '') {
        $model = get_term_by('slug', $slug, 'product_cat');
        if ($model && !is_wp_error($model)) {
            $add[] = (int) $model->term_id;
        }
    } else {
        // generic iPhone part without model — keep parent 16
        $add[] = $iphone_parent;
    }

    $new = array_values(array_unique(array_merge($new, $add)));
    sort($new);
    sort($terms);
    if ($new === $terms) {
        $unchanged++;
        continue;
    }
    if (!$dry) {
        wp_set_post_terms($pid, $new, 'product_cat', false);
    }
    $label = $slug !== '' ? $slug : 'iphone-parent-kept';
    echo ($dry ? 'DRY ' : '') . "IPHONE $label #$pid $title\n";
    $moved++;
}

if (!$dry && function_exists('wc_recount_all_terms')) {
    wc_recount_all_terms();
} elseif (!$dry) {
    wp_defer_term_counting(false);
    wp_update_term_count_now(array_merge([$iphone_parent, $aks_parent, $watch_parent, $ipad_parent]), 'product_cat');
}

echo "DONE moved=$moved unchanged=$unchanged orphans=" . count($orphan_ids) . ' dry=' . ($dry ? '1' : '0') . "\n";