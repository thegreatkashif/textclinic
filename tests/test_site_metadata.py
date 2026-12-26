"""Check the public playground's discovery metadata and generated HTML."""
from html.parser import HTMLParser
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET


DOCS = Path(__file__).resolve().parents[1] / "docs"
HOME = "https://thegreatkashif.github.io/textclinic/"


class HeadParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = {}
        self.canonical = None
        self.in_title = False
        self.title = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            key = attrs.get("name") or attrs.get("property")
            if key:
                self.tags[key] = attrs.get("content")
        elif tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs.get("href")
        elif tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


class SiteMetadataTests(unittest.TestCase):
    def test_metadata_and_sitemap(self):
        html = (DOCS / "index.html").read_text(encoding="utf-8")
        page = HeadParser()
        page.feed(html)
        self.assertIn("TextClinic", page.title)
        self.assertIn("Mohammad Kashif Rather", page.title)
        self.assertEqual(page.tags["author"], "Mohammad Kashif Rather")
        self.assertIn("Created by Mohammad Kashif Rather", html)
        self.assertEqual(page.canonical, HOME)
        self.assertEqual(page.tags["og:url"], HOME)
        self.assertTrue(page.tags["description"])
        self.assertNotIn("noindex", page.tags.get("robots", ""))
        root = ET.parse(DOCS / "sitemap.xml").getroot()
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        self.assertEqual([e.text for e in root.findall("s:url/s:loc", ns)], [HOME])

    def test_generated_page_matches_template(self):
        template = (DOCS / "index.template.html").read_text(encoding="utf-8")
        engine = (DOCS / "engine.js").read_text(encoding="utf-8")
        rendered = (DOCS / "index.html").read_text(encoding="utf-8")
        self.assertEqual(template.replace("/* ENGINE */", engine), rendered)


if __name__ == "__main__":
    unittest.main()
