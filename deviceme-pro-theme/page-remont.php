<?php
/**
 * Template Name: Ремонт (услуги)
 */
get_header();
$hero_repair = get_stylesheet_directory_uri() . '/assets/img/hero-remont-lab-kazan.jpg';
$hero_repair_m = get_stylesheet_directory_uri() . '/assets/img/hero-remont-lab-kazan-mobile.jpg';
$hero_v = '1.0.1';
?>
<section
  class="dmpro-hero dmpro-hero--page dmpro-hero--repair"
  style="--dmpro-repair-hero: url('<?php echo esc_url($hero_repair); ?>?v=<?php echo esc_attr($hero_v); ?>'); --dmpro-repair-hero-mobile: url('<?php echo esc_url($hero_repair_m); ?>?v=<?php echo esc_attr($hero_v); ?>');"
>
  <div class="dmpro-hero__media" aria-hidden="true"></div>
  <div class="dmpro-hero__veil"></div>
  <div class="dmpro-hero__inner">
    <p class="dmpro-hero__brand">Ремонт Apple</p>
    <p class="dmpro-hero__lead">Диагностика на месте, смета до работ, понятные сроки. Санкт-Петербург.</p>
    <div class="dmpro-hero__cta">
      <a class="dmpro-btn dmpro-btn--primary" href="#calc">Узнать стоимость</a>
      <a class="dmpro-btn dmpro-btn--ghost" href="https://t.me/deviceme_ru" target="_blank" rel="noopener">Записаться в Telegram</a>
    </div>
  </div>
</section>

<section class="dmpro-section" id="calc">
  <div class="dmpro-section__head">
    <h2>Стоимость ремонта</h2>
    <p>Модель → что случилось → ориентир цены на сайте. Только Apple.</p>
  </div>
  <?php echo do_shortcode('[dmpro_price_calc]'); ?>
  <p class="dmpro-note" style="margin-top:1.25rem;">
    Нужны только ориентиры «от» без выбора модели?
    <a href="#price-tables">Краткий прайс по всем устройствам</a>.
  </p>
</section>

<section class="dmpro-section">
  <div class="dmpro-section__head">
    <h2>Устройства</h2>
    <p>Подробнее по линейкам и типовым работам.</p>
  </div>
  <?php echo do_shortcode('[dmpro_device_cards]'); ?>
</section>

<section class="dmpro-section dmpro-section--muted">
  <div class="dmpro-section__inner">
    <div class="dmpro-section__head">
      <h2>Процесс</h2>
      <p>Диагностика → смета → ремонт → проверка.</p>
    </div>
    <?php echo do_shortcode('[dmpro_process]'); ?>
  </div>
</section>

<?php dmpro_render_repair_price_tables(); ?>

<section class="dmpro-section">
  <?php
  while (have_posts()) {
      the_post();
      the_content();
  }
  ?>
</section>

<section class="dmpro-cta-band">
  <div class="dmpro-cta-band__inner">
    <div>
      <h2>Пришлите модель и фото</h2>
      <p>Оценим срок и стоимость до визита.</p>
    </div>
    <a class="dmpro-btn dmpro-btn--primary" href="https://t.me/deviceme_ru" target="_blank" rel="noopener">@deviceme_ru</a>
  </div>
</section>
<?php
get_footer();
