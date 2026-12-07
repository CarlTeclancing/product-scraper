import unittest,tempfile,csv,zipfile
from pathlib import Path
from engine import extract,export,validate
class Tests(unittest.TestCase):
 def test_product(self):
  p,_=extract('<script type="application/ld+json">{"@type":"Product","name":"Test","image":"/a.jpg","offers":{"price":12,"priceCurrency":"USD"}}</script>','https://example.com/p'); self.assertEqual(p[0]['price'],12);self.assertEqual(p[0]['image_urls'],['https://example.com/a.jpg'])
 def test_export(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);export(p,[{'name':'=1+1','images':[]}]);self.assertIn('products.csv',zipfile.ZipFile(p/'export.zip').namelist());self.assertIn("'=1+1",(p/'products.csv').read_text())
 def test_private(self):
  with self.assertRaises(ValueError):validate('http://127.0.0.1')
if __name__=='__main__':unittest.main()
