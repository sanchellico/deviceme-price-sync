<?php
/**
 * Template Name: Прайс ремонта
 * Редирект на раздел «Ремонт» (#price-tables) — дублирующая страница снята с меню.
 */
get_header();
wp_safe_redirect(home_url('/remont/#price-tables'), 301);
exit;