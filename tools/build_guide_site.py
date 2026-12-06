"""The guide: a static site made from the Markdown pages in docs/guide.

docs/guide/nav.json names the sections and their pages in order; each page is one Markdown file beside it, the pictures are in
docs/guide/images and the style and the script in docs/guide/assets. The site that comes out is plain HTML with one style sheet and
one small script: a navigation that stays, the page before and the next, a table of contents on long pages, and a search over an
index made here, which needs no server. Every link in it is relative, so it opens from the file system and from any static host.

The same sources give the same bytes: nothing of the time, the computer or the order of a folder goes into a file. After the pages
are made every link, anchor and picture is looked up, and a link out of the site that is not one of the project's own on GitHub is
refused: the build then fails and writes nothing. Standard library only. Nothing is uploaded or published by this.

Usage, from the repository root:
    python -B tools/build_guide_site.py                      # docs/guide into build/guide-site
    python -B tools/build_guide_site.py --output build/guide-site-02
    python -B tools/build_guide_site.py --placeholders       # the pictures that are still to be made
    python -B tools/build_guide_site.py --check build/guide-site
The site starts at OUTPUT/index.html.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import posixpath
import re
import shutil
import struct
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'docs/guide'
OUTPUT = ROOT / 'build/guide-site'
PROJECT = 'https://github.com/danmigdev/bosun-midi-captain'          # the only address outside the site that a page may link to
MARKER = 'guide-site.json'                                 # what says that a folder is a site made here, and may be made again
INDEX_FILE = 'assets/search-index.js'
INDEX_NAME = 'GUIDE_SEARCH_INDEX'
ASSETS = ('site.css', 'site.js')
PICTURES = ('.png', '.gif')                                 # what a page may show: their size is read from their own header
NOTES = {'note': 'Note', 'warning': 'Warning', 'tried': 'What was tried'}
TO_BE_MADE = {'picture-to-be-made': 'Picture to be made', 'animation-to-be-made': 'Animation to be made'}
INSIDE = ('a', 'strong', 'em', 'code', 'b', 'span')            # the tags inside a sentence: its words stay together
TOC_FROM = 3                                               # a page with this many sections gets a table of contents

SCHEME = re.compile(r'^[A-Za-z][A-Za-z0-9+.-]*:')
URL = re.compile(r'https?://[^\s"\'<>)\\]+')
FENCE = re.compile(r'^(`{3,})\s*([\w+-]*)\s*$')
OPEN = re.compile(r'^:::\s*([a-z][a-z-]*)\s*(.*?)\s*$')
HEADING = re.compile(r'^(#{1,4})\s+(.*?)\s*(?:\{#([a-z0-9][a-z0-9-]*)\})?\s*$')
RULE = re.compile(r'^\s*(?:-{3,}|\*{3,})\s*$')
ITEM = re.compile(r'^( {0,3})([-*]|\d{1,4}[.)])( +)(\S.*)$')
SEPARATOR = re.compile(r'^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$')
FIGURE = re.compile(r'^!\[([^\]]*)\]\(\s*(\S+?)(?:\s+"([^"]*)")?\s*\)$')
ESCAPABLE = '\\`*_{}[]()#+-.!|<>:"'


class GuideError(ValueError):
    """What is wrong with the sources or with the site, in words for the person who writes the pages."""


def require(ok, message):
    if not ok:
        raise GuideError(message)


def escape(text):
    return html.escape(text, quote=True)


def allowed(url):
    """Whether an address outside the site is one of the project's own."""
    return url == PROJECT or url.startswith((PROJECT + '/', PROJECT + '#', PROJECT + '?'))


def slug(text):
    """The anchor of a heading, as GitHub makes it: small letters and digits, the spaces as hyphens."""
    out = re.sub(r'[^a-z0-9 -]', '', text.lower()).strip().replace(' ', '-')
    return re.sub(r'-{2,}', '-', out) or 'section'


def plain(markup):
    """The words of a piece of HTML, without its tags: those inside a sentence go without a trace, the others leave a space."""
    markup = re.sub(r'</?(?:' + '|'.join(INSIDE) + r')\b[^>]*>', '', markup)
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]*>', ' ', markup))).strip()


def picture_size(data, name):
    """Width and height of a PNG or a GIF, from its own header: the page keeps the room, and nothing jumps when the picture comes."""
    if data[:8] == b'\x89PNG\r\n\x1a\n' and data[12:16] == b'IHDR':
        return struct.unpack('>II', data[16:24])
    if data[:6] in (b'GIF87a', b'GIF89a'):
        return struct.unpack('<HH', data[6:10])
    raise GuideError(f'{name}: not a PNG or a GIF')


class Markdown:
    """One page from Markdown to HTML: the part of Markdown the guide uses, and three things of its own.

    A picture alone in a paragraph is a figure, its title the caption; one whose file is a GIF is an animation, shown as a still
    picture (the PNG of the same name) until it is asked for. `::: note`, `::: warning` and `::: tried` open a box that `:::`
    closes. `::: picture-to-be-made` is the place of a picture that does not exist yet, which is seen as such in the page."""

    def __init__(self, link=lambda url: url, picture=lambda src: (src, None, None), contents=lambda: ''):
        self.link, self.picture, self.contents = link, picture, contents
        self.headings, self.used, self.to_be_made = [], {}, []

    # -- inline ----------------------------------------------------------------------------------------------------------------
    def inline(self, text):
        out, i, n = [], 0, len(text)
        while i < n:
            c = text[i]
            if c == '\\' and i + 1 < n and text[i + 1] in ESCAPABLE:
                out.append(escape(text[i + 1]))
                i += 2
            elif c == '`':
                run = len(text) - len(text[i:].lstrip('`')) - i
                end = text.find('`' * run, i + run)
                if end < 0:
                    out.append(escape(c))
                    i += 1
                else:
                    out.append('<code>' + escape(text[i + run:end].strip()) + '</code>')
                    i = end + run
            elif c == '!' and text.startswith('![', i):
                raise GuideError(f'a picture stands alone in its paragraph, not in a line of text: {text[i:i + 60]}')
            elif c == '[':
                close = self.closing(text, i, '[', ']')
                if close < 0 or not text.startswith('(', close + 1):
                    out.append(escape(c))
                    i += 1
                    continue
                end = self.closing(text, close + 1, '(', ')')
                require(end > 0, f'a link is not closed: {text[i:i + 60]}')
                target = text[close + 2:end].strip()
                require(target and ' ' not in target, f'a link without an address, or with a space in it: {text[i:end + 1]}')
                href = self.link(target)
                outside = ' rel="noopener"' if SCHEME.match(href) else ''
                out.append(f'<a href="{escape(href)}"{outside}>{self.inline(text[i + 1:close])}</a>')
                i = end + 1
            elif c == '*':
                run = 2 if text.startswith('**', i) else 1
                end = text.find('**', i + 2) if run == 2 else self.single_star(text, i + 1)
                inner = text[i + run:end] if end > 0 else ''
                if not inner or inner[0] == ' ' or inner[-1] == ' ':
                    out.append(escape(c))
                    i += 1
                else:
                    tag = 'strong' if run == 2 else 'em'
                    out.append(f'<{tag}>{self.inline(inner)}</{tag}>')
                    i = end + run
            else:
                out.append(escape(c))
                i += 1
        return ''.join(out)

    @staticmethod
    def single_star(text, start):
        """Where the * that ends an emphasis is: a ** on the way belongs to bold words inside it."""
        k = start
        while k < len(text):
            if text.startswith('**', k):
                k = text.find('**', k + 2)
                if k < 0:
                    return -1
                k += 2
            elif text[k] == '*':
                return k
            else:
                k += 1
        return -1

    @staticmethod
    def closing(text, start, opener, closer):
        depth = 0
        for k in range(start, len(text)):
            if text[k] == '\\':
                continue
            if text[k] == opener and (k == 0 or text[k - 1] != '\\'):
                depth += 1
            elif text[k] == closer and text[k - 1] != '\\':
                depth -= 1
                if depth == 0:
                    return k
        return -1

    # -- blocks ----------------------------------------------------------------------------------------------------------------
    def convert(self, text):
        return self.blocks(text.replace('\r\n', '\n').replace('\t', '    ').split('\n'))

    def heading(self, level, text, ident=None):
        ident = ident or slug(plain(self.inline(text)))
        count = self.used.get(ident, 0)
        self.used[ident] = count + 1
        if count:
            ident = f'{ident}-{count + 1}'
            require(ident not in self.used, f'two headings with the anchor {ident}')
            self.used[ident] = 1
        body = self.inline(text)
        self.headings.append((level, ident, plain(body)))
        return f'<h{level} id="{ident}">{body}</h{level}>'

    def starts_block(self, line):
        return bool(FENCE.match(line) or OPEN.match(line) or line.strip() == ':::' or HEADING.match(line) or RULE.match(line)
                    or ITEM.match(line) or line.startswith('>'))

    def blocks(self, lines, tight=False):
        out, i, n = [], 0, len(lines)
        while i < n:
            line = lines[i]
            if not line.strip():
                i += 1
                continue
            m = FENCE.match(line)
            if m:
                end = next((k for k in range(i + 1, n) if lines[k].startswith(m.group(1)) and not lines[k].strip('` ')), None)
                require(end is not None, f'a code block is not closed: {lines[i + 1] if i + 1 < n else ""}')
                out.append('<pre><code>' + escape('\n'.join(lines[i + 1:end])) + '</code></pre>')
                i = end + 1
                continue
            m = OPEN.match(line)
            if m:
                depth, end = 1, i + 1
                while end < n:
                    depth += 1 if OPEN.match(lines[end]) else -1 if lines[end].strip() == ':::' else 0
                    if not depth:
                        break
                    end += 1
                require(end < n, f'a box is not closed: {line}')
                out.append(self.box(m.group(1), m.group(2), lines[i + 1:end]))
                i = end + 1
                continue
            m = HEADING.match(line)
            if m:
                out.append(self.heading(len(m.group(1)), m.group(2), m.group(3)))
                i += 1
                continue
            if RULE.match(line):
                out.append('<hr>')
                i += 1
                continue
            if '|' in line and i + 1 < n and SEPARATOR.match(lines[i + 1]) and '|' in lines[i + 1]:
                end = i + 2
                while end < n and lines[end].strip() and '|' in lines[end]:
                    end += 1
                out.append(self.table(lines[i], lines[i + 2:end]))
                i = end
                continue
            if line.startswith('>'):
                end = i
                while end < n and lines[end].startswith('>'):
                    end += 1
                out.append('<blockquote>' + self.blocks([re.sub(r'^> ?', '', x) for x in lines[i:end]]) + '</blockquote>')
                i = end
                continue
            if ITEM.match(line):
                markup, i = self.list(lines, i)
                out.append(markup)
                continue
            end = i + 1
            while end < n and lines[end].strip() and not self.starts_block(lines[end]):
                end += 1
            text = ' '.join(x.strip() for x in lines[i:end])
            m = FIGURE.match(text)
            out.append(self.figure(*m.groups()) if m else self.inline(text) if tight else f'<p>{self.inline(text)}</p>')
            i = end
        return '\n'.join(out)

    def list(self, lines, i):
        first = ITEM.match(lines[i])
        ordered, lead, n = first.group(2)[0].isdigit(), len(first.group(1)), len(lines)
        items, loose = [], False
        while i < n:
            m = ITEM.match(lines[i])
            if not m or len(m.group(1)) != lead or m.group(2)[0].isdigit() != ordered:
                break
            indent = len(m.group(1)) + len(m.group(2)) + len(m.group(3))
            body, i = [m.group(4)], i + 1
            while i < n:
                if not lines[i].strip():
                    following = next((x for x in lines[i + 1:] if x.strip()), None)
                    if following is None or len(following) - len(following.lstrip(' ')) < indent:
                        # the list ends here, unless another item of it follows the empty line
                        again = following is not None and ITEM.match(following)
                        if again and len(again.group(1)) == lead and again.group(2)[0].isdigit() == ordered:
                            loose = True
                        break
                    loose = True
                    body.append('')
                elif len(lines[i]) - len(lines[i].lstrip(' ')) >= indent:
                    body.append(lines[i][indent:])
                else:
                    break
                i += 1
            items.append(body)
            while i < n and not lines[i].strip():
                i += 1
        tag = 'ol' if ordered else 'ul'
        start = int(first.group(2)[:-1]) if ordered else 1
        attribute = f' start="{start}"' if ordered and start != 1 else ''
        inner = '\n'.join('<li>' + self.blocks(body, tight=not loose) + '</li>' for body in items)
        return f'<{tag}{attribute}>\n{inner}\n</{tag}>', i

    @staticmethod
    def cells(line):
        line = line.strip()
        line = line[1:] if line.startswith('|') else line
        line = line[:-1] if line.endswith('|') and not line.endswith('\\|') else line
        return [c.strip().replace('\\|', '|') for c in re.split(r'(?<!\\)\|', line)]

    def table(self, head, rows):
        head = self.cells(head)
        out = ['<div class="table-wrap" role="region" aria-label="Table" tabindex="0"><table>']
        if any(head):
            out.append('<thead><tr>' + ''.join(f'<th scope="col">{self.inline(c)}</th>' for c in head) + '</tr></thead>')
        out.append('<tbody>')
        for row in rows:
            cells = (self.cells(row) + [''] * len(head))[:len(head)]
            out.append('<tr>' + ''.join(f'<td>{self.inline(c)}</td>' for c in cells) + '</tr>')
        out.append('</tbody></table></div>')
        return '\n'.join(out)

    def box(self, kind, title, lines):
        if kind in TO_BE_MADE:
            text = ' '.join(x.strip() for x in lines if x.strip())
            require(text, f'{kind} says what the picture is to show')
            self.to_be_made.append((TO_BE_MADE[kind], text))
            return (f'<figure class="to-be-made" role="note"><p class="to-be-made-label">{TO_BE_MADE[kind]}</p>'
                    f'<p>{self.inline(text)}</p></figure>')
        if kind == 'contents':
            require(not any(x.strip() for x in lines), 'the box contents is filled in by the build: leave it empty')
            return self.contents()
        require(kind in NOTES, f'no box is called {kind}: ' + ', '.join([*NOTES, *TO_BE_MADE, 'contents']))
        label = self.inline(title) if title else NOTES[kind]
        return f'<div class="note note-{kind}" role="note">\n<p class="note-label">{label}</p>\n{self.blocks(lines)}\n</div>'

    def figure(self, alt, src, caption):
        require(alt.strip(), f'the picture {src} has no text for those who do not see it')
        animated = src.lower().endswith('.gif')
        still = src[:-4] + '.png' if animated else src
        href, width, height = self.picture(still)
        size = f' width="{width}" height="{height}"' if width else ''
        image = f'<img src="{escape(href)}" alt="{escape(alt.strip())}"{size} loading="lazy">'
        text = f'\n<figcaption>{self.inline(caption)}</figcaption>' if caption else ''
        if animated:
            moving = self.picture(src)[0]
            return (f'<figure class="anim">\n<a class="anim-frame" href="{escape(moving)}" data-still="{escape(href)}" '
                    f'data-moving="{escape(moving)}">{image}<span class="anim-play">Play the animation</span></a>{text}\n</figure>')
        return f'<figure>\n<a class="zoom" href="{escape(href)}">{image}</a>{text}\n</figure>'


class Sections(HTMLParser):
    """The words of a page under each of its headings, for the search."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.title, self.skip = [['', '', []]], None, 0

    def handle_starttag(self, tag, attrs):
        if tag in ('h2', 'h3'):
            self.parts.append([dict(attrs).get('id', ''), '', []])
            self.title = []
        if tag not in INSIDE:
            self.parts[-1][2].append(' ')

    def handle_endtag(self, tag):
        if tag in ('h2', 'h3') and self.title is not None:
            self.parts[-1][1] = ' '.join(''.join(self.title).split())
            self.title = None
        if tag not in INSIDE:
            self.parts[-1][2].append(' ')

    def handle_data(self, data):
        (self.title if self.title is not None else self.parts[-1][2]).append(data)


class Page:
    def __init__(self, name, label, section, text):
        self.name, self.section, self.text = name, section, text
        lines = text.replace('\r\n', '\n').split('\n')
        first = next((x for x in lines if x.strip()), '')
        m = HEADING.match(first)
        require(m and len(m.group(1)) == 1, f'{name}.md starts with its title, a line that begins with "# "')
        self.title = plain(Markdown().inline(m.group(2)))
        self.label = label or self.title
        rest = lines[lines.index(first) + 1:]
        opening = []
        for line in rest:
            if not line.strip():
                if opening:
                    break
                continue
            if not opening and (Markdown().starts_block(line) or line.startswith(('!', '|'))):
                break
            opening.append(line.strip())
        self.summary = plain(Markdown().inline(' '.join(opening))) if opening else ''
        self.path = name + '.html'


def short(text, limit=170):
    """A sentence for the page's description: whole words, up to the limit."""
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(' ', 1)[0].rstrip(',;:') + '…'


def load(source):
    """The navigation and the pages of a source folder. Every page is in the navigation, and every page of it is there."""
    source = Path(source)
    require((source / 'nav.json').is_file(), f'{source} has no nav.json')
    try:
        nav = json.loads((source / 'nav.json').read_text(encoding='utf-8'))
    except ValueError as error:
        raise GuideError(f'nav.json: {error}') from None
    require(isinstance(nav.get('title'), str) and nav.get('sections'), 'nav.json needs a title and sections')
    pages = []
    for section in nav['sections']:
        require(isinstance(section.get('title'), str) and section.get('pages'), 'a section of nav.json needs a title and pages')
        for entry in section['pages']:
            entry = {'page': entry} if isinstance(entry, str) else entry
            name = entry.get('page', '')
            require(re.fullmatch(r'[a-z0-9][a-z0-9-]*(?:/[a-z0-9][a-z0-9-]*)*', name), f'nav.json: a page is named in small letters, digits and hyphens: {name!r}')
            require(name not in [p.name for p in pages], f'nav.json names {name} twice')
            file = source / (name + '.md')
            require(file.is_file(), f'nav.json names {name}, and there is no {name}.md')
            pages.append(Page(name, entry.get('label'), section['title'], file.read_text(encoding='utf-8')))
    require(pages and pages[0].name == 'index', 'the first page of nav.json is index')
    there = sorted(p.relative_to(source).with_suffix('').as_posix() for p in source.rglob('*.md'))
    missing = [name for name in there if name not in [p.name for p in pages]]
    require(not missing, 'pages that nav.json does not name: ' + ', '.join(missing))
    return nav, pages


def relative(target, page):
    """The way from a page of the site to another file of it."""
    return posixpath.relpath(target, posixpath.dirname(page) or '.')


def navigation(nav, pages, here):
    out = [f'<p class="edition">{escape(nav["edition"])}</p>'] if nav.get('edition') else []
    for section in nav['sections']:
        out.append(f'<h2>{escape(section["title"])}</h2>\n<ul>')
        for page in (p for p in pages if p.section == section['title']):
            current = ' aria-current="page"' if page is here else ''
            out.append(f'<li><a href="{escape(relative(page.path, here.path))}"{current}>{escape(page.label)}</a></li>')
        out.append('</ul>')
    return '\n'.join(out)


def table_of_contents(headings):
    """The sections of a long page, and under each its own parts."""
    tree = []
    for level, ident, text in headings:
        if level == 2:
            tree.append((ident, text, []))
        elif level == 3 and tree:
            tree[-1][2].append((ident, text))
    if len(tree) < TOC_FROM:
        return ''
    out = ['<nav class="toc" aria-labelledby="toc-title">', '<h2 id="toc-title">On this page</h2>', '<ul>']
    for ident, text, parts in tree:
        inner = ''.join(f'<li><a href="#{i}">{escape(t)}</a></li>' for i, t in parts)
        out.append(f'<li><a href="#{ident}">{escape(text)}</a>' + (f'<ul>{inner}</ul>' if inner else '') + '</li>')
    out.append('</ul>\n</nav>')
    return '\n'.join(out)


def contents(nav, pages, here):
    """Every section with its pages and what each is for: the way in from the first page."""
    out = ['<div class="contents">']
    for section in nav['sections']:
        out.append(f'<section>\n<h3>{escape(section["title"])}</h3>\n<ul>')
        for page in (p for p in pages if p.section == section['title'] and p is not here):
            about = f' <span>{escape(short(page.summary, 120))}</span>' if page.summary else ''
            out.append(f'<li><a href="{escape(relative(page.path, here.path))}">{escape(page.label)}</a>{about}</li>')
        out.append('</ul>\n</section>')
    out.append('</div>')
    return '\n'.join(out)


TEMPLATE = '''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<link rel="stylesheet" href="{root}assets/site.css">
</head>
<body data-root="{root}">
<a class="skip" href="#content">Skip to the content</a>
<header class="top">
<div class="brand-box">
<a class="brand" href="{root}index.html"><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" focusable="false"><circle cx="12" cy="5" r="2.4"/><path d="M12 7.5V18.5M7 12H17M5 16Q12 22 19 16"/></svg><b>Bosun</b> <span>guide</span></a>
{edition}
</div>
<div class="search" role="search">
<label class="visually-hidden" for="search-field">Search the guide</label>
<input id="search-field" type="search" placeholder="Search the guide" autocomplete="off" spellcheck="false">
<p id="search-status" class="visually-hidden" role="status"></p>
<ul id="search-results" hidden></ul>
</div>
<a id="menu-button" class="menu-button" href="#guide-nav">Menu</a>
</header>
<div class="layout">
<nav id="guide-nav" class="side" aria-label="The pages of the guide">
{navigation}
</nav>
<main id="content">
<div class="page{with_toc}">
<h1>{heading}</h1>
{toc}
<article>
{body}
</article>
</div>
<nav class="prevnext" aria-label="The page before and the next">
{previous}
{following}
</nav>
<footer>
<p>{about}</p>
<p><a href="{project}" rel="noopener">Bosun on GitHub</a> · <a href="{project}/issues" rel="noopener">Report an issue</a></p>
</footer>
</main>
</div>
<script src="{root}assets/site.js" defer></script>
</body>
</html>
'''


def render(source=SOURCE):
    """Every file of the site, as {its path in the site: its bytes}, and what the pages hold."""
    source = Path(source)
    nav, pages = load(source)
    names = {p.name: p for p in pages}
    files, index, to_be_made, pictures = {}, [], [], {}
    for name in ASSETS:
        require((source / 'assets' / name).is_file(), f'{source} has no assets/{name}')
        files['assets/' + name] = (source / 'assets' / name).read_bytes().replace(b'\r\n', b'\n')

    for number, page in enumerate(pages):
        folder = posixpath.dirname(page.name)

        def inside(target, what):
            path = posixpath.normpath(posixpath.join(folder, target))
            require(not path.startswith('..') and not posixpath.isabs(path), f'{page.name}.md: {what} {target} leaves the guide')
            return path

        def link(url, page=page, inside=inside):
            if url.startswith('#'):
                return url
            if SCHEME.match(url) or url.startswith('//'):
                require(allowed(url), f'{page.name}.md links to {url}: only {PROJECT} is linked to')
                return url
            target, _, anchor = url.partition('#')
            path = inside(target, 'the link')
            require(path.endswith('.md') and path[:-3] in names, f'{page.name}.md links to {url}, which is not a page of the guide')
            return relative(names[path[:-3]].path, page.path) + ('#' + anchor if anchor else '')

        def picture(src, page=page, inside=inside):
            path = inside(src, 'the picture')
            file = source / path
            require(path.lower().endswith(PICTURES), f'{page.name}.md: {src} is not a picture')
            require(file.is_file(), f'{page.name}.md shows {src}, and there is no {path}')
            data = file.read_bytes()
            files[path] = pictures[path] = data
            width, height = picture_size(data, path)
            return relative(path, page.path), width, height

        markdown = Markdown(link, picture, lambda page=page: contents(nav, pages, page))
        lines = page.text.replace('\r\n', '\n').split('\n')
        first = next(k for k, x in enumerate(lines) if x.strip())
        try:
            body = markdown.convert('\n'.join(lines[first + 1:]))
        except GuideError as error:
            raise GuideError(f'{page.name}.md: {error}' if not str(error).startswith(page.name) else str(error)) from None
        require(not [h for h in markdown.headings if h[0] == 1], f'{page.name}.md has more than one title')
        to_be_made += [(page.name, kind, text) for kind, text in markdown.to_be_made]

        root = relative('.', page.path)
        root = '' if root == '.' else root + '/'
        toc = table_of_contents(markdown.headings)
        before, after = pages[number - 1] if number else None, pages[number + 1] if number + 1 < len(pages) else None
        step = lambda other, word, cls: (f'<a class="{cls}" href="{escape(relative(other.path, page.path))}"><span>{word}</span> '
                                         f'{escape(other.label)}</a>') if other else '<span></span>'
        files[page.path] = TEMPLATE.format(
            title=escape(page.title if page.name == 'index' else f'{page.title} · {nav["title"]}'),
            description=escape(short(page.summary or nav.get('tagline', nav['title']))), root=root,
            navigation=navigation(nav, pages, page), with_toc=' with-toc' if toc else '', heading=escape(page.title), toc=toc, body=body,
            previous=step(before, 'Before', 'prev'), following=step(after, 'Next', 'next'),
            edition=f'<span class="edition-tag">{escape(nav["edition_short"])}</span>' if nav.get('edition_short') else '',
            about=escape(nav.get('about', nav['title'])), project=PROJECT).encode('utf-8')

        sections = Sections()
        sections.feed(body)
        for ident, heading, words in sections.parts:
            text = ' '.join(''.join(words).split())
            if text or heading:
                index.append({'u': page.path + ('#' + ident if ident else ''), 'p': page.title, 'h': heading, 't': text})

    images = source / 'images'
    unused = sorted(p.relative_to(source).as_posix() for p in images.rglob('*') if p.is_file() and p.suffix.lower() in PICTURES
                    and p.relative_to(source).as_posix() not in pictures) if images.is_dir() else []
    require(not unused, 'pictures that no page shows: ' + ', '.join(unused))
    files[INDEX_FILE] = (f'window.{INDEX_NAME} = ' + json.dumps(index, ensure_ascii=False, separators=(',', ':')) + ';\n').encode('utf-8')
    report = {'kind': 'bosun-guide-site', 'pages': len(pages),
              'pictures': sum(1 for p in pictures if not p.lower().endswith('.gif') and p[:-4] + '.gif' not in pictures),
              'animations': sum(1 for p in pictures if p.lower().endswith('.gif')),
              'to_be_made': [{'page': name, 'kind': kind, 'what': text} for name, kind, text in to_be_made],
              'search_entries': len(index)}
    return files, report


class Links(HTMLParser):
    """What a page points to, and the anchors it has."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids, self.targets, self.no_text = [], [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('id'):
            self.ids.append(attrs['id'])
        for name in ('href', 'src', 'data-still', 'data-moving', 'poster', 'action'):
            if attrs.get(name) is not None:
                self.targets.append((tag, name, attrs[name]))
        if tag == 'img' and not (attrs.get('alt') or '').strip():
            self.no_text.append(attrs.get('src', ''))
        if tag in ('iframe', 'video', 'audio', 'embed', 'object'):
            self.targets.append((tag, 'tag', 'embed:'))


def index_entries(data):
    text = data.decode('utf-8')
    start = f'window.{INDEX_NAME} = '
    require(text.startswith(start) and text.rstrip().endswith(';'), f'{INDEX_FILE} is not the search index')
    return json.loads(text[len(start):].rstrip()[:-1])


def check(files):
    """Everything that is wrong with the links of a site: [] when every link, anchor and picture is there, every address outside
    the site is the project's, and every picture has its words."""
    problems, parsed = [], {}
    for path, data in sorted(files.items()):
        if path.endswith('.html'):
            parser = Links()
            parser.feed(data.decode('utf-8'))
            parsed[path] = parser
            for ident in sorted({i for i in parser.ids if parser.ids.count(i) > 1}):
                problems.append(f'{path}: the anchor {ident} is there twice')
            for src in parser.no_text:
                problems.append(f'{path}: the picture {src} has no text for those who do not see it')

    def look(path, target, what):
        if SCHEME.match(target) or target.startswith('//'):
            if not allowed(target):
                problems.append(f'{path}: {what} goes outside the site, to {target}')
            return
        if target.startswith('/'):
            problems.append(f'{path}: {what} {target} starts at the root of a host; links are relative')
            return
        file, _, anchor = target.partition('#')
        there = posixpath.normpath(posixpath.join(posixpath.dirname(path), file)) if file else path
        if there not in files:
            problems.append(f'{path}: {what} {target} leads to nothing')
        elif anchor and (there not in parsed or anchor not in parsed[there].ids):
            problems.append(f'{path}: {what} {target} has no such anchor')

    for path, parser in sorted(parsed.items()):
        for tag, name, target in parser.targets:
            if name == 'tag':
                problems.append(f'{path}: <{tag}> is not used in the guide')
            else:
                look(path, target, f'the {name} of <{tag}>')
    for path, data in sorted(files.items()):
        if not path.endswith(('.html', '.css', '.js', '.json')):
            continue
        text = data.decode('utf-8')
        for url in sorted(set(URL.findall(text))):
            if not allowed(url.rstrip('.,;')):
                problems.append(f'{path}: the address {url} is not the project\'s')
        if path.endswith('.css'):
            for target in re.findall(r'url\(\s*["\']?([^"\')]+)', text) + re.findall(r'@import\s+["\']([^"\']+)', text):
                look(path, target, 'the style\'s file')
    if INDEX_FILE not in files:
        problems.append(f'{INDEX_FILE} is missing: the search has nothing to look in')
    else:
        try:
            for entry in index_entries(files[INDEX_FILE]):
                look('index.html', entry['u'], 'the search result')
        except (GuideError, ValueError, KeyError) as error:
            problems.append(f'{INDEX_FILE}: {error}')
    for name in ASSETS:
        if 'assets/' + name not in files:
            problems.append(f'assets/{name} is missing')
    return problems


def manifest(files):
    return (json.dumps({'kind': 'bosun-guide-site', 'files': {path: hashlib.sha256(files[path]).hexdigest() for path in sorted(files)}},
                       indent=1) + '\n').encode('utf-8')


def read_site(folder):
    """The files of a site that is on the disk, as {its path in the site: its bytes}."""
    folder = Path(folder)
    require((folder / MARKER).is_file(), f'{folder} is not a guide site: it has no {MARKER}')
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob('*')) if p.is_file() and p.name != MARKER}


def write(files, output):
    """The site on the disk. A folder that is there already is made again only when it is a site made here."""
    output = Path(output).resolve()
    if output.exists():
        require(output.is_dir(), f'{output} is a file')
        require((output / MARKER).is_file() or not any(output.iterdir()),
                f'{output} is there and is not a guide site: give a new folder, or one that has {MARKER}')
        shutil.rmtree(output)
    for path in sorted(files):
        target = output / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(files[path])
    (output / MARKER).write_bytes(manifest(files))
    return output


def build(source=SOURCE, output=OUTPUT):
    """Make the site, look up its links, and write it only when they hold."""
    files, report = render(source)
    problems = check(files)
    if problems:
        raise GuideError('the site has links that do not hold:\n  ' + '\n  '.join(problems))
    output = write(files, output)
    report.update(files=len(files), bytes=sum(len(x) for x in files.values()), links_hold=True, index=(output / 'index.html').as_posix())
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', type=Path, default=SOURCE, help='the folder of nav.json and the pages (docs/guide)')
    parser.add_argument('--output', type=Path, default=OUTPUT, help='the folder of the site (build/guide-site)')
    parser.add_argument('--placeholders', action='store_true', help='list the pictures that are still to be made, and write nothing')
    parser.add_argument('--check', type=Path, metavar='SITE', help='look up the links of a site that is on the disk, and write nothing')
    args = parser.parse_args(argv)
    try:
        if args.check:
            problems = check(read_site(args.check))
            print(json.dumps({'kind': 'bosun-guide-site-check', 'site': args.check.as_posix(), 'problems': problems}, indent=1))
            return 1 if problems else 0
        if args.placeholders:
            print(json.dumps(render(args.source)[1]['to_be_made'], indent=1))
            return 0
        print(json.dumps(build(args.source, args.output), indent=1))
        return 0
    except GuideError as error:
        print(f'build_guide_site: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
