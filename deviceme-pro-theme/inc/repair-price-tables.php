<?php
declare(strict_types=1);

/**
 * Краткий прайс работ Apple («от») — один блок на странице «Ремонт».
 */
function dmpro_repair_price_rows(): array
{
    return [
        'iPhone' => [
            ['Замена экрана', 'от модели'],
            ['Замена аккумулятора', 'от 4 900 ₽'],
            ['Замена разъёма зарядки', 'от 4 500 ₽'],
            ['Восстановление после влаги', 'от 5 500 ₽'],
        ],
        'MacBook' => [
            ['Замена экрана', 'от 16 000 ₽'],
            ['Замена аккумулятора', 'от 9 900 ₽'],
            ['Замена клавиатуры', 'от 10 900 ₽'],
            ['Апгрейд SSD / чистка', 'от 5 500 ₽'],
        ],
        'iPad' => [
            ['Замена экрана', 'от модели'],
            ['Замена аккумулятора', 'от 6 200 ₽'],
            ['Разъём зарядки', 'от 5 200 ₽'],
        ],
        'Apple Watch' => [
            ['Замена экрана', 'от модели'],
            ['Замена аккумулятора', 'от 6 500 ₽'],
        ],
    ];
}

function dmpro_render_repair_price_tables(): void
{
    $rows = dmpro_repair_price_rows();
    ?>
<section class="dmpro-section dmpro-section--muted" id="price-tables">
  <div class="dmpro-section__inner">
    <div class="dmpro-section__head">
      <h2>Краткий прайс</h2>
      <p>Общие ориентиры «от», если модель ещё не выбрали. Точный расчёт — в калькуляторе выше.</p>
    </div>
    <?php foreach ($rows as $device => $items) : ?>
    <div class="dmpro-price-block" style="margin-bottom:1.25rem;">
      <h3><?php echo esc_html($device); ?></h3>
      <table class="dmpro-price-table">
        <thead><tr><th>Работа</th><th>Цена</th></tr></thead>
        <tbody>
        <?php foreach ($items as [$work, $price]) : ?>
          <tr><td><?php echo esc_html($work); ?></td><td><?php echo esc_html($price); ?></td></tr>
        <?php endforeach; ?>
        </tbody>
      </table>
    </div>
    <?php endforeach; ?>
    <p class="dmpro-note">Цены «от», зависят от модели и запчастей. Перед ремонтом согласуем смету. Samsung и Android не берём.</p>
  </div>
</section>
    <?php
}