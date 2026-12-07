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
1. Replace every href="#invite" in index.html with your real bot invite link
   from the Discord Developer Portal. There are several, in the hero, the
   how-it-works section and the closing call to action.
2. Replace every href="#" marked "support server" with your Discord invite.
   There is no support server yet, so these are deliberately left as "#".
3. Check every claim against what the bot really does. The footer line
   "Not affiliated with Discord or any AI provider." must stay.

Running locally
---------------
  python3 -m http.server 8000

The same files are mirrored in the bot repository under website/.
