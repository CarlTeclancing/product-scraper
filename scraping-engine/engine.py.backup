import os, json, csv, io, zipfile, socket, ipaddress, re, hashlib, time
from urllib.parse import urlsplit,urljoin
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup
from collections import deque
from pathlib import Path
ROOT=Path(os.getenv('DATA_DIR',str(Path(__file__).resolve().parent.parent/'storage')))
AGENT='CatalogMigrationBot'
def validate(url):
 p=urlsplit(url)
 if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.port not in (None,80,443): raise ValueError('Invalid public URL')
 for a in socket.getaddrinfo(p.hostname,p.port or (443 if p.scheme=='https' else 80)):
  if not ipaddress.ip_address(a[4][0]).is_global: raise ValueError('Non-public destination blocked')
 return url

def fetch(url,limit=8_000_000):
 for _ in range(5):
  validate(url)
  with requests.get(url,headers={'User-Agent':AGENT},timeout=(8,20),stream=True,allow_redirects=False) as r:
   if r.is_redirect: url=urljoin(url,r.headers['Location']); continue
   r.raise_for_status(); b=bytearray()
   for chunk in r.iter_content(65536):
    b.extend(chunk)
    if len(b)>limit: raise ValueError('Response too large')
   return bytes(b),url,r.headers.get('Content-Type','')
 raise ValueError('Too many redirects')

def nodes(x):
 if isinstance(x,list):
  for v in x: yield from nodes(v)
 elif isinstance(x,dict):
  yield x
  for v in x.values(): yield from nodes(v)

def extract(html,url):
 soup=BeautifulSoup(html,'html.parser'); out=[]
 for tag in soup.select('script[type="application/ld+json"]'):
  try: data=json.loads(tag.string or tag.get_text())
  except (ValueError,TypeError): continue
  for p in nodes(data):
   t=p.get('@type',[])
   if 'Product' not in ([t] if isinstance(t,str) else t) or not p.get('name'): continue
   offers=p.get('offers') or {}; offers=offers[0] if isinstance(offers,list) and offers else offers
   if not isinstance(offers,dict): offers={}
   imgs=p.get('image',[]); imgs=imgs if isinstance(imgs,list) else [imgs]
   imgs=[urljoin(url,i if isinstance(i,str) else i.get('url','')) for i in imgs if isinstance(i,str) or isinstance(i,dict)]
   brand=p.get('brand',''); brand=brand.get('name','') if isinstance(brand,dict) else brand
   out.append(dict(name=p['name'],sku=p.get('sku',''),description=BeautifulSoup(str(p.get('description','')),'html.parser').get_text(' ',strip=True),price=offers.get('price',offers.get('lowPrice','')),currency=offers.get('priceCurrency',''),availability=str(offers.get('availability','')).split('/')[-1],brand=brand,category=p.get('category',''),source_url=urljoin(url,p.get('url') or url),image_urls=imgs))
 if not out:
  def meta(k):
   el=soup.find('meta',attrs={'property':k}); return el.get('content','') if el else ''
  if meta('og:type') in ('product','product.item') or meta('product:price:amount'):
   out.append(dict(name=meta('og:title'),sku='',description=meta('og:description'),price=meta('product:price:amount'),currency=meta('product:price:currency'),availability='',brand='',category='',source_url=url,image_urls=[urljoin(url,meta('og:image'))] if meta('og:image') else []))
 return out,soup

def run(job,url,max_pages):
 folder=ROOT/job; folder.mkdir(parents=True,exist_ok=True); products=[]; errors=[]; seen=set(); keys=set(); robots={}; queue=deque([url]); host=urlsplit(url).hostname
 def save(status):
  temp=folder/'status.tmp'; temp.write_text(json.dumps(dict(status=status,pages=len(seen),products=products,errors=errors)),encoding='utf-8'); temp.replace(folder/'status.json')
 def allowed(u):
  p=urlsplit(u); origin=f'{p.scheme}://{p.netloc}'
  if origin not in robots:
   rp=RobotFileParser(); rp.set_url(origin+'/robots.txt')
   try: b,_,_=fetch(rp.url); rp.parse(b.decode(errors='replace').splitlines())
   except requests.HTTPError as e:
    if e.response.status_code==404: rp.parse([])
    else: rp.disallow_all=True
   except Exception: rp.disallow_all=True
   robots[origin]=rp
  return robots[origin].can_fetch(AGENT,u)
 try:
  validate(url); save('running')
  while queue and len(seen)<max_pages:
   u=queue.popleft().split('#')[0]
   if u in seen or urlsplit(u).hostname!=host: continue
   seen.add(u)
   try:
    if not allowed(u): continue
    time.sleep(0.5); html,final,ct=fetch(u)
    if urlsplit(final).hostname!=host: continue
    items,soup=extract(html,final)
    for p in items:
     key=(p['source_url'],p['sku'],p['name'])
     if key in keys or not p['name']: continue
     keys.add(key); p['images']=[]
     for img in p['image_urls'][:20]:
      try:
       if not allowed(img): continue
       b,_,ct=fetch(img); ext={'image/jpeg':'jpg','image/png':'png','image/webp':'webp','image/gif':'gif'}.get(ct.split(';')[0])
       if not ext: continue
       from PIL import Image
       Image.open(io.BytesIO(b)).verify()
       name='images/'+hashlib.sha256(b).hexdigest()+'.'+ext; (folder/'images').mkdir(exist_ok=True); (folder/name).write_bytes(b); p['images'].append(name)
      except Exception as e: errors.append(str(e)[:200])
     products.append(p)
    links=[]
    for a in soup.select('a[href]'):
     link=urljoin(final,a['href']).split('#')[0]; parts=urlsplit(link)
     if parts.scheme in ('http','https') and parts.hostname==host and link not in seen and not re.search(r'cart|checkout|logout|account|\\.(pdf|jpg|png|zip)$',parts.path,re.I): links.append(link)
    for link in sorted(set(links),key=lambda x: not bool(re.search(r'product|shop|collection|category|page=',x,re.I)))[:500]:
     if len(queue)<10000: queue.append(link)
   except Exception as e: errors.append(str(e)[:200])
   save('running')
  export(folder,products); save('completed')
 except Exception as e: errors.append(str(e)); save('failed')

def export(folder,products):
 fields=['name','sku','description','price','currency','availability','brand','category','source_url','image_urls','images']
 def safe(v):
  v=';'.join(map(str,v)) if isinstance(v,list) else str(v or '')
  return "'"+v if v.lstrip().startswith(('=','+','-','@')) else v
 with (folder/'products.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows([{k:safe(p.get(k)) for k in fields} for p in products])
 (folder/'products.json').write_text(json.dumps(products,ensure_ascii=False,indent=2),encoding='utf-8')
 for filename, columns in [('woocommerce.csv',{'Name':'name','SKU':'sku','Description':'description','Regular price':'price','Categories':'category','Images':'image_urls'}),('shopify.csv',{'Title':'name','Body (HTML)':'description','Vendor':'brand','Variant SKU':'sku','Variant Price':'price','Image Src':'image_urls'})]:
  with (folder/filename).open('w',encoding='utf-8-sig',newline='') as f:
   w=csv.DictWriter(f,fieldnames=list(columns)); w.writeheader()
   for p in products:
    row={k:safe(p.get(v)) for k,v in columns.items()}
    if filename=='woocommerce.csv': row['Images']=', '.join(p.get('image_urls',[]))
    else: row['Image Src']=next(iter(p.get('image_urls',[])),'')
    w.writerow(row)
 with zipfile.ZipFile(folder/'export.zip' ,'w',zipfile.ZIP_DEFLATED) as z:
  for name in ['products.csv','products.json','woocommerce.csv','shopify.csv']: z.write(folder/name,name)
  for p in (folder/'images').glob('*'): z.write(p,str(p.relative_to(folder)))
