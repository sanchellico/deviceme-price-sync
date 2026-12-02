<?php
/**
 * Удалить (trash) все корпуса/крышки/рамы с «аналог» в названии.
 * wp eval-file wp_trash_housing_analog.php --allow-root
 */
if (!defined('ABSPATH')) {
    fwrite(STDERR, "Run via wp eval-file --allow-root\n");
    exit(1);
}

function dm_trash_is_housing_name($name) {
    $n = mb_strtolower((string) $name);
    if (preg_match('/диспле|экран|lcd|oled|модул|incell|fog\s*premium/ui', $n)) {
        return false;
    }
    return (bool) preg_match(
        '/корпус|крышк|рам[аые]|middle\s*frame|средн\w*\s+част|housing|chassis|задн\w*\s+стекл/ui',
        $n
    );
}

$dry = getenv('TRASH_DRY_RUN') === '1';
$q = new WP_Query([
    'post_type' => 'product',
    'post_status' => ['publish', 'draft', 'private'],
    'posts_per_page' => -1,
]);

$trashed = 0;
foreach ($q->posts as $post) {
    if (!preg_match('/аналог|analog|\(Аналог\/Premium\)/ui', $post->post_title)) {
        continue;
    }
    if (!dm_trash_is_housing_name($post->post_title)) {
        continue;
    }
    if (!$dry) {
        wp_trash_post((int) $post->ID);
    }
    $trashed++;
    echo ($dry ? 'DRY ' : '') . "trash #{$post->ID} {$post->post_title}\n";
}

echo "DONE trashed=$trashed dry=" . ($dry ? '1' : '0') . "\n";