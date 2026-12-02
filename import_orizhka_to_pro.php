<?php
/**
 * Import Orizhka catalog into DeviceMe.pro WooCommerce.
 * Price +500 RUB, rewritten descriptions, no competitor images.
 * Idempotent via SKU dvme-{source_id}.
 *
 * Usage (inside container):
 *   wp eval-file /var/www/html-cli-scripts/import_orizhka_to_pro.php --allow-root
 * Or copy JSON to /tmp and run from host via docker exec.
 */

if (!defined('ABSPATH')) {
    fwrite(STDERR, "Run via: wp eval-file ... --allow-root\n");
    exit(1);
}

$json_path = getenv('ORIZHKA_JSON') ?: '/tmp/orizhka_catalog.json';
if (!is_readable($json_path)) {
    fwrite(STDERR, "Missing JSON: $json_path\n");
    exit(1);
}

$data = json_decode(file_get_contents($json_path), true);
if (!$data || empty($data['products'])) {
    fwrite(STDERR, "Bad JSON\n");
    exit(1);
}

$products = $data['products'];
$limit = getenv('IMPORT_LIMIT') !== false && getenv('IMPORT_LIMIT') !== ''
    ? (int) getenv('IMPORT_LIMIT')
    : 0;
$offset = (int) (getenv('IMPORT_OFFSET') ?: 0);
if ($limit > 0) {
    $products = array_slice($products, $offset, $limit);
} elseif ($offset > 0) {
    $products = array_slice($products, $offset);
}

echo "Importing " . count($products) . " products (offset=$offset)\n";

/** Parent category IDs already on DeviceMe.pro */
$parent_map = [
    'iphone' => 16, // Запчасти iPhone
    'ipad' => 17,
    'watch' => 19,
    'macbook' => 18,
    'aks' => 20, // Аксессуары
];

$term_cache = []; // slug => term_id

function pro_get_or_create_term($name, $slug, $parent_id, &$cache) {
    $key = $parent_id . ':' . $slug;
    if (isset($cache[$key])) {
        return $cache[$key];
    }
    $existing = get_term_by('slug', $slug, 'product_cat');
    if ($existing && !is_wp_error($existing)) {
        // If exists under wrong parent, still reuse
        $cache[$key] = (int) $existing->term_id;
        return $cache[$key];
    }
    $r = wp_insert_term($name, 'product_cat', [
        'slug' => $slug,
        'parent' => (int) $parent_id,
    ]);
    if (is_wp_error($r)) {
        // slug collision
        if ($r->get_error_code() === 'term_exists') {
            $tid = (int) $r->get_error_data();
            $cache[$key] = $tid;
            return $tid;
        }
        fwrite(STDERR, "term error $slug: " . $r->get_error_message() . "\n");
        return 0;
    }
    $cache[$key] = (int) $r['term_id'];
    return $cache[$key];
}

function pro_classify_source_cat($cat_name) {
    $n = mb_strtolower($cat_name);
    if (str_starts_with($n, 'iphone') || $n === 'jcid') {
        return 'iphone';
    }
    if (str_contains($n, 'ipad')) {
        return 'ipad';
    }
    if (str_contains($n, 'watch') || str_contains($n, 'apple watch')) {
        return 'watch';
    }
    if (str_contains($n, 'macbook') || str_contains($n, 'mac')) {
        return 'macbook';
    }
    // accessories buckets
    if (preg_match('/чехл|стекл|пленк|провод|адаптер|аксессуар|прочее/u', $n)) {
        return 'aks';
    }
    if (str_contains($n, 'запчасти для ipad')) {
        return 'ipad';
    }
    if (str_contains($n, 'запчасти для')) {
        if (str_contains($n, 'watch')) return 'watch';
        if (str_contains($n, 'mac')) return 'macbook';
        if (str_contains($n, 'ipad')) return 'ipad';
    }
    return 'iphone';
}

function pro_is_rear_glass_part($name) {
    $n = mb_strtolower((string) $name);
    if (preg_match('/стекл.*камер|стекло\s+(основн|фронт|камер)/u', $n)) {
        return false;
    }
    if (preg_match('/проклейк|скотч/u', $n)) {
        return false;
    }
    return (bool) preg_match(
        '/задн\w*\s+стекл|задн\w*\s+крышк|крышк\w*\/\s*стекл|заднее\s+стекло|^задняя\s+крышка/u',
        $n
    );
}

function pro_fix_rear_glass_cats(array &$cat_ids, $name) {
    if (!pro_is_rear_glass_part($name)) {
        return;
    }
    $cat_ids[] = 70;
    $cat_ids = array_values(array_unique(array_filter(array_diff($cat_ids, [20]))));
}

function pro_is_camera_glass_part($name) {
    $n = mb_strtolower((string) $name);
    return (bool) preg_match('/стекл.*камер|стекло\s+(основн|фронт|камер)/u', $n);
}

function pro_fix_camera_glass_cats(array &$cat_ids, $name) {
    if (!pro_is_camera_glass_part($name)) {
        return;
    }
    $cat_ids[] = 71;
    $cat_ids = array_values(array_unique(array_filter(array_diff($cat_ids, [20]))));
}

/** Корпус / крышка / рама — без дисплеев и экранов. */
function pro_is_housing_product_name($name) {
    $n = mb_strtolower((string) $name);
    if (preg_match('/диспле|экран|lcd|oled|модул|incell|fog\s*premium/ui', $n)) {
        return false;
    }
    return (bool) preg_match(
        '/корпус|крышк|рам[аые]|middle\s*frame|средн\w*\s+част|housing|chassis|задн\w*\s+стекл/ui',
        $n
    );
}

/** Не импортируем аналоговые корпуса с Orizhka. */
function pro_skip_orizhka_housing_analog($name) {
    if (!preg_match('/аналог|analog|premium\)/ui', (string) $name)) {
        return false;
    }
    return pro_is_housing_product_name($name);
}

function pro_rewrite_description($name, $price) {
    $n = mb_strtolower($name);
    $kind = 'запчасть';
    if (preg_match('/диспле|экран|oled|lcd|модул/u', $n)) $kind = 'дисплейный модуль';
    elseif (preg_match('/аккумулятор|акб|батар/u', $n)) $kind = 'аккумулятор';
    elseif (preg_match('/камер/u', $n)) $kind = 'модуль камеры';
    elseif (preg_match('/корпус/u', $n)) $kind = 'корпус';
    elseif (preg_match('/задн|крышк|стекл/u', $n)) $kind = 'элемент корпуса / стекло';
    elseif (preg_match('/шлейф|разъ[её]м|зарядк|коннектор/u', $n)) $kind = 'шлейф / разъём';
    elseif (preg_match('/плат|контроллер|jcid|face.?id/u', $n)) $kind = 'плата / контроллер';
    elseif (preg_match('/динамик|микрофон|вибро|кнопк/u', $n)) $kind = 'акустика / механика';
    elseif (preg_match('/чехол/u', $n)) $kind = 'чехол';
    elseif (preg_match('/стекл|пленк/u', $n)) $kind = 'защита экрана';

    $cond = '';
    if (preg_match('/снят|б\/у|б\.у|оригинал/ui', $name)) {
        $cond = ' Состояние и комплектность указаны в названии — перед установкой сверяем совместимость с вашей моделью.';
    } elseif (preg_match('/аналог|копия|refurb/ui', $name)) {
        $cond = ' Аналог / совместимая деталь — уточняйте качество и гарантийные условия при заказе.';
    } else {
        $cond = ' Перед установкой проверяем совместимость с конкретной ревизией устройства.';
    }

    $title = esc_html($name);
    $price_fmt = number_format((int) $price, 0, '', ' ');
    return "<p><strong>{$title}</strong> — {$kind} для сервиса DeviceMe.pro.</p>"
        . "<p>Цена: {$price_fmt} ₽.{$cond}</p>"
        . "<p>Доставка ТК по РФ, самовывоз и установка в сервисе — напишите менеджеру. Гарантия на деталь обсуждается при заказе (обычно до 14 дней при корректной установке).</p>"
        . "<p>Заказ: Telegram <a href=\"https://t.me/deviceme_ru\">@deviceme_ru</a> · сайт <a href=\"https://deviceme.pro\">deviceme.pro</a></p>";
}

function pro_short_description($name) {
    return 'В наличии на DeviceMe.pro. Уточняйте наличие и совместимость у менеджера — @deviceme_ru';
}

function pro_slugify($text) {
    $text = remove_accents($text);
    $text = strtolower($text);
    $text = preg_replace('/[^a-z0-9а-яё]+/u', '-', $text);
    $text = trim($text, '-');
    if ($text === '') {
        $text = 'part';
    }
    return substr($text, 0, 180);
}

$created = 0;
$updated = 0;
$skipped = 0;
$errors = 0;
$trashed = 0;

foreach ($products as $i => $src) {
    $src_id = (int) ($src['id'] ?? 0);
    $name = trim((string) ($src['name'] ?? ''));
    if ($name === '' || !$src_id) {
        $skipped++;
        continue;
    }

    $sku = 'dvme-' . $src_id;
    if (pro_skip_orizhka_housing_analog($name)) {
        $existing_id = wc_get_product_id_by_sku($sku);
        if ($existing_id) {
            wp_trash_post((int) $existing_id);
            $trashed++;
        }
        $skipped++;
        continue;
    }

    $base_price = (int) round((float) ($src['price'] ?? 0));
    if ($base_price <= 0) {
        $skipped++;
        continue;
    }
    $price = $base_price + 500;

    $cat_ids = [];
    foreach ($src['categories'] ?? [] as $c) {
        $cname = trim((string) ($c['name'] ?? ''));
        $cslug = trim((string) ($c['slug'] ?? ''));
        if ($cname === '') continue;
        if ($cslug === '') {
            $cslug = sanitize_title($cname);
        }
        $bucket = pro_classify_source_cat($cname);
        $parent_id = $parent_map[$bucket] ?? 16;

        // Top-level accessory-like cats map directly under Аксессуары without nesting duplicate
        $top_names = [
            'чехлы для iphone', 'защитные стекла', 'пленки', 'провода',
            'сетевой адаптер', 'аксессуары', 'прочее', 'jcid',
            'запчасти для ipad', 'запчасти для macbook', 'запчасти для apple watch',
        ];
        $is_top = in_array(mb_strtolower($cname), $top_names, true);

        if ($is_top && in_array($bucket, ['ipad', 'watch', 'macbook'], true)
            && preg_match('/запчасти для/u', mb_strtolower($cname))) {
            // products with only "Запчасти для iPad" stay in parent
            $cat_ids[] = $parent_id;
            continue;
        }

        if ($is_top && $bucket === 'aks') {
            $tid = pro_get_or_create_term($cname, $cslug, $parent_id, $term_cache);
            if ($tid) $cat_ids[] = $tid;
            continue;
        }

        if ($is_top && mb_strtolower($cname) === 'jcid') {
            $tid = pro_get_or_create_term('JC ID', 'jcid', $parent_map['iphone'], $term_cache);
            if ($tid) $cat_ids[] = $tid;
            continue;
        }

        // model / named category under parent
        $tid = pro_get_or_create_term($cname, $cslug, $parent_id, $term_cache);
        if ($tid) $cat_ids[] = $tid;
    }
    $cat_ids = array_values(array_unique(array_filter($cat_ids)));
    pro_fix_rear_glass_cats($cat_ids, $name);
    pro_fix_camera_glass_cats($cat_ids, $name);
    if (!$cat_ids) {
        $cat_ids = [$parent_map['iphone']];
    }

    $existing_id = wc_get_product_id_by_sku($sku);
    if ($existing_id) {
        $product = wc_get_product($existing_id);
        if (!$product) {
            $errors++;
            continue;
        }
        $is_new = false;
    } else {
        $product = new WC_Product_Simple();
        $product->set_sku($sku);
        $is_new = true;
    }

    $product->set_name($name);
    $product->set_slug(pro_slugify($name) . '-' . $src_id);
    $product->set_status('publish');
    $product->set_catalog_visibility('visible');
    $product->set_regular_price((string) $price);
    $product->set_price((string) $price);
    $product->set_description(pro_rewrite_description($name, $price));
    $product->set_short_description(pro_short_description($name));
    $product->set_manage_stock(false);
    $product->set_stock_status(!empty($src['is_in_stock']) ? 'instock' : 'outofstock');
    $product->set_category_ids($cat_ids);
    $product->update_meta_data('_orizhka_source_id', $src_id);
    $product->update_meta_data('_orizhka_base_price', $base_price);

    try {
        $id = $product->save();
        if ($is_new) {
            $created++;
        } else {
            $updated++;
        }
    } catch (Throwable $e) {
        $errors++;
        fwrite(STDERR, "save fail sku=$sku: " . $e->getMessage() . "\n");
    }

    if (($i + 1) % 50 === 0) {
        echo "progress " . ($i + 1) . "/". count($products) . " created=$created updated=$updated errors=$errors\n";
        if (function_exists('wp_cache_flush')) {
            wp_cache_flush();
        }
    }
}

echo "DONE created=$created updated=$updated skipped=$skipped trashed=$trashed errors=$errors\n";
