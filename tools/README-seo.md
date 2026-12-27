# Search metadata maintenance

Small Means Project publishes static HTML. Search metadata is generated from the
existing page titles, scripture references, conference speakers/talk titles, album
track links and available media files. The generator modifies only the HTML head
(title, description, canonical URL, social sharing tags and JSON-LD), sitemap.xml,
and robots.txt. It does not change lyrics, artwork, music, layouts or legacy redirects.

## Whenever you add or update a collection, album or song

From the GitHub repository checkout, run:

```powershell
py -3 tools\update_seo.py
py -3 tools\update_seo.py --check
```

On macOS/Linux, use `python3 tools/update_seo.py` instead.
Python 3.10+ is required; no third-party packages are needed. The script scans existing
HTML and assets. It adds all current content URLs to the sitemap, excluding redirect
pages, and omits absent media from the structured data. It validates unique titles and
descriptions, valid JSON-LD and sitemap XML, intact HTML bodies and linked album tracks.
The check command exits with a nonzero status if SEO metadata is out of date.

Review `git diff`, then commit the generated changes together with the new pages.
Do not manually edit the marked metadata block. If a new collection uses a different
folder or page template, update the generator's collection mapping and extraction
logic as needed. The Word Among Us collection mapping is included for future pages;
no unpublished pages are added to the sitemap.

This generator is run as part of publishing new or updated albums; it does not
schedule or push commits automatically.

## Search-engine setup (one time)

* Open Google Search Console (https://search.google.com/search-console).
* Add and verify the site (DNS verification for a domain property, or a supported
  verification method for the HTTPS URL-prefix property).
* Submit `https://smallmeansproject.com/sitemap.xml` in the Sitemaps section.
* In Bing Webmaster Tools (https://www.bing.com/webmasters), add/verify the site
  or import the verified property from Google, then submit the same sitemap.
* Monitor queries, impressions, clicks and coverage. Search display and indexing
  are controlled by the search engines; metadata does not guarantee rankings.
