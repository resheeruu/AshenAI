AshenAI website
===============

Plain HTML and CSS. No framework, no build step, no external requests —
every page opens straight from disk.

Pages
-----
index.html      Landing page.
commands.html   Full command reference.
status.html     Honest service status. States the pre-release truth; shows no
                uptime or incident numbers that do not exist.
privacy.html    What is stored, where it goes, how to export or delete it.
terms.html      Plain-language terms.

dashboard/      Nine mockup screens sharing css/dashboard.css:
                index, keys, model, insights, characters, personality,
                privacy, servers, owner.
                Every figure on these pages is SAMPLE DATA — the dashboard is
                a design, not a built product.

images/         29 PNG mockups (dashboard screens, Discord previews, brand
                boards, diagrams, social cards). Sample data throughout.

Before publishing
-----------------
The invite and support links are already filled in:

  bot invite    https://discord.com/oauth2/authorize?client_id=1579022649714155532
                &permissions=275414862848&integration_type=0&scope=bot+applications.commands
                (scopes bot + applications.commands; the six permissions the
                build guide calls for: View Channels, Send Messages, Send
                Messages in Threads, Embed Links, Read Message History,
                Manage Webhooks)

  support       https://discord.gg/q98Cx96pA

If either changes, edit the href attributes in index.html — there is no build
step, so nothing substitutes values in for you.

1. Check every claim against what the bot really does.
2. The footer line "Not affiliated with Discord or any AI provider." must stay.

Running locally
---------------
  python3 -m http.server 8000

The same files are mirrored in the bot repository under website/.

v2 source additions (from /sdcard/Download/ashenai v2)
------------------------------------------------------
  landing-v2-source.html   The 45.8 KB reference landing page from the v2
                           Visual Guide (animated intro + 7-scene tour).
                           Kept as a reference variant; index.html above is
                           the live page and was NOT overwritten.
  brand/                   The 8 official brand assets: hexagon/ember SVG,
                           32px favicon, 512px icons (dark/light/transparent),
                           ember mascot and 1200x630 social preview.
                           Palette: #121212 / #1E1E22 / #E9ECEF / #E8590C.
