<?php
/**
 * Template Name: Ремонт устройства
 */
get_header();
$title = get_the_title();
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
    <p class="dmpro-hero__brand"><?php echo esc_html($title); ?></p>
    <p class="dmpro-hero__lead">Диагностика и ремонт в сервисе DeviceMe.pro. Смета до начала работ.</p>
    <div class="dmpro-hero__cta">
      <a class="dmpro-btn dmpro-btn--primary" href="https://t.me/deviceme_ru" target="_blank" rel="noopener">Написать в Telegram</a>
      <a class="dmpro-btn dmpro-btn--ghost" href="<?php echo esc_url(home_url('/remont/#price-tables')); ?>">Краткий прайс</a>
    </div>
  </div>
</section>

<section class="dmpro-section">
  <?php
  while (have_posts()) {
      the_post();
      the_content();
  }
  ?>
</section>

<section class="dmpro-section dmpro-section--muted">
  <div class="dmpro-section__inner">
    <div class="dmpro-section__head">
      <h2>Как проходит ремонт</h2>
    </div>
    <?php echo do_shortcode('[dmpro_process]'); ?>
  </div>
</section>

<section class="dmpro-cta-band">
  <div class="dmpro-cta-band__inner">
    <div>
      <h2>Оценим по фото</h2>
      <p>Модель, симптом и пара кадров — ответим по сроку и цене.</p>
    </div>
    <a class="dmpro-btn dmpro-btn--primary" href="https://t.me/deviceme_ru" target="_blank" rel="noopener">@deviceme_ru</a>
  </div>
</section>
<?php
get_footer();
