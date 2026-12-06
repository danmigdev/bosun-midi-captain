/* The guide's one script: the menu on a small screen, the animations, and the search. It asks no server for anything: the search
   looks in assets/search-index.js, a file of the site, which is read the first time the search field is used. Nothing is stored. */
(function () {
  'use strict';
  var doc = document, body = doc.body, root = body.getAttribute('data-root') || '';
  doc.documentElement.classList.add('js');

  // The menu: without the script it is a link to the navigation under the page; with it, it opens the navigation over the page.
  var menu = doc.getElementById('menu-button'), nav = doc.getElementById('guide-nav');
  function setMenu(open) {
    body.classList.toggle('nav-open', open);
    menu.setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  if (menu && nav) {
    menu.setAttribute('role', 'button');
    menu.setAttribute('aria-controls', 'guide-nav');
    setMenu(false);
    menu.addEventListener('click', function (event) {
      event.preventDefault();
      var open = !body.classList.contains('nav-open');
      setMenu(open);
      if (open) {
        var first = nav.querySelector('a[aria-current]') || nav.querySelector('a');
        if (first) first.focus();
      }
    });
    menu.addEventListener('keydown', function (event) {
      if (event.key === ' ') { event.preventDefault(); menu.click(); }
    });
  }

  // An animation is a still picture until it is asked for; the same press stops it again.
  Array.prototype.forEach.call(doc.querySelectorAll('.anim-frame'), function (frame) {
    var image = frame.querySelector('img'), label = frame.querySelector('.anim-play');
    frame.setAttribute('role', 'button');
    frame.setAttribute('aria-pressed', 'false');
    function toggle(event) {
      event.preventDefault();
      var playing = !frame.classList.contains('playing');
      frame.classList.toggle('playing', playing);
      frame.setAttribute('aria-pressed', playing ? 'true' : 'false');
      image.src = frame.getAttribute(playing ? 'data-moving' : 'data-still');
      label.textContent = playing ? 'Stop the animation' : 'Play the animation';
    }
    frame.addEventListener('click', toggle);
    frame.addEventListener('keydown', function (event) { if (event.key === ' ') toggle(event); });
  });

  // The search.
  var field = doc.getElementById('search-field'), list = doc.getElementById('search-results'), status = doc.getElementById('search-status');
  var index = null, asked = false;

  function words(text) { return text.toLowerCase().split(/[^a-z0-9+]+/).filter(Boolean); }
  function clean(text) { return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }

  function stem(term) {
    // "restore" also finds "restoring", and "scenes" finds "scene": the end of a longer word is left off.
    var short = term.replace(/(ing|ed|es|s|e)$/, '');
    return term.length > 4 && short.length >= 4 ? short : term;
  }

  function weigh(entry, terms) {
    // Every word of the question has to be there; a heading counts more than the page's name, and that more than the text.
    // The opening of a page stands for the page: its name counts as its heading too.
    var total = 0, places = [[entry.h || entry.p, 12], [entry.p, 8], [entry.t, 1]];
    for (var i = 0; i < terms.length; i++) {
      var term = stem(terms[i]), found = 0;
      for (var k = 0; k < places.length; k++) {
        var text = ' ' + places[k][0].toLowerCase();
        if (text.indexOf(' ' + term) >= 0) found += places[k][1] * 2;
        else if (text.indexOf(term) >= 0) found += places[k][1];
      }
      if (!found) return 0;
      total += found;
    }
    return total;
  }

  function excerpt(text, terms) {
    var low = text.toLowerCase(), at = -1;
    for (var i = 0; i < terms.length && at < 0; i++) at = low.indexOf(stem(terms[i]));
    var from = Math.max(0, at - 50);
    if (from > 0) { var space = text.indexOf(' ', from); if (space >= 0 && space < at) from = space + 1; }
    var piece = text.slice(from, from + 150);
    var out = clean((from > 0 ? '… ' : '') + piece + (from + 150 < text.length ? ' …' : ''));
    terms.forEach(function (term) {
      out = out.replace(new RegExp('(^|[^a-z0-9&;])(' + stem(term).replace(/[+]/g, '\\+') + '[a-z0-9]*)', 'gi'), '$1<mark>$2</mark>');
    });
    return out;
  }

  function close() { list.hidden = true; list.innerHTML = ''; }

  function show() {
    var terms = words(field.value);
    if (!terms.length || !index) { close(); status.textContent = ''; return; }
    var found = [];
    index.forEach(function (entry, order) {
      var weight = weigh(entry, terms);
      if (weight) found.push([weight, order, entry]);
    });
    found.sort(function (a, b) { return b[0] - a[0] || a[1] - b[1]; });
    var shown = found.slice(0, 12);
    list.innerHTML = shown.length ? shown.map(function (row) {
      var entry = row[2];
      return '<li><a href="' + clean(root + entry.u) + '"><b>' + clean(entry.h || entry.p) + '</b>' +
        (entry.h ? '<small>' + clean(entry.p) + '</small>' : '') + '<span>' + excerpt(entry.t, terms) + '</span></a></li>';
    }).join('') : '<li class="nothing">Nothing found for these words.</li>';
    list.hidden = false;
    status.textContent = shown.length ? found.length + (found.length === 1 ? ' result' : ' results') + (found.length > shown.length ? ', the first ' + shown.length + ' shown' : '') : 'Nothing found';
  }

  function ask() {
    if (asked) return;
    asked = true;
    var script = doc.createElement('script');
    script.src = root + 'assets/search-index.js';
    script.onload = function () { index = window.GUIDE_SEARCH_INDEX || []; show(); };
    script.onerror = function () { asked = false; status.textContent = 'The search index could not be read'; };
    doc.head.appendChild(script);
  }

  if (field && list) {
    field.addEventListener('focus', ask);
    field.addEventListener('click', ask);
    field.addEventListener('input', function () { ask(); show(); });
    field.addEventListener('keydown', function (event) {
      if (event.key === 'ArrowDown') {
        var first = list.querySelector('a');
        if (first) { event.preventDefault(); first.focus(); }
      } else if (event.key === 'Enter') {
        var top = list.querySelector('a');
        if (top) { event.preventDefault(); location.href = top.href; }
      }
    });
    list.addEventListener('keydown', function (event) {
      var item = doc.activeElement && doc.activeElement.parentNode;
      if (!item || item.parentNode !== list) return;
      if (event.key === 'ArrowDown' && item.nextElementSibling) { event.preventDefault(); item.nextElementSibling.firstChild.focus(); }
      if (event.key === 'ArrowUp') { event.preventDefault(); (item.previousElementSibling ? item.previousElementSibling.firstChild : field).focus(); }
    });
    doc.addEventListener('click', function (event) {
      if (!event.target.closest || !event.target.closest('.search')) close();
    });
  }

  doc.addEventListener('keydown', function (event) {
    var typing = /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName || '');
    if (event.key === '/' && !typing && field && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault();
      field.focus();
    } else if (event.key === 'Escape') {
      if (list && !list.hidden) { close(); field.focus(); }
      else if (menu && body.classList.contains('nav-open')) { setMenu(false); menu.focus(); }
    }
  });
})();
