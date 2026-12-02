<?php
declare(strict_types=1);

require_once get_stylesheet_directory() . "/inc/dark-mode.php";
require_once get_stylesheet_directory() . "/inc/parts-stock.php";
require_once get_stylesheet_directory() . "/inc/repair-price-tables.php";

add_action('template_redirect', static function (): void {
    if (is_page('tseny')) {
        wp_safe_redirect(home_url('/remont/#price-tables'), 301);
        exit;
    }
});

add_action('wp_enqueue_scripts', function (): void {
    wp_enqueue_style(
        'blocksy-parent',
        get_template_directory_uri() . '/style.css',
        [],
        wp_get_theme('blocksy')->get('Version')
    );
    wp_enqueue_style(
        'deviceme-pro-fonts',
        'https://fonts.googleapis.com/css2?family=Onest:wght@500;600;700&family=Manrope:wght@400;500;600;700&family=Syne:wght@600;700;800&display=swap',
        [],
        null
    );
    wp_enqueue_style(
        'deviceme-pro',
        get_stylesheet_directory_uri() . '/assets/css/pro.css',
        ['blocksy-parent', 'deviceme-pro-fonts'],
        '1.4.5'
    );

    if (is_front_page()) {
        wp_enqueue_script(
            'deviceme-pro-garage',
            get_stylesheet_directory_uri() . '/assets/js/garage.js',
            [],
            '1.4.5',
            true
        );
    }

    $need_calc = is_page_template('page-remont.php') || is_page('remont');
    if ($need_calc) {
        wp_enqueue_script(
            'deviceme-pro-price-calc',
            get_stylesheet_directory_uri() . '/assets/js/price-calc.js',
            [],
            '1.4.2',
            true
        );
        $catalog = dmpro_price_catalog();
        wp_add_inline_script(
            'deviceme-pro-price-calc',
            'window.DMPRO_PRICE_CATALOG = ' . wp_json_encode($catalog, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . ';',
            'before'
        );
        wp_add_inline_script(
            'deviceme-pro-price-calc',
            'window.DMPRO_PARTS_STOCK = ' . wp_json_encode([
                'endpoint' => rest_url('deviceme/v1/parts-stock'),
            ], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . ';',
            'before'
        );
    }
}, 20);

/**
 * @return array<string,mixed>
 */
function dmpro_price_catalog(): array
{
    static $catalog = null;
    if ($catalog !== null) {
        return $catalog;
    }
    $path = get_stylesheet_directory() . '/inc/price-catalog.php';
    $catalog = is_readable($path) ? require $path : ['labor' => [], 'families' => []];
    return $catalog;
}

add_filter('blocksy:typography:css:variables', function (array $vars): array {
    $vars['fontFamily'] = '"Manrope", system-ui, sans-serif';
    return $vars;
});

add_action('after_setup_theme', function (): void {
    add_theme_support('woocommerce');
});

add_shortcode('dmpro_process', function (): string {
    ob_start();
    ?>
    <ol class="dmpro-process">
      <li class="dmpro-process__item"><span>01</span><h3>Диагностика</h3><p>Находим причину неисправности.</p></li>
      <li class="dmpro-process__item"><span>02</span><h3>Смета</h3><p>Фиксируем цену и срок до работ.</p></li>
      <li class="dmpro-process__item"><span>03</span><h3>Ремонт</h3><p>Оригинал или проверенные комплектующие.</p></li>
      <li class="dmpro-process__item"><span>04</span><h3>Проверка</h3><p>Тест после ремонта и гарантия.</p></li>
    </ol>
    <?php
    return (string) ob_get_clean();
});

add_shortcode('dmpro_device_cards', function (): string {
    $cards = [
        ['iPhone', 'Экраны, батареи, камеры, разъёмы', '/remont/iphone/'],
        ['MacBook', 'Экраны, клавиатуры, батареи, SSD', '/remont/macbook/'],
        ['iPad', 'Экраны, батареи, зарядка', '/remont/ipad/'],
        ['Apple Watch', 'Экраны, батареи, кнопки', '/remont/apple-watch/'],
    ];
    ob_start();
    echo '<div class="dmpro-devices">';
    foreach ($cards as [$title, $desc, $url]) {
        printf(
            '<a class="dmpro-device" href="%s"><h3>%s</h3><p>%s</p><span>Подробнее</span></a>',
            esc_url(home_url($url)),
            esc_html($title),
            esc_html($desc)
        );
    }
    echo '</div>';
    return (string) ob_get_clean();
});

/**
 * Product count for hub categories (includes child categories).
 */
function dmpro_category_hub_count(WP_Term $term): int
{
    $hub_prefixes = ['zapchasti-', 'aksessuary', 'bu-telefony', 'oborudovanie', 'tip-zapchasti'];
    $is_hub = false;
    foreach ($hub_prefixes as $prefix) {
        if ($term->slug === $prefix || str_starts_with($term->slug, $prefix)) {
            $is_hub = true;
            break;
        }
    }
    if (!$is_hub) {
        return (int) $term->count;
    }

    $ids = get_posts([
        'post_type'      => 'product',
        'post_status'    => 'publish',
        'posts_per_page' => -1,
        'fields'         => 'ids',
        'no_found_rows'  => true,
        'tax_query'      => [
            [
                'taxonomy'         => 'product_cat',
                'field'            => 'term_id',
                'terms'            => [(int) $term->term_id],
                'include_children' => true,
            ],
        ],
    ]);

    return count($ids);
}

add_shortcode('dmpro_parts_cats', function (): string {
    if (!taxonomy_exists('product_cat')) {
        return '';
    }
    $terms = get_terms([
        'taxonomy' => 'product_cat',
        'hide_empty' => false,
        'parent' => 0,
        'exclude' => array_filter([(int) get_option('default_product_cat')]),
    ]);
    if (is_wp_error($terms) || !$terms) {
        return '<p class="dmpro-note">Категории появятся после первых товаров из бота.</p>';
    }
    ob_start();
    echo '<div class="dmpro-parts">';
    foreach ($terms as $term) {
        if ($term->slug === 'uncategorized') {
            continue;
        }
        printf(
            '<a class="dmpro-part" href="%s"><h3>%s</h3><p>%d позиций</p></a>',
            esc_url(get_term_link($term)),
            esc_html($term->name),
            dmpro_category_hub_count($term)
        );
    }
    echo '</div>';
    return (string) ob_get_clean();
});

add_shortcode('dmpro_price_preview', function (): string {
    $preview = [
        'iPhone' => [
            ['Замена экрана', 'от 4 500 ₽'],
            ['Замена аккумулятора', 'от 2 900 ₽'],
            ['Разъём зарядки', 'от 3 200 ₽'],
        ],
        'MacBook' => [
            ['Замена экрана', 'от 12 000 ₽'],
            ['Замена аккумулятора', 'от 7 500 ₽'],
            ['Апгрейд SSD / чистка', 'от 3 500 ₽'],
        ],
    ];
    ob_start();
    echo '<div class="dmpro-price-grid">';
    foreach ($preview as $device => $items) {
        echo '<div class="dmpro-price-block">';
        echo '<h3>' . esc_html($device) . '</h3>';
        echo '<table class="dmpro-price-table"><tbody>';
        foreach ($items as [$work, $price]) {
            printf(
                '<tr><td>%s</td><td>%s</td></tr>',
                esc_html($work),
                esc_html($price)
            );
        }
        echo '</tbody></table></div>';
    }
    echo '</div>';
    return (string) ob_get_clean();
});


add_shortcode('dmpro_price_calc', static function (): string {
    ob_start();
    ?>
    <div class="dmpro-calc" data-price-calc>
      <ol class="dmpro-calc__steps" aria-label="Шаги оценки">
        <li class="dmpro-calc__step is-current" data-calc-step-family>1. Устройство</li>
        <li class="dmpro-calc__step" data-calc-step-model>2. Модель</li>
        <li class="dmpro-calc__step" data-calc-step-defect>3. Что случилось</li>
        <li class="dmpro-calc__step" data-calc-step-stock>4. Запчасти со склада</li>
      </ol>

      <div class="dmpro-calc__block">
        <p class="dmpro-calc__label">Устройство</p>
        <div class="dmpro-calc__chips" data-calc-families role="group" aria-label="Тип устройства"></div>
      </div>

      <div class="dmpro-calc__block" data-calc-models-wrap hidden>
        <div class="dmpro-calc__label-row">
          <p class="dmpro-calc__label">Модель</p>
          <label class="dmpro-calc__search">
            <span class="screen-reader-text">Поиск модели</span>
            <input type="search" data-calc-search placeholder="Найти модель…" autocomplete="off">
          </label>
        </div>
        <div class="dmpro-calc__choices" data-calc-models role="group" aria-label="Модель"></div>
      </div>

      <div class="dmpro-calc__block" data-calc-defects-wrap hidden>
        <p class="dmpro-calc__label">Что нужно починить</p>
        <div class="dmpro-calc__choices dmpro-calc__choices--defects" data-calc-defects role="group" aria-label="Дефект"></div>
      </div>

      <div class="dmpro-calc__result" data-calc-result hidden></div>
      <div class="dmpro-calc__stock" data-calc-stock hidden aria-live="polite"></div>
    </div>
    <?php
    return (string) ob_get_clean();
});

add_shortcode('dmpro_featured_parts', function (): string {
    if (!function_exists('wc_get_products')) {
        return '';
    }
    $products = wc_get_products([
        'status' => 'publish',
        'limit' => 4,
        'orderby' => 'date',
        'order' => 'DESC',
    ]);
    if (!$products) {
        return '';
    }
    ob_start();
    echo '<div class="dmpro-featured">';
    echo '<h3 class="dmpro-featured__title">Свежие позиции</h3>';
    echo '<div class="dmpro-featured__grid">';
    foreach ($products as $product) {
        $img = $product->get_image('woocommerce_thumbnail');
        printf(
            '<a class="dmpro-featured__item" href="%s">%s<strong>%s</strong><span>%s</span></a>',
            esc_url($product->get_permalink()),
            $img,
            esc_html($product->get_name()),
            wp_kses_post($product->get_price_html())
        );
    }
    echo '</div></div>';
    return (string) ob_get_clean();
});

/**
 * Part-type filter chips for /shop/ and Запчасти category archives.
 */
function dmpro_shop_filter_terms(): array
{
    $defs = [
        ['Дисплей', 'parts-display'],
        ['Корпус', 'parts-body'],
        ['Камера', 'parts-camera'],
        ['Шлейф', 'parts-flex'],
        ['АКБ', 'parts-battery'],
        ['Плата', 'parts-board'],
        ['JC ID', 'jcid'],
    ];
    $out = [];
    foreach ($defs as [$label, $slug]) {
        $term = get_term_by('slug', $slug, 'product_cat');
        if (!$term || is_wp_error($term)) {
            continue;
        }
        $out[] = [
            'label' => $label,
            'slug' => $slug,
            'url' => get_term_link($term),
            'count' => (int) $term->count,
            'term_id' => (int) $term->term_id,
        ];
    }
    return $out;
}

function dmpro_should_show_shop_filters(): bool
{
    if (!function_exists('is_shop')) {
        return false;
    }
    if (is_shop()) {
        return true;
    }
    if (!is_product_category()) {
        return false;
    }
    $term = get_queried_object();
    if (!$term || empty($term->term_id)) {
        return false;
    }
    $filter_slugs = ['tip-zapchasti', 'parts-display', 'parts-body', 'parts-camera', 'parts-flex', 'parts-battery', 'parts-board', 'jcid', 'zapchasti-iphone'];
    if (in_array($term->slug, $filter_slugs, true)) {
        return true;
    }
    // Model cats under Запчасти iPhone
    if ((int) $term->parent === 16 || term_is_ancestor_of(16, (int) $term->term_id, 'product_cat')) {
        return true;
    }
    // Children of Тип запчасти
    $tip = get_term_by('slug', 'tip-zapchasti', 'product_cat');
    if ($tip && !is_wp_error($tip) && (int) $term->parent === (int) $tip->term_id) {
        return true;
    }
    return false;
}

function dmpro_render_shop_filters(): string
{
    if (!taxonomy_exists('product_cat')) {
        return '';
    }
    $terms = dmpro_shop_filter_terms();
    if (!$terms) {
        return '';
    }
    $current_id = 0;
    if (function_exists('is_product_category') && is_product_category()) {
        $q = get_queried_object();
        $current_id = $q ? (int) $q->term_id : 0;
    }
    ob_start();
    echo '<nav class="dmpro-shop-filters" aria-label="Тип запчасти">';
    echo '<span class="dmpro-shop-filters__label">Тип запчасти</span>';
    echo '<div class="dmpro-shop-filters__row">';
    if (function_exists('is_shop') && !is_shop() && function_exists('wc_get_page_id')) {
        $shop_url = get_permalink(wc_get_page_id('shop'));
        if ($shop_url) {
            printf(
                '<a class="dmpro-shop-filter" href="%s">Все</a>',
                esc_url($shop_url)
            );
        }
    }
    foreach ($terms as $t) {
        if (is_wp_error($t['url'])) {
            continue;
        }
        $active = $current_id && $current_id === $t['term_id'];
        printf(
            '<a class="dmpro-shop-filter%s" href="%s">%s</a>',
            $active ? ' is-active' : '',
            esc_url($t['url']),
            esc_html($t['label'])
        );
    }
    echo '</div></nav>';
    return (string) ob_get_clean();
}

add_shortcode('dmpro_shop_filters', static function (): string {
    return dmpro_render_shop_filters();
});

add_action('woocommerce_before_shop_loop', static function (): void {
    if (!dmpro_should_show_shop_filters()) {
        return;
    }
    echo dmpro_render_shop_filters();
}, 15);

add_action('woocommerce_archive_description', static function (): void {
    // Also above empty archives / before loop when description hook fires
    if (!dmpro_should_show_shop_filters()) {
        return;
    }
    // Avoid duplicate if before_shop_loop will also fire with products
    if (woocommerce_product_loop()) {
        return;
    }
    echo dmpro_render_shop_filters();
}, 15);

/**
 * Shop: more products per page (6 cols × 8 rows).
 */
add_filter("loop_shop_per_page", "dmpro_loop_shop_per_page", 20);
function dmpro_loop_shop_per_page($n) {
    return 48;
}

add_filter("loop_shop_columns", "dmpro_loop_shop_columns", 20);
function dmpro_loop_shop_columns($n) {
    return 6;
}



add_action('wp_enqueue_scripts', function (): void {
    $need = is_front_page()
        || is_page('diagnostika')
        || is_page_template('page-diagnostika.php');
    if (!$need && is_singular()) {
        $post = get_post();
        $need = $post && has_shortcode((string) $post->post_content, 'dmpro_panic_assistant');
    }
    if (!$need) {
        return;
    }
    $ver = '1.0.1';
    wp_enqueue_style(
        'dmpro-panic-assistant',
        get_stylesheet_directory_uri() . '/assets/css/panic-assistant.css',
        ['deviceme-pro'],
        $ver
    );
    wp_enqueue_script(
        'dmpro-panic-assistant',
        get_stylesheet_directory_uri() . '/assets/js/panic-assistant.js',
        [],
        $ver,
        true
    );
}, 30);

add_shortcode('dmpro_panic_assistant', function (): string {
    ob_start();
    ?>
    <div class="dmpro-assist" data-dmpro-assist
         data-endpoint="<?php echo esc_url(home_url('/api/diagnose/panic')); ?>"
         data-welcome="<?php echo esc_url(home_url('/api/diagnose/welcome')); ?>">
      <div class="dmpro-assist__head">
        <h2>Ассистент диагностики</h2>
        <p>Скрин panic-full → причина → ссылки на запчасти в каталоге DeviceMe.pro</p>
      </div>
      <div class="dmpro-assist__log" data-log aria-live="polite"></div>
      <form class="dmpro-assist__form" data-form>
        <label class="dmpro-assist__hint" for="dmpro-assist-model">Модель iPhone (необязательно)</label>
        <input class="dmpro-assist__model" id="dmpro-assist-model" data-model type="text"
               placeholder="например iPhone 14 Pro Max" autocomplete="off">
        <div class="dmpro-assist__row">
          <input class="dmpro-assist__input" data-input type="text"
                 placeholder="Вопрос или текст лога…" autocomplete="off">
          <button class="dmpro-assist__btn" data-send type="submit">Отправить</button>
        </div>
        <div class="dmpro-assist__actions">
          <label class="dmpro-assist__btn dmpro-assist__btn--ghost dmpro-assist__file">
            Прикрепить скрин
            <input data-file type="file" accept="image/*,.txt,.log,.ips" />
          </label>
          <span class="dmpro-assist__hint">JPEG/PNG или текст panic-full. До 8 МБ.</span>
        </div>
      </form>
    </div>
    <?php
    return (string) ob_get_clean();
});

/* BU phones: uncropped larger thumbs in archive/loop */
add_filter('single_product_archive_thumbnail_size', function ($size) {
    if (function_exists('is_product_category') && is_product_category('bu-telefony')) {
        return 'medium_large';
    }
    return $size;
});

add_filter('blocksy:woocommerce:product-card:thumbnail:ratio', function ($ratio, $product_id = 0) {
    if ($product_id && has_term('bu-telefony', 'product_cat', (int) $product_id)) {
        return '3/4';
    }
    if (function_exists('is_product_category') && is_product_category('bu-telefony')) {
        return '3/4';
    }
    return $ratio;
}, 10, 2);

add_filter('woocommerce_product_get_image', function ($image, $product, $size, $attr, $placeholder, $original) {
    if (!($product instanceof WC_Product) || !is_string($image) || $image === '') {
        return $image;
    }
    if (!has_term('bu-telefony', 'product_cat', $product->get_id())) {
        return $image;
    }
    if (!in_array($size, ['woocommerce_thumbnail', 'woocommerce_archive_thumbnail'], true)) {
        return $image;
    }
    $id = (int) $product->get_image_id();
    if (!$id) {
        return $image;
    }
    $src = wp_get_attachment_image_src($id, 'medium_large');
    if (!$src || empty($src[0])) {
        $src = wp_get_attachment_image_src($id, 'full');
    }
    if (!$src || empty($src[0])) {
        return $image;
    }
    $url = esc_url($src[0]);
    // Keep Blocksy media wrapper; swap cropped square src for uncropped file.
    $image = preg_replace('/\ssrc="[^"]*"/', ' src="' . $url . '"', $image, 1);
    $image = preg_replace('/\ssrcset="[^"]*"/', '', $image, 1);
    $image = preg_replace('/\ssizes="[^"]*"/', '', $image, 1);
    $image = preg_replace('/aspect-ratio:\s*[^;"]+/', 'aspect-ratio: 3/4', $image);
    return $image;
}, 20, 6);
