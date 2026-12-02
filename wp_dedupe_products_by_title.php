<?php
/**
 * One winner per exact product title (post_title).
 * Priority: Моби-дисплей (ProService) > prosvc-display > ayda-* > dvme-* (Orizhka) > other.
 * Losers → trash. Env: DEDUPE_DRY_RUN=1, DEDUPE_TITLE_LIKE (optional SQL LIKE on title).
 */
$dry = getenv('DEDUPE_DRY_RUN') === '1';
$like = getenv('DEDUPE_TITLE_LIKE') ?: 'Дисплей для iPhone%';

global $wpdb;
$rows = $wpdb->get_results($wpdb->prepare(
    "SELECT p.ID, p.post_title, sk.meta_value AS sku
     FROM {$wpdb->posts} p
     INNER JOIN {$wpdb->postmeta} sk ON p.ID = sk.post_id AND sk.meta_key = '_sku'
     WHERE p.post_type = 'product'
       AND p.post_status IN ('publish','draft','private')
       AND p.post_title LIKE %s
       AND (
         sk.meta_value LIKE 'Моби-дисплей-%'
         OR sk.meta_value LIKE 'prosvc-display-%'
         OR sk.meta_value LIKE 'ayda-%'
         OR sk.meta_value LIKE 'dvme-%'
         OR sk.meta_value LIKE 'orzh-%'
       )
     ORDER BY p.post_title, p.ID",
    $like
));

function dm_title_priority($sku)
{
    $sku = (string) $sku;
    if (strpos($sku, 'Моби-дисплей-') === 0) {
        return 400;
    }
    if (strpos($sku, 'prosvc-display-') === 0) {
        return 300;
    }
    if (strpos($sku, 'ayda-display-') === 0 || strpos($sku, 'ayda-') === 0) {
        return 200;
    }
    if (strpos($sku, 'dvme-') === 0 || strpos($sku, 'orzh-') === 0) {
        return 100;
    }
  if (strpos($sku, 'avito-') === 0) {
        return 10;
    }
    return 50;
}

$groups = array();
foreach ($rows as $r) {
    $groups[$r->post_title][] = $r;
}

$kept = array();
$trashed = array();

foreach ($groups as $title => $items) {
    if (count($items) < 2) {
        continue;
    }
    usort($items, function ($a, $b) {
        $pa = dm_title_priority($a->sku);
        $pb = dm_title_priority($b->sku);
        if ($pa !== $pb) {
            return $pb - $pa;
        }
        return (int) $b->ID - (int) $a->ID;
    });
    $winner = $items[0];
    $kept[] = array('id' => (int) $winner->ID, 'title' => $title, 'sku' => $winner->sku);
    for ($i = 1; $i < count($items); $i++) {
        $pid = (int) $items[$i]->ID;
        if (!$dry) {
            wp_trash_post($pid);
        }
        $trashed[] = array(
            'id' => $pid,
            'title' => $title,
            'sku' => $items[$i]->sku,
            'kept_id' => (int) $winner->ID,
        );
    }
}

// Superseded ProService import batch (generic titles, wrong prices) — trash outright.
$legacy = $wpdb->get_col(
    "SELECT p.ID FROM {$wpdb->posts} p
     INNER JOIN {$wpdb->postmeta} sk ON p.ID = sk.post_id AND sk.meta_key = '_sku'
     WHERE p.post_type = 'product' AND p.post_status = 'publish'
       AND sk.meta_value REGEXP '^prosvc-display-'"
);
foreach ($legacy as $pid) {
    $pid = (int) $pid;
    if (!$dry) {
        wp_trash_post($pid);
    }
    $trashed[] = array('id' => $pid, 'title' => '(legacy prosvc)', 'sku' => 'prosvc-display', 'kept_id' => 0);
}

echo json_encode(
    array(
        'dry_run' => $dry,
        'groups' => count($kept),
        'kept' => $kept,
        'trashed' => $trashed,
        'trashed_count' => count($trashed),
    ),
    JSON_UNESCAPED_UNICODE
);