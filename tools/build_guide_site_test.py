"""The guide's site (tools/build_guide_site.py), with a small guide made here: its Markdown, the navigation, the links it looks
up, the search index, the same bytes from the same sources, and that nothing in it points anywhere but to the site itself and to
the project on GitHub. Then the site's one style sheet and one script (docs/guide/assets): colours that can be read, and a script
that keeps nothing and asks no one. The pages of the repository's guide are in tools/guide_pages_test.py. Offline; no browser."""
from __future__ import annotations

import hashlib
import json
import re
import struct
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build_guide_site as guide  # noqa: E402

GUIDE = ROOT / 'docs/guide'
PNG = b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>IIBBBBB', 640, 400, 8, 2, 0, 0, 0) + b'\0\0\0\0'
GIF = b'GIF89a' + struct.pack('<HH', 320, 200) + b'\x00\x00\x00;'
NAV = {'title': 'Test guide', 'edition': 'For a test', 'edition_short': 'test 1', 'about': 'About the test.', 'sections': [
    {'title': 'Start', 'pages': [{'page': 'index', 'label': 'Welcome'}, 'first']},
    {'title': 'More', 'pages': ['second', {'page': 'third', 'label': 'Third page'}]}]}
PAGES = {
    'index': '# The test guide\n\nThe way in.\n\n::: contents\n:::\n',
    'first': ('# First things\n\nWhat comes first, with a [link](second.md#deep-part) and one [out](https://github.com/danmigdev/bosun-midi-captain/issues).\n\n'
              '## One\n\nApples and pears.\n\n## Two\n\n![A picture of the thing](images/thing.png "The thing, simulated.")\n\n'
              '## Three\n\n### Inside three\n\nQuinces.\n'),
    'second': '# Second things\n\nMore of it.\n\n## Deep part\n\n![The thing moving](images/moves.gif "It moves.")\n\nBack to [the start](index.md).\n',
    'third': '# Third things\n\nThe last.\n\n::: picture-to-be-made\nThe thing from behind.\n:::\n',
}


def source(folder, pages=None, nav=None, pictures=('thing.png', 'moves.gif', 'moves.png')):
    """A small guide in a folder: its navigation, its pages, a style, a script and its pictures."""
    folder = Path(folder)
    (folder / 'assets').mkdir(parents=True)
    (folder / 'images').mkdir()
    (folder / 'nav.json').write_text(json.dumps(nav or NAV), encoding='utf-8')
    for name, text in (pages or PAGES).items():
        (folder / f'{name}.md').write_text(text, encoding='utf-8')
    (folder / 'assets/site.css').write_text('body { margin: 0; }\n', encoding='utf-8')
    (folder / 'assets/site.js').write_text('document.documentElement.className = "js";\n', encoding='utf-8')
    for name in pictures:
        (folder / 'images' / name).write_bytes(GIF if name.endswith('.gif') else PNG)
    return folder


class Tags(HTMLParser):
    """Every tag of a page with its attributes, and the text inside the tags that are asked for."""

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.tags, self.open, self.texts = [], [], []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        self.open.append([tag, dict(attrs), ''])

    def handle_endtag(self, tag):
        for k in range(len(self.open) - 1, -1, -1):
            if self.open[k][0] == tag:
                self.texts.append(tuple(self.open.pop(k)))
                break

    def handle_data(self, data):
        for entry in self.open:
            entry[2] += data

    def all(self, tag, **attrs):
        return [a for t, a in self.tags if t == tag and all(a.get(k.rstrip('_')) == v for k, v in attrs.items())]

    def text(self, tag, **attrs):
        return [' '.join(x.split()) for t, a, x in self.texts if t == tag and all(a.get(k.rstrip('_')) == v for k, v in attrs.items())]


class TheMarkdown(unittest.TestCase):
    def html(self, text, **more):
        return guide.Markdown(**more).convert(text)

    def test_headings_get_anchors_and_a_second_one_of_the_same_name_another(self):
        md = guide.Markdown()
        out = md.convert('## USB audio\n\n## What was tried, and what was not\n\n## USB audio\n\n### Named {#own-name}\n')
        self.assertIn('<h2 id="usb-audio">USB audio</h2>', out)
        self.assertIn('<h2 id="what-was-tried-and-what-was-not">', out)
        self.assertIn('<h2 id="usb-audio-2">', out)
        self.assertIn('<h3 id="own-name">Named</h3>', out)
        self.assertEqual([h[1] for h in md.headings], ['usb-audio', 'what-was-tried-and-what-was-not', 'usb-audio-2', 'own-name'])

    def test_inline(self):
        self.assertEqual(self.html('**Save to pedal** keeps *it*, `Ctrl+S` too.'),
                         '<p><strong>Save to pedal</strong> keeps <em>it</em>, <code>Ctrl+S</code> too.</p>')
        self.assertEqual(self.html('A+B, 2 * 3 and a < b & c'), '<p>A+B, 2 * 3 and a &lt; b &amp; c</p>')
        self.assertEqual(self.html('*one **two** three*'), '<p><em>one <strong>two</strong> three</em></p>')
        self.assertEqual(self.html('`%APPDATA%\\com.bosun.app` and \\*not\\*'), '<p><code>%APPDATA%\\com.bosun.app</code> and *not*</p>')
        self.assertEqual(self.html('`<script>`'), '<p><code>&lt;script&gt;</code></p>')
        self.assertEqual(self.html('[x](a.md) [**y**](#z)', link=lambda url: url.replace('.md', '.html')), '<p><a href="a.html">x</a> <a href="#z"><strong>y</strong></a></p>')

    def test_what_is_written_is_never_markup(self):
        out = self.html('<img src=x onerror=alert(1)> and <script>alert(1)</script>')
        self.assertNotIn('<img', out)
        self.assertNotIn('<script', out)

    def test_lists(self):
        out = self.html('1. One\n2. Two\n   - inside\n   - again\n3. Three\n\nAfter.')
        self.assertEqual(out, '<ol>\n<li>One</li>\n<li>Two\n<ul>\n<li>inside</li>\n<li>again</li>\n</ul></li>\n<li>Three</li>\n</ol>\n<p>After.</p>')
        self.assertIn('<ol start="4">', self.html('4. Four\n5. Five'))
        loose = self.html('- One\n\n  More of one.\n\n- Two')
        self.assertIn('<li><p>One</p>\n<p>More of one.</p></li>', loose)
        self.assertEqual(self.html('- a\n- b\n\nText\n\n- c').count('<ul>'), 2)

    def test_tables(self):
        out = self.html('| Do | What |\n|---|---|\n| A \\| B | **x** |\n| C |\n')
        self.assertIn('<th scope="col">Do</th><th scope="col">What</th>', out)
        self.assertIn('<td>A | B</td><td><strong>x</strong></td>', out)
        self.assertIn('<td>C</td><td></td>', out)
        self.assertIn('tabindex="0"', out)                       # it can be scrolled with the keys on a narrow screen
        self.assertNotIn('<thead>', self.html('| | |\n|---|---|\n| a | b |'))

    def test_code_and_quotes_and_rules(self):
        self.assertEqual(self.html('```text\na < b\n  **c**\n```'), '<pre><code>a &lt; b\n  **c**</code></pre>')
        self.assertEqual(self.html('> said\n> so'), '<blockquote><p>said so</p></blockquote>')
        self.assertEqual(self.html('a\n\n---\n\nb'), '<p>a</p>\n<hr>\n<p>b</p>')
        with self.assertRaises(guide.GuideError):
            self.html('```\nnever closed')

    def test_boxes(self):
        self.assertEqual(self.html('::: warning\nMind **this**.\n:::'),
                         '<div class="note note-warning" role="note">\n<p class="note-label">Warning</p>\n<p>Mind <strong>this</strong>.</p>\n</div>')
        self.assertIn('<p class="note-label">Keep the copies</p>', self.html('::: note Keep the copies\nThem.\n:::'))
        self.assertIn('note-tried', self.html('::: tried\nOne pedal.\n:::'))
        with self.assertRaises(guide.GuideError):
            self.html('::: danger\nx\n:::')
        with self.assertRaises(guide.GuideError):
            self.html('::: note\nnever closed')

    def test_a_picture_to_be_made_is_seen_and_counted(self):
        md = guide.Markdown()
        out = md.convert('::: picture-to-be-made\nThe menu of the connection.\n:::\n\n::: animation-to-be-made\nLearn.\n:::')
        self.assertIn('<p class="to-be-made-label">Picture to be made</p><p>The menu of the connection.</p>', out)
        self.assertIn('Animation to be made', out)
        self.assertEqual(md.to_be_made, [('Picture to be made', 'The menu of the connection.'), ('Animation to be made', 'Learn.')])
        with self.assertRaises(guide.GuideError):
            guide.Markdown().convert('::: picture-to-be-made\n:::')

    def test_figures(self):
        sized = lambda src: ('P/' + src, 640, 400)
        out = self.html('![The editor](images/editor.png "With a simulated pedal.")', picture=sized)
        self.assertEqual(out, '<figure>\n<a class="zoom" href="P/images/editor.png"><img src="P/images/editor.png" alt="The editor" width="640" height="400" loading="lazy"></a>\n'
                              '<figcaption>With a simulated pedal.</figcaption>\n</figure>')
        moving = self.html('![Three steps](images/steps.gif "Steps.")', picture=sized)
        self.assertIn('<img src="P/images/steps.png" alt="Three steps"', moving)          # still until it is asked for
        self.assertIn('href="P/images/steps.gif"', moving)                                 # without the script it is a link
        self.assertIn('data-still="P/images/steps.png" data-moving="P/images/steps.gif"', moving)
        self.assertIn('Play the animation', moving)
        with self.assertRaises(guide.GuideError):
            self.html('![](images/editor.png)', picture=sized)                             # no words for those who do not see it
        with self.assertRaises(guide.GuideError):
            self.html('Text with ![a picture](x.png) inside.', picture=sized)

    def test_the_size_of_a_picture_is_read_from_its_header(self):
        self.assertEqual(tuple(guide.picture_size(PNG, 'x.png')), (640, 400))
        self.assertEqual(tuple(guide.picture_size(GIF, 'x.gif')), (320, 200))
        with self.assertRaises(guide.GuideError):
            guide.picture_size(b'not a picture', 'x.png')


class ASmallGuide(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def rendered(self, **more):
        self.made = getattr(self, 'made', 0) + 1
        return guide.render(source(self.folder / f'guide-{self.made}', **more))

    def fails(self, words, **more):
        with self.assertRaises(guide.GuideError) as caught:
            self.rendered(**more)
        self.assertIn(words, str(caught.exception))

    # -- navigation --------------------------------------------------------------------------------------------------------
    def test_every_page_has_the_whole_navigation_and_knows_where_it_is(self):
        files, report = self.rendered()
        self.assertEqual(report['pages'], 4)
        for name in ('index', 'first', 'second', 'third'):
            page = Tags(files[f'{name}.html'].decode('utf-8'))
            nav = [a for a in page.all('a') if a.get('href') in ('index.html', 'first.html', 'second.html', 'third.html') and 'class' not in a]
            links = [a['href'] for a in nav][:4]
            self.assertEqual(links, ['index.html', 'first.html', 'second.html', 'third.html'], name)
            self.assertEqual([a['href'] for a in page.all('a') if a.get('aria-current') == 'page'], [f'{name}.html'])
            text = files[f'{name}.html'].decode('utf-8')
            self.assertLess(text.index('<h2>Start</h2>'), text.index('<h2>More</h2>'))
            self.assertIn('<p class="edition">For a test</p>', text)
            self.assertIn('<span class="edition-tag">test 1</span>', text[text.index('<header'):text.index('</header>')])      # in the bar at the top, on every page
            self.assertIn('>Third page</a>', text)                # the label of nav.json, not the page's title
            self.assertIn('>First things</a>', text)              # and the title where there is no label

    def test_the_page_before_and_the_next(self):
        files, _ = self.rendered()
        step = lambda name, cls: [a['href'] for a in Tags(files[f'{name}.html'].decode('utf-8')).all('a', class_=cls)]
        self.assertEqual([step('index', 'prev'), step('index', 'next')], [[], ['first.html']])
        self.assertEqual([step('first', 'prev'), step('first', 'next')], [['index.html'], ['second.html']])
        self.assertEqual([step('second', 'prev'), step('second', 'next')], [['first.html'], ['third.html']])
        self.assertEqual([step('third', 'prev'), step('third', 'next')], [['second.html'], []])

    def test_a_long_page_has_its_contents_and_a_short_one_none(self):
        files, _ = self.rendered()
        first, second = files['first.html'].decode('utf-8'), files['second.html'].decode('utf-8')
        toc = first[first.index('<nav class="toc"'):first.index('</nav>', first.index('<nav class="toc"'))]
        self.assertEqual(re.findall(r'href="(#[^"]+)"', toc), ['#one', '#two', '#three', '#inside-three'])
        self.assertIn('<li><a href="#three">Three</a><ul><li><a href="#inside-three">Inside three</a></li></ul></li>', toc)
        self.assertIn('class="page with-toc"', first)
        self.assertNotIn('<nav class="toc"', second)

    def test_the_first_page_lists_every_other_page_with_what_it_is_for(self):
        files, _ = self.rendered()
        index = files['index.html'].decode('utf-8')
        contents = index[index.index('<div class="contents">'):]
        self.assertIn('<a href="first.html">First things</a> <span>What comes first, with a link and one out.</span>', contents)
        self.assertIn('<a href="third.html">Third page</a> <span>The last.</span>', contents)

    def test_a_page_in_a_folder_finds_its_way(self):
        nav = {'title': 'T', 'sections': [{'title': 'S', 'pages': ['index', 'deep/inside']}]}
        guide_folder = source(self.folder / 'guide', pages={'index': '# T\n\n[In](deep/inside.md)\n'}, nav={'title': 'T', 'sections': [{'title': 'S', 'pages': ['index']}]}, pictures=('thing.png',))
        (guide_folder / 'deep').mkdir()
        (guide_folder / 'deep/inside.md').write_text('# Inside\n\n[Out](../index.md)\n\n![It](../images/thing.png "Simulated.")\n', encoding='utf-8')
        (guide_folder / 'nav.json').write_text(json.dumps(nav), encoding='utf-8')
        files, _ = guide.render(guide_folder)
        inside = files['deep/inside.html'].decode('utf-8')
        for wanted in ('href="../assets/site.css"', 'src="../assets/site.js"', 'href="../index.html"', 'src="../images/thing.png"', 'data-root="../"'):
            self.assertIn(wanted, inside)
        self.assertIn('href="deep/inside.html"', files['index.html'].decode('utf-8'))
        self.assertEqual(guide.check(files), [])

    def test_the_pages_and_the_navigation_are_the_same(self):
        self.fails('nav.json names ghost', nav={'title': 'T', 'sections': [{'title': 'S', 'pages': ['index', 'first', 'second', 'third', 'ghost']}]})
        self.fails('pages that nav.json does not name: third', nav={'title': 'T', 'sections': [{'title': 'S', 'pages': ['index', 'first', 'second']}]})
        self.fails('names first twice', nav={'title': 'T', 'sections': [{'title': 'S', 'pages': ['index', 'first', 'first', 'second', 'third']}]})
        self.fails('the first page of nav.json is index', nav={'title': 'T', 'sections': [{'title': 'S', 'pages': ['first', 'index', 'second', 'third']}]})
        self.fails('starts with its title', pages={**PAGES, 'third': 'No title here.\n'})

    # -- links -------------------------------------------------------------------------------------------------------------
    def test_links_between_pages_keep_their_anchors(self):
        files, _ = self.rendered()
        self.assertIn('<a href="second.html#deep-part">link</a>', files['first.html'].decode('utf-8'))
        self.assertIn('<a href="index.html">the start</a>', files['second.html'].decode('utf-8'))
        self.assertIn('<a href="https://github.com/danmigdev/bosun-midi-captain/issues" rel="noopener">out</a>', files['first.html'].decode('utf-8'))
        self.assertEqual(guide.check(files), [])

    def test_a_link_to_nothing_stops_the_build(self):
        self.fails('first.md links to nowhere.md, which is not a page of the guide', pages={**PAGES, 'first': '# First\n\n[x](nowhere.md)\n'})

    def test_a_link_out_of_the_guide_stops_the_build(self):
        for target in ('../MANUAL.md', '../../README.md', '/etc/passwd.md'):
            with self.subTest(target):
                with tempfile.TemporaryDirectory() as temp:
                    with self.assertRaises(guide.GuideError):
                        guide.render(source(Path(temp) / 'guide', pages={**PAGES, 'third': f'# Third\n\n[x]({target})\n'}))

    def test_only_the_project_is_linked_to_outside(self):
        for url in ('https://example.com/', 'http://github.com/danmigdev/bosun-midi-captain', 'https://github.com/danmigdev/bosun-midi-captain-old', 'https://github.com/someone/else',
                    '//cdn.example.com/x.js', 'mailto:someone@example.com', 'javascript:alert(1)', 'https://www.kemper-amps.com', 'https://paintaudio.com/pages/surports'):
            with self.subTest(url):
                self.assertFalse(guide.allowed(url))
                with tempfile.TemporaryDirectory() as temp:
                    with self.assertRaises(guide.GuideError) as caught:
                        guide.render(source(Path(temp) / 'guide', pages={**PAGES, 'third': f'# Third\n\n[x]({url})\n'}))
                    self.assertIn('only https://github.com/danmigdev/bosun-midi-captain is linked to', str(caught.exception))
        for url in ('https://github.com/danmigdev/bosun-midi-captain', 'https://github.com/danmigdev/bosun-midi-captain/releases', 'https://github.com/danmigdev/bosun-midi-captain/issues/new/choose',
                    'https://github.com/danmigdev/bosun-midi-captain#for-developers', 'https://github.com/danmigdev/bosun-midi-captain/blob/main/docs/releases/0.8.8.md'):
            self.assertTrue(guide.allowed(url), url)

    def test_an_anchor_that_is_not_there_stops_the_build_and_nothing_is_written(self):
        folder = source(self.folder / 'guide', pages={**PAGES, 'third': '# Third\n\n[x](second.md#no-such-part) and [y](#nor-this)\n'})
        problems = guide.check(guide.render(folder)[0])
        self.assertEqual(problems, ['third.html: the href of <a> second.html#no-such-part has no such anchor', 'third.html: the href of <a> #nor-this has no such anchor'])
        with self.assertRaises(guide.GuideError) as caught:
            guide.build(folder, self.folder / 'site')
        self.assertIn('second.html#no-such-part has no such anchor', str(caught.exception))
        self.assertFalse((self.folder / 'site').exists())

    def test_pictures_are_there_and_are_shown(self):
        self.fails('first.md shows images/thing.png, and there is no images/thing.png', pictures=('moves.gif', 'moves.png'))
        self.fails('second.md shows images/moves.png, and there is no images/moves.png', pictures=('thing.png', 'moves.gif'))       # the still picture of the animation
        self.fails('pictures that no page shows: images/left-over.png', pictures=('thing.png', 'moves.gif', 'moves.png', 'left-over.png'))
        files, report = self.rendered()
        self.assertEqual(files['images/thing.png'], PNG)
        self.assertEqual(files['images/moves.gif'], GIF)
        self.assertEqual((report['pictures'], report['animations']), (1, 1))
        self.assertEqual(report['to_be_made'], [{'page': 'third', 'kind': 'Picture to be made', 'what': 'The thing from behind.'}])

    def test_the_check_finds_what_is_wrong_with_a_site(self):
        files, _ = self.rendered()
        good = files['third.html'].decode('utf-8')

        def with_(more):
            return guide.check({**files, 'third.html': good.replace('</article>', more + '</article>').encode('utf-8')})

        self.assertEqual(guide.check(files), [])
        self.assertEqual(with_('<a href="gone.html">x</a>'), ['third.html: the href of <a> gone.html leads to nothing'])
        self.assertEqual(with_('<a href="first.html#gone">x</a>'), ['third.html: the href of <a> first.html#gone has no such anchor'])
        self.assertEqual(with_('<img src="images/gone.png" alt="x">'), ['third.html: the src of <img> images/gone.png leads to nothing'])
        self.assertEqual(with_('<img src="images/thing.png">'), ['third.html: the picture images/thing.png has no text for those who do not see it'])
        self.assertEqual(with_('<a href="/index.html">x</a>'), ['third.html: the href of <a> /index.html starts at the root of a host; links are relative'])
        self.assertEqual(with_('<p id="content">x</p>'), ['third.html: the anchor content is there twice'])
        self.assertEqual(with_('<iframe src="first.html"></iframe>'), ['third.html: <iframe> is not used in the guide'])
        for outside in ('<script src="https://cdn.example.com/x.js"></script>', '<link rel="stylesheet" href="//fonts.example.com/css">', '<img src="http://example.com/p.gif" alt="x">',
                        '<a href="https://example.com/">x</a>', '<p>See https://example.com/page</p>'):
            with self.subTest(outside):
                self.assertTrue(any('example.com' in p for p in with_(outside)), with_(outside))
        self.assertEqual(guide.check({**files, 'assets/site.css': b'@import "https://fonts.example.com/x.css"; body { background: url(https://example.com/a.png); }'})[0],
                         "assets/site.css: the address https://example.com/a.png is not the project's")
        self.assertEqual(guide.check({**files, 'assets/site.css': b'body { background: url("gone.png"); }'}), ["assets/site.css: the style's file gone.png leads to nothing"])
        self.assertEqual(guide.check({**files, 'assets/site.js': b'fetch("https://example.com/collect");'}), ["assets/site.js: the address https://example.com/collect is not the project's"])
        missing = dict(files)
        del missing['assets/search-index.js']
        self.assertEqual(guide.check(missing), ['assets/search-index.js is missing: the search has nothing to look in'])

    # -- the search index --------------------------------------------------------------------------------------------------
    def test_the_search_index_has_every_part_of_every_page(self):
        files, report = self.rendered()
        entries = guide.index_entries(files['assets/search-index.js'])
        self.assertEqual(report['search_entries'], len(entries))
        self.assertEqual([e['u'] for e in entries], ['index.html', 'index.html', 'index.html', 'first.html', 'first.html#one', 'first.html#two', 'first.html#three',
                                                    'first.html#inside-three', 'second.html', 'second.html#deep-part', 'third.html'])
        one = next(e for e in entries if e['u'] == 'first.html#one')
        self.assertEqual(one, {'u': 'first.html#one', 'p': 'First things', 'h': 'One', 't': 'Apples and pears.'})
        self.assertIn('The thing, simulated.', next(e for e in entries if e['u'] == 'first.html#two')['t'])                   # a caption is found too
        self.assertIn('The thing from behind.', next(e for e in entries if e['u'] == 'third.html')['t'])
        self.assertTrue(all(set(e) == {'u', 'p', 'h', 't'} and '<' not in e['t'] for e in entries))
        self.assertTrue(files['assets/search-index.js'].startswith(b'window.GUIDE_SEARCH_INDEX = ['))                          # a script: a page from the file system reads it

    def test_a_search_result_that_leads_nowhere_is_found(self):
        files, _ = self.rendered()
        bad = files['assets/search-index.js'].replace(b'first.html#one', b'first.html#none')
        self.assertEqual(guide.check({**files, 'assets/search-index.js': bad}), ['index.html: the search result first.html#none has no such anchor'])

    # -- the same bytes, and the folder ------------------------------------------------------------------------------------
    def test_the_same_sources_give_the_same_bytes(self):
        one, _ = guide.render(source(self.folder / 'a'))
        two, _ = guide.render(source(self.folder / 'b'))
        self.assertEqual(one, two)
        self.assertEqual(guide.manifest(one), guide.manifest(two))
        self.assertEqual(list(json.loads(guide.manifest(one))['files']), sorted(one))

    def test_the_site_on_the_disk(self):
        folder = source(self.folder / 'guide')
        report = guide.build(folder, self.folder / 'site')
        site = self.folder / 'site'
        self.assertTrue(report['links_hold'])
        self.assertEqual(Path(report['index']), (site / 'index.html').resolve())
        files = guide.read_site(site)
        self.assertEqual(files, guide.render(folder)[0])
        self.assertEqual(guide.check(files), [])
        listed = json.loads((site / guide.MARKER).read_text(encoding='utf-8'))['files']
        self.assertEqual(listed, {name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
        # made again in the same place, without what is no longer there
        (site / 'stale.html').write_text('old', encoding='utf-8')
        guide.build(folder, site)
        self.assertFalse((site / 'stale.html').exists())
        self.assertEqual(guide.main(['--check', str(site)]), 0)
        (site / 'first.html').write_text('<a href="gone.html">x</a>', encoding='utf-8')
        self.assertEqual(guide.main(['--check', str(site)]), 1)

    def test_a_folder_that_is_not_a_site_is_left_alone(self):
        folder = source(self.folder / 'guide')
        other = self.folder / 'other'
        other.mkdir()
        (other / 'mine.txt').write_text('keep', encoding='utf-8')
        with self.assertRaises(guide.GuideError):
            guide.build(folder, other)
        self.assertEqual((other / 'mine.txt').read_text(encoding='utf-8'), 'keep')
        self.assertEqual(guide.main(['--source', str(folder), '--output', str(other)]), 1)


def contrast(a, b):
    """The contrast of two colours, as WCAG counts it."""
    def light(colour):
        parts = [int(colour[k:k + 2], 16) / 255 for k in (1, 3, 5)]
        r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class TheStyleAndTheScript(unittest.TestCase):
    """docs/guide/assets: the one style sheet and the one script of the site."""

    def test_the_script_keeps_nothing_and_asks_no_one(self):
        script = (GUIDE / 'assets/site.js').read_text(encoding='utf-8')
        for word in ('cookie', 'localStorage', 'sessionStorage', 'indexedDB', 'fetch(', 'XMLHttpRequest', 'sendBeacon', 'WebSocket', 'navigator.', 'eval('):
            self.assertNotIn(word, script)
        self.assertLess(len(script), 12_000)
        self.assertLess((GUIDE / 'assets/site.css').stat().st_size, 16_000)
        self.assertNotIn('@import', (GUIDE / 'assets/site.css').read_text(encoding='utf-8'))
        self.assertNotIn('url(', (GUIDE / 'assets/site.css').read_text(encoding='utf-8'))
        self.assertNotIn('@font-face', (GUIDE / 'assets/site.css').read_text(encoding='utf-8'))

    def test_the_colours_can_be_read_in_the_light_and_in_the_dark(self):
        style = (GUIDE / 'assets/site.css').read_text(encoding='utf-8')
        light = dict(re.findall(r'--([a-z-]+):\s*(#[0-9a-f]{6});', style[style.index(':root {'):style.index('@media (prefers-color-scheme: dark)')]))
        dark_part = style[style.index('@media (prefers-color-scheme: dark)'):]
        dark = {**light, **dict(re.findall(r'--([a-z-]+):\s*(#[0-9a-f]{6});', dark_part[:dark_part.index('*, *::before')]))}
        self.assertNotEqual(light['bg'], dark['bg'])
        for name, colours in (('light', light), ('dark', dark)):
            for front, back in (('text', 'bg'), ('text', 'surface'), ('muted', 'bg'), ('muted', 'surface'), ('accent', 'bg'), ('accent', 'surface'), ('accent-text', 'accent-bg'),
                                ('text', 'code-bg'), ('mark-text', 'mark-bg'), ('text', 'note-bg'), ('note-label', 'note-bg'), ('text', 'warning-bg'), ('warning-label', 'warning-bg'),
                                ('text', 'tried-bg'), ('tried-label', 'tried-bg'), ('accent', 'note-bg'), ('accent', 'warning-bg'), ('accent', 'tried-bg')):
                self.assertGreaterEqual(contrast(colours[front], colours[back]), 4.5, f'{name}: {front} on {back}')
            for front, back in (('focus', 'bg'), ('focus', 'surface'), ('muted', 'bg')):
                self.assertGreaterEqual(contrast(colours[front], colours[back]), 3, f'{name}: {front} on {back}')


if __name__ == '__main__':
    unittest.main()
