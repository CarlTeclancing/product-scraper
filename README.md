# Ferox Catalog Studio 0.2
Local single-user catalog extraction prototype. Requires Python 3.12 and Node.js 22. No database required.

Windows: extract archive, open root in VS Code, run ` .\setup.bat ` and then ` .\start.bat `. Open http://localhost:3000. Close both service terminals to stop. Linux/macOS: `bash setup.sh` then `bash start.sh`.

Enter an authorized public storefront URL and page limit, confirm permission and start. Products tab supports search, pagination and details. Exports tab offers generic CSV, JSON, ZIP with downloaded images and simple-product starter mappings for WooCommerce and Shopify. Review mappings before import; platform exports use source URLs and do not guarantee compatibility with every destination. Diagnostics lists crawl issues. Storage persists in the root storage directory. Interrupted jobs cannot resume; start a new job after restart.

Extraction uses JSON-LD Product and Open Graph metadata, same-host HTML discovery, robots.txt, bounded downloads, image verification and deduplication. No browser rendering, authenticated crawling, variants or universal coverage. Use only authorized catalogs. Local use only: DNS validation is not hardened against rebinding; do not expose the services publicly.

Tests from root: `python -m unittest discover -s tests` with PYTHONPATH set to scraping-engine, using installed dependencies. Frontend and backend dependencies require internet at installation.
