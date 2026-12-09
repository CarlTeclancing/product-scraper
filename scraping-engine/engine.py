import os
import json
import csv
import io
import zipfile
import socket
import ipaddress
import re
import hashlib
import time

from urllib.parse import urlsplit, urljoin
from urllib.robotparser import RobotFileParser
from collections import deque
from pathlib import Path

import requests
from bs4 import BeautifulSoup


ROOT = Path(
    os.getenv(
        'DATA_DIR',
        str(Path(__file__).resolve().parent.parent / 'storage')
    )
)

AGENT = 'CatalogMigrationBot'


def validate(url):
    p = urlsplit(url)

    if (
        p.scheme not in ('http', 'https')
        or not p.hostname
        or p.username
        or p.password
        or p.port not in (None, 80, 443)
    ):
        raise ValueError('Invalid public URL')

    for a in socket.getaddrinfo(
        p.hostname,
        p.port or (443 if p.scheme == 'https' else 80)
    ):
        if not ipaddress.ip_address(a[4][0]).is_global:
            raise ValueError('Non-public destination blocked')

    return url


def fetch(url, limit=8_000_000):
    for _ in range(5):
        validate(url)

        with requests.get(
            url,
            headers={'User-Agent': AGENT},
            timeout=(8, 20),
            stream=True,
            allow_redirects=False
        ) as r:

            if r.is_redirect:
                location = r.headers.get('Location')

                if not location:
                    raise ValueError('Redirect without Location header')

                url = urljoin(url, location)
                continue

            r.raise_for_status()
            b = bytearray()

            for chunk in r.iter_content(65536):
                b.extend(chunk)

                if len(b) > limit:
                    raise ValueError('Response too large')

            return bytes(b), url, r.headers.get('Content-Type', '')

    raise ValueError('Too many redirects')


def nodes(x):
    if isinstance(x, list):
        for v in x:
            yield from nodes(v)

    elif isinstance(x, dict):
        yield x

        for v in x.values():
            yield from nodes(v)


def clean_text(value):
    if not value:
        return ''

    return BeautifulSoup(
        str(value),
        'html.parser'
    ).get_text(' ', strip=True)


def parse_price(value):
    if not value:
        return '', ''

    value = clean_text(value).replace(',', '').strip()

    currency = ''

    if '£' in value:
        currency = 'GBP'
    elif '€' in value:
        currency = 'EUR'
    elif '$' in value:
        currency = 'USD'

    match = re.search(r'-?\d+(?:\.\d+)?', value)

    return (match.group(0), currency) if match else ('', currency)


def extract(html, url):
    soup = BeautifulSoup(html, 'html.parser')
    out = []

    # --------------------------------------------------
    # 1. JSON-LD PRODUCT EXTRACTION
    # --------------------------------------------------

    for tag in soup.select('script[type="application/ld+json"]'):

        try:
            data = json.loads(tag.string or tag.get_text())

        except (ValueError, TypeError):
            continue

        for p in nodes(data):

            t = p.get('@type', [])

            if isinstance(t, str):
                t = [t]

            if 'Product' not in t or not p.get('name'):
                continue

            offers = p.get('offers') or {}

            if isinstance(offers, list):
                offers = offers[0] if offers else {}

            if not isinstance(offers, dict):
                offers = {}

            imgs = p.get('image', [])

            if not isinstance(imgs, list):
                imgs = [imgs]

            imgs = [
                urljoin(
                    url,
                    i if isinstance(i, str) else i.get('url', '')
                )
                for i in imgs
                if isinstance(i, (str, dict))
            ]

            brand = p.get('brand', '')

            if isinstance(brand, dict):
                brand = brand.get('name', '')

            rating = p.get('aggregateRating') or {}

            out.append({
                'name': clean_text(p.get('name')),
                'sku': p.get('sku', ''),
                'description': clean_text(p.get('description')),
                'price': offers.get(
                    'price',
                    offers.get('lowPrice', '')
                ),
                'currency': offers.get('priceCurrency', ''),
                'availability': str(
                    offers.get('availability', '')
                ).split('/')[-1],
                'brand': brand,
                'category': p.get('category', ''),
                'source_url': urljoin(
                    url,
                    p.get('url') or url
                ),
                'image_urls': imgs,
                'rating': rating.get('ratingValue', ''),
                'review_count': rating.get('reviewCount', ''),
                'upc': '',
                'product_type': '',
                'price_excl_tax': '',
                'price_incl_tax': '',
                'tax': ''
            })

    # --------------------------------------------------
    # 2. OPEN GRAPH FALLBACK
    # --------------------------------------------------

    if not out:

        def meta(k):
            el = soup.find('meta', attrs={'property': k})
            return el.get('content', '') if el else ''

        if (
            meta('og:type') in ('product', 'product.item')
            or meta('product:price:amount')
        ):

            out.append({
                'name': meta('og:title'),
                'sku': '',
                'description': meta('og:description'),
                'price': meta('product:price:amount'),
                'currency': meta('product:price:currency'),
                'availability': '',
                'brand': '',
                'category': '',
                'source_url': url,
                'image_urls': [
                    urljoin(url, meta('og:image'))
                ] if meta('og:image') else [],
                'rating': '',
                'review_count': '',
                'upc': '',
                'product_type': '',
                'price_excl_tax': '',
                'price_incl_tax': '',
                'tax': ''
            })

    # --------------------------------------------------
    # 3. HTML INDIVIDUAL PRODUCT EXTRACTION
    # --------------------------------------------------

    if not out:

        title = soup.select_one('h1')

        price_el = soup.select_one(
            '.product_main .price_color, '
            'p.price_color, '
            '[itemprop="price"]'
        )

        availability_el = soup.select_one(
            '.product_main .availability, '
            '.availability, '
            '[itemprop="availability"]'
        )

        description_el = soup.select_one(
            '#product_description + p'
        )

        table_data = {}

        for row in soup.select('table tr'):

            heading = row.find('th')
            value = row.find('td')

            if heading and value:
                table_data[
                    heading.get_text(' ', strip=True).lower()
                ] = value.get_text(' ', strip=True)

        product_indicators = (
          'upc' in table_data
           or soup.select_one('.product_main') is not None
           or soup.select_one('[itemtype*="Product"]') is not None
        )

        if title and product_indicators:

            raw_price = (
                price_el.get('content')
                if price_el and price_el.has_attr('content')
                else price_el.get_text(strip=True)
                if price_el
                else ''
            )

            price, currency = parse_price(raw_price)

            image_urls = []

            for img in soup.select(
                '.item.active img, '
                '.product_gallery img, '
                '[itemprop="image"]'
            ):

                image_url = (
                    img.get('src')
                    or img.get('data-src')
                    or ''
                )

                if image_url:
                    image_urls.append(urljoin(url, image_url))

            rating = ''

            rating_el = soup.select_one('.star-rating')

            if rating_el:
                rating_classes = rating_el.get('class', [])

                if len(rating_classes) > 1:
                    rating = rating_classes[-1]

            out.append({
                'name': title.get_text(' ', strip=True),
                'sku': table_data.get('upc', ''),
                'description': (
                    description_el.get_text(' ', strip=True)
                    if description_el
                    else ''
                ),
                'price': price,
                'currency': currency,
                'availability': (
                    availability_el.get_text(' ', strip=True)
                    if availability_el
                    else table_data.get('availability', '')
                ),
                'brand': '',
                'category': table_data.get('product type', ''),
                'source_url': url,
                'image_urls': list(dict.fromkeys(image_urls)),
                'rating': rating,
                'review_count': table_data.get(
                    'number of reviews',
                    ''
                ),
                'upc': table_data.get('upc', ''),
                'product_type': table_data.get('product type', ''),
                'price_excl_tax': parse_price(
                    table_data.get('price (excl. tax)', '')
                )[0],
                'price_incl_tax': parse_price(
                    table_data.get('price (incl. tax)', '')
                )[0],
                'tax': parse_price(
                    table_data.get('tax', '')
                )[0]
            })

    # --------------------------------------------------
    # 4. HTML PRODUCT LISTING EXTRACTION
    # --------------------------------------------------

    if not out:

        for card in soup.select('.product_pod'):

            title_el = card.select_one('h3 a')

            if not title_el:
                continue

            price_el = card.select_one('.price_color')
            availability_el = card.select_one('.availability')
            image_el = card.select_one('img')
            rating_el = card.select_one('.star-rating')

            raw_price = (
                price_el.get_text(strip=True)
                if price_el
                else ''
            )

            price, currency = parse_price(raw_price)

            image_url = ''

            if image_el:

                image_url = (
                    image_el.get('src')
                    or image_el.get('data-src')
                    or ''
                )

                if image_url:
                    image_url = urljoin(url, image_url)

            rating = ''

            if rating_el:
                classes = rating_el.get('class', [])

                if len(classes) > 1:
                    rating = classes[-1]

            product_url = urljoin(
                url,
                title_el.get('href', '')
            )

            out.append({
                'name': title_el.get('title')
                or title_el.get_text(' ', strip=True),
                'sku': '',
                'description': '',
                'price': price,
                'currency': currency,
                'availability': (
                    availability_el.get_text(' ', strip=True)
                    if availability_el
                    else ''
                ),
                'brand': '',
                'category': '',
                'source_url': product_url,
                'image_urls': [image_url] if image_url else [],
                'rating': rating,
                'review_count': '',
                'upc': '',
                'product_type': '',
                'price_excl_tax': '',
                'price_incl_tax': '',
                'tax': ''
            })

    return out, soup


def run(job, url, max_pages):

    folder = ROOT / job
    folder.mkdir(parents=True, exist_ok=True)

    products = []
    product_index = {}
    errors = []
    seen = set()
    robots = {}
    queue = deque([url])
    host = urlsplit(url).hostname

    def save(status):

        temp = folder / 'status.tmp'

        temp.write_text(
            json.dumps({
                'status': status,
                'pages': len(seen),
                'products': products,
                'errors': errors
            }),
            encoding='utf-8'
        )

        temp.replace(folder / 'status.json')

    def allowed(u):

        p = urlsplit(u)
        origin = f'{p.scheme}://{p.netloc}'

        if origin not in robots:

            rp = RobotFileParser()
            rp.set_url(origin + '/robots.txt')

            try:
                b, _, _ = fetch(rp.url)

                rp.parse(
                    b.decode(errors='replace').splitlines()
                )

            except requests.HTTPError as e:

                if e.response.status_code == 404:
                    rp.parse([])
                else:
                    rp.disallow_all = True

            except Exception:
                rp.disallow_all = True

            robots[origin] = rp

        return robots[origin].can_fetch(AGENT, u)

    try:

        validate(url)
        save('running')

        while queue and len(seen) < max_pages:

            u = queue.popleft().split('#')[0]

            if u in seen or urlsplit(u).hostname != host:
                continue

            seen.add(u)

            try:

                if not allowed(u):
                    continue

                time.sleep(0.5)

                html, final, ct = fetch(u)

                if urlsplit(final).hostname != host:
                    continue

                items, soup = extract(html, final)

                # --------------------------------------
                # PRODUCT MERGING AND DEDUPLICATION
                # --------------------------------------

                for p in items:

                    if not p.get('name'):
                        continue

                    product_url = p.get('source_url') or final

                    key = product_url.split('#')[0]

                    if key in product_index:

                        existing = products[
                            product_index[key]
                        ]

                        for field, value in p.items():

                            if field == 'image_urls':

                                existing[field] = list(
                                    dict.fromkeys(
                                        existing.get(field, [])
                                        + value
                                    )
                                )

                            elif value and not existing.get(field):

                                existing[field] = value

                        p = existing

                    else:

                        p['images'] = []

                        product_index[key] = len(products)
                        products.append(p)

                    # ----------------------------------
                    # IMAGE DOWNLOADING
                    # ----------------------------------

                    downloaded_urls = p.setdefault(
                        '_downloaded_image_urls',
                        []
                    )

                    for img in p.get('image_urls', [])[:20]:

                        if img in downloaded_urls:
                            continue

                        try:

                            if not allowed(img):
                                continue

                            b, _, image_ct = fetch(img)

                            ext = {
                                'image/jpeg': 'jpg',
                                'image/png': 'png',
                                'image/webp': 'webp',
                                'image/gif': 'gif'
                            }.get(
                                image_ct.split(';')[0].lower()
                            )

                            if not ext:
                                continue

                            from PIL import Image

                            Image.open(
                                io.BytesIO(b)
                            ).verify()

                            name = (
                                'images/'
                                + hashlib.sha256(b).hexdigest()
                                + '.'
                                + ext
                            )

                            (folder / 'images').mkdir(
                                exist_ok=True
                            )

                            image_path = folder / name

                            if not image_path.exists():
                                image_path.write_bytes(b)

                            p['images'].append(name)
                            downloaded_urls.append(img)

                        except Exception as e:
                            errors.append(str(e)[:200])

                # --------------------------------------
                # INTERNAL LINK DISCOVERY
                # --------------------------------------

                links = []

                for a in soup.select('a[href]'):

                    link = urljoin(
                        final,
                        a['href']
                    ).split('#')[0]

                    parts = urlsplit(link)

                    if (
                        parts.scheme in ('http', 'https')
                        and parts.hostname == host
                        and link not in seen
                        and not re.search(
                            r'cart|checkout|logout|account|'
                            r'\.(pdf|jpg|png|zip)$',
                            parts.path,
                            re.I
                        )
                    ):

                        links.append(link)

                for link in sorted(
    set(links),
    key=lambda x: (
        0 if re.search(
            r'/catalogue/[^/]+_\d+/index\.html$',
            urlsplit(x).path,
            re.I
        ) else 1,
        x
    )
)[:500]:

                    if len(queue) < 10000:
                        queue.append(link)

            except Exception as e:

                errors.append(str(e)[:200])

            save('running')

        # Remove internal processing metadata before export.
        for p in products:
            p.pop('_downloaded_image_urls', None)

        export(folder, products)
        save('completed')

    except Exception as e:

        errors.append(str(e))
        save('failed')


def export(folder, products):

    fields = [
        'name',
        'sku',
        'upc',
        'description',
        'price',
        'currency',
        'availability',
        'brand',
        'category',
        'product_type',
        'rating',
        'review_count',
        'price_excl_tax',
        'price_incl_tax',
        'tax',
        'source_url',
        'image_urls',
        'images'
    ]

    def safe(v):

        v = (
            ';'.join(map(str, v))
            if isinstance(v, list)
            else str(v or '')
        )

        return (
            "'" + v
            if v.lstrip().startswith(('=', '+', '-', '@'))
            else v
        )

    # ----------------------------------------------
    # GENERAL CSV
    # ----------------------------------------------

    with (folder / 'products.csv').open(
        'w',
        encoding='utf-8-sig',
        newline=''
    ) as f:

        w = csv.DictWriter(f, fieldnames=fields)

        w.writeheader()

        w.writerows([
            {k: safe(p.get(k)) for k in fields}
            for p in products
        ])

    # ----------------------------------------------
    # JSON
    # ----------------------------------------------

    (folder / 'products.json').write_text(
        json.dumps(
            products,
            ensure_ascii=False,
            indent=2
        ),
        encoding='utf-8'
    )

    # ----------------------------------------------
    # WOOCOMMERCE AND SHOPIFY CSV
    # ----------------------------------------------

    for filename, columns in [

        (
            'woocommerce.csv',
            {
                'Name': 'name',
                'SKU': 'sku',
                'Description': 'description',
                'Regular price': 'price',
                'Categories': 'category',
                'Images': 'image_urls'
            }
        ),

        (
            'shopify.csv',
            {
                'Title': 'name',
                'Body (HTML)': 'description',
                'Vendor': 'brand',
                'Variant SKU': 'sku',
                'Variant Price': 'price',
                'Image Src': 'image_urls'
            }
        )

    ]:

        with (folder / filename).open(
            'w',
            encoding='utf-8-sig',
            newline=''
        ) as f:

            w = csv.DictWriter(
                f,
                fieldnames=list(columns)
            )

            w.writeheader()

            for p in products:

                row = {
                    k: safe(p.get(v))
                    for k, v in columns.items()
                }

                if filename == 'woocommerce.csv':

                    row['Images'] = ', '.join(
                        p.get('image_urls', [])
                    )

                else:

                    row['Image Src'] = next(
                        iter(p.get('image_urls', [])),
                        ''
                    )

                w.writerow(row)

    # ----------------------------------------------
    # ZIP EXPORT
    # ----------------------------------------------

    with zipfile.ZipFile(
        folder / 'export.zip',
        'w',
        zipfile.ZIP_DEFLATED
    ) as z:

        for name in [
            'products.csv',
            'products.json',
            'woocommerce.csv',
            'shopify.csv'
        ]:

            z.write(folder / name, name)

        image_folder = folder / 'images'

        if image_folder.exists():

            for p in image_folder.glob('*'):

                if p.is_file():
                    z.write(
                        p,
                        str(p.relative_to(folder))
                    )