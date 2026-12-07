"""The guide of the repository (docs/guide), as tools/build_guide_site.py makes it: that it builds and every link holds, that it has the
pages a player needs, that nothing in it points anywhere but to the site and to the project, and that its pictures are what their
record says: made with a simulated pedal, light, each with its words. Offline; no browser, and nothing here is a test of a pedal."""
from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build_guide_site as guide  # noqa: E402
from build_guide_site_test import Tags  # noqa: E402

GUIDE = ROOT / 'docs/guide'
PAGES = 'https://danmigdev.github.io/bosun-midi-captain/'          # where .github/workflows/guide.yml puts the guide
# A picture that the tool only copies says what it is instead: the stand is a drawing from the project's CAD preview.
NOT_OF_THE_APP = {'stand.png': 'CAD preview'}


class TheGuideOfTheRepository(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files, cls.report = guide.render(GUIDE)
        cls.pages = {name: data.decode('utf-8') for name, data in cls.files.items() if name.endswith('.html')}
        cls.nav = json.loads((GUIDE / 'nav.json').read_text(encoding='utf-8'))

    def test_it_builds_and_every_link_holds(self):
        self.assertEqual(guide.check(self.files), [])
        self.assertEqual(self.report['pages'], len(self.pages))

    def test_every_page_says_which_bosun_it_is_for(self):
        release = json.loads((ROOT / 'editor/package.json').read_text(encoding='utf-8'))['version']
        self.assertEqual(self.nav['edition'], f'For Bosun {release}',
                         'docs/guide/nav.json names another release than editor/package.json: tools/bump-version.ps1 writes both')
        self.assertEqual(self.nav['edition_short'], release)
        for name, text in self.pages.items():
            top = text[text.index('<header'):text.index('</header>')]
            self.assertIn(f'<span class="edition-tag">{release}</span>', top, name)
            self.assertIn(f'<p class="edition">For Bosun {release}</p>', text, name)
        # tools/bump-version.ps1 rewrites nav.json with whatever PowerShell runs it: plain letters survive every one of them
        self.assertTrue((GUIDE / 'nav.json').read_bytes().isascii())

    def test_the_documents_that_point_to_the_guide_point_to_pages_it_has(self):
        """The guide is read at one address. The README names it, and a page it names is a page of the guide; the guide itself
        does not name the address it is read at."""
        text = (ROOT / 'README.md').read_text(encoding='utf-8')
        found = [u.rstrip('.,;>)') for u in guide.URL.findall(text) if 'github.io' in u]
        self.assertTrue(found, 'the README does not point to the guide')
        parsers = {}
        for url in found:
            self.assertTrue(url.startswith(PAGES), url)
            path, _, anchor = url[len(PAGES):].partition('#')
            path = path or 'index.html'
            self.assertIn(path, self.pages, url)
            if anchor:
                parser = parsers.setdefault(path, guide.Links())
                if not parser.ids:
                    parser.feed(self.pages[path])
                self.assertIn(anchor, parser.ids, url)
        for name, data in self.files.items():
            if name.endswith(('.html', '.css', '.js')):
                self.assertNotIn(b'github.io', data, name)

    def test_it_has_what_a_player_needs(self):
        for page in ('index', 'choose-your-setup', 'install', 'first-profile', 'the-app', 'profiles', 'patches', 'starter-layout', 'footswitches',
                     'quick-setup', 'banks',
                     'expression-pedals', 'captain-screen', 'setlists', 'stage', 'stage-banks', 'stage-tuner', 'stage-morph', 'stage-appearance',
                     'connections', 'raspberry-pi', 'pi-wireless', 'android', 'backup', 'updating', 'mini6', 'kemper-profiler', 'troubleshooting',
                     'tested', 'stand', 'about'):
            self.assertIn(page + '.html', self.pages)
        first = self.pages['install.html']
        first = first[first.index('<article>'):]
        order = [first.index(words) for words in ('Extract the whole ZIP', 'straight to the computer', 'Install Bosun firmware', 'saves the whole Captain',
                                                  'Bosun installed', 'The pedal has Bosun now', 'first-profile.html')]
        self.assertEqual(order, sorted(order))                                           # from the download to the pedal that has Bosun

    def test_what_is_experimental_is_said_to_be(self):
        """Kemper Head, Rack and Stage and the Mini 6 are not tried on hardware: wherever the guide sends a reader to them, it says so."""
        for page, words in (('index.html', 'supported experimentally'), ('mini6.html', 'not tried on a real one'), ('mini6.html', 'Nothing about the Mini 6 was tried on a real pedal'),
                            ('kemper-profiler.html', 'was not tried on a real Head, Rack or Stage yet'), ('kemper-profiler.html', 'No Head, Rack or Stage was connected'),
                            ('tested.html', 'Experimental. Not tried on a real pedal.'), ('tested.html', 'The test on hardware is pending'),
                            ('choose-your-setup.html', 'Support for Head, Rack and Stage is experimental'), ('stand.html', 'was not tried yet'),
                            ('stage-morph.html', 'Morph with a real Kemper, from end to end, was not tried yet'), ('install.html', 'Not tried.')):
            self.assertIn(words, self.pages[page], page)
        for name, text in self.pages.items():                                            # a check of the pictures is never called a test of the thing
            for claim in ('tested on a real pedal', 'verified on hardware', 'hardware-verified'):
                self.assertNotIn(claim, text, name)

    def test_nothing_points_outside_but_to_the_project(self):
        seen = set()
        for name, data in self.files.items():
            if name.endswith(('.html', '.css', '.js', '.json')):
                seen |= set(guide.URL.findall(data.decode('utf-8')))
        self.assertTrue(seen)
        self.assertEqual(sorted(u for u in seen if not guide.allowed(u.rstrip('.,;'))), [])
        for name, text in self.pages.items():
            page = Tags(text)
            self.assertEqual([a.get('src') for a in page.all('script')], [guide.relative('assets/site.js', name)], name)
            self.assertEqual([a.get('href') for a in page.all('link')], [guide.relative('assets/site.css', name)], name)
            self.assertEqual([t for t, _ in page.tags if t in ('iframe', 'video', 'audio', 'embed', 'object', 'style')], [], name)
            self.assertFalse([a for _, a in page.tags if any(k.startswith('on') for k in a)], name)             # no script in the pages themselves

    def test_every_page_can_be_read_and_reached(self):
        names = [p if isinstance(p, str) else p['page'] for s in self.nav['sections'] for p in s['pages']]
        self.assertEqual(sorted(n + '.html' for n in names), sorted(self.pages))
        for name, text in self.pages.items():
            page = Tags(text)
            self.assertEqual(page.all('html')[0].get('lang'), 'en', name)
            self.assertEqual(len(page.all('h1')), 1, name)
            self.assertEqual(len(page.all('main', id='content')), 1, name)
            self.assertEqual(page.all('a', class_='skip')[0]['href'], '#content', name)
            self.assertTrue(page.all('meta', name='viewport'), name)
            self.assertTrue(page.all('meta', name='description')[0]['content'], name)
            self.assertTrue(page.text('title')[0], name)
            self.assertEqual(len([a for a in page.all('a') if a.get('aria-current') == 'page']), 1, name)
            self.assertTrue(all(a.get('alt', '').strip() for a in page.all('img')), name)
            self.assertTrue(page.all('label', for_='search-field'), name)
            reachable = {a['href'].split('#')[0] for a in page.all('a') if a.get('href', '').endswith('.html')}
            self.assertTrue(set(self.pages) <= reachable, name)                           # the navigation leads everywhere from everywhere

    def test_the_pictures_are_what_their_record_says(self):
        record = json.loads((GUIDE / 'images/pictures.json').read_text(encoding='utf-8'))
        self.assertEqual((record['kind'], record['device_io'], record['hardware_test'], record['made_from']['pedal']),
                         ('bosun-guide-pictures', False, False, 'simulated'))
        there = {p.name: p for p in (GUIDE / 'images').iterdir() if p.suffix != '.json'}
        self.assertEqual(sorted(record['files']), sorted(there))
        for name, path in there.items():
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), record['files'][name]['sha256'], name)
        self.assertEqual(self.report['pictures'] + 2 * self.report['animations'], len(there))
        self.assertEqual(sorted(record['made_from'].get('copied', {})), sorted(NOT_OF_THE_APP))

    def test_an_animation_is_light_and_has_its_still_picture_and_its_words(self):
        moving = sorted(p for p in (GUIDE / 'images').glob('*.gif'))
        self.assertTrue(moving)
        for path in moving:
            self.assertLessEqual(path.stat().st_size, 300_000, path.name)
            self.assertEqual(tuple(guide.picture_size(path.read_bytes(), path.name)), tuple(guide.picture_size(path.with_suffix('.png').read_bytes(), path.name)))
        for name, text in self.pages.items():
            page = Tags(text)
            for frame in page.all('a', class_='anim-frame'):
                self.assertTrue(frame['href'].endswith('.gif') and frame['data-still'].endswith('.png'), name)
            stills = [a['src'] for a in page.all('img')]
            self.assertFalse([s for s in stills if s.endswith('.gif')], name)             # nothing moves before it is asked for
        self.assertLess(sum(len(d) for d in self.files.values()), 4_000_000)

    def test_every_picture_says_what_it_is(self):
        """A picture of the App says that its pedal is simulated; the one picture that is not of the App says what it is instead."""
        for name, text in self.pages.items():
            page = Tags(text)
            figures = [a for a in page.all('figure') if a.get('class') != 'to-be-made']
            captions = page.text('figcaption')
            self.assertEqual(len(captions), len(figures), name)
            sources = [a['src'].rsplit('/', 1)[-1] for a in page.all('img')]
            self.assertEqual(len(sources), len(captions), name)
            for source, caption in zip(sources, captions):
                wanted = NOT_OF_THE_APP.get(source, 'simulated')
                self.assertIn(wanted.lower(), caption.lower(), f'{name}: {source}: {caption}')

    def test_what_is_still_to_be_made_is_seen_in_the_page(self):
        to_be_made = self.report['to_be_made']
        self.assertEqual(sum(text.count('class="to-be-made"') for text in self.pages.values()), len(to_be_made))
        for entry in to_be_made:
            self.assertIn(entry['kind'], self.pages[entry['page'] + '.html'])


if __name__ == '__main__':
    unittest.main()
