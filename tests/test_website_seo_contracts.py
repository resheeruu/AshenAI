import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class WebsiteSeoContractsTests(unittest.TestCase):
    def test_every_dashboard_page_is_explicitly_noindex(self):
        pages = sorted((ROOT / "website" / "dashboard").glob("*.html"))
        self.assertGreaterEqual(len(pages), 10)
        for page in pages:
            with self.subTest(page=page.name):
                html = page.read_text(encoding="utf-8").lower()
                self.assertRegex(
                    html,
                    r'<meta\s+name=["\']robots["\']\s+content=["\'][^"\']*noindex[^"\']*["\']',
                )

    def test_robots_allows_dashboard_noindex_to_be_seen_but_blocks_private_endpoints(self):
        robots = (ROOT / "website" / "robots.txt").read_text(encoding="utf-8")
        self.assertNotIn("Disallow: /dashboard/", robots)
        for path in ("/api/", "/auth/", "/healthz", "/readyz"):
            self.assertIn("Disallow: " + path, robots)

    def test_sitemap_contains_only_public_pages(self):
        tree = ET.parse(ROOT / "website" / "sitemap.xml")
        locations = [node.text or "" for node in tree.findall(".//{*}loc")]
        self.assertGreaterEqual(len(locations), 8)
        for location in locations:
            with self.subTest(location=location):
                self.assertNotIn("/dashboard/", location)
                self.assertNotIn("/api/", location)
                self.assertNotIn("/auth/", location)

    def test_homepage_description_and_web_schema_are_accurate(self):
        html = (ROOT / "website" / "index.html").read_text(encoding="utf-8")
        self.assertIn("A Discord AI companion for your own provider keys", html)
        self.assertIn('"@type":"WebSite"', html)
        self.assertIn("explicit Free and Paid model modes", html)
        self.assertIn('rel="canonical"', html)

    def test_provider_guide_metadata_does_not_promise_free_keys(self):
        guide_dir = ROOT / "website" / "guides"
        pages = sorted(guide_dir.glob("*.html"))
        self.assertGreaterEqual(len(pages), 5)
        for page in pages:
            with self.subTest(page=page.name):
                html = page.read_text(encoding="utf-8").lower()
                self.assertNotIn("how to get a free", html)
                self.assertNotIn("free api key guides", html)

    def test_mistral_guide_discloses_that_free_plan_has_no_api_usage(self):
        html = " ".join((ROOT / "website" / "guides" / "mistral.html").read_text(encoding="utf-8").lower().split())
        self.assertIn("does not include api inference", html)
        self.assertIn("http 402", html)
        self.assertNotIn("offers free-tier access to its models", html)

    def test_cerebras_guide_describes_trial_credits_not_a_permanent_free_tier(self):
        html = " ".join((ROOT / "website" / "guides" / "cerebras.html").read_text(encoding="utf-8").lower().split())
        self.assertIn("$5 in trial credits", html)
        self.assertIn("expire 30 days", html)
        self.assertIn("not a permanent free api tier", html)

    def test_gemini_and_groq_guides_qualify_account_specific_free_limits(self):
        gemini = " ".join((ROOT / "website" / "guides" / "gemini.html").read_text(encoding="utf-8").lower().split())
        groq = " ".join((ROOT / "website" / "guides" / "groq.html").read_text(encoding="utf-8").lower().split())
        self.assertIn("eligible for the free tier", gemini)
        self.assertIn("cannot inspect your google billing tier", gemini)
        self.assertIn("organization level", groq)
        self.assertIn("cannot inspect your provider billing tier", groq)

    def test_zhipu_media_copy_matches_current_free_model_listing(self):
        source = (ROOT / "core" / "media.py").read_text(encoding="utf-8").lower()
        self.assertIn("documented free cogview-3-flash", source)
        self.assertNotIn("zhipu free image generation failed", source)

    def test_dashboard_global_navigation_has_accessible_mobile_menu(self):
        shell = (ROOT / "website" / "dashboard" / "shared-shell.js").read_text(encoding="utf-8")
        styles = (ROOT / "website" / "dashboard" / "css" / "dashboard.css").read_text(encoding="utf-8")
        self.assertIn('class="site-nav-toggle"', shell)
        self.assertIn('aria-controls="site-nav-links"', shell)
        self.assertIn('aria-expanded', shell)
        self.assertIn("permissions=310043077648&amp;integration_type=0", shell)
        self.assertNotIn("permissions=8&amp;integration_type=0", shell)
        self.assertIn('event.key === "Escape"', shell)
        self.assertIn('closeSiteMenu(true)', shell)
        self.assertIn(".site-nav.has-mobile-menu .site-nav-links.is-open", styles)
        self.assertIn("min-height: 44px", styles)
        self.assertIn("scroll-snap-type: x proximity", styles)

    def test_dashboard_pages_use_the_shared_responsive_shell(self):
        pages = sorted((ROOT / "website" / "dashboard").glob("*.html"))
        for page in pages:
            with self.subTest(page=page.name):
                html = page.read_text(encoding="utf-8")
                if "http-equiv=\"refresh\"" in html.lower():
                    continue
                self.assertIn("shared-shell.js", html)

    def test_public_mobile_navigation_closes_on_escape_and_restores_focus(self):
        shell = (ROOT / "website" / "site-shell.js").read_text(encoding="utf-8")
        self.assertIn('event.key === "Escape"', shell)
        self.assertIn("closeMenu(true)", shell)
        self.assertIn("if (restoreFocus) toggle.focus()", shell)
        self.assertIn('aria-expanded', shell)

    def test_homepage_navigation_preserves_in_page_discovery_links(self):
        shell = (ROOT / "website" / "site-shell.js").read_text(encoding="utf-8")
        for href in ('["How it works", "#how"', '["Features", "#features"', '["Privacy", "#privacy"', '["FAQ", "#faq"'):
            with self.subTest(href=href):
                self.assertIn(href, shell)
        self.assertIn("const visibleRoutes = path === \"\" || path === \"/\" ? homeRoutes : routes;", shell)

    def test_homepage_feature_tour_has_pause_and_keyboard_controls(self):
        html = (ROOT / "website" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="tourToggle"', html)
        self.assertIn('aria-pressed="false"', html)
        self.assertIn("function pauseTour(paused)", html)
        self.assertIn("pauseTour(true);go(i,false)", html)
        self.assertIn("pauseTour(true);go(next,false)", html)
        self.assertIn("e.key==='ArrowRight'", html)
        self.assertIn("e.key==='ArrowLeft'", html)
        self.assertIn("e.key==='Home'", html)
        self.assertIn("e.key==='End'", html)
        self.assertIn("prefers-reduced-motion: reduce", html)
        self.assertIn("setAttribute('aria-hidden',i!==cur)", html)

    def test_public_pages_have_complete_social_and_canonical_metadata(self):
        pages = [
            ROOT / "website" / "commands.html",
            ROOT / "website" / "guides" / "index.html",
            ROOT / "website" / "status.html",
            ROOT / "website" / "privacy.html",
            ROOT / "website" / "terms.html",
            *sorted((ROOT / "website" / "guides").glob("*.html")),
        ]
        for page in pages:
            with self.subTest(page=page.name):
                html = page.read_text(encoding="utf-8")
                for token in (
                    'rel="canonical"',
                    'property="og:url"',
                    'property="og:title"',
                    'property="og:description"',
                    'property="og:image"',
                    'name="twitter:title"',
                    'name="twitter:description"',
                    'name="twitter:image"',
                ):
                    self.assertIn(token, html)
                self.assertIn('name="description"', html)
                self.assertIn(
                    "https://ashenai.freesrv.com/brand/ashenai-social-preview-1200x630.png",
                    html,
                )

    def test_openrouter_guide_description_meta_is_well_formed(self):
        html = (ROOT / "website" / "guides" / "openrouter.html").read_text(encoding="utf-8")
        self.assertRegex(
            html,
            r'content="How to create an OpenRouter API key and connect it to AshenAI\. Check current model availability and account billing before use\."\s*/>',
        )

    def test_command_reference_search_filters_cards_and_sections(self):
        html = (ROOT / "website" / "commands.html").read_text(encoding="utf-8")
        self.assertIn('class="command-search" role="search" hidden', html)
        self.assertIn('id="commandSearch"', html)
        self.assertIn('field.closest(".command-search").hidden = false', html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn("card.hidden = !match", html)
        self.assertIn('section.hidden = !section.querySelector("article:not([hidden])")', html)
        self.assertIn('id="commandEmpty"', html)


    def test_provider_catalog_has_accessible_search_and_clear_filters(self):
        html = (ROOT / "website" / "dashboard" / "providers.html").read_text(encoding="utf-8")
        script = (ROOT / "website" / "dashboard" / "providers.js").read_text(encoding="utf-8")
        self.assertIn('aria-label="Search provider names, descriptions and model IDs"', html)
        self.assertIn('id="provider-catalog-results" class="form-hint" role="status" aria-live="polite"', html)
        self.assertIn('id="reset-provider-catalog-filters"', html)
        self.assertIn('totalMatches.toLocaleString()', script)
        self.assertIn('resetCatalogFilters?.addEventListener("click"', script)
        self.assertIn('catalogSearch?.focus()', script)

    def test_template_studio_preset_controls_expose_selection_to_assistive_technology(self):
        html = (ROOT / "website" / "dashboard" / "template-studio.html").read_text(encoding="utf-8")
        self.assertIn('role="group" aria-label="Starter template layouts"', html)
        self.assertIn('aria-pressed="true" data-preset="community"', html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn('x.setAttribute("aria-pressed",String(selected))', html)
        self.assertIn('class="studio-actions"', html)
        self.assertLess(html.index('</section><div class="studio-actions"'), html.index('<aside>'))
        self.assertIn('env(safe-area-inset-bottom)', html)
        self.assertIn('id="preview-server-name"', html)
        self.assertIn('id="preview-channels"', html)
        self.assertIn('id="preview-roles"', html)
        self.assertIn("function renderLivePreview()", html)
        self.assertIn("label.textContent", html)
        self.assertIn("meta.textContent", html)
        self.assertIn("chip.textContent=role", html)


    def test_template_studio_preview_syncs_after_load_starter_and_import(self):
        html = (ROOT / "website" / "dashboard" / "template-studio.html").read_text(encoding="utf-8")
        self.assertIn("await loadVersions();syncVisual();", html)
        self.assertIn('editor.value=JSON.stringify(starter,null,2);syncVisual();dirty=true;', html)
        self.assertIn('editor.value=JSON.stringify(imported.config,null,2);syncVisual();dirty=false;', html)
        self.assertIn('editor.value=JSON.stringify(current,null,2);syncVisual();dirty=true;', html)


    def test_template_marketplace_filters_have_accessible_names(self):
        html = (ROOT / "website" / "dashboard" / "templates.html").read_text(encoding="utf-8")
        self.assertIn('aria-label="Search templates by name, description or category"', html)
        self.assertIn('aria-label="Filter templates by category"', html)
        self.assertIn('aria-label="Filter templates by visibility and favorites"', html)


    def test_command_and_provider_guide_pages_have_no_literal_newline_escapes(self):
        pages = [
            ROOT / "website" / "commands.html",
            *sorted((ROOT / "website" / "guides").glob("*.html")),
        ]
        for page in pages:
            with self.subTest(page=page.name):
                self.assertNotIn("\\n", page.read_text(encoding="utf-8"))

    def test_usage_insights_announces_a_daily_summary_and_keeps_table_headers_scoped(self):
        html = (ROOT / "website" / "dashboard" / "insights.html").read_text(encoding="utf-8")
        script = (ROOT / "website" / "dashboard" / "insights.js").read_text(encoding="utf-8")
        self.assertIn('id="daily-summary" class="form-hint" role="status" aria-live="polite"', html)
        self.assertIn('<th scope="col">UTC date</th>', html)
        self.assertIn('dailySummary.textContent', script)
        self.assertIn('busiest day: ', script)
        self.assertIn('dailySummary.textContent = signedOut', script)
        self.assertIn('track.setAttribute("aria-label"', script)

    def test_usage_insights_sanitizes_non_finite_metrics_before_rendering(self):
        script = (ROOT / "website" / "dashboard" / "insights.js").read_text(encoding="utf-8")
        self.assertIn("Number.isFinite(parsed)", script)
        self.assertIn("const normalizedDays = days.map(day => ({", script)
        self.assertIn("const totalRequests = normalizedDays.reduce", script)
        self.assertIn("empty.hidden = totalRequests > 0", script)

    def test_dashboard_overview_quota_bars_expose_accessible_progress_values(self):
        html = (ROOT / "website" / "dashboard" / "index.html").read_text(encoding="utf-8")
        script = (ROOT / "website" / "dashboard" / "api.js").read_text(encoding="utf-8")
        self.assertIn('role="progressbar" aria-label="Today’s Discord bot request quota used"', html)
        self.assertIn('role="progressbar" aria-label="Today’s Discord bot token quota used"', html)
        self.assertIn('aria-valuenow', script)
        self.assertIn('daily requests used', script)
        self.assertIn('daily tokens used', script)
        self.assertIn('class="table-responsive" role="region"', html)
        self.assertIn('<th scope="col">Provider</th>', html)

    def test_server_settings_populates_question_of_the_day_text_channels(self):
        html = (ROOT / "website" / "dashboard" / "server-settings.html").read_text(encoding="utf-8")
        script = (ROOT / "website" / "dashboard" / "server-settings.js").read_text(encoding="utf-8")
        self.assertIn('id="qotdChannel"', html)
        self.assertIn('const select=document.getElementById("allowed"),qotdSelect=document.getElementById("qotdChannel")', script)
        self.assertIn('qotdOption.value=c.id', script)
        self.assertIn('qotdOption.textContent="# "+c.name', script)
        self.assertIn('qotdSelect.append(qotdOption)', script)
        self.assertIn('document.getElementById("qotdChannel").value=settings.qotdChannelId||""', script)

    def test_static_website_images_have_accessible_text_dimensions_and_lazy_loading(self):
        pages = sorted((ROOT / "website").rglob("*.html"))
        image_count = 0
        for page in pages:
            html = page.read_text(encoding="utf-8")
            for tag in re.findall(r"<img\b[^>]*>", html, flags=re.IGNORECASE):
                image_count += 1
                attrs = {
                    name.lower(): value
                    for name, value in re.findall(
                        r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*["']([^"']*)["']""",
                        tag,
                    )
                }
                with self.subTest(page=page.relative_to(ROOT), image=tag[:120]):
                    self.assertIn("alt", attrs, "Every image must declare alt text; use empty alt for decorative marks.")
                    self.assertTrue(attrs.get("width"), "Images must reserve intrinsic width to reduce layout shift.")
                    self.assertTrue(attrs.get("height"), "Images must reserve intrinsic height to reduce layout shift.")
                    decorative = not attrs["alt"].strip()
                    if not decorative:
                        self.assertEqual(
                            attrs.get("loading"),
                            "lazy",
                            "Non-decorative content images should be lazy-loaded unless a deliberate above-the-fold exception is documented.",
                        )
        self.assertGreater(image_count, 0)


    def test_dashboard_overview_uses_real_seven_day_request_metric(self):
        html = (ROOT / "website" / "dashboard" / "index.html").read_text(encoding="utf-8")
        script = (ROOT / "website" / "dashboard" / "api.js").read_text(encoding="utf-8")
        self.assertIn('<div class="stat-label">Bot Requests (7d)</div>', html)
        self.assertIn('<div class="stat-label">Bot Requests Today</div>', html)
        self.assertIn('<div class="stat-label">Bot Reported Tokens</div>', html)
        self.assertIn('<div class="stat-label">Bot Success Rate (7d)</div>', html)
        self.assertIn("The summary cards above show Discord bot activity.", html)
        self.assertIn('Number(usage.sevenDayRequests || 0).toLocaleString()', script)
        self.assertIn('Discord bot requests in the last 7 days', script)
        self.assertNotIn('Not tracked by API yet', script)


if __name__ == "__main__":
    unittest.main()


    def test_homepage_smooth_scroll_is_gated_by_reduced_motion_preference(self):
        html = (ROOT / "website" / "index.html").read_text(encoding="utf-8")
        self.assertIn("@media (prefers-reduced-motion:no-preference){html{scroll-behavior:smooth}}", html)
        self.assertNotIn("*{box-sizing:border-box}html{scroll-behavior:smooth}", html)

    def test_light_theme_accent_text_meets_contrast_and_buttons_keep_brand_orange(self):
        # Regression: orange text on the light surface must meet WCAG AA while buttons retain the brand fill.
        html = (ROOT / "website" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(html, r":root:not\(\[data-theme=\"?dark\"?\]\)\s*\{[^}]*--acc-text:\s*#c2410c")
        self.assertRegex(html, r":root\{[^}]*--acc-text:\s*#e8590c")
        self.assertIsNone(re.search(r"(?<![-\w])color\s*:\s*var\(--acc\)", html))

    def test_dashboard_form_inputs_show_visible_keyboard_focus(self):
        css = (ROOT / "website" / "dashboard" / "css" / "dashboard.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.form-input:focus-visible\s*\{[^}]*outline:\s*3px solid var\(--acc\)")
        self.assertNotRegex(css, r"\.form-input:focus\s*\{[^}]*outline:\s*none")

    def test_status_page_has_main_landmark_and_guides_do_not_skip_heading_levels(self):
        status = (ROOT / "website" / "status.html").read_text(encoding="utf-8")
        self.assertIn('<main class="container">', status)
        self.assertEqual(status.count("<main"), status.count("</main>"))
        guides = (ROOT / "website" / "guides" / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(guides, r"<h3[\s>]")
        self.assertIn(".guide-card h2 {", guides)

    def test_template_studio_import_and_rollback_controls_have_accessible_names(self):
        html = (ROOT / "website" / "dashboard" / "template-studio.html").read_text(encoding="utf-8")
        self.assertIn('id="discord-template-url"', html)
        self.assertRegex(html, r'id="discord-template-url"[^>]*aria-label="[^"]+"')
        self.assertRegex(html, r'<select id="install-history"[^>]*aria-label="[^"]+"')

    def test_homepage_hero_and_chat_mockup_shrink_within_phone_width(self):
        html = (ROOT / "website" / "index.html").read_text(encoding="utf-8")
        self.assertIn(".hero-g{grid-template-columns:minmax(0,1fr)!important}", html)
        self.assertIn(".phone{width:min(390px,100%);", html)
        self.assertNotIn(".hero-g{grid-template-columns:1fr!important}", html)
