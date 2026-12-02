<?php
/**
 * Dark mode toggle + dual logo (light/dark), DeviceMe.ru pattern for Blocksy.
 *
 * @package DeviceMe_Pro
 */

declare(strict_types=1);

defined('ABSPATH') || exit;

add_action('wp_head', static function (): void {
    ?>
    <script>
    (function () {
        try {
            if (localStorage.getItem('dmpro-theme') === 'dark') {
                document.documentElement.setAttribute('data-theme', 'dark');
            }
        } catch (e) {}
    })();
    </script>
    <?php
}, 0);

function dmpro_theme_toggle_markup(): void
{
    ?>
    <button
        type="button"
        class="dmpro-theme-toggle"
        id="dmpro-theme-toggle"
        aria-label="Включить тёмную тему"
        aria-pressed="false"
    >
        <span class="dmpro-theme-toggle__icon dmpro-theme-toggle__icon--moon" aria-hidden="true">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.39 5.39 0 0 1-4.4 2.26 5.403 5.403 0 0 1-3.14-9.8c-.44-.06-.9-.1-1.36-.1z"/></svg>
        </span>
        <span class="dmpro-theme-toggle__icon dmpro-theme-toggle__icon--sun" aria-hidden="true">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10zm0-5v2a1 1 0 1 0 2 0V2a1 1 0 1 0-2 0zm0 20v2a1 1 0 1 0 2 0v-2a1 1 0 1 0-2 0zM2 11a1 1 0 1 0 0 2h2a1 1 0 1 0 0-2H2zm20 0a1 1 0 1 0 0 2h2a1 1 0 1 0 0-2h-2zM4.22 4.22a1 1 0 0 0-1.42 1.42l1.42 1.42a1 1 0 0 0 1.42-1.42L4.22 4.22zm14.14 14.14a1 1 0 0 0-1.42 1.42l1.42 1.42a1 1 0 0 0 1.42-1.42l-1.42-1.42zM4.22 19.78a1 1 0 0 0 1.42 1.42l1.42-1.42a1 1 0 0 0-1.42-1.42l-1.42 1.42zm14.14-14.14a1 1 0 0 0 1.42-1.42l-1.42-1.42a1 1 0 0 0-1.42 1.42l1.42 1.42z"/></svg>
        </span>
    </button>
    <?php
}

add_action('wp_body_open', static function (): void {
    echo '<div id="dmpro-theme-toggle-mount" hidden>';
    dmpro_theme_toggle_markup();
    echo '</div>';
}, 5);

add_action('wp_footer', static function (): void {
    $dark_id  = (int) get_option('dmpro_logo_dark_id');
    $dark_url = $dark_id > 0 ? (string) wp_get_attachment_image_url($dark_id, 'full') : '';
    $dark_url_js = wp_json_encode($dark_url);
    ?>
    <script>
    (function () {
        var darkUrl = <?php echo $dark_url_js; ?>;

        document.querySelectorAll('.site-logo-container img.default-logo, .site-logo-container img.custom-logo').forEach(function (img) {
            img.classList.add('custom-logo', 'custom-logo--light');
            if (darkUrl && !img.parentElement.querySelector('.custom-logo--dark')) {
                var dark = img.cloneNode(true);
                dark.className = 'custom-logo custom-logo--dark';
                dark.removeAttribute('srcset');
                dark.removeAttribute('sizes');
                dark.src = darkUrl + (darkUrl.indexOf('?') >= 0 ? '&' : '?') + 'v=1.2.3';
                img.after(dark);
            }
        });

        var mount = document.getElementById('dmpro-theme-toggle-mount');
        var btn = document.getElementById('dmpro-theme-toggle');
        if (!btn) return;

        function isToggleVisible(el) {
            if (!el || !el.isConnected) return false;
            var r = el.getBoundingClientRect();
            if (r.width < 8 || r.height < 8) return false;
            var st = window.getComputedStyle(el);
            return st.display !== 'none' && st.visibility !== 'hidden' && st.opacity !== '0';
        }

        function findHeaderHost() {
            var trigger = document.querySelector('.ct-header .ct-header-trigger');
            if (trigger && trigger.parentElement) {
                return { node: trigger.parentElement, before: trigger };
            }
            var middle = document.querySelector('.ct-header [data-column="end"], .ct-header [data-column="middle"]');
            if (middle) {
                return { node: middle, before: null };
            }
            var container = document.querySelector('.ct-header .ct-container');
            if (container) {
                return { node: container, before: null };
            }
            return null;
        }

        var wrap = document.createElement('div');
        wrap.className = 'dmpro-header-actions';
        wrap.appendChild(btn);

        var host = findHeaderHost();
        if (host) {
            if (host.before) {
                host.before.insertAdjacentElement('beforebegin', wrap);
            } else {
                host.node.appendChild(wrap);
            }
        } else if (mount) {
            mount.hidden = false;
            mount.removeAttribute('hidden');
            mount.className = 'dmpro-header-actions dmpro-header-actions--fallback';
            mount.appendChild(btn);
        }

        if (mount && mount !== wrap.parentElement) {
            mount.remove();
        }

        if (!isToggleVisible(btn)) {
            wrap.classList.add('dmpro-header-actions--fixed');
            document.body.appendChild(wrap);
        }

        function applyTheme(theme) {
            var isDark = theme === 'dark';
            if (isDark) {
                document.documentElement.setAttribute('data-theme', 'dark');
            } else {
                document.documentElement.removeAttribute('data-theme');
            }
            btn.setAttribute('aria-pressed', isDark ? 'true' : 'false');
            btn.setAttribute('aria-label', isDark ? 'Включить светлую тему' : 'Включить тёмную тему');
            try {
                localStorage.setItem('dmpro-theme', isDark ? 'dark' : 'light');
            } catch (e) {}
        }

        applyTheme(document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light');

        btn.addEventListener('click', function () {
            var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
            applyTheme(next);
        });
    })();
    </script>
    <?php
}, 5);