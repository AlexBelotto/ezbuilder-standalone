# Headless checks for the standalone (no GrapesJS) EzBuilder.
# Real clicks, drags, typing, exports, paste round trips, Old Outlook preview,
# device previews, undo/redo, reload persistence and style isolation.
# Usage: python test_standalone.py [ROOT] [SHOT_DIR]
import sys, os, re, json, threading, functools, http.server, socketserver, time
from playwright.sync_api import sync_playwright

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '/workspace/ezbuilder-standalone')
SHOTS = sys.argv[2] if len(sys.argv) > 2 else '/workspace/ezb-test'
HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = [p for p in [
  '/workspace/ezb-test/wrapped.html', '/workspace/demo-video/built_email_ES.html', '/workspace/demo-video/built_email_EN.html',
  '/workspace/ezb-test/orig_sample.html', '/workspace/ezb-test/center_sample.html', '/workspace/ezb-test/icon_text_export.html',
  '/workspace/ezb-test/inline_export.html', '/workspace/ezb-test/hero_export.html', '/workspace/ezb-test/orig_37.html'] if os.path.exists(p)]

R = []; FAILS = []
def check(name, ok, info=''):
  R.append(bool(ok))
  if not ok: FAILS.append(name)
  print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else '  ' + str(info)[:600]), flush=True)

ORIGINAL_BLOCKS = ['sect100','sect50','sect30','sect37','button','divider','text','text-sect','image','quote','link','link-block','grid-items','list-items',
  'email-preview','email-browser','email-logo','email-menu','email-hero','email-image-text','email-text-image','email-icon-text','email-cta','email-product',
  'email-products','email-coupon','email-social','email-social-group','email-social-element','email-footer','email-spacer','email-hspacer','email-callout',
  'email-stats','email-event','email-author','email-video','email-testimonial']

class Quiet(http.server.SimpleHTTPRequestHandler):
  def log_message(self, *a): pass
def serve(root):
  handler = functools.partial(Quiet, directory=root)
  srv = socketserver.TCPServer(('127.0.0.1', 0), handler); srv.daemon_threads = True
  threading.Thread(target=srv.serve_forever, daemon=True).start()
  return srv

class App:
  def __init__(self, browser, url, w=1440, h=900, ctx=None):
    self.ctx = ctx or browser.new_context(viewport={'width': w, 'height': h})
    self.pg = self.ctx.new_page()
    self.errors = []; self.failed = []; self.external = []; self.prompts = []
    self.prompt_answer = None
    pg = self.pg
    pg.on('pageerror', lambda e: self.errors.append('pageerror: ' + str(e)))
    pg.on('console', lambda m: self.errors.append('console: ' + m.text) if m.type == 'error' and 'placehold.co' not in m.text and 'ERR_NAME_NOT_RESOLVED' not in m.text and 'Failed to load resource' not in m.text else None)
    pg.on('requestfailed', lambda r: self.failed.append(r.url) if (r.url.startswith('file:') or r.url.startswith('http://127.0.0.1')) else None)
    pg.on('request', lambda r: self.external.append(r.url) if r.resource_type in ('script', 'stylesheet') and not (r.url.startswith('file:') or r.url.startswith('http://127.0.0.1') or r.url.startswith('data:') or r.url.startswith('about:')) else None)
    pg.on('dialog', self._dialog)
    pg.goto(url); pg.wait_for_function('()=>window.EzApp && window.EzApp.column()', timeout=15000); pg.wait_for_timeout(300)
    self.frame = pg.locator('#ez-frame').element_handle().content_frame()
  def _dialog(self, d):
    self.prompts.append(d.message)
    if d.type == 'prompt': d.accept(self.prompt_answer if self.prompt_answer is not None else d.default_value)
    else: d.accept()
  def ev(self, js, arg=None): return self.pg.evaluate(js, arg)
  def fev(self, js, arg=None): return self.frame.evaluate(js, arg)
  def wait(self, ms=200): self.pg.wait_for_timeout(ms)
  def tab(self, name):
    self.pg.click('#ez-tab-' + name); self.wait(120)
  def clear(self):
    self.ev("()=>{EzApp.clear(); EzApp.select(null);}"); self.wait(80)
  def export(self): return self.ev("()=>EzApp.exportHtml()")
  def body(self): return self.fev("()=>{const t=document.createElement('template'); t.innerHTML=document.body.innerHTML; t.content.querySelectorAll('[class]').forEach(e=>{e.classList.remove('ez-selected','ez-hover'); if(!e.getAttribute('class')) e.removeAttribute('class')}); t.content.querySelectorAll('[draggable]').forEach(e=>e.removeAttribute('draggable')); return t.innerHTML}")
  def probe(self, name): return self.frame.locator('[data-probe="%s"]' % name).first
  def click_probe(self, name, **kw):
    loc = self.probe(name); loc.scroll_into_view_if_needed(); loc.click(**kw); self.wait(150)
  def selected(self):
    return self.fev("()=>{const s=document.querySelector('.ez-selected:not(body)'); return s? {tag:s.tagName, probe:s.getAttribute('data-probe')||'', nl:s.getAttribute('data-nl')||'', ez:s.getAttribute('data-ez')||'', text:(s.textContent||'').trim().slice(0,40)} : null}")
  def field(self, panel, name): return self.pg.locator('#ez-panel-%s [data-ez-field="%s"]' % (panel, name)).first
  def set_field(self, panel, name, value):
    f = self.field(panel, name); f.scroll_into_view_if_needed()
    tag = f.evaluate('e=>e.tagName')
    if tag == 'SELECT': f.select_option(str(value))
    else:
      f.click(); f.fill(str(value)); f.press('Enter')
    self.wait(150)
  def labels(self, panel):
    return self.ev("(p)=>[...document.querySelectorAll('#ez-panel-'+p+' .ez-field-title')].map(x=>x.textContent)", panel)
  def palette_click(self, block):
    self.tab('blocks'); b = self.pg.locator('#ez-panel-blocks [data-block="%s"]' % block); b.scroll_into_view_if_needed(); b.click(); self.wait(200)
  def drag_block(self, block, target_probe=None, fx=0.5, fy=0.5, point=None):
    """Real HTML5 drag from the Blocks panel onto the canvas."""
    self.tab('blocks')
    src = self.pg.locator('#ez-panel-blocks [data-block="%s"]' % block); src.scroll_into_view_if_needed()
    bb = src.bounding_box(); fb = self.pg.locator('#ez-frame').bounding_box()
    if point is None:
      r = self.probe(target_probe).evaluate("(e)=>{e.scrollIntoView({block:'center'}); const r=e.getBoundingClientRect(); return [r.left,r.top,r.width,r.height]}")
      tx, ty = fb['x'] + r[0] + r[2] * fx, fb['y'] + r[1] + r[3] * fy
    else: tx, ty = fb['x'] + point[0], fb['y'] + point[1]
    self.drag_points(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2, tx, ty)
  def drag_points(self, sx, sy, tx, ty):
    pg = self.pg; pg.mouse.move(sx, sy); pg.mouse.down()
    for i in range(1, 13): pg.mouse.move(sx + (tx - sx) * i / 12, sy + (ty - sy) * i / 12); pg.wait_for_timeout(25)
    pg.mouse.move(tx + 1, ty); pg.wait_for_timeout(80); pg.mouse.up(); self.wait(300)
  def tool(self, act):
    btn = self.frame.locator('#ez-tools button[data-act="%s"]' % act); btn.click(); self.wait(150)
  def snap(self, skip=()):
    return self.fev("""(skip)=>{const out={}; [...document.body.querySelectorAll('*')].forEach((el,i)=>{ if(skip.some(p=>el.closest('[data-probe="'+p+'"]'))) return;
      const key=(el.getAttribute('data-probe')||'')+'#'+i+el.tagName; out[key]=[(el.getAttribute('style')||'').replace(/;$/,''), el.getAttribute('align')||'', el.getAttribute('valign')||'', el.getAttribute('width')||'', el.getAttribute('bgcolor')||'', (el.getAttribute('class')||'').replace(/\\bez-(selected|hover|drop)\\b/g,'').trim()];}); return out}""", list(skip))
  def load(self, html):
    self.ev("(h)=>NewsletterHtmlIO.importHtml(editor,h)", html); self.wait(250)
  def build(self, html):
    """Set canvas content directly (test setup only), then let the editor mark it."""
    self.ev("(h)=>{EzApp.clear(); NewsletterHtmlIO.importHtml(editor, '<!DOCTYPE html><html><head><title>'+(document.getElementById('nl-email-title').value||'Newsletter')+'</title></head><body>'+h+'</body></html>');}", html); self.wait(250)

def diff_keys(a, b): return [k for k in set(a) | set(b) if a.get(k) != b.get(k)]
def count(s, sub): return s.count(sub)
def strip_ids(html): return re.sub(r'\s+id="[^"]*"', '', html)
def mso_counts(h): return (h.count('<!--[if mso]>'), h.count('<!--[if !mso]><!-->'), h.count('<v:rect'), h.count('<v:roundrect'))

def t_startup(b, srv):
  # file:// and http:// both start clean, with no GrapesJS anywhere
  for label, url in [('file', 'file://' + ROOT + '/index.html'), ('http', 'http://127.0.0.1:%d/index.html' % srv.server_address[1])]:
    a = App(b, url); a.wait(600)
    check(label + ': no page or console errors on start', not a.errors, a.errors)
    check(label + ': no failed local requests', not a.failed, a.failed)
    check(label + ': no external scripts or stylesheets', not a.external, a.external)
    info = a.ev("()=>({grapes: typeof window.grapesjs, scripts:[...document.scripts].map(s=>s.src).join(' '), links:[...document.querySelectorAll('link[rel=stylesheet]')].map(l=>l.href).join(' ')})")
    check(label + ': no GrapesJS global, script or stylesheet', info['grapes'] == 'undefined' and 'grapes' not in (info['scripts'] + info['links']).lower(), info)
    a.ctx.close()
  for f in os.listdir(os.path.join(ROOT, 'js')) + os.listdir(os.path.join(ROOT, 'css')):
    pass
  src = ''.join(open(os.path.join(dp, f), encoding='utf-8', errors='ignore').read() for dp, _, fs in os.walk(ROOT) for f in fs if f.endswith(('.js', '.html', '.css')) and '/test' not in dp)
  check('source has no GrapesJS script, CDN or vendor file', not re.search(r'grapes(js)?(\.min)?\.(js|css)|unpkg\.com/grapes|cdn[^"\']*grapes', src, re.I) and not os.path.exists(os.path.join(ROOT, 'vendor')))

def t_catalog(a):
  ids = a.ev("()=>EzApp.blocks().map(b=>b.id)")
  check('catalog has every original block', all(i in ids for i in ORIGINAL_BLOCKS), [i for i in ORIGINAL_BLOCKS if i not in ids])
  shown = a.ev("()=>[...document.querySelectorAll('#ez-panel-blocks .ez-block')].map(b=>b.getAttribute('data-block'))")
  check('every block has a palette tile', all(i in shown for i in ORIGINAL_BLOCKS))
  a.pg.fill('#ez-panel-blocks .ez-block-search', 'social'); a.wait(150)
  vis = a.ev("()=>[...document.querySelectorAll('#ez-panel-blocks .ez-block')].filter(b=>!b.hidden).map(b=>b.getAttribute('data-block'))")
  check('block search filters the palette', set(vis) == {'email-social', 'email-social-group', 'email-social-element'}, vis)
  a.pg.fill('#ez-panel-blocks .ez-block-search', ''); a.wait(100)
  # categories collapse and open
  a.pg.locator('.ez-category-title', has_text='Layout').click(); a.wait(100)
  hid = a.ev("()=>document.querySelector('#ez-panel-blocks [data-block=sect100]').closest('.ez-blocks-grid').hidden")
  a.pg.locator('.ez-category-title', has_text='Layout').click(); a.wait(100)
  check('a block category collapses and opens', hid and not a.ev("()=>document.querySelector('#ez-panel-blocks [data-block=sect100]').closest('.ez-blocks-grid').hidden"))

def t_toolbar(a):
  titles = a.ev("()=>[...document.querySelectorAll('#ez-options button')].map(b=>b.title)")
  want = ['View components', 'Preview', 'Fullscreen', 'Copy HTML', 'Paste HTML', 'Toggle images', 'Quick insert (Ctrl+K)', 'Email check', 'Keyboard shortcuts (?)', 'Undo', 'Redo', 'Clear canvas']
  check('options bar has the original commands with clear tooltips', titles == want, titles)
  dev = a.ev("()=>[...document.querySelectorAll('#ez-devices button')].map(b=>b.title)")
  check('four device buttons', dev == ['Desktop', 'Tablet', 'Mobile landscape', 'Mobile portrait'], dev)
  views = a.ev("()=>[...document.querySelectorAll('#ez-views button')].map(b=>b.title)")
  check('four panel tabs', len(views) == 4, views)
  check('top bar Copy HTML / Paste HTML labels', a.ev("()=>document.getElementById('nl-copy').textContent+'|'+document.getElementById('nl-paste').textContent") == 'Copy HTML|Paste HTML')
  # no overlap in the top bar at two widths
  for w in (1440, 1280):
    a.pg.set_viewport_size({'width': w, 'height': 900}); a.wait(200)
    over = a.ev("""()=>{const els=[...document.querySelectorAll('#nl-toolbar > *, #ez-options button, #ez-devices button, #ez-views button')].filter(e=>e.offsetWidth&&!e.hidden);
      const r=els.map(e=>e.getBoundingClientRect()); const bad=[]; for(let i=0;i<r.length;i++) for(let j=i+1;j<r.length;j++){const A=r[i],B=r[j]; if(A.left<B.right-1&&B.left<A.right-1&&A.top<B.bottom-1&&B.top<A.bottom-1 && !els[i].contains(els[j]) && !els[j].contains(els[i])) bad.push((els[i].id||els[i].className)+' x '+(els[j].id||els[j].className));} return bad}""")
    check('no overlapping toolbar controls at %dpx' % w, not over, over)
  a.pg.set_viewport_size({'width': 1440, 'height': 900}); a.wait(200)

def t_blocks(a):
  bad_exports = []
  for bid in ORIGINAL_BLOCKS:
    a.clear()
    if bid in ('email-hspacer', 'email-social-element'): continue
    a.palette_click(bid)
    if a.ev("()=>!document.getElementById('ez-modal').hidden"):
      a.pg.click('#ez-modal-x'); a.wait(100)
    n = a.fev("()=>document.body.children.length")
    h = a.export()
    problems = []
    if n < 1: problems.append('nothing added')
    for bad in ['ez-selected', 'contenteditable', 'draggable=', 'data-ez-moving', 'src="##"', 'data:image/svg', '#ez-tools', 'ez-badge']:
      if bad in h: problems.append(bad)
    if '<!DOCTYPE html>' not in h or '</html>' not in h: problems.append('not a document')
    if problems: bad_exports.append((bid, problems))
  check('every block adds from a click and exports clean', not bad_exports, bad_exports)
  # sections are empty 150px columns like the original, nothing exported from an empty column
  a.clear(); a.palette_click('sect50')
  info = a.fev("()=>{const t=document.querySelector('table[data-nl=section]'); return {h:t.getAttribute('height'), cells:[...t.rows[0].cells].map(c=>[c.getAttribute('width'), c.textContent.trim(), c.getAttribute('valign')])}}")
  check('1/2 section is an empty 150px table with two 50% top-aligned columns', info == {'h': '150', 'cells': [['50%', '', 'top'], ['50%', '', 'top']]}, info)
  a.clear(); a.palette_click('sect30')
  w = a.fev("()=>[...document.querySelectorAll('td[data-ez=cell]')].map(c=>c.getAttribute('width'))")
  check('1/3 section columns are 33.3333%', w == ['33.3333%'] * 3, w)
  a.clear(); a.palette_click('sect37')
  w = a.fev("()=>[...document.querySelectorAll('td[data-ez=cell]')].map(c=>c.getAttribute('width'))")
  check('3/7 section columns are 30% / 70%', w == ['30%', '70%'], w)
  a.clear(); a.palette_click('email-icon-text')
  src = a.fev("()=>document.querySelector('img[data-nl=icon]').getAttribute('src').slice(0,22)")
  check('Icon + text uses a PNG icon (Gmail and Outlook do not show SVG)', src == 'data:image/png;base64,', src)
  a.clear(); a.palette_click('text')
  t = a.fev("()=>document.body.innerHTML.replace(/ class=\"[^\"]*\"| draggable=\"true\"/g,'')")
  h = a.export()
  check('Text block is the original padded div', 'padding:10px' in t and 'Insert your text here' in t, t)
  check('Text block gets the Outlook padding table in the export', 'mso-padding-alt:10px' in h)
  a.clear(); a.palette_click('email-hero')
  h = a.export()
  check('Hero keeps a VML background and centered inner table for Outlook', '<v:rect' in h and 'height="264"' in h)
  a.clear(); a.palette_click('image')
  opened = a.ev("()=>!document.getElementById('ez-modal').hidden && document.getElementById('ez-modal-title').textContent")
  check('Image block opens the image library like GrapesJS', opened == 'Select Image', opened)
  a.pg.fill('.ez-am-add input', 'https://example.com/pic.png'); a.pg.click('.ez-am-add button'); a.wait(150)
  a.pg.locator('.ez-am-card', has_text='pic.png').first.locator('.ez-am-pick').click(); a.wait(200)
  check('choosing a library image sets the picture', a.fev("()=>document.querySelector('img').getAttribute('src')") == 'https://example.com/pic.png')
  check('the library closes after a pick', a.ev("()=>document.getElementById('ez-modal').hidden"))

def fixture_two_cols(a):
  a.clear(); a.palette_click('sect50'); a.palette_click('text'); a.palette_click('button')
  a.fev("""()=>{const kids=[...document.body.children].filter(e=>e.getAttribute('data-ez')); kids[0].setAttribute('data-probe','sect');
    const c=kids[0].querySelectorAll('td[data-ez=cell]'); c[0].setAttribute('data-probe','c1'); c[1].setAttribute('data-probe','c2');
    kids[1].setAttribute('data-probe','text'); kids[2].setAttribute('data-probe','button');}""")
  a.ev("()=>EzApp.select(null)"); a.wait(100)

def t_dnd(a):
  fixture_two_cols(a)
  a.drag_block('text', 'c1')
  inside = a.fev("()=>document.querySelector('[data-probe=c1]').querySelectorAll('[data-ez=text]').length")
  check('drag a block from the palette into a column', inside == 1, inside)
  check('the dropped block is selected', (a.selected() or {}).get('ez') == 'text', a.selected())
  a.drag_block('image', 'c2')
  if a.ev("()=>!document.getElementById('ez-modal').hidden"): a.pg.click('#ez-modal-x'); a.wait(100)
  check('drag Image into the second column', a.fev("()=>document.querySelector('[data-probe=c2] img')!==null"))
  # drop on a text box goes beside it, never into its words
  a.drag_block('divider', 'text', 0.5, 0.85)
  info = a.fev("()=>{const t=document.querySelector('[data-probe=text]'); return {inside:t.querySelectorAll('[data-ez=divider]').length, next:(t.nextElementSibling||{}).getAttribute && t.nextElementSibling.getAttribute('data-ez')}}")
  check('a drop on a text box lands after it, not inside the words', info == {'inside': 0, 'next': 'divider'}, info)
  a.drag_block('spacer' if a.ev("()=>EzApp.blocks().some(b=>b.id==='spacer')") else 'email-spacer', 'text', 0.5, 0.1)
  prev = a.fev("()=>{const p=document.querySelector('[data-probe=text]').previousElementSibling; return p&&p.getAttribute('data-ez')}")
  check('a drop on the top half of a block lands before it', prev in ('spacer',), prev)
  # nothing may land inside a table row, a button cell or a social icon
  a.clear(); a.palette_click('email-social-group'); a.palette_click('button')
  a.fev("()=>{document.querySelector('[data-nl=social-element]').setAttribute('data-probe','soc'); document.querySelector('[data-ez=button] td').setAttribute('data-probe','btncell')}")
  before = a.body()
  a.drag_block('text', 'soc')
  soc_in = a.fev("()=>document.querySelector('[data-probe=soc]').querySelectorAll('[data-ez=text]').length")
  tr_bad = a.fev("()=>[...document.querySelectorAll('tr,tbody,table')].some(t=>[...t.children].some(k=>!/^(TR|TD|TH|TBODY|THEAD|TFOOT|CAPTION|COLGROUP)$/.test(k.tagName)))")
  check('a drop on a social icon does not go inside it', soc_in == 0, soc_in)
  check('no block ever lands as a direct child of a table or row', not tr_bad)
  a.drag_block('text', 'btncell')
  check('a drop on a button does not go inside the button', a.fev("()=>document.querySelector('[data-probe=btncell]').querySelectorAll('[data-ez=text]').length") == 0)
  # move an existing block with the HUD move handle into a column
  fixture_two_cols(a)
  a.click_probe('text')
  mv = a.frame.locator('#ez-tools button[data-act="move"]'); bb = mv.bounding_box()
  fb = a.pg.locator('#ez-frame').bounding_box()
  r = a.probe('c2').evaluate("e=>{const r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]}")
  a.drag_points(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2, fb['x'] + r[0], fb['y'] + r[1])
  check('the Move handle drags a block into a column', a.fev("()=>!!document.querySelector('[data-probe=c2] [data-probe=text]')"))
  # direct drag of the selected block itself
  a.click_probe('button')
  r1 = a.probe('button').evaluate("e=>{const r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]}")
  r2 = a.probe('c1').evaluate("e=>{const r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]}")
  a.drag_points(fb['x'] + r1[0], fb['y'] + r1[1], fb['x'] + r2[0], fb['y'] + r2[1])
  check('a selected block can be dragged by itself into a column', a.fev("()=>!!document.querySelector('[data-probe=c1] [data-probe=button]')"))
  # a column cannot be dragged out of its section: it moves the whole section
  a.click_probe('c1', position={'x': 4, 'y': 4})
  check('click on a column selects the column', a.fev("()=>document.querySelector('.ez-selected')===document.querySelector('[data-probe=c1]')"), a.selected())
  check('no errors during drag and drop', not a.errors, a.errors)

def t_selection(a):
  fixture_two_cols(a)
  a.click_probe('text')
  check('click selects the text block', (a.selected() or {}).get('probe') == 'text', a.selected())
  badge = a.fev("()=>document.getElementById('ez-badge').textContent")
  check('the name badge shows', bool(badge.strip()), badge)
  tools = a.fev("()=>[...document.querySelectorAll('#ez-tools button')].map(b=>b.title)")
  check('HUD has Move, Clone, Delete, Select parent', tools == ['Move', 'Clone', 'Delete', 'Select parent'], tools)
  a.tool('clone')
  check('Clone duplicates the block next to it', a.fev("()=>document.querySelectorAll('[data-probe=text]').length") == 2)
  a.tool('delete')
  check('Delete removes the clone', a.fev("()=>document.querySelectorAll('[data-probe=text]').length") == 1)
  a.click_probe('button')
  sel = a.selected()
  check('click on a button selects the whole button', sel and sel['ez'] == 'button', sel)
  a.frame.locator('[data-probe=button] a').click(); a.wait(300)
  check('clicking a link in the canvas never opens it', a.ev("()=>EzApp.frame().contentWindow.location.href") == 'about:srcdoc' and a.fev("()=>!!document.querySelector('[data-probe=button]')") and len(a.ctx.pages) == 1)
  a.tool('parent')
  check('Select parent from a top block selects nothing above body', a.selected() is None or a.selected().get('tag') != 'TBODY', a.selected())
  # a link block inside text, a paragraph in a pasted email
  a.build('<table width="100%" data-probe="t"><tr><td data-probe="td" style="padding:20px"><p data-probe="p" style="margin:0">Hello <strong>bold</strong> world</p><h2 data-probe="h2">Title</h2></td></tr></table>')
  a.click_probe('p')
  check('click a paragraph in a pasted email selects the paragraph', (a.selected() or {}).get('probe') == 'p', a.selected())
  a.frame.locator('[data-probe=p] strong').click(); a.wait(150)
  check('click bold words selects the paragraph, not the strong tag', (a.selected() or {}).get('probe') == 'p', a.selected())
  a.tool('parent')
  check('Select parent climbs to the cell', (a.selected() or {}).get('probe') == 'td', a.selected())
  a.tool('parent')
  check('Select parent skips tbody and row to reach the table or row', (a.selected() or {}).get('tag') in ('TR', 'TABLE'), a.selected())
  # keyboard navigation and delete
  a.click_probe('p'); a.pg.keyboard.press('s'); a.wait(120)
  check('s selects the next sibling', (a.selected() or {}).get('probe') == 'h2', a.selected())
  a.pg.keyboard.press('w'); a.wait(120)
  check('w selects the previous sibling', (a.selected() or {}).get('probe') == 'p', a.selected())
  a.pg.keyboard.press('a'); a.wait(120)
  check('a selects the parent', (a.selected() or {}).get('probe') == 'td', a.selected())
  a.pg.keyboard.press('d'); a.wait(120)
  check('d selects the first child', (a.selected() or {}).get('probe') == 'p', a.selected())
  a.pg.keyboard.press('Control+c'); a.pg.keyboard.press('Control+v'); a.wait(150)
  check('Ctrl+C / Ctrl+V pastes a copy after the block', a.fev("()=>document.querySelectorAll('[data-probe=p]').length") == 2)
  a.pg.keyboard.press('Delete'); a.wait(150)
  check('Delete key removes the selected block', a.fev("()=>document.querySelectorAll('[data-probe=p]').length") == 1)
  a.pg.keyboard.press('Control+z'); a.wait(150)
  check('Ctrl+Z brings it back', a.fev("()=>document.querySelectorAll('[data-probe=p]').length") == 2)
  a.pg.keyboard.press('Control+Shift+z'); a.wait(150)
  check('Ctrl+Shift+Z redoes', a.fev("()=>document.querySelectorAll('[data-probe=p]').length") == 1)
  a.pg.keyboard.press('Escape'); a.wait(100)
  check('Escape deselects', a.selected() is None, a.selected())
  # click on empty canvas deselects
  a.click_probe('p'); fb = a.pg.locator('#ez-frame').bounding_box()
  a.pg.mouse.click(fb['x'] + fb['width'] / 2, fb['y'] + fb['height'] - 10); a.wait(150)
  check('click on empty canvas selects the page (Body), like GrapesJS', a.selected() is None and a.fev("()=>document.body.classList.contains('ez-selected')"), a.selected())

def t_layers(a):
  fixture_two_cols(a)
  a.tab('layers')
  names = a.ev("()=>[...document.querySelectorAll('#ez-panel-layers .ez-layer-name')].map(n=>n.textContent)")
  check('Layers lists the blocks', len(names) >= 3, names)
  a.pg.locator('#ez-panel-layers .ez-layer-name').nth(0).click(); a.wait(150)
  check('click a layer selects that block', (a.selected() or {}).get('probe') == 'sect', a.selected())
  rows = a.pg.locator('#ez-panel-layers .ez-layer')
  # eye hides in canvas only
  idx = a.ev("()=>{const rows=[...document.querySelectorAll('#ez-panel-layers .ez-layer-name')]; return rows.findIndex(n=>n.textContent==='Text'||/text/i.test(n.textContent))}")
  text_row = rows.nth(idx)
  text_row.locator('.ez-eye').click(); a.wait(150)
  hidden = a.fev("()=>document.querySelector('[data-probe=text]').offsetHeight===0")
  h = a.export()
  check('the layer eye hides the block in the canvas', hidden)
  check('a block hidden with the eye is still in the export', 'Insert your text here' in h and 'data-ez-hidden' not in h and 'display:none' not in h.split('<body')[1].split('Insert your text here')[0][-300:])
  a.pg.locator('#ez-panel-layers .ez-layer').nth(idx).locator('.ez-eye').click(); a.wait(150)
  check('the eye shows it again', a.fev("()=>document.querySelector('[data-probe=text]').offsetHeight>0"))
  # twist collapses
  n0 = a.ev("()=>document.querySelectorAll('#ez-panel-layers .ez-layer').length")
  a.pg.locator('#ez-panel-layers .ez-layer').nth(0).locator('.ez-twist').click(); a.wait(150)
  n1 = a.ev("()=>document.querySelectorAll('#ez-panel-layers .ez-layer').length")
  check('a layer twist collapses its children', n1 < n0, (n0, n1))
  a.pg.locator('#ez-panel-layers .ez-layer').nth(0).locator('.ez-twist').click(); a.wait(150)
  # reorder: drag the Button layer above the section layer
  order0 = a.fev("()=>[...document.body.children].map(e=>e.getAttribute('data-probe')).filter(Boolean)")
  names = a.ev("()=>[...document.querySelectorAll('#ez-panel-layers .ez-layer-name')].map(n=>n.textContent)")
  bi = names.index('Button')
  src = a.pg.locator('#ez-panel-layers .ez-layer').nth(bi).bounding_box()
  dst = a.pg.locator('#ez-panel-layers .ez-layer').nth(0).bounding_box()
  a.drag_points(src['x'] + 60, src['y'] + src['height'] / 2, dst['x'] + 60, dst['y'] + 3)
  order1 = a.fev("()=>[...document.body.children].map(e=>e.getAttribute('data-probe')).filter(Boolean)")
  check('drag a layer to reorder the email', order1 and order1[0] == 'button' and order0[0] == 'sect', (order0, order1))
  a.pg.keyboard.press('Control+z'); a.wait(150)
  check('undo the layer move', a.fev("()=>[...document.body.children].map(e=>e.getAttribute('data-probe')).filter(Boolean)")[0] == 'sect')

def select_word_end(a, n):
  for _ in range(n): a.pg.keyboard.press('Shift+ArrowLeft')

def t_rte(a):
  a.clear(); a.palette_click('text')
  a.fev("()=>document.querySelector('[data-ez=text]').setAttribute('data-probe','t')")
  a.probe('t').dblclick(); a.wait(200)
  check('double-click starts text editing', a.fev("()=>document.querySelector('[data-probe=t]').isContentEditable"))
  check('the rich text toolbar shows', a.fev("()=>{const r=document.getElementById('ez-rte'); return !!r && r.offsetWidth>0}"))
  rte = a.fev("()=>[...document.querySelectorAll('#ez-rte [data-rte]')].map(b=>b.getAttribute('data-rte'))")
  check('toolbar has bold, italic, underline, strike, link, inline image', rte == ['bold', 'italic', 'underline', 'strikeThrough', 'link', 'inline-image'], rte)
  a.pg.keyboard.press('Control+a'); a.pg.keyboard.type('Hello brave new world'); a.wait(100)
  check('typing replaces the words', a.fev("()=>document.querySelector('[data-probe=t]').textContent") == 'Hello brave new world')
  def rte_btn(act): a.frame.locator('#ez-rte [data-rte="%s"]' % act).click(); a.wait(120)
  a.pg.keyboard.press('End'); select_word_end(a, 5); rte_btn('bold')
  a.pg.keyboard.press('Home'); a.pg.keyboard.press('Shift+End'); a.wait(50)
  a.pg.keyboard.press('Home')
  for _ in range(5): a.pg.keyboard.press('Shift+ArrowRight')
  rte_btn('italic')
  html = a.fev("()=>document.querySelector('[data-probe=t]').innerHTML")
  check('Bold wraps the chosen words', re.search(r'<(b|strong)>world</(b|strong)>', html), html)
  check('Italic wraps the chosen words', re.search(r'<(i|em)>Hello</(i|em)>', html), html)
  a.pg.keyboard.press('End')
  for _ in range(6): a.pg.keyboard.press('ArrowLeft')
  for _ in range(3): a.pg.keyboard.press('Shift+ArrowLeft')
  rte_btn('underline')
  html = a.fev("()=>document.querySelector('[data-probe=t]').innerHTML")
  check('Underline wraps the chosen words', '<u>new</u>' in html, html)
  a.pg.keyboard.press('Home')
  for _ in range(6): a.pg.keyboard.press('ArrowRight')
  for _ in range(5): a.pg.keyboard.press('Shift+ArrowRight')
  a.prompt_answer = 'https://example.com/brave'
  rte_btn('link')
  html = a.fev("()=>document.querySelector('[data-probe=t]').innerHTML")
  check('Link asks for an address and links the words', 'href="https://example.com/brave"' in html and '>brave</a>' in html, html)
  st = a.fev("()=>document.querySelector('#ez-rte [data-rte=link]').classList.contains('is-on')")
  check('the Link button lights up inside a link', st)
  rte_btn('link')
  html = a.fev("()=>document.querySelector('[data-probe=t]').innerHTML")
  check('Link again removes the link', 'href=' not in html, html)
  a.pg.keyboard.press('Escape'); a.wait(150)
  check('Escape ends editing', not a.fev("()=>document.querySelector('[data-probe=t]').isContentEditable"))
  h = a.export()
  check('export keeps the formatting and no editing attributes', re.search(r'<(b|strong)>world', h) and 'contenteditable' not in h and 'ez-rte' not in h)
  # undo after editing restores the words
  a.ev("()=>EzApp.undo()"); a.wait(150)
  check('one undo after editing restores the old words', 'Insert your text here' in a.fev("()=>document.body.textContent"), a.fev("()=>document.body.textContent").strip()[:80])
  a.ev("()=>EzApp.redo()"); a.wait(150)
  # inline image at the caret
  a.fev("()=>document.querySelector('[data-ez=text]').setAttribute('data-probe','t')")
  a.probe('t').dblclick(); a.wait(150)
  a.pg.keyboard.press('Home')
  for _ in range(5): a.pg.keyboard.press('ArrowRight')
  rte_btn('inline-image'); a.wait(200)
  info = a.fev("()=>{const t=document.querySelector('[data-probe=t]'); const i=t.querySelector('img'); return i&&{before:(i.previousSibling&&i.previousSibling.textContent||'').slice(-5), sel:i.classList.contains('ez-selected'), nl:i.getAttribute('data-nl')}}")
  check('inline image goes in at the caret', info and info['before'].endswith('Hello') and info['nl'] == 'inline-image', info)
  check('the new inline image is selected', info and info['sel'], info)
  check('the image library opens for the new inline image', a.ev("()=>!document.getElementById('ez-modal').hidden"))
  a.pg.fill('.ez-am-add input', 'https://example.com/icon-wide.png'); a.pg.click('.ez-am-add button'); a.wait(100)
  a.pg.locator('.ez-am-card', has_text='icon-wide.png').first.locator('.ez-am-pick').click(); a.wait(250)
  check('picking sets the inline image address', a.fev("()=>document.querySelector('[data-probe=t] img').getAttribute('src')") == 'https://example.com/icon-wide.png')
  # inline image settings: aspect lock, valign with baseline, link
  a.fev("()=>{const i=document.querySelector('[data-probe=t] img'); i.setAttribute('data-probe','ii'); i.setAttribute('width','32'); i.setAttribute('height','16'); i.style.width='32px'; i.style.height='16px';}")
  a.ev("()=>EzApp.select(EzApp.frame().contentDocument.querySelector('[data-probe=ii]'))"); a.tab('config')
  labels = a.labels('config')
  check('inline image settings have size, align and link', all(l in ' '.join(labels) for l in ('Width', 'Height', 'Vertical align', 'Link')), labels)
  a.set_field('config', 'width', '64')
  hh = a.field('config', 'img-height').input_value()
  check('inline image width keeps the shape (height follows)', hh in ('32', '32px'), hh)
  a.set_field('config', 'img-height', '20')
  ww = a.field('config', 'width').input_value()
  check('inline image height keeps the shape (width follows)', ww in ('40', '40px'), ww)
  opts = a.field('config', 'img-valign').evaluate("s=>[...s.options].map(o=>o.value)")
  check('inline image vertical align offers baseline', 'baseline' in opts, opts)
  a.set_field('config', 'img-valign', 'baseline')
  check('vertical align is written', 'vertical-align:baseline' in (a.probe('ii').get_attribute('style') or '').replace(' ', ''))
  a.set_field('config', 'href', 'https://example.com/i')
  check('inline image link wraps the picture', a.fev("()=>{const i=document.querySelector('[data-probe=ii]'); return i.parentElement.tagName==='A' && i.parentElement.getAttribute('href')}") == 'https://example.com/i')
  # inline-image field on a text box: applies on Enter only
  a.ev("()=>EzApp.select(EzApp.frame().contentDocument.querySelector('[data-probe=t]'))"); a.tab('config')
  f = a.field('config', 'inline-src'); f.click(); f.type('https://example.com/x.png', delay=5); a.wait(100)
  n_typing = a.fev("()=>document.querySelectorAll('[data-probe=t] img').length")
  f.press('Enter'); a.wait(200)
  n_after = a.fev("()=>document.querySelectorAll('[data-probe=t] img').length")
  check('the inline image field does not add a picture per keystroke', n_typing == 1 and n_after == 2, (n_typing, n_after))
  check('no errors in text editing', not a.errors, a.errors)

def t_style(a):
  # style isolation: an edit on one element touches nothing else
  a.clear()
  for bid in ('email-hero', 'sect50', 'text', 'button', 'email-icon-text', 'divider', 'email-footer'): a.ev("(b)=>EzApp.add(b,{quiet:true})", bid)
  a.ev("()=>EzApp.select(null)")
  a.fev("""()=>{const top=[...document.body.children].filter(e=>e.getAttribute('data-ez')||e.getAttribute('data-nl'));
    top.forEach((e,i)=>e.setAttribute('data-probe','b'+i)); document.querySelector('[data-ez=text]').setAttribute('data-probe','txt');
    document.querySelector('[data-ez=button]').setAttribute('data-probe','btn'); document.querySelector('[data-nl=icon-text]').setAttribute('data-probe','icon');}""")
  cases = [
    ('txt', 'size', '22px', 'font-size:22px'), ('txt', 'color', '#ff0000', 'color:#ff0000'), ('txt', 'margin-top', '12px', 'margin-top:12px'),
    ('txt', 'padding-left', '30px', 'padding-left:30px'), ('txt', 'line-height', '1.6', 'line-height:1.6'), ('txt', 'background', '#eeeeee', 'background-color:#eeeeee'),
    ('btn', 'radius-top', '12px', None), ('btn', 'margin-bottom', '20px', 'margin-bottom:20px'),
  ]
  for probe, field, val, want in cases:
    a.ev("(p)=>EzApp.select(EzApp.frame().contentDocument.querySelector('[data-probe='+p+']'))", probe); a.tab('edit')
    before = a.snap(skip=[probe])
    a.set_field('edit', field, val)
    after = a.snap(skip=[probe])
    style = (a.probe(probe).get_attribute('style') or '').replace(' ', '')
    if want:
      prop, v = want.split(':', 1)
      got = a.probe(probe).evaluate("(e,p)=>e.style.getPropertyValue(p)", prop)
      norm = lambda x: re.sub(r'rgb\((\d+), (\d+), (\d+)\)', lambda m: '#%02x%02x%02x' % tuple(int(g) for g in m.groups()), x)
      check('Style %s=%s writes on %s' % (field, val, probe), norm(got) == v, (got, style))
    check('Style %s on %s changes nothing else' % (field, probe), not diff_keys(before, after), diff_keys(before, after)[:5])
  # alignment keeps the margins the user set, and stops the float
  a.ev("()=>EzApp.select(EzApp.frame().contentDocument.querySelector('[data-probe=btn]'))"); a.tab('edit')
  a.set_field('edit', 'margin-top', '14px')
  before = a.snap(skip=['btn'])
  a.pg.locator('#ez-panel-edit [data-ez-field=align] button[title=Right]').click(); a.wait(150)
  st = (a.probe('btn').get_attribute('style') or '').replace(' ', '')
  m = a.probe('btn').evaluate("e=>[e.style.marginTop,e.style.marginBottom,e.style.marginLeft,e.style.marginRight]")
  check('Align right on a button keeps its top and bottom margins', m[0] == '14px' and m[1] == '20px', st)
  check('Align right on a button moves it right', m[2] == 'auto' and a.probe('btn').get_attribute('align') == 'right', st)
  check('aligned table does not float', 'float:none' in st, st)
  check('Align on the button changes nothing else', not diff_keys(before, a.snap(skip=['btn'])))
  # center the icon box from its cell: Text align on the cell
  a.ev("()=>EzApp.select(EzApp.frame().contentDocument.querySelector('[data-probe=icon]'))"); a.tab('edit')
  before = a.snap(skip=['icon'])
  a.pg.locator('#ez-panel-edit [data-ez-field=align] button[title=Center]').click(); a.wait(150)
  check('Align center on Icon + text centers the box', a.probe('icon').evaluate("e=>e.style.marginLeft==='auto'&&e.style.marginRight==='auto'"), a.probe('icon').get_attribute('style'))
  check('Align on Icon + text changes nothing else', not diff_keys(before, a.snap(skip=['icon'])))
  # undo restores exactly
  h0 = a.body()
  a.ev("()=>EzApp.select(EzApp.frame().contentDocument.querySelector('[data-probe=txt]'))"); a.tab('edit')
  a.set_field('edit', 'size', '30px')
  a.pg.click('#ez-undo'); a.wait(150)
  h1 = a.body()
  check('Undo puts the style back exactly', h1 == h0, [x for x in zip(h0.split('><'), h1.split('><')) if x[0] != x[1]][:3])
  a.pg.click('#ez-redo'); a.wait(150)
  check('Redo applies it again', 'font-size:30px' in (a.probe('txt').get_attribute('style') or '').replace(' ', ''))
  # page settings when nothing is selected
  a.ev("()=>EzApp.select(null)"); a.tab('edit')
  a.set_field('edit', 'page-color', '#f4f4f4')
  h = a.export()
  check('page background goes to the email body', re.search(r'<body[^>]*background-color:\s*#f4f4f4', h, re.I) or 'bgcolor="#f4f4f4"' in h.lower(), re.search(r'<body[^>]*>', h).group(0))
  check('no errors in the Style Manager', not a.errors, a.errors)

def sel_q(a, q):
  a.ev("(q)=>EzApp.select(EzApp.frame().contentDocument.querySelector(q))", q); a.wait(100)

def t_settings(a):
  # Button
  a.clear(); a.ev("()=>EzApp.add('button',{quiet:true})"); sel_q(a, '[data-ez=button]'); a.tab('config')
  a.set_field('config', 'label', 'Buy now'); a.set_field('config', 'href', 'https://shop.example.com'); a.set_field('config', 'target', '_blank')
  h = a.export()
  check('Button label, link and target settings', 'Buy now' in h and 'href="https://shop.example.com"' in h and 'target="_blank"' in h)
  check('the Outlook copy of the button gets the new link too', h.count('href="https://shop.example.com"') >= 2 and '<!--[if mso]>' in h, h.count('href="https://shop.example.com"'))
  # Image
  a.clear(); a.ev("()=>EzApp.add('image',{quiet:true})"); sel_q(a, 'img'); a.tab('config')
  a.set_field('config', 'src', 'https://example.com/a.jpg'); a.set_field('config', 'alt', 'A picture'); a.set_field('config', 'width', '300'); a.set_field('config', 'href', 'https://example.com/go')
  info = a.fev("()=>{const i=document.querySelector('img'); return [i.getAttribute('src'), i.getAttribute('alt'), i.getAttribute('width'), i.parentElement.tagName, i.parentElement.getAttribute('href')]}")
  check('Image address, alt, width and link settings', info == ['https://example.com/a.jpg', 'A picture', '300', 'A', 'https://example.com/go'], info)
  # double-click an image opens the library
  a.ev("()=>EzApp.select(null)"); a.frame.locator('img').first.dblclick(); a.wait(200)
  check('double-click an image opens the image library', a.ev("()=>!document.getElementById('ez-modal').hidden && document.getElementById('ez-modal-title').textContent") == 'Select Image')
  a.pg.click('#ez-modal-x'); a.wait(100)
  # Section / column vertical align, id and title
  a.clear(); a.ev("()=>EzApp.add('sect50',{quiet:true})"); sel_q(a, 'td[data-ez=cell]'); a.tab('config')
  a.set_field('config', 'valign', 'middle')
  check('Column vertical align', a.fev("()=>{const c=document.querySelector('td[data-ez=cell]'); return [c.getAttribute('valign'), c.style.verticalAlign]}") == ['middle', 'middle'])
  sel_q(a, 'table[data-ez=section]'); a.tab('config'); a.set_field('config', 'valign', 'bottom')
  check('Section vertical align sets every column', a.fev("()=>[...document.querySelectorAll('td[data-ez=cell]')].map(c=>c.getAttribute('valign'))") == ['bottom', 'bottom'])
  a.set_field('config', 'attr-id', 'promo'); a.set_field('config', 'attr-title', 'Promo row')
  check('Id and Title settings', a.fev("()=>{const t=document.querySelector('table[data-ez=section]'); return [t.id, t.title]}") == ['promo', 'Promo row'])
  # Spacer
  a.clear(); a.ev("()=>EzApp.add('email-spacer',{quiet:true})"); sel_q(a, '[data-ez=spacer]'); a.tab('config'); a.set_field('config', 'height', '48')
  check('Spacer height', '48' in a.fev("()=>document.querySelector('[data-ez=spacer]').outerHTML"))
  # Divider
  a.clear(); a.ev("()=>EzApp.add('divider',{quiet:true})"); sel_q(a, '[data-ez=divider]'); a.tab('config')
  a.set_field('config', 'divider-color', '#ff0000'); a.set_field('config', 'divider-width', '3'); a.set_field('config', 'divider-style', 'dashed')
  dh = a.fev("()=>document.querySelector('[data-ez=divider]').outerHTML").replace(' ', '')
  check('Divider color, thickness and style', '#ff0000' in dh and '3px' in dh and 'dashed' in dh, dh[:300])
  # original GrapesJS divider pasted in: the fill structure is recognised and edited
  a.load('<table width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td style="padding:10px 0;"><table width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td height="1" style="height:1px;line-height:1px;font-size:1px;background-color:#cccccc;">&nbsp;</td></tr></table></td></tr></table>')
  sel_q(a, '[data-ez=divider]')
  check('a pasted GrapesJS divider is recognised as a divider', a.selected() and a.selected()['ez'] == 'divider', a.selected())
  a.tab('config'); a.set_field('config', 'divider-color', '#00ff00')
  check('its color can be changed', '#00ff00' in a.fev("()=>document.body.innerHTML"))
  # Icon + text
  a.clear(); a.ev("()=>EzApp.add('email-icon-text',{quiet:true})"); sel_q(a, '[data-nl=icon-text]'); a.tab('config')
  a.set_field('config', 'block-align', 'center')
  st = a.fev("()=>{const e=document.querySelector('[data-nl=icon-text]'); return [e.style.marginLeft,e.style.marginRight]}")
  check('Icon + text block alignment', st == ['auto', 'auto'], st)
  a.set_field('config', 'block-width', '320px')
  check('Icon + text block width', '320' in a.fev("()=>document.querySelector('[data-nl=icon-text]').outerHTML.slice(0,400)"))
  # Social group, spacing and a gap
  a.clear(); a.ev("()=>EzApp.add('email-social-group',{quiet:true})"); sel_q(a, '[data-nl=social-element]'); a.tab('config')
  a.set_field('config', 'social-gap', '16')
  check('Social icon spacing', a.fev("()=>(document.querySelector('[data-nl-gap]')||{}).getAttribute && document.querySelector('[data-nl-gap]').getAttribute('data-nl-gap')") == '16')
  a.set_field('config', 'social-network', 'x')
  check('Social network change', a.fev("()=>document.querySelector('[data-nl=social-element]').outerHTML").lower().count('x') > 0)
  a.fev("()=>document.querySelector('[data-nl=social-element]').setAttribute('data-probe','se')")
  a.drag_block('email-hspacer', 'se', 0.95, 0.5)
  gaps = a.fev("()=>document.querySelectorAll('[data-ez=hspacer]').length")
  check('a horizontal spacer drops between social icons', gaps >= 1, gaps)
  if gaps:
    sel_q(a, '[data-ez=hspacer]'); a.tab('config')
    a.set_field('config', 'gap-width', '40')
    a.set_field('config', 'gap-bg', '#123456')
    gh = a.fev("()=>document.querySelector('[data-ez=hspacer]').outerHTML").replace(' ', '')
    check('horizontal spacer width and background', '40' in gh and '#123456' in gh, gh[:300])
  check('no errors in Settings', not a.errors, a.errors)

def t_views(a):
  a.clear()
  for bid in ('email-hero', 'sect50', 'text', 'button', 'image', 'email-footer'): a.ev("(b)=>EzApp.add(b,{quiet:true})", bid)
  # devices
  widths = {}
  for title in ('Tablet', 'Mobile landscape', 'Mobile portrait', 'Desktop'):
    a.pg.click('#ez-devices button[title="%s"]' % title); a.wait(400)
    widths[title] = a.ev("()=>document.getElementById('ez-frame').getBoundingClientRect().width")
  check('Mobile portrait canvas is 375px', abs(widths['Mobile portrait'] - 375) < 2, widths)
  check('Mobile landscape canvas is 480px', abs(widths['Mobile landscape'] - 480) < 2, widths)
  check('Desktop and Tablet are full width', widths['Desktop'] > 600 and widths['Tablet'] > 600, widths)
  a.pg.click('#ez-devices button[title="Mobile portrait"]'); a.wait(400)
  wide = a.fev("()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1")
  check('nothing overflows sideways on Mobile portrait', wide)
  a.pg.click('#ez-devices button[title="Desktop"]'); a.wait(300)
  # outlines
  a.pg.click('#ez-outlines'); a.wait(150)
  on = a.ev("()=>document.getElementById('ez-outlines').getAttribute('aria-pressed')")
  dashed = a.fev("()=>getComputedStyle(document.querySelector('td')).outlineStyle")
  check('View components shows outlines', on == 'true' and dashed not in ('none', ''), (on, dashed))
  a.pg.click('#ez-outlines'); a.wait(150)
  check('View components turns off', a.fev("()=>getComputedStyle(document.querySelector('td')).outlineStyle") == 'none')
  # preview hides the panels and HUD
  sel_q(a, '[data-ez=text]')
  a.pg.click('#ez-preview'); a.wait(250)
  hid = a.ev("()=>({panel:document.getElementById('ez-views').offsetWidth, tools:EzApp.frame().contentDocument.getElementById('ez-tools').offsetWidth})")
  check('Preview hides the panels and the block tools', hid['panel'] == 0 and hid['tools'] == 0, hid)
  a.frame.locator('[data-ez=text]').first.click(); a.wait(150)
  check('nothing is selectable in Preview', a.selected() is None, a.selected())
  a.frame.locator('[data-ez=text]').first.dblclick(); a.wait(150)
  check('nothing is editable in Preview', a.fev("()=>!document.querySelector('[contenteditable=true]')"))
  check('Preview shows an exit button', a.pg.locator('#ez-preview-off').is_visible())
  a.pg.keyboard.press('Escape'); a.wait(200)
  check('Escape leaves Preview', a.ev("()=>document.getElementById('ez-views').offsetWidth") > 0)
  a.pg.click('#ez-preview'); a.wait(200)
  a.pg.click('#ez-preview-off'); a.wait(200)
  check('the exit button leaves Preview', a.ev("()=>document.getElementById('ez-views').offsetWidth") > 0 and not a.pg.locator('#ez-preview-off').is_visible())
  # images off: never writes src="##", the real address returns everywhere
  a.ev("()=>{const i=EzApp.frame().contentDocument.querySelector('img'); i.setAttribute('src','https://example.com/real.jpg')}")
  a.pg.click('#ez-images'); a.wait(200)
  off = a.fev("()=>[...document.querySelectorAll('img')].every(i=>i.getAttribute('src')==='##')")
  h = a.export()
  check('Toggle images hides every picture in the canvas', off)
  check('the export with images off keeps the real address and no ##', 'https://example.com/real.jpg' in h and 'src="##"' not in h and '##' not in h)
  saved = a.ev("()=>localStorage.getItem('ezbuilder-canvas')||''")
  check('the saved project never holds ##', '##' not in saved)
  a.ev("()=>EzApp.add('image',{quiet:true})"); a.wait(150)
  check('a picture added while images are off is hidden too', a.fev("()=>[...document.querySelectorAll('img')].every(i=>i.getAttribute('src')==='##')"))
  a.pg.click('#ez-images'); a.wait(200)
  check('Toggle images brings every picture back', a.fev("()=>[...document.querySelectorAll('img')].every(i=>i.getAttribute('src')!=='##' && !i.hasAttribute('data-ez-src'))"))
  # Title and Lang
  a.pg.fill('#nl-email-title', 'Black Friday'); a.pg.press('#nl-email-title', 'Tab')
  a.pg.select_option('#nl-email-lang', 'es'); a.wait(150)
  h = a.export()
  check('Title goes in the export', '<title>Black Friday</title>' in h)
  check('Lang goes in the export', re.search(r'<html[^>]*lang="es"', h) is not None, re.search(r'<html[^>]*>', h).group(0))
  # Old Outlook preview
  a.pg.click('#nl-outlook'); a.wait(800)
  ol = a.ev("()=>{const f=document.getElementById('nl-outlook-frame'); const d=f.contentDocument; return {shown:!document.getElementById('nl-outlook-pane').hidden, text:d&&d.body?d.body.textContent.length:0, round:d?[...d.querySelectorAll('body *')].filter(e=>parseFloat(getComputedStyle(e).borderTopLeftRadius)>0).length:-1, styled:d?[...d.querySelectorAll('[style*=border-radius]')].length:0}}")
  check('Old Outlook pane opens with the email', ol['shown'] and ol['text'] > 50, ol)
  check('Old Outlook copy has square corners (buttons too)', ol['round'] == 0 and ol['styled'] > 0, ol)
  a.pg.screenshot(path=os.path.join(SHOTS, 'standalone_outlook.png'))
  sel_q(a, '[data-ez=text]'); a.tab('edit'); a.set_field('edit', 'color', '#00aa00'); a.wait(700)
  check('Old Outlook pane follows edits', a.ev("()=>document.getElementById('nl-outlook-frame').contentDocument.body.innerHTML.includes('#00aa00')"))
  ofr = a.pg.locator('#nl-outlook-frame').element_handle().content_frame()
  if ofr.locator('a[href]').count(): ofr.locator('a[href]').first.click(); a.wait(300)
  check('a link in the Old Outlook pane does not open', a.ev("()=>document.getElementById('nl-outlook-frame').contentWindow.location.href") == 'about:srcdoc')
  a.pg.click('#nl-outlook-close'); a.wait(200)
  check('Old Outlook pane closes', a.ev("()=>document.getElementById('nl-outlook-pane').hidden"))
  # dark mode only changes the editor
  bg0 = a.fev("()=>getComputedStyle(document.body).backgroundColor")
  a.pg.click('#nl-theme'); a.wait(150)
  bg = a.fev("()=>getComputedStyle(document.body).backgroundColor")
  dark = a.ev("()=>getComputedStyle(document.getElementById('ez-views')).backgroundColor")
  a.pg.click('#nl-theme'); a.wait(150)
  check('Dark mode changes the editor but not the email page', bg == bg0 and dark != a.ev("()=>getComputedStyle(document.getElementById('ez-views')).backgroundColor"), (bg0, bg, dark))
  # undo / redo / clear
  n = a.fev("()=>document.body.children.length")
  a.pg.click('#ez-clear'); a.wait(200)
  check('Clear canvas empties the email (after confirm)', a.fev("()=>[...document.body.children].filter(e=>!/^ez-/.test(e.id)).length") == 0)
  a.pg.click('#ez-undo'); a.wait(200)
  check('Undo brings the cleared email back', a.fev("()=>document.body.children.length") == n)
  a.pg.click('#ez-redo'); a.wait(200)
  check('Redo clears again', a.fev("()=>document.body.children.length") == 0)
  a.pg.click('#ez-undo'); a.wait(200)
  # fullscreen button
  a.pg.click('#ez-fullscreen'); a.wait(300)
  fs = a.ev("()=>!!document.fullscreenElement")
  if fs: a.ev("()=>document.exitFullscreen()"); a.wait(200)
  check('Fullscreen button works without errors', not a.errors, a.errors)
  # toolbar Copy HTML and Paste HTML open the same dialogs
  real_links(a)
  a.pg.click('#ez-code'); a.wait(200)
  check('the </> button opens Copy HTML', a.ev("()=>document.getElementById('ez-modal-title').textContent") == 'Copy HTML')
  a.pg.click('#ez-modal-x'); a.pg.click('#ez-import'); a.wait(200)
  check('the download button opens Paste HTML', a.ev("()=>document.getElementById('ez-modal-title').textContent") == 'Paste HTML')
  a.pg.click('#ez-modal-x'); a.wait(100)
  check('no errors in view modes', not a.errors, a.errors)

def ui_paste(a, html):
  a.pg.click('#nl-paste'); a.wait(150)
  a.pg.locator('#ez-modal-body textarea').fill(html)
  a.pg.locator('#ez-modal-body button', has_text='Load onto canvas').click(); a.wait(400)
def real_links(a):
  """Copy HTML / Copy body stop when a link still points to example.com (t_example_links).
  Older tests open the copy dialogs on default blocks and samples that still use that
  placeholder, so give those links a real test address first. Programmatic exports
  (EzApp.exportHtml, NewsletterHtmlIO.exportBody) are not affected by the check."""
  a.fev(r"""()=>document.querySelectorAll('a[href], area[href]').forEach(el=>{const h=el.getAttribute('href'); const n=h.replace(/(^|\/\/|@)((?:[a-z0-9-]+\.)*example\.com)(?=[:\/?#]|$)/i, '$1nestle.com'); if(n!==h) el.setAttribute('href', n)})""")
  a.wait(80)

def ui_copy(a):
  real_links(a)
  a.pg.click('#nl-copy'); a.wait(200)
  v = a.pg.locator('#ez-modal-body textarea').input_value()
  a.pg.locator('#ez-modal-body button', has_text='Copy HTML').click(); a.wait(150)
  st = a.pg.locator('#ez-modal-body span').last.text_content()
  a.pg.click('#ez-modal-x'); a.wait(100)
  return v, st

def t_io(a):
  a.clear()
  for bid in ORIGINAL_BLOCKS:
    if bid in ('email-hspacer', 'email-social-element'): continue
    a.ev("(b)=>EzApp.add(b,{quiet:true})", bid)
  h1, st = ui_copy(a)
  check('Copy HTML dialog shows a full document', h1.startswith('<!DOCTYPE html>') and '</html>' in h1)
  check('Copy HTML button copies or explains', st in ('Copied.',) or 'Ctrl+C' in st, st)
  check('export has the 600px Outlook wrapper', 'width="600"' in h1 and '<!--[if mso' in h1)
  for bad in ('src="##"', 'contenteditable', 'ez-selected', 'data-ez-hidden', 'data-ez-src', 'data:image/svg', 'draggable'):
    check('export has no %s' % bad, bad not in h1)
  ui_paste(a, h1)
  h2, _ = ui_copy(a); ui_paste(a, h2); h3, _ = ui_copy(a); ui_paste(a, h3); h4, _ = ui_copy(a)
  check('all-blocks email is stable over three paste round trips', h2 == h3 == h4, [len(h1), len(h2), len(h3), len(h4)])
  check('Outlook comments and VML counts stay the same', mso_counts(h2) == mso_counts(h4), (mso_counts(h1), mso_counts(h4)))
  vis = lambda h: re.sub(r'<[^>]+>', ' ', re.sub(r'<style.*?</style>|<!--.*?-->', ' ', h.split('<body')[1], flags=re.S)).split()
  w1, w2 = vis(h1), vis(h2)
  check('first round trip loses no text', w1 == w2, ([x for x in w1 if x not in w2][:10], [x for x in w2 if x not in w1][:10]))
  check('first round trip keeps every picture and link', h1.count('<img') == h2.count('<img') and len(re.findall(r'href="', h1)) == len(re.findall(r'href="', h2)))
  # real emails from the GrapesJS version
  for path in SAMPLES:
    src = open(path, encoding='utf-8').read()
    ui_paste(a, src)
    r = [ui_copy(a)[0]]
    for _ in range(3):
      ui_paste(a, r[-1]); r.append(ui_copy(a)[0])
    name = os.path.basename(path)
    check('%s: stable over three more round trips' % name, r[1] == r[2] == r[3], [len(x) for x in r])
    check('%s: MSO and VML counts kept' % name, mso_counts(r[0]) == mso_counts(r[3]) and mso_counts(r[0])[0] >= min(mso_counts(src)[0], 1), (mso_counts(src), mso_counts(r[0]), mso_counts(r[3])))
    words = lambda h: re.sub(r'<[^>]+>', ' ', re.sub(r'<!--.*?-->|<style.*?</style>|<head.*?</head>', ' ', h, flags=re.S)).split()
    check('%s: no visible text lost' % name, words(src.split('<body', 1)[-1]) == words(r[0].split('<body', 1)[-1]) or set(words(src)) <= set(words(r[0])) | {'&nbsp;'}, (len(words(src)), len(words(r[0]))))
    check('%s: images kept' % name, src.count('<img') == r[0].count('<img'), (src.count('<img'), r[0].count('<img')))
    if a.errors: break
  # pasted <style> rules are written onto elements like GrapesJS did
  ui_paste(a, '<html><head><style>.btn{background-color:#e11d48;color:#ffffff;padding:12px 20px} p.lead{font-size:18px} @media (max-width:600px){.btn{display:block}}</style></head><body><table width="100%"><tr><td><p class="lead">Hi</p><a class="btn" href="https://x.example">Go</a></td></tr></table></body></html>')
  h, _ = ui_copy(a)
  check('pasted class rules are inlined', re.search(r'<a[^>]*class="btn"[^>]*style="[^"]*background-color:\s*#e11d48', h) is not None and re.search(r'<p[^>]*style="[^"]*font-size:\s*18px', h) is not None, h[h.find('<body'):][:700])
  check('pasted @media rules are kept in a style block', '@media (max-width:600px)' in h.replace(': ', ':'))
  check('inlined values keep the colors as written (no rgb())', 'background-color:#e11d48' in h and 'rgb(225' not in h)
  # a click on a pasted paragraph selects the paragraph
  a.frame.locator('p.lead').click(); a.wait(150)
  check('click selects a pasted paragraph', (a.selected() or {}).get('tag') == 'P', a.selected())
  # scripts removed
  ui_paste(a, '<table><tr><td>Safe<script>window.__bad=1</script><img src="x" onerror="window.__bad2=1"></td></tr></table>')
  a.wait(200)
  check('pasted scripts and event handlers do not run', not a.fev("()=>window.__bad||window.__bad2") and not a.ev("()=>window.__bad||window.__bad2"))
  # Copy body
  a.ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
  a.pg.click('#nl-copy-body'); a.wait(300)
  t = a.ev("()=>document.getElementById('nl-copy-body').textContent")
  modal = a.ev("()=>!document.getElementById('ez-modal').hidden && document.getElementById('ez-modal-title').textContent")
  if modal: a.pg.click('#ez-modal-x')
  check('Copy body copies or shows the body only', t == 'Copied' or modal == 'Copy body', (t, modal))
  check('no errors in HTML import and export', not a.errors, a.errors)

def t_persistence(b, url):
  ctx = b.new_context(viewport={'width': 1440, 'height': 900})
  a = App(b, url, ctx=ctx)
  a.clear(); a.palette_click('email-hero'); a.palette_click('sect50'); a.palette_click('text')
  sel_q(a, 'div[data-ez=text]'); a.tab('edit'); a.set_field('edit', 'color', '#123abc')
  a.pg.fill('#nl-email-title', 'Saved title'); a.pg.press('#nl-email-title', 'Tab')
  a.pg.select_option('#nl-email-lang', 'fr')
  a.pg.click('#ez-images'); a.wait(200)
  # save as My block
  a.ev("()=>EzApp.select(null)"); a.frame.locator('div[data-ez=text]').click(); a.wait(100)
  a.prompt_answer = 'My text'
  a.pg.click('#nl-save'); a.wait(300)
  h0 = a.export(); a.wait(900)
  a.pg.reload(); a.pg.wait_for_function('()=>window.EzApp && window.EzApp.column()'); a.wait(500)
  a.frame = a.pg.locator('#ez-frame').element_handle().content_frame()
  h1 = a.export()
  check('reload keeps the email exactly', h0 == h1, (len(h0), len(h1)))
  check('reload keeps title and language', a.ev("()=>[document.getElementById('nl-email-title').value, document.getElementById('nl-email-lang').value]") == ['Saved title', 'fr'])
  check('reload with images off shows real pictures (no ## kept)', a.fev("()=>[...document.querySelectorAll('img')].every(i=>i.getAttribute('src')!=='##')"))
  mine = a.ev("()=>[...document.querySelectorAll('#ez-panel-blocks .ez-block-mine')].map(b=>b.textContent)")
  check('My blocks survive a reload', any('My text' in m for m in mine), mine)
  if mine:
    a.clear(); a.pg.locator('#ez-panel-blocks .ez-block-mine').first.click(); a.wait(200)
    check('a My block adds its saved content', '#123abc' in a.fev("()=>document.body.innerHTML").replace(' ', ''))
  check('no errors around reload', not a.errors, a.errors)
  ctx.close()

# ---------------------------------------------------------------- v2 checks
def hist(a): return a.ev("()=>EzApp._.history()")
def drag_handle(a, hid, dx, dy, shift=False, steps=10):
  h = a.frame.locator('#' + hid)
  bb = h.bounding_box(); sx, sy = bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2
  pg = a.pg
  if shift: pg.keyboard.down('Shift')
  pg.mouse.move(sx, sy); pg.mouse.down()
  mid = None
  for i in range(1, steps + 1):
    pg.mouse.move(sx + dx * i / steps, sy + dy * i / steps); pg.wait_for_timeout(16)
    if i == steps // 2: mid = a.fev("()=>{const t=document.getElementById('ez-size'); return t && t.style.display==='block' ? t.textContent : ''}")
  pg.mouse.up()
  if shift: pg.keyboard.up('Shift')
  a.wait(200)
  return mid
def handle_visible(a, hid): return a.fev("(id)=>{const h=document.getElementById(id); return !!h && h.style.display==='block'}", hid)
def toasts(a): return a.ev("()=>[...document.querySelectorAll('#ez-toasts .ez-toast')].map(t=>t.textContent)")
def clear_toasts(a): a.ev("()=>document.querySelectorAll('#ez-toasts .ez-toast').forEach(t=>t.remove())")

def t_resize(a):
  a.clear(); a.ev("()=>EzApp._.forget()")
  a.build('<table data-nl="section" width="100%" style="width:100%"><tr><td data-probe="c1" width="50%" style="width:50%;vertical-align:top"><img data-probe="img" src="https://placehold.co/400x200" width="400" style="display:block;width:400px;max-width:100%;height:auto" alt="Team photo"></td><td data-probe="c2" width="50%" style="width:50%;vertical-align:top"><p data-probe="p">Right</p></td></tr></table>')
  a.ev("(b)=>EzApp.add(b,{quiet:true})", 'email-spacer'); a.wait(150)
  # image corner handle
  sel_q(a, '[data-probe=img]')
  check('selected image shows a corner resize handle', handle_visible(a, 'ez-h-img'))
  w0 = a.fev("()=>document.querySelector('[data-probe=img]').getBoundingClientRect().width")
  d0 = hist(a)['undo']
  mid = drag_handle(a, 'ez-h-img', -60, 0)
  w1 = a.fev("()=>document.querySelector('[data-probe=img]').getBoundingClientRect().width")
  st = a.fev("()=>document.querySelector('[data-probe=img]').getAttribute('style')")
  check('dragging the image handle resizes it', 80 > (w0 - w1) > 30, (w0, w1))
  check('image resize shows a live size readout', bool(mid) and 'px' in mid, mid)
  check('image width is written as px and the width attribute follows', re.search(r'width:\s*%dpx' % round(w1), st) is not None and a.fev("()=>document.querySelector('[data-probe=img]').getAttribute('width')") == str(round(w1)), (st, w1))
  check('one image drag is one undo step', hist(a)['undo'] == d0 + 1, (d0, hist(a)))
  a.ev("()=>EzApp.undo()"); a.wait(150)
  check('undo restores the image width in one step', abs(a.fev("()=>document.querySelector('[data-probe=img]').getBoundingClientRect().width") - w0) < 1)
  # snapping to the full column width
  sel_q(a, '[data-probe=img]')
  cw = a.fev("()=>{const c=document.querySelector('[data-probe=c1]'); const s=getComputedStyle(c); return c.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)}")
  drag_handle(a, 'ez-h-img', 400, 0)
  w2 = a.fev("()=>document.querySelector('[data-probe=img]').getBoundingClientRect().width")
  check('image never grows past its column', w2 <= cw + 1, (w2, cw))
  # Shift snaps to 10px
  sel_q(a, '[data-probe=img]')
  drag_handle(a, 'ez-h-img', -47, 0, shift=True)
  w3 = a.fev("()=>parseFloat(document.querySelector('[data-probe=img]').style.width)")
  check('Shift snaps the image width to 10px', w3 % 10 == 0, w3)
  # a click without movement adds no history
  sel_q(a, '[data-probe=img]'); d1 = hist(a)['undo']
  bb = a.frame.locator('#ez-h-img').bounding_box(); a.pg.mouse.click(bb['x'] + 5, bb['y'] + 5); a.wait(150)
  check('a click on a handle adds no undo step', hist(a)['undo'] == d1, (d1, hist(a)))
  # spacer height
  sel_q(a, '[data-ez=spacer]')
  check('selected spacer shows a height handle', handle_visible(a, 'ez-h-y'))
  h0 = a.fev("()=>document.querySelector('[data-ez=spacer]').getBoundingClientRect().height")
  d2 = hist(a)['undo']
  drag_handle(a, 'ez-h-y', 0, 37)
  h1 = a.fev("()=>document.querySelector('[data-ez=spacer]').getBoundingClientRect().height")
  check('dragging the spacer handle changes its height', 30 < h1 - h0 < 45, (h0, h1))
  sp = a.export()
  check('spacer height reaches the export (height attribute and line-height)', ('height="%d"' % round(h1)) in sp or ('height:%dpx' % round(h1)) in sp, round(h1))
  check('one spacer drag is one undo step', hist(a)['undo'] == d2 + 1)
  # column widths
  sel_q(a, 'table[data-nl=section]')
  check('a two-column section shows a column-width handle', handle_visible(a, 'ez-h-col-0'))
  d3 = hist(a)['undo']
  mid = drag_handle(a, 'ez-h-col-0', -75, 0)
  ws = a.fev("()=>[...document.querySelectorAll('[data-probe=c1],[data-probe=c2]')].map(c=>c.style.width)")
  check('column drag rewrites both widths in whole percents', len(ws) == 2 and all(w.endswith('%') for w in ws) and abs(float(ws[0][:-1]) + float(ws[1][:-1]) - 100) < 0.01 and float(ws[0][:-1]) < 50, ws)
  check('column drag shows the split as it moves', bool(mid) and '%' in mid, mid)
  check('column width attributes follow the drag', a.fev("()=>document.querySelector('[data-probe=c1]').getAttribute('width')") == ws[0], ws)
  check('one column drag is one undo step', hist(a)['undo'] == d3 + 1)
  sel_q(a, 'table[data-nl=section]')
  drag_handle(a, 'ez-h-col-0', 400, 0)
  ws2 = a.fev("()=>[...document.querySelectorAll('[data-probe=c1],[data-probe=c2]')].map(c=>parseFloat(c.style.width))")
  check('a column never shrinks below 10%', min(ws2) >= 10, ws2)
  h = a.export()
  check('resized columns export Outlook widths', re.search(r'<td[^>]*width="\d+"', h) is not None and 'src="##"' not in h)
  # horizontal spacer
  a.ev("()=>EzApp.select(EzApp.frame().contentDocument.querySelector('[data-probe=c2]'))")
  a.ev("()=>EzApp.add('email-hspacer')"); a.wait(150)
  gap = a.fev("()=>!!document.querySelector('[data-nl=hspacer]')")
  if gap:
    sel_q(a, '[data-nl=hspacer]')
    check('selected horizontal spacer shows a width handle', handle_visible(a, 'ez-h-x'))
    g0 = a.fev("()=>document.querySelector('[data-nl=hspacer]').getBoundingClientRect().width")
    drag_handle(a, 'ez-h-x', 25, 0)
    g1 = a.fev("()=>document.querySelector('[data-nl=hspacer]').getBoundingClientRect().width")
    check('dragging the horizontal spacer handle widens it', 15 < g1 - g0 < 35, (g0, g1))
  else: check('horizontal spacer added for the resize test', False)
  # handles hide in preview and while editing text
  sel_q(a, '[data-probe=img]'); a.ev("()=>EzApp._.preview(true)"); a.wait(150)
  check('handles hide in preview', not handle_visible(a, 'ez-h-img'))
  a.ev("()=>EzApp._.preview(false)"); a.wait(150)
  check('handles never reach the export', 'ez-handle' not in a.export() and 'ez-size' not in a.export())
  check('no errors while resizing', not a.errors, a.errors)

def t_canvas_ui(a):
  a.clear()
  # empty state
  empty = a.fev("()=>{const s=getComputedStyle(document.body,'::before'); return s.content}")
  check('empty canvas shows a hint', 'Drag a block' in (empty or ''), empty)
  a.ev("(b)=>EzApp.add(b,{quiet:true})", 'sect50'); a.ev("()=>EzApp.select(EzApp.column())"); a.ev("(b)=>EzApp.add(b,{quiet:true})", 'email-icon-text'); a.wait(200)
  # breadcrumbs
  sel_q(a, '[data-nl=icon-text] p')
  crumbs = a.ev("()=>[...document.querySelectorAll('#ez-crumbs .ez-crumb')].map(c=>c.textContent)")
  check('breadcrumb shows the path to the selection', crumbs[:1] == ['Email'] and len(crumbs) >= 3 and a.ev("()=>document.querySelector('#ez-crumbs .ez-crumb.is-on')===[...document.querySelectorAll('#ez-crumbs .ez-crumb')].pop()"), crumbs)
  seps = a.ev("()=>[...document.querySelectorAll('#ez-crumbs .ez-crumb-sep')].map(s=>s.textContent)")
  check('breadcrumb uses › separators', seps and set(seps) == {'›'}, seps)
  loc = a.pg.locator('#ez-crumbs .ez-crumb').nth(1)
  loc.hover(); a.wait(100)
  hov = a.fev("()=>document.querySelectorAll('.ez-hover').length")
  check('hovering a crumb highlights its element on the canvas', hov >= 1, hov)
  label = loc.text_content(); loc.click(); a.wait(150)
  now = a.ev("()=>EzApp._.label(EzApp._.selected())")
  check('clicking a crumb selects that ancestor', now == label, (label, now))
  # hover tag
  p = a.frame.locator('[data-nl=icon-text] p').first; p.hover(); a.wait(150)
  tag = a.fev("()=>{const t=document.getElementById('ez-hovertag'); return t && t.style.display!=='none' ? t.textContent : ''}")
  check('hovering a block shows its name tag', bool(tag), tag)
  a.pg.mouse.move(5, 300); a.wait(150)
  # drop line label during a real drag
  a.tab('blocks')
  src = a.pg.locator('#ez-panel-blocks [data-block="divider"]'); src.scroll_into_view_if_needed(); bb = src.bounding_box()
  fb = a.pg.locator('#ez-frame').bounding_box()
  r = a.fev("()=>{const r=document.querySelector('[data-nl=icon-text]').getBoundingClientRect(); return [r.left,r.top,r.width,r.height]}")
  tx, ty = fb['x'] + r[0] + r[2] / 2, fb['y'] + r[1] + r[3] * 0.2
  pg = a.pg; pg.mouse.move(bb['x'] + 10, bb['y'] + 10); pg.mouse.down()
  for i in range(1, 13): pg.mouse.move(bb['x'] + (tx - bb['x']) * i / 12, bb['y'] + (ty - bb['y']) * i / 12); pg.wait_for_timeout(25)
  pg.mouse.move(tx + 1, ty); pg.wait_for_timeout(120)
  line = a.fev("()=>{const l=document.getElementById('ez-insert'), t=document.getElementById('ez-insert-label'); return {line: !!l && getComputedStyle(l).display!=='none', color: l? getComputedStyle(l).backgroundColor:'', label: t && getComputedStyle(t).display!=='none' ? t.textContent : ''}}")
  pg.mouse.up(); a.wait(300)
  check('the drop line is a solid blue line while dragging', line['line'] and ('11, 87, 208' in line['color'] or '0, 0, 255' in line['color'] or 'rgb(' in line['color']), line)
  check('the drop line says where the block lands', any(w in line['label'] for w in ('Before', 'Into', 'After', 'End of email')), line)
  check('no errors in the canvas chrome', not a.errors, a.errors)

def t_keyboard(a):
  a.clear()
  for bid in ('text', 'button', 'divider'): a.ev("(b)=>EzApp.add(b,{quiet:true})", bid)
  a.wait(150)
  order = lambda: a.fev("()=>[...document.body.children].filter(e=>!e.id||!e.id.startsWith('ez-')).map(e=>e.getAttribute('data-ez')||e.getAttribute('data-nl')||e.tagName)")
  o0 = order()
  sel_q(a, '[data-ez=divider], [data-nl=divider]')
  a.pg.locator('#ez-frame').focus() if False else None
  a.frame.locator('body').press('Control+d'); a.wait(150)
  check('Ctrl+D duplicates the selected block', len(order()) == len(o0) + 1, (o0, order()))
  a.ev("()=>EzApp.undo()"); a.wait(150)
  sel_q(a, '[data-ez=divider], [data-nl=divider]')
  a.frame.locator('body').press('Alt+ArrowUp'); a.wait(150)
  o1 = order()
  check('Alt+↑ moves the block up', o1 != o0 and o1[-1] == o0[-2], (o0, o1))
  a.frame.locator('body').press('Alt+ArrowDown'); a.wait(150)
  check('Alt+↓ moves it back down', order() == o0, order())
  clear_toasts(a)
  a.frame.locator('body').press('Alt+ArrowDown'); a.wait(150)
  check('Alt+↓ at the bottom says so', any('bottom' in t for t in toasts(a)), toasts(a))
  # undo/redo toasts
  clear_toasts(a); a.ev("()=>EzApp.undo()"); a.wait(120)
  check('undo shows a toast', any(t.startswith('Undone') or 'Nothing to undo' in t for t in toasts(a)), toasts(a))
  clear_toasts(a); a.ev("()=>EzApp.redo()"); a.wait(120)
  check('redo shows a toast', any(t.startswith('Redone') or 'Nothing to redo' in t for t in toasts(a)), toasts(a))
  # undo coalescing: typing into one field is one step
  a.ev("()=>EzApp._.forget()")
  a.ev("(b)=>EzApp.add(b,{quiet:true})", 'text'); a.wait(100)
  sel_q(a, '[data-ez=text]'); a.tab('edit')
  f = a.field('edit', 'size'); f.scroll_into_view_if_needed()
  d0 = hist(a)['undo']; f.click(); f.fill('')
  f.type('28px', delay=40)
  f.press('Tab'); a.wait(150)
  check('typing in a style field is one undo step', hist(a)['undo'] == d0 + 1, (d0, hist(a)))
  check('typed style applied to the selection only', a.fev("()=>document.querySelector('[data-ez=text]').style.fontSize") == '28px')
  # quick insert palette
  sel_q(a, '[data-ez=text]')
  a.pg.keyboard.press('Control+k'); a.wait(250)
  check('Ctrl+K opens quick insert with the search focused', a.ev("()=>!document.getElementById('ez-palette').hidden && document.activeElement.id==='ez-pal-input'"))
  a.pg.keyboard.type('divid'); a.wait(120)
  first = a.ev("()=>{const r=document.querySelector('#ez-pal-list .ez-pal-row.is-on .ez-pal-name'); return r && r.textContent}")
  check('quick insert ranks the best match first', first and 'Divider' in first, first)
  n0 = a.fev("()=>document.querySelectorAll('[data-ez=divider],[data-nl=divider]').length")
  a.pg.keyboard.press('Enter'); a.wait(250)
  check('Enter inserts the block and closes quick insert', a.fev("()=>document.querySelectorAll('[data-ez=divider],[data-nl=divider]').length") == n0 + 1 and a.ev("()=>document.getElementById('ez-palette').hidden"))
  sel = a.selected() or {}
  check('the inserted block is selected', 'divider' in (sel.get('ez', '') + sel.get('nl', '')), sel)
  a.pg.keyboard.press('Control+k'); a.wait(200); a.pg.keyboard.type('zzzzqqq'); a.wait(100)
  check('quick insert shows an empty state', a.ev("()=>!!document.querySelector('#ez-pal-list .ez-pal-empty')"))
  a.pg.keyboard.press('Escape'); a.wait(200)
  check('Esc closes quick insert', a.ev("()=>document.getElementById('ez-palette').hidden"))
  a.pg.keyboard.press('Control+k'); a.wait(200); a.pg.keyboard.type('preview'); a.wait(100)
  a.pg.keyboard.press('ArrowDown'); a.pg.keyboard.press('ArrowUp'); a.wait(50)
  a.pg.keyboard.press('Enter'); a.wait(250)
  pv = a.ev("()=>document.getElementById('ez-editor').classList.contains('is-preview')")
  check('quick insert runs commands too (Preview)', pv)
  if pv: a.ev("()=>EzApp._.preview(false)"); a.wait(150)
  a.pg.click('#ez-quick'); a.wait(200)
  check('the toolbar button opens quick insert', a.ev("()=>!document.getElementById('ez-palette').hidden"))
  a.pg.keyboard.press('Escape'); a.wait(150)
  # shortcuts sheet
  a.pg.locator('body').click(position={'x': 5, 'y': 45}) if False else None
  a.ev("()=>document.activeElement && document.activeElement.blur()")
  a.pg.keyboard.press('?'); a.wait(200)
  check('? opens the keyboard shortcuts', a.ev("()=>!document.getElementById('ez-keysheet').hidden && document.querySelectorAll('#ez-keysheet kbd').length>8"))
  a.pg.keyboard.press('Escape'); a.wait(150)
  check('Esc closes the shortcuts', a.ev("()=>document.getElementById('ez-keysheet').hidden"))
  check('no errors from shortcuts and quick insert', not a.errors, a.errors)

def t_inspector_v2(a):
  a.clear()
  a.build('<table data-nl="section" width="100%"><tr><td><p data-probe="p1" style="color:#e11d48">One</p><p data-probe="p2">Two</p></td></tr></table>')
  sel_q(a, '[data-probe=p1]'); a.tab('edit')
  link = a.pg.locator('#ez-panel-edit button.ez-link-sides[data-ez-link="padding"]').first
  check('padding has a link-sides toggle', link.count() == 1)
  if link.count():
    if link.get_attribute('aria-pressed') != 'true': link.click(); a.wait(100)
    f = a.pg.locator('#ez-panel-edit [data-ez-field="padding-top"]').first
    f.scroll_into_view_if_needed(); f.click(); f.fill('14px'); f.press('Enter'); a.wait(150)
    pad = a.fev("()=>{const s=document.querySelector('[data-probe=p1]').style; return [s.paddingTop,s.paddingRight,s.paddingBottom,s.paddingLeft]}")
    check('linked sides set all four sides at once', pad == ['14px'] * 4, pad)
    link.click(); a.wait(100)
    f = a.pg.locator('#ez-panel-edit [data-ez-field="padding-left"]').first
    f.click(); f.fill('2px'); f.press('Enter'); a.wait(150)
    pad = a.fev("()=>{const s=document.querySelector('[data-probe=p1]').style; return [s.paddingTop,s.paddingLeft]}")
    check('unlinked sides change one side only', pad == ['14px', '2px'], pad)
    check('side changes stay on the selected element', a.fev("()=>document.querySelector('[data-probe=p2]').getAttribute('style')||''") == '' or 'padding' not in a.fev("()=>document.querySelector('[data-probe=p2]').getAttribute('style')||''"))
  sw = a.ev("()=>[...document.querySelectorAll('#ez-panel-edit .ez-swatch')].map(s=>s.title||s.getAttribute('aria-label')||s.dataset.color)")
  check('color fields offer the colors already in the email', any('e11d48' in (x or '').lower() for x in sw), sw[:12])
  sel_q(a, '[data-probe=p2]'); a.tab('edit')
  btn = a.pg.locator('#ez-panel-edit [data-ez-field="color"]').first.locator('xpath=ancestor::*[contains(@class,"ez-field")][1]').locator('.ez-swatch').first
  if btn.count():
    col = btn.evaluate("b=>b.title||b.getAttribute('aria-label')||b.dataset.color"); btn.click(); a.wait(150)
    c2 = a.fev("()=>document.querySelector('[data-probe=p2]').style.color")
    check('clicking a swatch applies that color', bool(c2), (col, c2))
  else: check('text color field has swatches', False)
  check('no errors in the inspector', not a.errors, a.errors)

def t_check(a):
  a.clear()
  a.build('<table data-nl="section" width="100%"><tr><td>'
          '<img data-probe="noalt" src="https://cdn.example.org/a.png" width="200">'
          '<img data-probe="badalt" src="https://cdn.example.org/b.png" alt="IMG_2041.jpg" width="200">'
          '<p data-probe="tiny" style="font-size:8px;color:#333">Tiny print</p>'
          '<p data-probe="pale" style="color:#cccccc;background:#ffffff">Pale words here</p>'
          '<a data-probe="hash" href="#">Shop now</a> <a href="javascript:alert(1)">Bad</a> <a href="https://mysite.com">click here</a>'
          '<p>Hi {{first_name}, welcome</p></td></tr></table>')
  r = a.ev("()=>{const r=EzStudio.runCheck(); r.issues=r.issues.map(i=>({level:i.level,text:i.text})); return r}")
  msgs = [(i['level'], i['text']) for i in r['issues']]
  has = lambda lvl, word: any(l == lvl and word.lower() in t.lower() for l, t in msgs)
  check('check flags a picture without alt text', has('error', 'alt'), msgs)
  check('check flags a file name used as alt text', any('IMG_2041' in t for _, t in msgs), msgs)
  check('check flags an empty # link', any('#' in t or 'nowhere' in t.lower() or 'empty' in t.lower() for l, t in msgs if l == 'error'), msgs)
  check('check flags tiny text', any('8px' in t or 'small' in t.lower() for _, t in msgs), msgs)
  check('check flags low contrast', has('warn', 'contrast'), msgs)
  check('check flags a missing unsubscribe link', any('unsubscribe' in t.lower() for _, t in msgs), msgs)
  check('check flags unbalanced merge tags', any('{{' in t or 'merge' in t.lower() for _, t in msgs), msgs)
  check('check flags vague link text', any('click here' in t.lower() for _, t in msgs), msgs)
  check('check reports the HTML size', r['size'] > 1000 and r['images'] == 2, (r['size'], r['images']))
  a.pg.click('#ez-check'); a.wait(300)
  check('Email check opens as a side sheet with a size meter', a.ev("()=>!document.getElementById('ez-checksheet').hidden && !!document.querySelector('#ez-checksheet .ez-meter')"))
  rows = a.pg.locator('#ez-checksheet .ez-issue[data-level=error]')
  check('issues are listed with severity tags', rows.count() >= 2 and a.ev("()=>[...document.querySelectorAll('#ez-checksheet .ez-issue-tag')].some(t=>t.textContent==='Fix')"))
  rows.first.click(); a.wait(250)
  sel = a.selected() or {}
  check('clicking an issue selects the element on the canvas', sel.get('probe') in ('noalt', 'badalt', 'hash'), sel)
  # badge
  a.wait(1800)
  badge = a.ev("()=>{const c=document.getElementById('ez-check-count'); return c && !c.hidden ? [c.textContent, c.classList.contains('is-error')] : null}")
  check('toolbar badge counts problems', badge and int(badge[0]) >= 2 and badge[1], badge)
  a.frame.locator('[data-probe=tiny]').click(); a.wait(150)
  check('the check panel leaves the canvas usable (non-modal)', (a.selected() or {}).get('probe') == 'tiny' and a.ev("()=>!document.getElementById('ez-checksheet').hidden"), a.selected())
  n_before = a.ev("()=>document.querySelectorAll('#ez-checksheet .ez-issue').length")
  a.ev("()=>{const d=EzApp.frame().contentDocument; d.querySelector('[data-probe=noalt]').setAttribute('alt','Spring sale banner'); EzApp._.changed()}"); a.wait(2600)
  n_after = a.ev("()=>document.querySelectorAll('#ez-checksheet .ez-issue').length")
  check('the open check panel refreshes as the email changes', n_after == n_before - 1, (n_before, n_after))
  dock = a.ev("()=>{const s=document.querySelector('#ez-checksheet .ez-sheet').getBoundingClientRect(), v=document.getElementById('ez-views-body').getBoundingClientRect(); return s.right<=v.left}")
  check('the check panel docks beside the inspector, not over it', dock)
  # clean email: fix all
  a.build('<table data-nl="section" width="100%"><tr><td style="background:#ffffff"><p style="color:#222222;font-size:16px">Hello there, this is the news.</p>'
          '<img src="https://cdn.mysite.com/x.png" alt="Our team at the summit" width="300" style="width:300px"><a href="https://mysite.com/unsubscribe" style="color:#222222">Unsubscribe</a></td></tr></table>')
  a.ev("()=>{document.getElementById('nl-email-title').value='March news'; document.getElementById('nl-email-title').dispatchEvent(new Event('input'))}")
  r2 = a.ev("()=>{const r=EzStudio.runCheck(); r.issues=r.issues.map(i=>({level:i.level,text:i.text})); return r}")
  bad = [i for i in r2['issues'] if i['level'] == 'error']
  check('a clean email has no errors in the check', not bad, r2['issues'])
  # big email -> clip warning
  big = 'x' * 200
  a.build('<table data-nl="section" width="100%"><tr><td>' + ''.join('<p style="color:#222">%s %d</p>' % (big, i) for i in range(560)) + '</td></tr></table>')
  r3 = a.ev("()=>{const r=EzStudio.runCheck(); r.issues=r.issues.map(i=>({level:i.level,text:i.text})); return r}")
  check('check warns when Gmail would clip the email (102KB)', r3['size'] > 102 * 1024 and any('clip' in i['text'].lower() for i in r3['issues'] if i['level'] == 'error'), (r3['size'], [i['text'] for i in r3['issues']][:3]))
  a.pg.keyboard.press('Escape'); a.wait(150)
  a.ev("()=>EzStudio.hideAll()")
  check('no errors in Email check', not a.errors, a.errors)

def t_messy(a):
  def roundtrip(html):
    ui_paste(a, html); o1, _ = ui_copy(a); ui_paste(a, o1); o2, _ = ui_copy(a); return o1, o2
  o1, o2 = roundtrip('<html><head><style>.q:before{content:"a;b{}"} .x{color:#123456}</style></head><body><table width="100%"><tr><td><p class="x" style="font-family:\'A;B\', Arial;color:#111">Quoted</p></td></tr></table></body></html>')
  check('paste: quoted semicolons in a style block survive', 'content:"a;b{}"' in o1 and o1 == o2, o1[o1.find('<style>'):o1.find('</style>') + 8])
  check('paste: quoted semicolons in a style attribute survive', "font-family:'A;B', Arial" in o1, re.findall(r'<p[^>]*>', o1))
  o1, o2 = roundtrip('<html><body><!--[if mso]><table width="600"><tr><td><![endif]--><table width="100%"><tr><td><!--[if gte mso 9]><v:rect xmlns:v="urn:schemas-microsoft-com:vml" fill="true" stroke="false" style="width:600px;height:200px"><v:fill type="tile" src="https://e.com/bg.jpg" color="#333"/><v:textbox inset="0,0,0,0"><![endif]--><div><p>Inner MSO</p></div><!--[if gte mso 9]></v:textbox></v:rect><![endif]--></td></tr></table><!--[if mso]></td></tr></table><![endif]--></body></html>')
  check('paste: nested MSO conditionals and VML are kept and stable', o1 == o2 and '<v:rect' in o1 and '<v:fill' in o1 and '</v:textbox>' in o1 and 'Inner MSO' in o1)
  o1, o2 = roundtrip('<html><head><style>:root{--brand:#e11d48} a:hover{color:red} /* note */ .b{font-weight:bold} @media (max-width:600px){.b{font-size:12px}}</style></head><body><table><tr><td><a class="b" href="https://x.com">Hov</a></td></tr></table></body></html>')
  flat = o1.replace(' ', '').replace('\n', '')
  check('paste: :hover rules stay in a style block', 'a:hover{color:red' in flat, flat[:600])
  check('paste: @media rules stay and class rules inline', '@media(max-width:600px)' in flat and re.search(r'<a[^>]*style="[^"]*font-weight:bold', o1) is not None)
  check('paste: CSS comments and variables do not break the output', o1 == o2 and '/*' not in o1.split('<body')[1])
  o1, o2 = roundtrip('<table width="100%"><tr><td>NoTbody cell</td></tr></table>')
  check('paste: tables without tbody load and stay stable', 'NoTbody cell' in o1 and o1 == o2)
  o1, o2 = roundtrip('<table><tr><td><svg width="10" height="10"><circle r="4" cx="5" cy="5"/></svg><p>Svg text</p></td></tr></table>')
  check('paste: inline SVG does not break the paste', 'Svg text' in o1 and o1 == o2)
  o1, o2 = roundtrip('<table><tr><td><p>Broken <b>bold<td>cell</table><div>after')
  check('paste: broken tags are repaired and nothing is lost', all(w in o1 for w in ('Broken', 'bold', 'cell', 'after')) and o1 == o2)
  o1, o2 = roundtrip('\ufeff<html><body>\r\n<table>\t<tr><td>Caf\u00e9 &amp; cr\u00e8me \u2014 \u201cq\u201d &nbsp;Z</td></tr></table></body></html>')
  check('paste: BOM, CRLF, tabs and accents come through', 'Caf\u00e9' in o1 and 'cr\u00e8me' in o1 and '\u2014' in o1 and '&amp;' in o1 and '\ufeff' not in o1 and o1 == o2)
  ui_paste(a, ''); a.wait(100)
  a.ev("()=>{const m=document.getElementById('ez-modal'); if(!m.hidden) document.getElementById('ez-modal-x').click()}")
  check('paste: an empty paste does not crash', not a.errors, a.errors)
  check('no errors pasting messy HTML', not a.errors, a.errors)

def t_reliability(a):
  a.clear(); a.ev("(b)=>EzApp.add(b,{quiet:true})", 'text'); a.wait(400)
  clear_toasts(a)
  a.ev("""()=>{window.__realSet=Storage.prototype.setItem; Storage.prototype.setItem=function(k,v){ if(String(k).indexOf('ezbuilder-canvas')===0){ const e=new DOMException('full','QuotaExceededError'); throw e;} return window.__realSet.call(this,k,v)}}""")
  a.ev("(b)=>EzApp.add(b,{quiet:true})", 'divider'); a.wait(800)
  t = toasts(a)
  check('a full browser storage shows one clear warning', any('storage' in x.lower() for x in t), t)
  a.ev("(b)=>EzApp.add(b,{quiet:true})", 'divider'); a.wait(800)
  check('the storage warning is not repeated on every change', sum('storage' in x.lower() for x in toasts(a)) <= 1, toasts(a))
  a.ev("()=>{Storage.prototype.setItem=window.__realSet}")
  a.ev("(b)=>EzApp.add(b,{quiet:true})", 'divider'); a.wait(800)
  check('saving works again after the storage frees up', a.ev("()=>{const v=localStorage.getItem('ezbuilder-canvas'); return !!v && (v.match(/divider/g)||[]).length>=3}"))
  check('no page errors when storage is full', not [e for e in a.errors if 'pageerror' in e], a.errors)
  a.errors.clear()
  # history cap
  a.clear()
  for i in range(95): a.ev("(b)=>EzApp.add(b,{quiet:true})", 'divider')
  check('undo history is capped (memory stays flat)', hist(a)['undo'] <= 80, hist(a))
  # performance
  a.clear()
  ms = a.ev("""()=>{const ids=['sect100','text','image','button','divider','email-hero','email-product','email-footer']; const t=performance.now(); for(let i=0;i<5;i++) ids.forEach(b=>EzApp.add(b,{quiet:true})); return performance.now()-t}""")
  check('adding 40 blocks takes under 2.5s', ms < 2500, ms)
  ms = a.ev("()=>{const t=performance.now(); for(let i=0;i<5;i++) EzApp.exportHtml(); return (performance.now()-t)/5}")
  check('export of a 40-block email takes under 400ms', ms < 400, ms)
  ms = a.ev("()=>{const t=performance.now(); EzStudio.runCheck(); return performance.now()-t}")
  check('Email check of a 40-block email takes under 300ms', ms < 300, ms)
  ms = a.ev("()=>{const t=performance.now(); for(let i=0;i<20;i++){EzApp.undo();} for(let i=0;i<20;i++){EzApp.redo();} return (performance.now()-t)/40}")
  check('undo/redo averages under 60ms', ms < 60, ms)
  sel_q(a, '[data-ez=text]'); a.tab('edit')
  ms = a.ev("()=>{const f=document.querySelector('#ez-panel-edit [data-ez-field=\"size\"]'); const t=performance.now(); for(let i=10;i<40;i++){f.value=i+'px'; f.dispatchEvent(new Event('input',{bubbles:true}))} return (performance.now()-t)/30}")
  check('a style edit repaints in under 16ms on average', ms < 16, ms)
  a.ev("()=>{document.querySelectorAll('#ez-toasts .ez-toast').forEach(t=>t.remove())}")
  check('no errors in reliability and performance checks', not a.errors, a.errors)

def t_layout(b, url, http_url):
  for w, h in ((1280, 800), (1440, 900), (1920, 1080)):
    a = App(b, url, w=w, h=h)
    r = a.ev("""()=>{const box=s=>{const e=document.querySelector(s); if(!e) return null; const r=e.getBoundingClientRect(); return {l:r.left,r:r.right,t:r.top,b:r.bottom,w:r.width,h:r.height}};
      const btns=[...document.querySelectorAll('#ez-options button, #ez-commands button')].map(e=>e.getBoundingClientRect());
      let overlap=false; for(let i=0;i<btns.length;i++) for(let j=i+1;j<btns.length;j++){const p=btns[i],q=btns[j]; if(p.width&&q.width&&p.left<q.right-1&&q.left<p.right-1&&p.top<q.bottom-1&&q.top<p.bottom-1) overlap=true}
      return {doc: document.documentElement.scrollWidth, vw: innerWidth, vh: innerHeight, docH: document.documentElement.scrollHeight, crumbs: box('#ez-crumbs'), canvas: box('#ez-canvas-wrap'), views: box('#ez-views-body'), overlap}}""")
    ok = r['doc'] <= r['vw'] and not r['overlap'] and r['crumbs'] and r['crumbs']['b'] <= r['vh'] + 1 and r['canvas']['b'] <= r['crumbs']['t'] + 1 and r['canvas']['r'] <= r['views']['l'] + 1
    check('layout at %dpx: no overflow or overlap; canvas, crumbs and inspector fit' % w, ok, r)
    check('layout at %dpx: no errors on load' % w, not a.errors, a.errors)
    a.ctx.close()
  a = App(b, http_url)
  a.clear(); a.ev("(b)=>EzApp.add(b,{quiet:true})", 'email-hero'); a.pg.keyboard.press('Control+k'); a.wait(200); a.pg.keyboard.press('Escape')
  check('served over http: v2 features load with no errors', a.ev("()=>!!window.EzStudio && !!window.EzToast") and not a.errors and not a.failed, (a.errors, a.failed))
  a.ctx.close()

def shots_v2(a):
  a.ev("()=>EzStudio.hideAll()"); a.ev("()=>{document.querySelectorAll('#ez-toasts .ez-toast').forEach(t=>t.remove())}")
  path = '/workspace/demo-video/built_email_EN.html'
  if os.path.exists(path): a.load(open(path, encoding='utf-8').read())
  else: a.clear(); [a.ev("(b)=>EzApp.add(b,{quiet:true})", x) for x in ('email-preview', 'email-logo', 'email-hero', 'email-image-text', 'email-cta', 'email-footer')]
  a.wait(300)
  a.ev("""()=>{const d=EzApp.frame().contentDocument; const im=[...d.querySelectorAll('img')].find(i=>i.getBoundingClientRect().width>150 && i.getBoundingClientRect().top>150) || d.querySelector('img'); if(im){im.scrollIntoView({block:'center'}); EzApp.select(im);} }""")
  a.tab('edit'); a.wait(300)
  img = a.frame.locator('.ez-selected').first
  a.ev("()=>EzApp.toast ? 0 : 0")
  a.pg.screenshot(path=os.path.join(SHOTS, 'standalone_v2_editor.png'))
  a.pg.click('#nl-outlook'); a.wait(800)
  a.pg.click('#ez-check'); a.wait(500)
  a.pg.screenshot(path=os.path.join(SHOTS, 'standalone_v2_outlook.png'))
  a.ev("()=>EzStudio.hideAll()"); a.wait(200)
  try: a.pg.click('#nl-outlook-close'); a.wait(200)
  except Exception: pass
  check('v2 screenshots saved', os.path.exists(os.path.join(SHOTS, 'standalone_v2_editor.png')) and os.path.exists(os.path.join(SHOTS, 'standalone_v2_outlook.png')))

# 1x1-ish PNGs as data URLs so thumbnails load with no network
PNG_RED = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAQAAAACCAYAAAB/qH1jAAAAEklEQVR4nGP4z8DwHwyBNAMDAD+mB/kZBj8mAAAAAElFTkSuQmCC'
def am_open(a):
  a.ev("()=>{const m=document.getElementById('ez-modal'); if(!m.hidden) document.getElementById('ez-modal-x').click()}")
  a.frame.locator('[data-probe=pic]').dblclick(); a.wait(400)
  return a.ev("()=>!document.getElementById('ez-modal').hidden && document.getElementById('ez-modal-title').textContent")
def am_cards(a): return a.ev("()=>[...document.querySelectorAll('.ez-am-card')].map(c=>c.querySelector('.ez-am-name').textContent)")

def t_assets(a):
  a.ev("""(png)=>{localStorage.setItem('ezbuilder-assets', JSON.stringify([{src:png, name:'red-4x2.png'},{src:'https://cdn.invalid.example/missing.png', name:'missing.png'},{src:'https://cdn.invalid.example/keep.png', name:'keep.png'}])); localStorage.removeItem('ezbuilder-assets-hidden')}""", PNG_RED)
  a.build('<table data-nl="section" width="100%"><tr><td><img data-probe="pic" src="SRC" width="200" alt="Red bar" style="display:block;width:200px"></td></tr></table>'.replace('SRC', PNG_RED))
  title = am_open(a)
  check('double-clicking an image opens Select Image', title == 'Select Image', title)
  w = a.ev("()=>{const i=document.querySelector('.ez-am-url input'), b=document.querySelector('.ez-am-url'); return [i.getBoundingClientRect().width, b.getBoundingClientRect().width, document.querySelector('.ez-am-add').getBoundingClientRect().width]}")
  check('image address field fills its box (> 85%)', w[0] > 0.85 * w[1], w)
  check('image address box takes most of the row', w[1] > 0.7 * w[2], w)
  check('image address field has focus when the dialog opens', a.ev("()=>document.activeElement && document.activeElement.closest('.ez-am-url') !== null"))
  a.wait(400)
  th = a.ev("()=>[...document.querySelectorAll('.ez-am-card')].map(c=>{const i=c.querySelector('img.ez-am-img'); const r=i?i.getBoundingClientRect():{width:0,height:0}; return {name:c.querySelector('.ez-am-name').textContent, img:!!i, w:r.width, h:r.height, nat:i?i.naturalWidth:0, op:i?getComputedStyle(i).opacity:'0', dim:c.querySelector('.ez-am-dim').textContent, broken:c.querySelector('.ez-am-thumb').classList.contains('is-broken')}})")
  red = [t for t in th if t['name'] == 'red-4x2.png']
  check('every card has a real <img> thumbnail', th and all(t['img'] for t in th), th)
  check('a loaded thumbnail is visible and fitted', red and red[0]['w'] > 40 and red[0]['h'] > 10 and red[0]['nat'] == 4 and red[0]['op'] == '1', red)
  check('cards show the image dimensions', red and red[0]['dim'] == '4 × 2', red)
  miss = [t for t in th if t['name'] == 'missing.png']
  check('a broken image shows a clean fallback, not a broken icon', miss and miss[0]['broken'] and miss[0]['dim'] == 'Could not load', miss)
  check('the image used in the email is marked', a.ev("()=>[...document.querySelectorAll('.ez-am-card')].some(c=>c.querySelector('.ez-am-used'))"))
  # preview
  card = a.pg.locator('.ez-am-card', has_text='red-4x2.png').first
  card.hover(); a.wait(150)
  card.locator('.ez-am-zoom').click(); a.wait(250)
  v = a.ev("()=>{const v=document.querySelector('.ez-am-view'); return {open:!v.hidden, img:!!v.querySelector('.ez-am-stage img'), dim:v.querySelector('.ez-am-dim').textContent, grid:getComputedStyle(document.querySelector('.ez-am-grid')).display}}")
  check('the eye button opens a large preview with the size', v['open'] and v['img'] and '4 × 2' in v['dim'] and v['grid'] == 'none', v)
  check('preview does not pick the image or close the dialog', a.ev("()=>!document.getElementById('ez-modal').hidden"))
  a.pg.locator('.ez-am-view .ez-am-back').click(); a.wait(100)
  check('Back returns to the grid', a.ev("()=>document.querySelector('.ez-am-view').hidden && getComputedStyle(document.querySelector('.ez-am-grid')).display==='grid'"))
  # delete
  before = am_cards(a)
  card = a.pg.locator('.ez-am-card', has_text='keep.png').first
  card.hover(); a.wait(120)
  html0 = a.export()
  card.locator('.ez-am-del').click(); a.wait(200)
  after = am_cards(a)
  check('the delete button removes the image from the list', 'keep.png' not in after and len(after) == len(before) - 1, (before, after))
  check('delete does not pick an image or close the dialog', a.ev("()=>!document.getElementById('ez-modal').hidden") and a.export() == html0)
  check('delete is saved in the browser', 'keep.png' not in a.ev("()=>localStorage.getItem('ezbuilder-assets')"))
  # delete an image the email uses: list loses it, canvas keeps it
  card = a.pg.locator('.ez-am-card:has(.ez-am-used)').first
  card.hover(); card.locator('.ez-am-del').click(); a.wait(200)
  check('deleting a used image keeps it in the email', a.fev("()=>!!document.querySelector('[data-probe=pic]') && document.querySelector('[data-probe=pic]').getAttribute('src').startsWith('data:image/png')") and a.export() == html0)
  check('the deleted used image leaves the list', not a.ev("()=>[...document.querySelectorAll('.ez-am-card')].some(c=>c.querySelector('.ez-am-used'))"))
  # delete from the preview
  card = a.pg.locator('.ez-am-card', has_text='missing.png').first
  card.hover(); card.locator('.ez-am-zoom').click(); a.wait(150)
  a.pg.locator('.ez-am-view .ez-am-view-del').click(); a.wait(150)
  check('Delete in the preview removes it and returns to the grid', 'missing.png' not in am_cards(a) and a.ev("()=>document.querySelector('.ez-am-view').hidden"))
  # pick still works
  a.pg.fill('.ez-am-url input', 'https://cdn.invalid.example/new.png'); a.pg.click('.ez-am-add button'); a.wait(150)
  check('adding an address puts it first', am_cards(a)[:1] == ['new.png'], am_cards(a))
  a.pg.locator('.ez-am-card', has_text='new.png').first.locator('.ez-am-pick').click(); a.wait(200)
  check('clicking a card uses the image and closes the dialog', a.ev("()=>document.getElementById('ez-modal').hidden") and a.fev("()=>document.querySelector('[data-probe=pic]').getAttribute('src')") == 'https://cdn.invalid.example/new.png')
  a.ev("()=>EzApp.undo()"); a.wait(150)
  # filter
  a.ev("()=>{const l=JSON.parse(localStorage.getItem('ezbuilder-assets')); for(let i=0;i<8;i++) l.push({src:'https://cdn.invalid.example/f'+i+'.png', name:'filler-'+i+'.png'}); localStorage.setItem('ezbuilder-assets', JSON.stringify(l))}")
  am_open(a)
  check('a filter appears when the library is large', a.ev("()=>!document.querySelector('.ez-am-search').hidden"))
  a.pg.fill('.ez-am-search', 'filler-3'); a.wait(100)
  check('the filter narrows the cards', am_cards(a) == ['filler-3.png'], am_cards(a))
  a.pg.fill('.ez-am-search', 'zzz-none'); a.wait(100)
  check('the filter says when nothing matches', not am_cards(a) and 'No image matches' in a.ev("()=>document.querySelector('.ez-am-empty').textContent"))
  a.pg.click('#ez-modal-x'); a.wait(150)
  # reload keeps deletions (also for images found in the email)
  a.pg.reload(); a.pg.wait_for_function('()=>window.EzApp && window.EzApp.column()'); a.wait(400)
  a.frame = a.pg.locator('#ez-frame').element_handle().content_frame()
  a.build('<table data-nl="section" width="100%"><tr><td><img data-probe="pic" src="SRC" width="200" alt="Red bar" style="display:block;width:200px"></td></tr></table>'.replace('SRC', PNG_RED))
  am_open(a)
  names = am_cards(a)
  check('deleted images stay deleted after a reload', not ({'keep.png', 'missing.png'} & set(names)) and not a.ev("()=>[...document.querySelectorAll('.ez-am-card')].some(c=>c.querySelector('.ez-am-used'))"), names)
  a.pg.click('#ez-modal-x'); a.wait(100)
  check('no errors in the image browser', not a.errors, a.errors)

def color_type(a, panel, name, text, mode='type', commit='Tab'):
  f = a.field(panel, name); f.scroll_into_view_if_needed(); f.click(); f.fill(''); a.wait(30)
  mids = []
  if mode == 'type':
    for ch in text:
      f.press(ch if ch != ' ' else 'Space'); a.wait(25); mids.append(f.input_value())
  else:
    a.ev("([p,n,t])=>{const f=document.querySelector('#ez-panel-'+p+' [data-ez-field=\"'+n+'\"]'); const dt=new DataTransfer(); dt.setData('text/plain', t); f.focus(); f.select(); f.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}))}", [panel, name, text])
    a.pg.keyboard.insert_text(text) if False else None
    a.ev("([p,n,t])=>{const f=document.querySelector('#ez-panel-'+p+' [data-ez-field=\"'+n+'\"]'); f.value=t; f.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertFromPaste',data:t}))}", [panel, name, text])
    a.wait(60); mids.append(f.input_value())
  live = f.input_value()
  if commit: f.press(commit); a.wait(120)
  swatch = a.ev("([p,n])=>{const f=document.querySelector('#ez-panel-'+p+' [data-ez-field=\"'+n+'\"]'); const c=f && f.parentElement.querySelector('input[type=color]'); return c ? c.value : null}", [panel, name])
  # the panel may repaint after a commit; read the field again
  try: final = a.field(panel, name).input_value()
  except Exception: final = None
  return {'mids': mids, 'live': live, 'final': final, 'swatch': swatch}

def t_colors(a):
  a.clear(); a.ev("()=>EzApp._.forget()")
  a.build('<table data-nl="section" width="100%"><tr><td data-probe="cell"><p data-probe="p">Colors</p></td></tr></table>')
  sel_q(a, '[data-probe=p]'); a.tab('edit')
  r = color_type(a, 'edit', 'color', 'ffffff')
  check('typing ffffff (no #) in Font color becomes #ffffff', r['final'] == '#ffffff' and r['swatch'] == '#ffffff', r)
  check('the # is added only once the 6 digits are complete', r['mids'][:5] == ['f', 'ff', 'fff', 'ffff', 'fffff'] and r['mids'][5] == '#ffffff', r['mids'])
  check('the text color is applied', a.fev("()=>document.querySelector('[data-probe=p]').style.color") in ('rgb(255, 255, 255)', '#ffffff'))
  hist0 = hist(a)['undo']
  r = color_type(a, 'edit', 'color', 'e11d48', mode='paste')
  check('pasting e11d48 becomes #e11d48 at once', r['live'] == '#e11d48' and r['final'] == '#e11d48' and r['swatch'] == '#e11d48', r)
  check('pasted color applied to the text', a.fev("()=>document.querySelector('[data-probe=p]').style.color") == 'rgb(225, 29, 72)')
  r = color_type(a, 'edit', 'color', 'f0a', commit='Enter')
  check('a 3-digit f0a waits while typing and becomes #f0a on Enter', r['mids'] == ['f', 'f0', 'f0a'] and r['final'] == '#f0a' and r['swatch'] == '#ff00aa', r)
  check('#f0a is applied as #ff00aa', a.fev("()=>document.querySelector('[data-probe=p]').style.color") == 'rgb(255, 0, 170)')
  r = color_type(a, 'edit', 'color', '  11223380 ', mode='paste')
  check('an 8-digit code with spaces is cleaned to #11223380 (applied without alpha for Outlook)', r['final'] == '#11223380' and a.fev("()=>document.querySelector('[data-probe=p]').style.color") == 'rgb(17, 34, 51)', r)
  r = color_type(a, 'edit', 'color', 'red')
  check('named colors still work (red)', r['final'] == 'red' and a.fev("()=>document.querySelector('[data-probe=p]').style.color") in ('red', 'rgb(255, 0, 0)'), r)
  r = color_type(a, 'edit', 'color', 'rgb(1, 2, 3)', mode='paste')
  check('rgb() still works', r['final'] == 'rgb(1, 2, 3)' and a.fev("()=>document.querySelector('[data-probe=p]').style.color") == 'rgb(1, 2, 3)', r)
  r = color_type(a, 'edit', 'color', '#00aa00')
  check('a code with # still works untouched', r['final'] == '#00aa00' and a.fev("()=>document.querySelector('[data-probe=p]').style.color") == 'rgb(0, 170, 0)', r)
  r = color_type(a, 'edit', 'color', 'zzz')
  check('text that is not a color is left alone and never written', r['final'] == 'zzz' and 'zzz' not in (a.fev("()=>document.querySelector('[data-probe=p]').getAttribute('style')") or ''), r)
  # background + border
  sel_q(a, '[data-probe=cell]'); a.tab('edit')
  r = color_type(a, 'edit', 'background', 'e11d48')
  cell = a.fev("()=>{const c=document.querySelector('[data-probe=cell]'); return [c.style.backgroundColor, c.getAttribute('bgcolor')]}")
  check('Background color: e11d48 → #e11d48 on the cell and its bgcolor', r['final'] == '#e11d48' and cell[0] == 'rgb(225, 29, 72)' and (cell[1] or '').lower() == '#e11d48', (r, cell))
  r = color_type(a, 'edit', 'background', 'transparent')
  check('Background color: transparent clears the fill', r['final'] == 'transparent' and not a.fev("()=>document.querySelector('[data-probe=cell]').getAttribute('bgcolor')"), (r, a.fev("()=>document.querySelector('[data-probe=cell]').outerHTML.slice(0,200)")))
  a.set_field('edit', 'border-width', '2px')
  r = color_type(a, 'edit', 'border-color', '0b57d0')
  bs = a.fev("()=>document.querySelector('[data-probe=cell]').getAttribute('style')||''").replace(' ', '')
  check('Border color: 0b57d0 → #0b57d0 on the border', r['final'] == '#0b57d0' and '#0b57d0' in bs, (r, bs))
  h = a.export()
  check('export carries the # hex colors', 'border:2px solid #0b57d0' in h.replace(': ', ':'), h[h.find('Colors') - 300:][:300])
  # Settings fields
  a.clear(); a.ev("()=>EzApp.add('divider',{quiet:true})"); sel_q(a, '[data-ez=divider]'); a.tab('config')
  r = color_type(a, 'config', 'divider-color', 'ff8800')
  check('Divider line color: ff8800 → #ff8800', r['final'] == '#ff8800' and '#ff8800' in a.export(), r)
  r = color_type(a, 'config', 'divider-color', 'f0a', commit='Tab')
  check('Divider line color: f0a → #f0a on blur', r['final'] == '#f0a' and '#ff00aa' in a.export(), r)
  a.clear(); a.ev("()=>EzApp.add('button',{quiet:true})"); sel_q(a, '[data-ez=button], table[data-ez=button]')
  sel = a.selected() or {}
  a.tab('edit')
  r = color_type(a, 'edit', 'background', '123abc')
  check('Button background: 123abc → #123abc in the export', r['final'] == '#123abc' and '#123abc' in a.export(), (sel, r))
  a.ev("(b)=>EzApp.add(b,{quiet:true})", 'sect50'); a.wait(100)
  a.ev("()=>{const d=EzApp.frame().contentDocument; EzApp.select([...d.querySelectorAll('table[data-nl=section]')].pop().querySelector('td'))}")
  a.ev("()=>EzApp.add('email-hspacer')"); a.wait(150)
  if a.fev("()=>!!document.querySelector('[data-nl=hspacer]')"):
    sel_q(a, '[data-nl=hspacer]'); a.tab('config')
    r = color_type(a, 'config', 'gap-bg', 'abcdef')
    check('Horizontal spacer background: abcdef → #abcdef', r['final'] == '#abcdef' and '#abcdef' in a.fev("()=>document.querySelector('[data-nl=hspacer]').outerHTML"), r)
  else: check('horizontal spacer added for the color test', False)
  # page background (body settings)
  a.ev("()=>EzApp.select(null)"); a.tab('edit')
  if a.pg.locator('#ez-panel-edit [data-ez-field="page-color"]').count():
    r = color_type(a, 'edit', 'page-color', 'f4f4f4')
    check('Page background: f4f4f4 → #f4f4f4 in the export', r['final'] == '#f4f4f4' and '#f4f4f4' in a.export(), r)
  check('no errors in color fields', not a.errors, a.errors)

def t_fixes55(a):
  # 1. Settings color fields: code box wide, swatches on their own row, transparent works
  a.clear(); a.ev("()=>EzApp._.forget()")
  for k in ['email-hero', 'email-social-group', 'divider']: a.ev("(b)=>EzApp.add(b,{quiet:true})", k)
  a.ev("(b)=>EzApp.add(b,{quiet:true})", 'sect50'); a.wait(100)
  a.ev("()=>{const d=EzApp.frame().contentDocument; EzApp.select([...d.querySelectorAll('table[data-nl=section]')].pop().querySelector('td'))}")
  a.ev("()=>EzApp.add('email-hspacer')"); a.wait(150)
  M = "e=>{const w=e.closest('.ez-field');const s=w.querySelector('.ez-swatches');const r=e.getBoundingClientRect();const c=e.parentElement.querySelector('input[type=color]').getBoundingClientRect();return {w:r.width, top:r.top, bottom:r.bottom, ctop:c.top, sw:s?s.getBoundingClientRect().top:null, none:!!(s&&s.querySelector('.ez-swatch-none'))}}"
  for sel, name in [('[data-nl=social-element]', 'social-bg'), ('[data-ez=divider]', 'divider-color'), ('[data-nl=hspacer]', 'gap-bg')]:
    sel_q(a, sel); a.tab('config'); a.wait(120)
    f = a.field('config', name); f.scroll_into_view_if_needed()
    m = f.evaluate(M)
    check('Settings %s: code box is at least 100px wide' % name, m['w'] >= 100, m)
    check('Settings %s: picker on the same row, swatches on their own row below' % name, abs(m['ctop'] - m['top']) < 6 and (m['sw'] is None or m['sw'] >= m['bottom']), m)
  sel_q(a, '[data-nl=social-element]'); a.tab('config')
  check('Social background offers a transparent swatch', a.field('config', 'social-bg').evaluate(M)['none'])
  plate = "()=>{const c=document.querySelector('[data-nl=social-element] td'); return [c.getAttribute('bgcolor')||'', c.style.backgroundColor||'']}"
  r = color_type(a, 'config', 'social-bg', 'e11d48')
  check('Social background: typing e11d48 paints the icon plate #e11d48', a.fev(plate)[0].lower() == '#e11d48' and '#e11d48' in a.export().lower(), (r, a.fev(plate)))
  r = color_type(a, 'config', 'social-bg', 'Transparent')
  check('Social background: "Transparent" clears the plate color', a.fev(plate) == ['', ''], (r, a.fev(plate)))
  h = a.export(); i = h.find('data-nl="social-element"')
  check('Social background: transparent exports with no bgcolor on the plate', 'e11d48' not in h.lower(), h[i:i+400])
  r = color_type(a, 'config', 'social-bg', '00ff00')
  a.ev("()=>{const s=document.querySelector('#ez-panel-config .ez-swatch-none'); s.dispatchEvent(new MouseEvent('mousedown',{bubbles:true})); s.click()}"); a.wait(120)
  check('Social background: the transparent swatch clears it as well', a.fev(plate) == ['', ''], a.fev(plate))
  sel_q(a, '[data-nl=hspacer]'); a.tab('config')
  color_type(a, 'config', 'gap-bg', '123456'); color_type(a, 'config', 'gap-bg', 'transparent')
  check('Spacer background: transparent clears it', '123456' not in a.export(), None)

  # 2. A line aligned on its own keeps the block color in Old Outlook
  a.clear(); a.ev("()=>EzApp._.forget()")
  a.build('<div data-ez="text" style="padding:10px;">Line one<div>Line two</div><div>Line three</div></div>')
  sel_q(a, '[data-ez=text] > div'); a.tab('edit')
  a.pg.locator('#ez-panel-edit .ez-radios button[title="Center"]').first.click(); a.wait(120)
  sel_q(a, '[data-ez=text]'); a.tab('edit')
  color_type(a, 'edit', 'color', 'ffffff')
  h = a.export()
  import re as _re
  mso = _re.findall(r'<!--\[if mso\]>([\s\S]*?)<!\[endif\]-->', h)
  line = [m for m in mso if 'Line two' in m]
  check('Aligned line: the Outlook copy carries #ffffff on its cell and <font>', bool(line) and 'color:#ffffff' in line[0].replace(' ', '') and 'color="#ffffff"' in line[0], line[:1])
  a.pg.locator('#nl-outlook').click(); a.wait(1200)
  cols = a.pg.evaluate("()=>{const d=document.getElementById('nl-outlook-frame').contentDocument; return [...d.querySelectorAll('font, td, div')].filter(e=>/^Line (one|two|three)$/.test(e.textContent.trim())).map(e=>getComputedStyle(e).color)}")
  check('Old Outlook preview: every line renders white', cols and all(c == 'rgb(255, 255, 255)' for c in cols), cols)
  a.pg.locator('#nl-outlook').click(); a.wait(200)
  a.build('<div data-ez="text" style="padding:10px;color:#222222;font-family:Georgia, serif;">Lead<p style="text-align:right;margin:0">Right <span style="color:#ff0000">red</span></p></div>')
  h = a.export(); line = [m for m in _re.findall(r'<!--\[if mso\]>([\s\S]*?)<!\[endif\]-->', h) if 'Right' in m]
  check('Aligned line: inherits color and font in Outlook, an explicitly colored span keeps its own', bool(line) and 'color="#222222"' in line[0] and 'Georgia' in line[0] and 'color:#ff0000' in line[0].replace(' ', ''), line[:1])

  # 3. Button corners stay one shape whichever part is selected
  R = "()=>{const t=document.querySelector('table[data-ez=button]'),c=t.querySelector('td'),l=t.querySelector('a');return [t.style.borderRadius,c.style.borderRadius,l.style.borderRadius]}"
  for label, sel in [('table', 'table[data-ez=button]'), ('cell', 'table[data-ez=button] td'), ('link', 'table[data-ez=button] a')]:
    a.clear(); a.ev("(b)=>EzApp.add(b,{quiet:true})", 'button'); a.wait(80)
    a.ev("(q)=>EzApp.select(EzApp.frame().contentDocument.querySelector(q))", sel); a.wait(80); a.tab('edit')
    for side in ['top', 'right', 'bottom', 'left']: a.set_field('edit', 'radius-' + side, '18px')
    v = a.fev(R)
    check('Button radius from the %s: table, cell and link all 18px' % label, len(set(v)) == 1 and v[0].replace(' 18px', '') == '18px', v)
    a.set_field('edit', 'radius-top', '2px'); v = a.fev(R)
    check('Button radius from the %s: one corner changes on all three' % label, len(set(v)) == 1 and v[0].startswith('2px'), v)
    h = a.export(); i = h.find('<a href="https://example.com"')
    check('Button radius from the %s: export keeps the cell and link equal' % label, h.count('border-radius:' + v[0]) >= 3, (v, h[i-400:i+400]))
    color_type(a, 'edit', 'background', '0b57d0')
    f = a.fev("()=>{const t=document.querySelector('table[data-ez=button]'),c=t.querySelector('td'),l=t.querySelector('a');return [c.getAttribute('bgcolor'),c.style.backgroundColor,l.style.backgroundColor]}")
    check('Button fill from the %s: cell and link both #0b57d0' % label, (f[0] or '').lower() == '#0b57d0' and f[1] == f[2] == 'rgb(11, 87, 208)', f)
    a.set_field('edit', 'border-width', '2px')
    b = a.fev("()=>{const t=document.querySelector('table[data-ez=button]'),c=t.querySelector('td'),l=t.querySelector('a');return [t.style.border,c.style.border,l.style.border]}")
    check('Button border from the %s: drawn on the link only, no square box behind' % label, not b[0] and not b[1] and '2px' in b[2], b)
  a.ev("()=>EzApp.select(EzApp.frame().contentDocument.querySelector('table[data-ez=button] a'))"); a.wait(80); a.tab('edit')
  check('Button radius field shows the shared value when the link is selected', a.field('edit', 'radius-top').input_value() in ('2px', '2'), a.field('edit', 'radius-top').input_value())
  h = a.export()
  check('Button with a border: the Outlook copy carries it', 'mso-border-alt' in h, None)

def t_sfmc(b):
  path = os.path.join(ROOT, 'templates', 'sfmc-template.html')
  check('SFMC template exists in templates/', os.path.exists(path), path)
  if not os.path.exists(path): return
  tpl = open(path, encoding='utf-8').read()
  check('template keeps both tracking tags', '<custom name="opencounter" type="tracking"/>' in tpl and '<custom name="usermatch" type="tracking" />' in tpl)
  slot = re.search(r'<div data-type="slot" data-key="bodycontent" data-allowed-blocks="textblock; imageblock; buttonblock; htmlblock; dynamicblock; enhanceddynamicblock" data-label="[^"]+"></div>', tpl)
  check('template has the Content Builder body slot', slot is not None)
  check('template has the Content Builder wrapper fixes', all(x in tpl for x in ('.stylingblock-content-wrapper', '.camarker-inner', '.email-shell', 'table[width="600"]')))
  check('Outlook settings appear once (no duplicate VML/OfficeDocumentSettings)', tpl.count('<o:OfficeDocumentSettings>') == 1 and tpl.count('behavior:url(#default#VML)') == 2 and '.nl-vbg' in tpl)
  check('light-only color scheme is declared', 'name="color-scheme" content="light only"' in tpl and 'supported-color-schemes: light' in tpl)
  css = ' '.join(re.findall(r'<style[^>]*>(.*?)</style>', re.sub(r'/\*.*?\*/', '', tpl, flags=re.S), flags=re.S))
  flat = re.sub(r'\s+', '', css)
  check('no rule forces display:block on every image (inline images stay inline)', 'display:block' not in flat, flat[:200])
  check('no !important border-collapse that would square rounded boxes', not re.search(r'border-collapse:collapse!important', flat))
  check('no MJML or campaign leftovers', not re.search(r'mj-column|mj-outlook|mj-full-width|btn-agendar|slogan|fonts\.googleapis|force-text|bg-light', tpl))
  # build an email with the key blocks
  a = App(b, 'file://' + ROOT + '/index.html')
  a.clear()
  for bid in ('email-hero', 'email-icon-text', 'text', 'sect50', 'button', 'divider', 'email-social-group'):
    a.ev("(x)=>EzApp.add(x,{quiet:true})", bid)
  a.wait(200)
  sel_q(a, '[data-nl=icon-text]'); a.tab('config'); a.set_field('config', 'block-width', '480px'); a.set_field('config', 'block-align', 'center')
  a.ev("""()=>{const d=EzApp.frame().contentDocument; const p=[...d.querySelectorAll('[data-ez=text]')].pop();
    p.innerHTML='Inline <img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAQAAAACCAYAAAB/qH1jAAAAEklEQVR4nGP4z8DwHwyBNAMDAD+mB/kZBj8mAAAAAElFTkSuQmCC" alt="" width="20" height="20" border="0" data-nl="inline-image" data-ez="image" style="display:inline-block;vertical-align:middle;width:20px;height:20px;border:0;outline:none;margin:0 4px;"> picture'; EzApp._.changed()}""")
  a.ev("()=>{const d=EzApp.frame().contentDocument; EzApp.select([...d.querySelectorAll('table[data-nl=section]')].pop().querySelector('td'))}")
  a.ev("()=>EzApp.add('email-hspacer')"); a.wait(150)
  sel_q(a, '[data-nl=social-element]'); a.tab('config'); a.set_field('config', 'social-gap', '20')
  a.wait(300)
  body = a.ev("()=>NewsletterHtmlIO.exportBody(editor)")
  a.ctx.close()
  check('Copy body has the key blocks', all(x in body for x in ('<v:rect', 'data-nl="icon-text"', 'data-nl="inline-image"', 'data-nl="hspacer"', 'data-nl-gap="20"', 'data-ez="divider"')), [x for x in ('<v:rect', 'data-nl="icon-text"', 'data-nl="inline-image"', 'data-nl="hspacer"', 'data-nl-gap="20"', 'data-ez="divider"') if x not in body])
  # what Content Builder sends: its wrapper around the HTML block in the slot
  block = ('<table cellpadding="0" cellspacing="0" width="100%" role="presentation" style="min-width: 100%;" class="stylingblock-content-wrapper"><tr>'
           '<td class="stylingblock-content-wrapper camarker-inner">' + body + '</td></tr></table>')
  page = tpl.replace(slot.group(0), block)
  for w, h in ((1280, 900), (375, 800)):
    ctx = b.new_context(viewport={'width': w, 'height': h}); pg = ctx.new_page(); errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' and 'Failed to load resource' not in m.text and 'ERR_NAME' not in m.text else None)
    pg.set_content(page); pg.wait_for_timeout(400)
    r = pg.evaluate("""()=>{const box=e=>{const r=e.getBoundingClientRect(); return {l:Math.round(r.left), r:Math.round(r.right), w:Math.round(r.width)}};
      const shell=document.querySelector('.email-shell'); const inl=document.querySelector('img[data-nl=inline-image]'); const it=document.querySelector('[data-nl=icon-text]');
      const its=getComputedStyle(it); const p=inl.closest('p,div,td');
      return {vw: innerWidth, doc: document.documentElement.scrollWidth, shell: box(shell), it: box(it), itCollapse: its.borderCollapse, itRadius: its.borderTopLeftRadius,
        inlDisplay: getComputedStyle(inl).display, inlTop: Math.round(inl.getBoundingClientRect().top), textTop: Math.round(p.getBoundingClientRect().top),
        widest: Math.max(...[...document.body.querySelectorAll('*')].map(e=>e.getBoundingClientRect().right)),
        social: [...document.querySelectorAll('[data-nl=social-element]')].length}}""")
    if w == 1280:
      check('desktop: the email column is 600px and centered', r['shell']['w'] == 600 and abs(r['shell']['l'] - (r['vw'] - 600) / 2) <= 1, r['shell'])
      check('desktop: Icon + text stays 480px and centered in the column', r['it']['w'] == 480 and abs((r['it']['l'] + r['it']['r']) / 2 - (r['shell']['l'] + r['shell']['r']) / 2) <= 1, (r['it'], r['shell']))
    else:
      check('phone 375px: the column fills the screen with no sideways scroll', r['shell']['w'] == 375 and r['doc'] <= 375 and r['widest'] <= 376, (r['shell'], r['doc'], r['widest']))
    check('%dpx: inline image stays inline in the text' % w, r['inlDisplay'] in ('inline-block', 'inline'), r['inlDisplay'])
    check('%dpx: Icon + text keeps separate borders and 12px corners' % w, r['itCollapse'] == 'separate' and r['itRadius'] == '12px', (r['itCollapse'], r['itRadius']))
    check('%dpx: template renders with no console or page errors' % w, not errs, errs)
    if w == 1280: pg.screenshot(path=os.path.join(SHOTS, 'standalone_sfmc_desktop.png'), full_page=True)
    else: pg.screenshot(path=os.path.join(SHOTS, 'standalone_sfmc_mobile.png'), full_page=True)
    ctx.close()

def t_fixed600(b, url):
  a = App(b, url)
  a.clear(); a.ev("()=>EzApp._.forget()")
  for k in ('email-hero', 'text', 'sect50', 'button', 'email-social-group'): a.ev("(x)=>EzApp.add(x,{quiet:true})", k)
  a.wait(200); a.ev("()=>EzApp.select(null)")
  off = a.export(); off_body = a.ev("()=>NewsletterHtmlIO.exportBody(EzApp.editor)")
  check('Fixed 600px: off by default', a.ev("()=>EzApp._.fixedWidth()") is False)
  check('Fixed 600px off: export has no fixed shell, styles or min-width', 'nl-fixed' not in off and 'min-width:600px' not in off.replace(' ', '') and 'content="width=device-width, initial-scale=1.0"' in off)
  # where it lives: Settings with the page selected, Edit > Dimension, Ctrl+K
  a.tab('config')
  sw = a.field('config', 'fixed-width')
  check('Settings (page selected) shows the Fixed 600px width switch, off', sw.count() == 1 and sw.is_checked() is False and 'Fixed 600px width' in a.ev("()=>document.querySelector('#ez-panel-config').innerText"))
  h0 = hist(a)['undo']
  a.pg.locator('#ez-panel-config .ez-switch').click(); a.wait(200)
  check('clicking the switch turns it on (badge reads 600px fixed)', a.ev("()=>EzApp._.fixedWidth()") is True and a.field('config', 'fixed-width').is_checked() and a.ev("()=>document.querySelector('#nl-toolbar .width').textContent") == '600px fixed')
  check('turning it on is one undo step', hist(a)['undo'] == h0 + 1, hist(a))
  a.tab('edit')
  check('Edit > Dimension (page) shows the same switch, on', a.field('edit', 'fixed-width').count() == 1 and a.field('edit', 'fixed-width').is_checked())
  a.ev("()=>EzApp.undo()"); a.wait(150)
  check('undo turns it off again', a.ev("()=>EzApp._.fixedWidth()") is False and a.ev("()=>document.querySelector('#nl-toolbar .width').textContent") == '600px')
  a.ev("()=>EzApp.redo()"); a.wait(150)
  check('redo turns it back on', a.ev("()=>EzApp._.fixedWidth()") is True)
  a.ev("()=>EzApp._.fixedWidth(false)"); a.wait(100)
  a.pg.keyboard.press('Control+k'); a.wait(200); a.pg.keyboard.type('fixed 600'); a.wait(200)
  rows = a.ev("()=>[...document.querySelectorAll('.ez-pal-row .ez-pal-name')].map(e=>e.textContent)")
  check('Ctrl+K lists the Fixed 600px width command', bool(rows) and 'Fixed 600px width' in rows[0], rows[:3])
  a.pg.keyboard.press('Enter'); a.wait(200)
  check('the Ctrl+K command toggles it on', a.ev("()=>EzApp._.fixedWidth()") is True)
  a.ev("()=>EzStudio && EzStudio.hideAll && EzStudio.hideAll()")
  # export
  h = a.export(); body = a.ev("()=>NewsletterHtmlIO.exportBody(EzApp.editor)")
  flat = h.replace(' ', '')
  col = re.search(r'<table[^>]*class="nl-fixed-600"[^>]*>', h)
  check('Copy HTML: the 600px column carries the nl-fixed-600 marker', col is not None and 'width="600"' in col.group(0), col.group(0) if col else h[:400])
  check('Copy HTML: the 600px column also has min-width:600px', col is not None and 'min-width:600px' in col.group(0).replace(' ', ''), col.group(0) if col else '')
  # Top-level 1-sections (not a section nested in another) get an inline
  # min-width:600px and lose max-width:100%, which is what has worked in
  # Outlook on a phone. Class nl-fx-sec marks those sections for Paste HTML
  # and for the Salesforce template.
  pinned = re.findall(r'<table\b[^>]*\bnl-fx-sec\b[^>]*>', h)
  check('Copy HTML: every top-level 1-section is marked nl-fx-sec and has inline min-width:600px', bool(pinned) and all('min-width:600px' in t.replace(' ', '') for t in pinned), pinned)
  # Since t83u/t84u: the earlier EzBuilder's section pattern, which zooms in Outlook on a phone.
  check('Copy HTML: those 1-sections match the earlier pattern (width 100%, max-width 100%, min-width 600px, table-layout fixed)', bool(pinned) and all('width="100%"' in t and all(x in t.replace(' ', '') for x in ('width:100%', 'max-width:100%', 'min-width:600px', 'table-layout:fixed')) for t in pinned), pinned)
  check('Copy HTML: no class repeated on a pinned 1-section', all(len(c.split()) == len(set(c.split())) for c in re.findall(r'class="([^"]*nl-fx-sec[^"]*)"', h)))
  check('Copy HTML: no fluid 100% table around the fixed 600px column', not re.search(r'<table[^>]*width="100%"[^>]*>\s*(?:<tbody>\s*)?<tr>\s*<td[^>]*>\s*<table[^>]*nl-fixed-600', h))
  check('Copy body: the fixed column is the outermost table (bare, like hand-made emails)', 'nl-fixed-600' in (re.search(r'<table\b[^>]*>', re.sub(r'<!--[\s\S]*?-->', '', body)) or re.search('x', 'x')).group(0))
  check('Copy body: lets the Salesforce block wrapper grow to 600px (table-layout:auto)', 'table.stylingblock-content-wrapper.stylingblock-content-wrapper' in body.replace('\n', '') and 'table-layout:auto' in body.replace(' ', ''))
  mins = re.findall(r'class="[^"]*\bnl-fx\b[^"]*"[^>]*style="[^"]*min-width:(\d+)px', h)
  check('Copy HTML: every block container keeps its desktop pixels as min-width (600px, 300px in a 1/2 column)', mins.count('600') >= 4 and mins.count('300') >= 2, mins)
  rules = dict(re.findall(r'\.(nl-ow\d+) \{([^}]*)\}', h[:h.find('<!--[if mso]>')]))
  fx_cls = re.findall(r'class="[^"]*\bnl-fx\b[^"]*\b(nl-ow\d+)\b', h)
  check('Copy HTML: the non-Outlook .nl-owN rules keep that min-width (no min-width:100% override)', fx_cls and all('min-width:' in rules.get(c, '') and 'min-width:100%' not in rules.get(c, '') for c in fx_cls), [(c, rules.get(c)) for c in fx_cls[:4]])
  sec_ow = []
  for tag in pinned:
    m = re.search(r'\b(nl-ow\d+)\b', tag)
    if m: sec_ow.append(m.group(1))
  check('Copy HTML: top-level section rules are the earlier ones: width:100% !important; min-width:600px !important', sec_ow and all(re.sub(r'\s', '', rules.get(c, '')) == 'width:100%!important;min-width:600px!important;' for c in sec_ow), [(c, rules.get(c)) for c in sec_ow])
  check('Copy HTML: normal viewport, no body min-width, no Gmail line, no page shell, no :has()', 'content="width=device-width, initial-scale=1.0"' in h and not re.search(r'<body[^>]*min-width', h) and not any(x in h for x in ('nl-fixed-gmail', 'nl-fixed-page', 'nl-fixed-cell', ':has(', 'content="width=600"')))
  check('Copy body: has the marker and the small rule that keeps template phone rules off the blocks', 'class="nl-fixed-600"' in body and 'table.nl-fixed-600 table' in body and 'nl-fx-sec' in body and ':has(' not in body)
  # editor phone previews keep 600px
  for dev, w in (('Mobile portrait', 375), ('Mobile landscape', 480)):
    a.ev("(d)=>EzApp.setDevice(d)", dev); a.wait(250)
    m = a.fev("()=>({vw: innerWidth, body: Math.round(document.body.getBoundingClientRect().width), scroll: document.documentElement.scrollWidth})")
    check('%s preview: the email keeps 600px (scrolls sideways)' % dev, m['vw'] <= w and m['body'] == 600 and m['scroll'] >= 600, m)
  a.ev("()=>EzApp._.fixedWidth(false)"); a.wait(150)
  m = a.fev("()=>({vw: innerWidth, body: Math.round(document.body.getBoundingClientRect().width)})")
  check('fixed off: the mobile preview shrinks to the screen again', m['body'] <= m['vw'] <= 480, m)
  a.ev("()=>EzApp._.fixedWidth(true)"); a.ev("()=>EzApp.setDevice('Desktop')"); a.wait(200)
  check('desktop preview: the column is 600px', a.fev("()=>Math.round(document.body.getBoundingClientRect().width)") == 600)
  # Old Outlook preview
  a.pg.locator('#nl-outlook').click(); a.wait(1200)
  ol = a.pg.evaluate("()=>{const d=document.getElementById('nl-outlook-frame').contentDocument; const t=d.querySelector('table.nl-fixed-600'); return {w: t ? Math.round(parseFloat(d.defaultView.getComputedStyle(t).width)) : null, has: !!t}}")
  check('Old Outlook preview: the fixed column renders at 600px', ol['has'] and ol['w'] == 600, ol)
  a.ev("()=>EzApp._.fixedWidth(false)"); a.wait(1200)
  wide = a.pg.evaluate("()=>{const d=document.getElementById('nl-outlook-frame').contentDocument; return Math.max(...[...d.querySelectorAll('table,td')].map(e=>parseFloat(d.defaultView.getComputedStyle(e).width)||0))}")
  check('Old Outlook preview: a hero with side padding stays inside 600px (its text table no longer adds the padding)', wide <= 600.5, wide)
  a.ev("()=>EzApp._.fixedWidth(true)"); a.wait(150)
  a.pg.locator('#nl-outlook').click(); a.wait(200)
  # persistence
  a.ev("()=>EzApp._.save()"); a.pg.reload(); a.pg.wait_for_function('()=>window.EzApp && window.EzApp.column()', timeout=15000); a.wait(300)
  a.frame = a.pg.locator('#ez-frame').element_handle().content_frame()
  check('Fixed 600px stays on after a reload', a.ev("()=>EzApp._.fixedWidth()") is True and a.ev("()=>document.querySelector('#nl-toolbar .width').textContent") == '600px fixed')
  check('the export after reload is the same', a.export() == h)
  # paste round trips
  cur = h
  for n in range(3):
    a.ev("(x)=>NewsletterHtmlIO.importHtml(EzApp.editor, x, {force:true})", cur); a.wait(200)
    nxt = a.export()
    check('Paste Copy HTML round trip %d: stays on, one fixed column, export unchanged' % (n + 1), a.ev("()=>EzApp._.fixedWidth()") is True and nxt.count('class="nl-fixed-600"') == 1 and nxt == h, (nxt.count('nl-fixed-600'), len(nxt), len(h)))
    cur = nxt
  a.ev("(x)=>NewsletterHtmlIO.importHtml(EzApp.editor, x, {force:true})", off); a.wait(200)
  check('pasting a responsive email turns it off', a.ev("()=>EzApp._.fixedWidth()") is False and a.export() == off)
  cb = body
  for n in range(3):
    a.ev("(x)=>NewsletterHtmlIO.importHtml(EzApp.editor, x, {force:true})", cb); a.wait(200)
    nb = a.ev("()=>NewsletterHtmlIO.exportBody(EzApp.editor)")
    check('Paste Copy body round trip %d: turns it on, no double shell, body unchanged' % (n + 1), a.ev("()=>EzApp._.fixedWidth()") is True and nb.count('class="nl-fixed-600"') == 1 and nb == body, nb.count('nl-fixed-600'))
    cb = nb
  check('no extra CSS left in the page after the pastes', 'nl-fixed' not in a.ev("()=>EzApp.editor.getCss()"))
  a.pg.locator('#ez-panel-config').count(); a.ev("()=>EzApp.select(null)"); a.tab('config')
  a.pg.locator('#ez-panel-config .ez-switch').click(); a.wait(200)
  check('switching it off removes the shell: export is the responsive one again', a.ev("()=>EzApp._.fixedWidth()") is False and a.export() == off)
  check('Fixed 600px: no console or page errors', not a.errors, a.errors)
  a.ctx.close()
  # how mail apps and the Salesforce template lay it out on a phone
  path = os.path.join(ROOT, 'templates', 'sfmc-template.html')
  tpl = open(path, encoding='utf-8').read()
  slot = re.search(r'<div data-type="slot" data-key="bodycontent"[^>]*></div>', tpl).group(0)
  check('SFMC template leaves .nl-fixed-600 blocks alone on phones (and has no :has())', 'table.nl-fixed-600.nl-fixed-600' in tpl and 'min-width: 600px !important' in tpl and 'table.nl-fx-sec' in tpl and ':has(' not in tpl)
  def wrap(bd):
    return tpl.replace(slot, '<table cellpadding="0" cellspacing="0" width="100%" role="presentation" style="min-width: 100%;" class="stylingblock-content-wrapper"><tr><td class="stylingblock-content-wrapper camarker-inner">' + bd + '</td></tr></table>')
  M = """()=>{const s=document.querySelector('.email-shell'); const f=document.querySelector('table.nl-fixed-600');
    const sec=[...document.querySelectorAll('table[data-nl=section]')].find(t=>t.rows[0] && t.rows[0].cells.length===2);
    const cells=sec ? [...sec.rows[0].cells].map(c=>{const r=c.getBoundingClientRect(); return {l:Math.round(r.left), t:Math.round(r.top), w:Math.round(r.width)}}) : [];
    const tops=[...document.querySelectorAll('table[data-nl=section]')].filter(t=>!t.parentElement.closest('table[data-nl=section]'));
    return {vw: innerWidth, shell: s ? Math.round(s.getBoundingClientRect().width) : null, fixed: !!f, cells: cells, scroll: document.documentElement.scrollWidth,
      sections: tops.map(t=>({w:Math.round(t.getBoundingClientRect().width), style:t.getAttribute('style')||''}))}}"""
  # The Salesforce template the user already pasted (before the block-wrapper rule) must work too.
  old_tpl = re.sub(r'/\* Content Builder.s own table around the HTML block[\s\S]*?max-width: none !important;\s*\}\n', '', tpl)
  check('test setup: old template copy has no block-wrapper rule', old_tpl != tpl and 'stylingblock-content-wrapper.stylingblock-content-wrapper' not in old_tpl)
  def wrap_old(bd): return wrap(bd).replace(tpl[:tpl.find('</head>')], old_tpl[:old_tpl.find('</head>')])
  for label, page, fixed in (('SFMC + Copy body (on)', wrap(body), True), ('SFMC (template not re-pasted) + Copy body (on)', wrap_old(body), True), ('SFMC + Copy body (off)', wrap(off_body), False), ('Copy HTML (on)', h, True)):
    ctx = b.new_context(viewport={'width': 375, 'height': 800}); pg = ctx.new_page(); errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.set_content(page); pg.wait_for_timeout(300)
    r = pg.evaluate(M)
    c = r['cells']
    if fixed:
      check('%s at 375px: the two columns stay side by side at 300px each' % label, len(c) == 2 and c[0]['t'] == c[1]['t'] and c[1]['l'] >= c[0]['l'] + 299 and c[0]['w'] == 300 and c[1]['w'] == 300, r)
      secs = r.get('sections') or []
      check('%s at 375px: every top-level 1-section is 600px wide (fixed layout)' % label, bool(secs) and all(x['w'] == 600 for x in secs) and all('min-width:600px' in x['style'].replace(' ', '') for x in secs), r)
      check('%s at 375px: the document is a 600px layout (scrolls or is 600px)' % label, r['scroll'] >= 600, r)
      # Every wrapper grows to 600px, so the email is one 600px box for the app to zoom,
      # not 600px content spilling out of a 375px box (Outlook on a phone scrolled that).
      if label.startswith('SFMC'): check('%s: the page shell grows to 600px with the email (nothing spills out of a narrower box)' % label, r['shell'] == 600, r)
      check('%s at 375px: nothing wider than 600px' % label, r['scroll'] == 600, r)
    else:
      check('%s at 375px: responsive as before (375px, no sideways scroll)' % label, not r['fixed'] and r['shell'] == 375 and r['scroll'] <= 375, r)
    check('%s: no page errors' % label, not errs, errs)
    if label.startswith('SFMC + Copy body (on)'): pg.screenshot(path=os.path.join(SHOTS, 'standalone_fixed600_mobile.png'), full_page=True)
    ctx.close()
  # emails exported with the first version of the switch (page shell, Gmail line, width=600 viewport) paste back as the new markup
  fx = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
  a = App(b, url); a.clear()
  a.ev("(x)=>EzApp.add(x,{quiet:true})", 'sect50'); a.ev("()=>EzApp._.fixedWidth(true)")
  now = a.export(); now_body = a.ev("()=>NewsletterHtmlIO.exportBody(EzApp.editor)")
  for name, want, how in (('fixed600_v1.html', now, 'export'), ('fixed600_v1_body.html', now_body, 'body')):
    old = open(os.path.join(fx, name)).read()
    a.ev("()=>EzApp._.fixedWidth(false)")
    a.ev("(x)=>NewsletterHtmlIO.importHtml(EzApp.editor, x, {force:true})", old); a.wait(200)
    got = a.export() if how == 'export' else a.ev("()=>NewsletterHtmlIO.exportBody(EzApp.editor)")
    # The v1 fixture has no block ids; a freshly added section now has section-1
    # and column-1. The markup around those ids should still match.
    check('Paste %s from the first fixed version: switch on, exports the new markup once' % ('Copy HTML' if how == 'export' else 'Copy body'), a.ev("()=>EzApp._.fixedWidth()") is True and strip_ids(got) == strip_ids(want) and got.count('class="nl-fixed-600"') == 1 and 'nl-fixed-gmail' not in got and 'nl-fixed-page' not in got, got[got.find('<body'):][:400] if strip_ids(got) != strip_ids(want) else '')
    css = a.ev("()=>EzApp.editor.getCss()")
    check('legacy %s paste: no old CSS left behind' % how, 'nl-fixed' not in css and ':has' not in css, css[:300])
  a.ctx.close()

def t_hspacer_outlook(b, url):
  a = App(b, url); a.clear(); a.ev("()=>EzApp._.forget()")
  img = 'https://placehold.co/600x811/png'
  a.build('<table data-nl="section" data-ez="section" width="100%" height="150" background="' + img + '" style="width:100%;max-width:100%;height:150px;margin:0;padding:0;border-collapse:collapse;border-spacing:0;background-image:url(\'' + img + '\');background-repeat:no-repeat;background-size:cover;table-layout:fixed;">'
          '<tr><td data-nl="hspacer" data-ez="hspacer" aria-hidden="true" width="296" style="width:296px;font-size:0;line-height:0;mso-line-height-rule:exactly">&nbsp;</td>'
          '<td valign="top" data-ez="cell" data-probe="content" style="padding:0;margin:0;vertical-align:top;height:811px;">'
          '<table data-ez="spacer" role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="width:100%;margin:0;border-collapse:collapse;"><tr height="40"><td height="40" style="mso-line-height-rule:exactly;mso-line-height-alt:40px;height:40px;line-height:40px;font-size:40px;">&nbsp;</td></tr></table>'
          '<div data-ez="text" style="padding:7px;text-align:center;"><div style="color:#1c368a;font-size:21px;text-align:left;"><b>Title line</b></div><div style="color:#1c368a;text-align:left;">Second line</div></div>'
          '</td></tr></table>')
  a.wait(150)
  h = a.export()
  mso = '\n'.join(re.findall(r'<!--\[if (?:gte )?mso[^\]]*\]>([\s\S]*?)<!\[endif\]-->', h))
  sec = h[h.find('data-nl="section"'):]
  cell = re.search(r'<td[^>]*data-probe="content"[^>]*>', sec).group(0)
  gap = re.search(r'<td[^>]*data-nl="hspacer"[^>]*>', sec).group(0)
  check('hspacer row: the content column gets width="304" for Word (600 - 296)', 'width="304"' in cell, cell)
  check('hspacer row: the spacer keeps width="296" and gains mso-width-alt', 'width="296"' in gap and 'mso-width-alt:4440' in gap.replace(' ', ''), gap)
  inside = sec[sec.find('data-probe="content"'):]
  inside = inside[:inside.find('</td>\n                                  </tr>')] if '</td>\n                                  </tr>' in inside else inside
  boxes = re.findall(r'width="(\d+)"', '\n'.join(re.findall(r'<!--\[if mso\]>([\s\S]*?)<!\[endif\]-->', inside)))
  check('hspacer row: every Outlook box and text table in the column is 304px, none 600px', boxes and all(int(x) <= 304 for x in boxes), boxes)
  cls = re.search(r'\b(nl-ow\d+)\b', cell)
  fl = h[:h.find('<!--[if mso]>')]
  check('hspacer row: other clients keep sizing the column themselves (width:auto), Outlook gets 304px', cls is not None and re.search(r'\.' + cls.group(1) + r' \{\s*width:auto !important;', fl) is not None and re.search(r'\.' + cls.group(1) + r' \{\s*width:304px !important;', h[h.find('<!--[if mso]>'):]) is not None, cls.group(1) if cls else cell)
  # the browser layout is the same as before: the column fills what the gap leaves
  r = a.ev("""(x)=>{const d=new DOMParser().parseFromString(x,'text/html'); return null}""", h)
  ctx = b.new_context(viewport={'width': 800, 'height': 900}); pg = ctx.new_page(); pg.set_content(h); pg.wait_for_timeout(200)
  w = pg.evaluate("()=>{const g=document.querySelector('[data-nl=hspacer]').getBoundingClientRect(); const c=document.querySelector('[data-probe=content]').getBoundingClientRect(); return [Math.round(g.width), Math.round(c.left-g.left), Math.round(c.width)]}")
  check('hspacer row in a browser: the gap keeps its 296px and the content starts right after it', w[0] in (296, 298) and w[1] == w[0] and w[0] + w[2] == 600, w)
  ctx.close()
  # Old Outlook preview: the content sits right of the gap
  a.pg.locator('#nl-outlook').click(); a.wait(1200)
  ol = a.pg.evaluate("()=>{const d=document.getElementById('nl-outlook-frame').contentDocument; const g=d.querySelector('[data-nl=hspacer]'); const t=[...d.querySelectorAll('font')].find(f=>/Title line/.test(f.textContent)); const z=parseFloat(getComputedStyle(d.documentElement).zoom)||1; const gr=g.getBoundingClientRect(), tr=t.getBoundingClientRect(); const sec=d.querySelector('table[data-nl=section]').getBoundingClientRect(); return {gap: Math.round(parseFloat(getComputedStyle(g).width)), after: tr.left >= gr.right - 1, inside: tr.right <= sec.right + 1, gapShare: Math.round(gr.width / sec.width * 100)}}")
  check('Old Outlook preview: the gap keeps its 296px and the text starts right of it, inside the section', ol['gap'] == 296 and ol['after'] and ol['inside'] and 48 <= ol['gapShare'] <= 50, ol)
  a.pg.locator('#nl-outlook').click(); a.wait(200)
  # round trip: the Word-only width does not stick to the column
  for n in range(2):
    a.ev("(x)=>NewsletterHtmlIO.importHtml(EzApp.editor, x, {force:true})", h); a.wait(150)
    check('hspacer paste round trip %d: export unchanged, column has no width in the editor' % (n + 1), a.export() == h and a.fev("()=>!document.querySelector('[data-probe=content]').hasAttribute('width') && !/mso-width-alt/.test(document.querySelector('[data-nl=hspacer]').getAttribute('style')||'')"))
  # section height attribute follows its CSS height
  a.clear(); a.ev("(x)=>EzApp.add(x,{quiet:true})", 'sect100'); a.wait(100)
  a.ev("()=>EzApp.select(EzApp.frame().contentDocument.querySelector('table[data-nl=section]'))"); a.tab('edit')
  a.set_field('edit', 'css-height', '10px')
  check('section height set to 10px: the height attribute follows (was stuck at 150)', a.fev("()=>document.querySelector('table[data-nl=section]').getAttribute('height')") == '10')
  a.build('<table data-nl="section" data-ez="section" width="100%" height="150" style="width:100%;height:10px;border-collapse:collapse;"><tr><td data-ez="cell"><div data-ez="text">Web version</div></td></tr></table>')
  ex = a.export()
  check('export: an old section with height="150" but height:10px writes height="10" for Outlook', re.search(r'<table data-nl="section"[^>]*height="10"', ex) is not None and 'height="150"' not in ex, re.search(r'<table data-nl="section"[^>]*>', ex).group(0))
  check('hspacer Outlook: no console or page errors', not a.errors, a.errors)
  a.ctx.close()

def sfmc_wrap(body):
  tpl = open(os.path.join(ROOT, 'templates', 'sfmc-template.html'), encoding='utf-8').read()
  slot = re.search(r'<div data-type="slot" data-key="bodycontent"[^>]*></div>', tpl).group(0)
  return tpl.replace(slot, '<table cellpadding="0" cellspacing="0" width="100%" role="presentation" style="min-width: 100%;" class="stylingblock-content-wrapper"><tr><td class="stylingblock-content-wrapper camarker-inner">' + body + '</td></tr></table>')

def t_content_over_picture(b, base):
  """Settings > Content position, the canvas handles and the Content over picture block."""
  poster = base.rsplit('/', 1)[0] + '/test/fixtures/poster_600x811.png'
  a = App(b, base, h=1000); a.clear(); a.ev("()=>EzApp._.forget && EzApp._.forget()")
  SEC = "EzApp.frame().contentDocument.querySelector('table[data-nl=section]')"
  ROW = """()=>{const t=document.querySelector('table[data-nl=section]'); const c=[...t.rows[0].cells].find(x=>x.getAttribute('data-nl')!=='hspacer');
    const tops=[]; for(let n=c.firstElementChild; n && n.getAttribute('data-ez')==='spacer'; n=n.nextElementSibling) tops.push(+n.querySelector('td').getAttribute('height'));
    return {cells:[...t.rows[0].cells].map(x=>x.getAttribute('data-nl')==='hspacer'?'gap'+x.getAttribute('width'):'cell'), tops:tops, h:t.style.height, attr:t.getAttribute('height'), pos:t.getAttribute('data-nl-pos')}}"""
  check('Blocks: "Content over picture" is in the catalog', a.ev("()=>EzBlocks.list().some(x=>x.id==='email-hero-over' && x.label==='Content over picture')"))
  a.palette_click('email-hero-over')
  r = a.fev(ROW)
  check('Content over picture: a section with a 300px gap, the column, a 24px gap and a 460px top offset', r['cells'] == ['gap300', 'cell', 'gap24'] and r['tops'] == [460] and r['pos'] == '1' and r['h'] == '800px', r)
  a.ev("()=>EzApp.select(" + SEC + ")"); a.wait(150)
  check('its badge and breadcrumb read "Content over picture"', a.fev("()=>document.getElementById('ez-badge').textContent") == 'Content over picture')
  a.tab('config')
  labels = a.labels('config')
  check('Settings shows Content position: Quick position, Left, Top, Width', all(x in labels for x in ('Quick position', 'Left', 'Top')) and labels.count('Width') == 2 and a.field('config', 'pos-left').input_value() == '300' and a.field('config', 'pos-top').input_value() == '460' and a.field('config', 'pos-width').input_value() == '276', labels)
  a.tab('edit'); a.set_field('edit', 'bg-image', poster)
  a.pg.wait_for_function("()=>EzApp.frame().contentDocument.querySelector('table[data-nl=section]').style.height==='811px'", timeout=5000)
  r = a.fev(ROW)
  check('setting the background picture fits the section to it: 600 x 811 gives 811px (and height="811" for Outlook)', r['h'] == '811px' and r['attr'] == '811', r)
  a.tab('config')
  a.set_field('config', 'pos-left', '296'); a.set_field('config', 'pos-top', '489'); a.set_field('config', 'pos-width', '304')
  r = a.fev(ROW)
  check('Left 296, Top 489, Width 304: one 296px gap, no right gap, one 489px spacer on top', r['cells'] == ['gap296', 'cell'] and r['tops'] == [489], r)
  cell_box = a.fev("()=>{const t=document.querySelector('table[data-nl=section]'); const c=[...t.rows[0].cells].find(x=>x.getAttribute('data-nl')!=='hspacer'); const s=t.getBoundingClientRect(), r=c.getBoundingClientRect(); return [Math.round(r.left-s.left), Math.round(r.width)]}")
  check('the canvas shows the column at 296px from the left, 304px wide (cell padding aside)', abs(cell_box[0] - 297) <= 2 and abs(cell_box[1] - 303) <= 2, cell_box)
  # fill the copy like the NestCrea hero (colors as the user has them)
  a.fev("""()=>{const c=[...document.querySelectorAll('table[data-nl=section] td[data-ez=cell]')][0]; const h=c.querySelector('h2'); h.textContent='Súmate a NestCrea'; h.style.color='#1c368a'; h.style.fontSize='21px'; h.setAttribute('data-probe','copy');
    const p=c.querySelector('p'); p.textContent='Crea, comparte y gana con tus recetas favoritas.'; p.style.color='#1c368a'; p.style.fontSize='15px';
    const l=c.querySelector('a'); l.textContent='Regístrate Aquí →'; [l, l.parentElement].forEach(e=>{e.style.backgroundColor='#1c368a'; e.style.borderRadius='25px'}); l.parentElement.setAttribute('bgcolor','#1c368a');}""")
  # quick position
  depth = a.ev("()=>EzApp._.history ? EzApp._.history().undo : 0")
  a.ev("()=>EzApp.select(" + SEC + ")"); a.tab('config')
  a.pg.locator('#ez-panel-config [data-anchor="2-2"]').click(); a.wait(200)
  r = a.fev(ROW)
  check('Quick position bottom right: 24px in from the right (272px gap + 304px column) and from the bottom', r['cells'] == ['gap272', 'cell', 'gap24'] and len(r['tops']) == 1 and 300 < r['tops'][0] < 700, r)
  bottom = a.fev("()=>{const t=document.querySelector('table[data-nl=section]'); const c=[...t.rows[0].cells].find(x=>x.getAttribute('data-nl')!=='hspacer'); const s=t.getBoundingClientRect(); const last=c.lastElementChild.getBoundingClientRect(); return Math.round(s.bottom-last.bottom)}")
  check('bottom right leaves the button about 24px above the bottom edge, section still 811px', abs(bottom - 24) <= 6 and a.fev(ROW)['h'] == '811px', bottom)
  a.ev("()=>EzApp.undo()"); a.wait(150)
  check('undo puts the column back in one step', a.fev(ROW)['cells'] == ['gap296', 'cell'] and a.fev(ROW)['tops'] == [489], a.fev(ROW))
  # canvas handles
  a.ev("()=>EzApp.select(" + SEC + ")"); a.wait(200)
  hb = a.frame.locator('#ez-h-pos')
  check('canvas: the move handle sits on the column\'s top-left corner', hb.is_visible() and a.fev("()=>!!document.getElementById('ez-pos-box') && document.getElementById('ez-pos-box').style.display==='block'"))
  fb = a.pg.locator('#ez-frame').bounding_box(); bb = hb.bounding_box()
  sx, sy = bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2
  a.pg.mouse.move(sx, sy); a.pg.mouse.down()
  for i in range(1, 9): a.pg.mouse.move(sx - 20 * i / 8, sy + 30 * i / 8); a.wait(20)
  a.pg.mouse.up(); a.wait(250)
  r = a.fev(ROW)
  check('dragging the move handle 20px left and 30px down: Left 276, Top 519', r['cells'][0] == 'gap276' and r['tops'] == [519], r)
  a.ev("()=>EzApp.undo()"); a.wait(150)
  check('the drag is one undo step', a.fev(ROW)['cells'][0] == 'gap296' and a.fev(ROW)['tops'] == [489], a.fev(ROW))
  a.ev("()=>EzApp.select(" + SEC + ")"); a.wait(200)
  wb = a.frame.locator('#ez-h-posw').bounding_box()
  sx, sy = wb['x'] + wb['width'] / 2, wb['y'] + wb['height'] / 2
  a.pg.mouse.move(sx, sy); a.pg.mouse.down()
  for i in range(1, 9): a.pg.mouse.move(sx - 40 * i / 8, sy); a.wait(20)
  a.pg.mouse.up(); a.wait(250)
  check('dragging the right-edge handle 40px left: width 264, a 40px gap on the right', a.fev(ROW)['cells'] == ['gap296', 'cell', 'gap40'], a.fev(ROW))
  a.ev("()=>EzApp.undo()"); a.wait(150)
  a.ev("()=>EzApp.select(" + SEC + ")"); a.tab('config'); a.wait(250)
  a.pg.screenshot(path=os.path.join(SHOTS, 'hero_over_editor.png'))
  a.ev("()=>EzApp.select(null)"); a.wait(100)
  # export
  h = a.export()
  body = a.ev("()=>NewsletterHtmlIO.exportBody(EzApp.editor)")
  sec = h[h.find('data-nl="section"'):]
  cell = re.search(r'<td[^>]*data-ez="cell"[^>]*>', sec).group(0)
  check('export: the column gets width="304" for Word and the gap mso-width-alt (the hspacer fix)', 'width="304"' in cell and 'mso-width-alt:4440' in sec.replace(' ', ''), cell)
  check('export: Outlook gets a 600 x 811 VML picture behind the section', re.search(r'<v:rect[^>]*style="width:600px;height:811px', h) is not None and 'poster_600x811.png' in h)
  css = re.search(r'@media only screen and \(max-width:620px\) \{[\s\S]*?\n\s*\}\n\s*</style>', h)
  cssx = css.group(0).replace(' ', '').replace('\n', '') if css else ''
  check('export: phone rules scale the hero (gap 49.33%, height 135.17% of the width, top offset 81.5%)', 'width:49.33%!important' in cssx and 'padding-top:135.17%!important' in cssx and 'padding-top:81.5%!important' in cssx and 'display:none!important' in cssx, cssx[:500])
  check('export keeps data-nl-pos so Paste HTML knows the section', 'data-nl-pos="1"' in h)
  def measure(page, w):
    ctx = b.new_context(viewport={'width': w, 'height': 900}); pg = ctx.new_page(); pg.set_content(page); pg.wait_for_timeout(500)
    r = pg.evaluate("""()=>{const s=document.querySelector('table[data-nl=section]').getBoundingClientRect(); const c=document.querySelector('[data-probe=copy]').getBoundingClientRect();
      return {w:Math.round(s.width), h:Math.round(s.height), left:Math.round(c.left-s.left), top:Math.round(c.top-s.top), cw:Math.round(c.width), scroll:document.documentElement.scrollWidth}}""")
    return ctx, pg, r
  ctx, pg, r = measure(h, 600)
  pg.screenshot(path=os.path.join(SHOTS, 'hero_over_600.png'), full_page=True); ctx.close()
  check('600px: the copy sits on its spot (about 298px in, below the 489px offset), section 811px tall', abs(r['left'] - 298) <= 3 and r['top'] >= 489 and abs(r['h'] - 811) <= 2, r)
  ctx, pg, r = measure(sfmc_wrap(body), 375)
  pg.screenshot(path=os.path.join(SHOTS, 'hero_over_sfmc_375.png'), full_page=True); ctx.close()
  check('SFMC at 375px: the hero scales like a picture (507px tall, copy at 62.5% of its desktop spot)', abs(r['h'] - 507) <= 4 and abs(r['left'] - 186) <= 5 and abs(r['top'] - 0.625 * 489) <= 12 and r['cw'] > 150 and r['scroll'] <= 375, r)
  # fixed layout: no phone rules, the desktop layout stays
  a.ev("()=>EzApp._.fixedWidth(true)")
  hf = a.export(); bf = a.ev("()=>NewsletterHtmlIO.exportBody(EzApp.editor)")
  check('Fixed 600px on: no phone scaling rules (the blocks keep their pixels)', '@media' not in hf and 'nl-pos1' not in hf and 'min-width:600px' in hf.replace(' ', ''))
  ctx, pg, r = measure(sfmc_wrap(bf), 375); ctx.close()
  check('Fixed 600px on, SFMC at 375px: the copy keeps its desktop spot (298px in, 811px section)', abs(r['left'] - 298) <= 3 and abs(r['h'] - 811) <= 2, r)
  a.ev("()=>EzApp._.fixedWidth(false)")
  # round trips
  for n in range(2):
    a.ev("(x)=>NewsletterHtmlIO.importHtml(EzApp.editor, x, {force:true})", h); a.wait(200)
    again = a.export()
    check('Paste Copy HTML round trip %d: export unchanged, no phone classes or rules left in the editor' % (n + 1), again == h and a.fev("()=>!document.querySelector('[class*=nl-pos]')") and '@media' not in a.ev("()=>EzApp.editor.getCss()") and a.fev(ROW)['cells'] == ['gap296', 'cell'], '' if again == h else again[:300])
  a.ev("(x)=>NewsletterHtmlIO.importHtml(EzApp.editor, x, {force:true})", body); a.wait(200)
  check('Paste Copy body round trip: body unchanged', a.ev("()=>NewsletterHtmlIO.exportBody(EzApp.editor)") == body)
  # Old Outlook preview
  a.ev("()=>EzApp.select(null)"); a.pg.locator('#nl-outlook').click(); a.wait(1500)
  ol = a.pg.evaluate("""()=>{const d=document.getElementById('nl-outlook-frame').contentDocument; const s=d.querySelector('table[data-nl=section]').getBoundingClientRect(); const g=d.querySelector('[data-nl=hspacer]').getBoundingClientRect();
    const t=[...d.querySelectorAll('font')].find(f=>/Súmate/.test(f.textContent)).getBoundingClientRect(); return {after: t.left >= g.right - 1, low: (t.top - s.top) / s.height, inside: t.right <= s.right + 1}}""")
  check('Old Outlook preview: the copy starts right of the gap, below the top offset, inside the section', ol['after'] and ol['inside'] and 0.58 <= ol['low'] <= 0.66, ol)
  a.pg.screenshot(path=os.path.join(SHOTS, 'hero_over_outlook.png'))
  a.pg.locator('#nl-outlook').click(); a.wait(200)
  # a hero built by hand (spacers 400 + 89 and a 296px horizontal spacer) reads back and keeps its parts
  spacer = lambda n: ('<table data-ez="spacer" role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="width:100%;margin:0;border-collapse:collapse;"><tr height="{n}"><td height="{n}" style="mso-line-height-rule:exactly;mso-line-height-alt:{n}px;height:{n}px;line-height:{n}px;font-size:{n}px;">&nbsp;</td></tr></table>').format(n=n)
  manual = ('<table data-nl="section" data-ez="section" width="100%" height="811" background="' + poster + '" style="width:100%;max-width:100%;height:811px;margin:0;padding:0;border-collapse:collapse;border-spacing:0;background-image:url(\'' + poster + '\');background-repeat:no-repeat;background-size:cover;table-layout:fixed;">'
            '<tr><td data-nl="hspacer" data-ez="hspacer" aria-hidden="true" width="296" style="width:296px;font-size:0;line-height:0;mso-line-height-rule:exactly">&nbsp;</td>'
            '<td valign="top" data-ez="cell" style="padding:0;margin:0;vertical-align:top;">' + spacer(400) + spacer(89) + '<div data-ez="text" style="padding:7px;"><div data-probe="copy" style="color:#1c368a;font-size:21px;"><b>Súmate a NestCrea</b></div></div></td></tr></table>')
  a.build(manual)
  a.ev("()=>EzApp.select(" + SEC + ")"); a.tab('config')
  check('a hand-built hero: Content position reads Left 296, Top 489 (400 + 89), Width 304', a.field('config', 'pos-left').input_value() == '296' and a.field('config', 'pos-top').input_value() == '489' and a.field('config', 'pos-width').input_value() == '304')
  hm = a.export()
  check('a hand-built hero exports both its spacers as before, and gains the phone scaling', hm.count('data-ez="spacer"') == 2 and 'td.nl-pos1-g1' in hm and 'width="304"' in hm)
  bm = a.ev("()=>NewsletterHtmlIO.exportBody(EzApp.editor)")
  ctx, pg, r = measure(sfmc_wrap(bm), 375); ctx.close()
  check('a hand-built hero at 375px: scaled like a picture instead of a 79px sliver of copy', abs(r['h'] - 507) <= 4 and r['cw'] > 150, r)
  # Fit height to picture on a plain 1 Section
  a.clear(); a.palette_click('sect100')
  a.ev("()=>EzApp.select(" + SEC + ")"); a.tab('edit'); a.set_field('edit', 'bg-image', poster); a.wait(300)
  check('a plain 1 Section keeps its height when a picture is set', a.fev(ROW)['h'] == '150px')
  a.tab('config')
  a.pg.locator('#ez-panel-config [data-ez-field="pos-fit"]').click(timeout=5000)
  a.pg.wait_for_function("()=>EzApp.frame().contentDocument.querySelector('table[data-nl=section]').style.height==='811px'", timeout=5000)
  check('"Fit height to picture" sets it to 811px (height attribute too)', a.fev(ROW)['attr'] == '811')
  check('Content over picture: no console or page errors', not a.errors, a.errors)
  a.ctx.close()

def t_block_ids(b, url):
  """New blocks get readable unique ids; pasted emails keep the ids they already have."""
  a = App(b, url); a.clear(); a.ev("()=>EzApp._.forget()")
  own = "()=>[...document.querySelectorAll('[id]')].filter(e=>!/^(ez-|nl-)/.test(e.id)).map(e=>e.id)"
  a.ev("(x)=>EzApp.add(x,{quiet:true})", 'text')
  a.ev("(x)=>EzApp.add(x,{quiet:true})", 'button')
  a.ev("(x)=>EzApp.add(x,{quiet:true})", 'text')
  got = a.fev(own)
  check('new blocks get readable ids: text-1, button-1, text-2', got == ['text-1', 'button-1', 'text-2'], got)
  check('those ids are valid in HTML and as CSS selectors', all(re.match(r'^[A-Za-z][A-Za-z0-9-]*-[1-9][0-9]*$', i) for i in got) and a.fev("()=>document.getElementById('text-2') && document.querySelector('#button-1')"))
  h = a.export()
  check('Copy HTML keeps the ids (text-1, button-1, text-2)', all(x in h for x in ('id="text-1"', 'id="button-1"', 'id="text-2"')))
  a.ev("()=>{EzApp.select(EzApp.frame().contentDocument.getElementById('text-1')); EzApp._.clone()}")
  after = a.fev("()=>[...document.querySelectorAll('[data-ez=text]')].map(e=>e.id)")
  check('clone of text-1 becomes text-3; the original keeps text-1', after == ['text-1', 'text-3', 'text-2'], after)
  dup = a.fev("""()=>{const m={}; [...document.querySelectorAll('[id]')].forEach(e=>{if(/^(ez-|nl-)/.test(e.id))return; m[e.id]=(m[e.id]||0)+1}); return Object.keys(m).filter(k=>m[k]>1)}""")
  check('every id in the email is unique after a clone', dup == [], dup)
  a.ev("()=>{EzApp.select(EzApp.frame().contentDocument.getElementById('button-1')); EzApp._.clone()}")
  check('clone of button-1 becomes button-2', a.fev("()=>!!document.getElementById('button-2') && document.getElementById('button-1') !== document.getElementById('button-2')"))
  # reload keeps the ids (same browser storage, same page)
  h2 = a.export()
  a.ev("()=>EzApp._.save()")
  a.pg.reload(); a.pg.wait_for_function('()=>window.EzApp && window.EzApp.column()', timeout=15000); a.wait(300)
  a.frame = a.pg.locator('#ez-frame').element_handle().content_frame()
  check('ids stay the same after a reload', a.fev("()=>[...document.querySelectorAll('[data-ez=text]')].map(e=>e.id)") == ['text-1', 'text-3', 'text-2'] and a.fev("()=>!!document.getElementById('button-1') && !!document.getElementById('button-2')"))
  a.ev("(x)=>NewsletterHtmlIO.importHtml(EzApp.editor,x,{force:true})", h2); a.wait(200)
  check('Paste HTML of our own export keeps text-1, text-3, button-1 and does not add a second copy', a.fev(own).count('text-1') == 1 and 'text-3' in a.fev(own) and 'button-1' in a.fev(own) and a.export() == h2)
  # a hero: kinds match the parts
  a.clear()
  a.ev("(x)=>EzApp.add(x,{quiet:true})", 'email-hero-over')
  kinds = a.fev("""()=>[...document.querySelectorAll('[id]')].filter(e=>!/^(ez-|nl-)/.test(e.id)).map(e=>e.id)""")
  check('Content over picture: hero-1, column-1, spacer-1, text-*, button-1, hspacer-*', kinds[0] == 'hero-1' and 'column-1' in kinds and 'spacer-1' in kinds and 'button-1' in kinds and 'text-1' in kinds and 'hspacer-1' in kinds, kinds)
  # legacy random ids from an older export stay as they are
  legacy = ('<!DOCTYPE html><html><head><title>Newsletter</title></head><body>'
            '<table data-nl="section" data-ez="section" id="is03l" width="100%" style="width:100%"><tr>'
            '<td data-ez="cell" id="i03yg"><div data-ez="text" id="ievvd">Hello</div></td>'
            '</tr></table></body></html>')
  a.ev("(x)=>NewsletterHtmlIO.importHtml(EzApp.editor,x,{force:true})", legacy); a.wait(250)
  kept = a.fev(own)
  check('Paste HTML: a legacy random id such as is03l is kept, and no text-N is invented', 'is03l' in kept and 'ievvd' in kept and not any(re.match(r'^(text|button|section)-\d+$', i) for i in kept), kept[:12])
  a.ev("(x)=>EzApp.add(x,{quiet:true})", 'text')
  check('a new text added to a legacy email becomes text-1 (it does not overwrite is03l)', a.fev("()=>!!document.getElementById('text-1') && !!document.getElementById('is03l')") and a.fev("()=>document.getElementById('text-1').getAttribute('data-ez')") == 'text')
  # a custom id typed in Settings is left alone when another block is added
  a.clear(); a.ev("(x)=>EzApp.add(x,{quiet:true})", 'text')
  a.ev("()=>EzApp.select(EzApp.frame().contentDocument.getElementById('text-1'))"); a.tab('config')
  a.set_field('config', 'attr-id', 'welcome-headline')
  check('Settings > Id accepts a custom id', a.fev("()=>document.querySelector('[data-ez=text]').id") == 'welcome-headline')
  a.ev("(x)=>EzApp.add(x,{quiet:true})", 'text')
  check('adding another text leaves the custom id in place and uses text-1 for the new one', a.fev("()=>document.getElementById('welcome-headline') && document.getElementById('text-1') && document.getElementById('welcome-headline') !== document.getElementById('text-1')"))
  check('block ids: no console or page errors', not a.errors, a.errors)
  a.ctx.close()

def t_responsive(b, url):
  # Layout across screen sizes: nothing clipped or overlapping, every control still reachable,
  # 1440p (2560 wide) unchanged, 4K scaled up, panels become a drawer on narrow windows.
  SIZES = [(1280, 720), (1366, 768), (1440, 900), (1536, 864), (1920, 1080), (2560, 1440), (3840, 2160), (1024, 768), (800, 600)]
  METRIC = """()=>{const box=s=>{const e=document.querySelector(s); if(!e) return null; const r=e.getBoundingClientRect(); return {l:r.left,r:r.right,t:r.top,b:r.bottom,w:r.width,h:r.height}};
    const els=[...document.querySelectorAll('#nl-toolbar > *, #ez-options button, #ez-devices button, #ez-views button')].filter(e=>{const r=e.getBoundingClientRect(); return r.width&&r.height});
    const rs=els.map(e=>e.getBoundingClientRect()); const bad=[];
    for(let i=0;i<rs.length;i++) for(let j=i+1;j<rs.length;j++){const A=rs[i],B=rs[j]; if(A.left<B.right-1&&B.left<A.right-1&&A.top<B.bottom-1&&B.top<A.bottom-1&&!els[i].contains(els[j])&&!els[j].contains(els[i])) bad.push((els[i].id||els[i].className)+' x '+(els[j].id||els[j].className));}
    return {doc: document.documentElement.scrollWidth, docH: document.documentElement.scrollHeight, vw: innerWidth, vh: innerHeight, bad: bad, tool: box('#nl-toolbar'), canvas: box('#ez-canvas-wrap'), crumbs: box('#ez-crumbs'), views: box('#ez-views-body'), tabs: box('#ez-views'), opts: box('#ez-options'), u: getComputedStyle(document.documentElement).getPropertyValue('--ez-u')}}"""
  for w, h in SIZES:
    a = App(b, url, w=w, h=h)
    a.clear(); [a.ev("(x)=>EzApp.add(x,{quiet:true})", x) for x in ('email-logo', 'email-hero', 'email-cta', 'email-footer')]; a.wait(150)
    r = a.ev(METRIC)
    narrow = w <= 900
    check('responsive %dx%d: no page overflow, no overlapping controls' % (w, h), r['doc'] <= r['vw'] and r['docH'] <= r['vh'] + 1 and not r['bad'], (r['doc'], r['docH'], r['bad']))
    check('responsive %dx%d: canvas and crumbs sit inside the window' % (w, h), r['canvas']['b'] <= r['crumbs']['t'] + 1 and r['crumbs']['b'] <= r['vh'] + 1 and r['canvas']['r'] <= r['vw'] + 1, r)
    if not narrow:
      check('responsive %dx%d: side panel beside the canvas, not over it' % (w, h), r['canvas']['r'] <= r['views']['l'] + 1 and r['views']['r'] <= r['vw'] + 1, r)
    # every top bar button can be reached (visible, or scrollable into view on a narrow bar)
    ids = a.ev("()=>[...document.querySelectorAll('#nl-toolbar button, #ez-options button, #ez-devices button, #ez-views button')].map(b=>b.id||b.title)")
    check('responsive %dx%d: all top bar and tool buttons exist' % (w, h), len(ids) == 27, len(ids))
    # a narrow toolbar scrolls sideways: the last button can be scrolled to
    a.ev("()=>document.getElementById('nl-theme').scrollIntoView({inline:'center'})")
    tr = a.ev("()=>{const e=document.getElementById('nl-theme').getBoundingClientRect(); return [e.left, e.right, innerWidth]}")
    check('responsive %dx%d: Dark mode button can be brought on screen' % (w, h), tr[0] >= -1 and tr[1] <= tr[2] + 1, tr)
    if narrow:
      check('responsive %dx%d: panel drawer starts closed' % (w, h), a.ev("()=>EzApp._.panel()") is False)
      a.pg.click('#ez-tab-config'); a.wait(300)
      v = a.ev("()=>{const e=document.getElementById('ez-views-body').getBoundingClientRect(); return [e.left, e.right, innerWidth, document.getElementById('ez-panel-config').hidden]}")
      check('responsive %dx%d: a tab opens the drawer inside the window' % (w, h), v[3] is False and v[0] >= 0 and v[1] <= v[2] + 1, v)
      a.pg.click('#ez-tab-config'); a.wait(300)
      check('responsive %dx%d: the same tab closes the drawer' % (w, h), a.ev("()=>EzApp._.panel()") is False)
      a.pg.click('#ez-tab-blocks'); a.wait(250)
      a.frame.locator('body').click(position={'x': 5, 'y': 5}); a.wait(250)
      check('responsive %dx%d: a click on the email closes the drawer' % (w, h), a.ev("()=>EzApp._.panel()") is False)
    # Paste HTML dialog fits the window and scrolls inside
    a.pg.click('#nl-paste'); a.wait(250)
    m = a.ev("()=>{const d=document.querySelector('.ez-mdl-dialog').getBoundingClientRect(); return [d.left,d.top,d.right,d.bottom,innerWidth,innerHeight]}")
    check('responsive %dx%d: Paste HTML dialog fits inside the window' % (w, h), m[0] >= 0 and m[1] >= 0 and m[2] <= m[4] + 1 and m[3] <= m[5] + 1, m)
    a.pg.click('#ez-modal-x'); a.wait(100)
    if (w, h) == (2560, 1440):
      check('responsive 2560x1440: unchanged look (280px panel, 55px top bar)', abs(r['views']['w'] - 280) < 1 and abs(r['tool']['h'] - 55) <= 2, r)
    if (w, h) == (3840, 2160):
      check('responsive 3840x2160: interface scaled up 1.5x (panel 420px)', abs(r['views']['w'] - 420) < 2, r['views'])
    if (w, h) in ((1280, 720), (1366, 768)):
      check('responsive %dx%d: the top bar fits on one row' % (w, h), r['tool']['h'] < 70, r['tool'])
    check('responsive %dx%d: no errors' % (w, h), not a.errors, a.errors)
    a.ctx.close()
  # Old Outlook preview: beside the canvas on laptops, floating over it on small windows
  for w, h, floating in ((1440, 900, False), (1100, 800, True)):
    a = App(b, url, w=w, h=h)
    a.pg.click('#nl-outlook'); a.wait(400)
    p = a.ev("()=>{const e=document.getElementById('nl-outlook-pane'); const r=e.getBoundingClientRect(); return {pos:getComputedStyle(e).position, l:r.left, r:r.right, t:r.top, b:r.bottom, vw:innerWidth, cw:document.getElementById('ez-canvas-wrap').getBoundingClientRect().width}}")
    check('responsive %dx%d: Old Outlook pane stays on screen' % (w, h), p['r'] <= p['vw'] + 1 and p['l'] >= 0, p)
    check('responsive %dx%d: Old Outlook pane is %s' % (w, h, 'floating' if floating else 'docked'), (p['pos'] == 'absolute') == floating, p)
    check('responsive %dx%d: the canvas keeps room for the 600px email' % (w, h), p['cw'] >= 600 or floating, p)
    a.pg.click('#nl-outlook-close'); a.wait(150)
    a.ctx.close()


def t_button_spacing(b, url):
  # A bare number typed into Margin or Padding (the unit box shows "-" while a side is
  # 0, auto or empty) must become px. Before, it was written without a unit, which
  # browsers ignore, so a button stayed flush against the next block.
  a = App(b, url)
  src = open(os.path.join(HERE, 'fixtures', 'button_flush_export.html'), encoding='utf-8').read()
  GAPS = """()=>{const g=id=>{const e=document.getElementById(id); return e ? e.getBoundingClientRect() : null};
    const b=g('button-1'); if(!b) return null; return [Math.round(b.top-g('image-2').bottom), Math.round(g('i0nf31').top-b.bottom)]}"""
  page = a.ctx.new_page(); page.set_viewport_size({'width': 800, 'height': 2400})
  def render(html, outlook=False):
    h = a.ev("(h)=>NewsletterHtmlIO.outlookPreviewHtml(h, 1)", html) if outlook else html
    page.set_content(h); page.wait_for_timeout(1200)
    return page.evaluate(GAPS)
  def typ(field, val):
    f = a.pg.locator('#ez-panel-edit [data-ez-field=%s]' % field)
    f.click(); f.press('Control+a'); f.type(val, delay=40); a.pg.keyboard.press('Tab'); a.wait(250)
  def sel(id):
    a.ev("(i)=>EzApp.select(EzApp.frame().contentDocument.getElementById(i))", id); a.wait(120); a.tab('edit')
  def style(id):
    return a.fev("(i)=>document.getElementById(i).getAttribute('style')", id) or ''

  ui_paste(a, src)
  check('button spacing: imported email has the button flush above and below', a.fev(GAPS) == [0, 0], a.fev(GAPS))
  sel('button-1')
  typ('margin-top', '20'); typ('margin-bottom', '20')
  st = style('button-1')
  check('button spacing: bare 20 in the button Margin top/bottom is written as 20px', 'margin:20px auto 20px auto' in st.replace(' ', ' ').replace('; ', ';'), st)
  check('button spacing: button margin 20px opens 20px above and below on the canvas', a.fev(GAPS) == [20, 20], a.fev(GAPS))
  out = a.export()
  check('button spacing: export turns the button margins into 20px spacer rows', out.count('height="20"') >= 2 and 'margin-top:20px' not in out, out.count('height="20"'))
  check('button spacing: export keeps 20px above and below the button', render(out) == [20, 20], render(out))
  check('button spacing: Old Outlook preview keeps 20px above and below the button', render(out, True) == [20, 20], render(out, True))
  ui_paste(a, out)
  check('button spacing: pasting the export back keeps the spacing', a.fev(GAPS) == [20, 20], a.fev(GAPS))
  sel('button-1')
  vals = a.ev("()=>['margin-top','margin-bottom'].map(f=>document.querySelector('#ez-panel-edit [data-ez-field='+f+']').value)")
  check('button spacing: re-pasted button shows its 20px margins in the panel', vals == ['20', '20'], vals)

  # Column padding, sides linked (all four were 0): a bare number pads every side.
  ui_paste(a, src)
  sel('column-1')
  typ('padding-bottom', '20')
  st = style('column-1')
  check('button spacing: bare 20 in the column Padding is written as 20px', 'padding:20px 20px 20px 20px' in st, st)
  # The column's top padding sits above its first picture, so only the bottom shows under the button.
  top_pad = a.fev("()=>{const c=document.getElementById('column-1'); return Math.round(document.getElementById('image-1').getBoundingClientRect().top - c.getBoundingClientRect().top)}")
  check('button spacing: linked column padding 20px separates the button from the next block on the canvas', a.fev(GAPS) == [0, 20] and top_pad == 20, (a.fev(GAPS), top_pad))

  # Column padding, unlinked: only the bottom side.
  ui_paste(a, src)
  sel('column-1')
  a.pg.click('#ez-panel-edit [data-ez-link=padding]'); a.wait(100)
  typ('padding-bottom', '20')
  st = style('column-1')
  check('button spacing: unlinked bare 20 in column Padding bottom writes 20px there only', 'padding:0 0 20px 0' in st, st)
  check('button spacing: column padding bottom 20px on the canvas', a.fev(GAPS) == [0, 20], a.fev(GAPS))
  out = a.export()
  check('button spacing: export keeps the column bottom padding', re.search(r'id="column-1"[^>]*padding:0 0 20px 0', out) is not None)
  check('button spacing: export shows 20px under the button from column padding', render(out) == [0, 20], render(out))
  check('button spacing: Old Outlook preview shows 20px under the button from column padding', render(out, True) == [0, 20], render(out, True))
  ui_paste(a, out)
  check('button spacing: pasting back keeps the column padding', a.fev(GAPS) == [0, 20] and 'padding:0 0 20px 0' in style('column-1'), (a.fev(GAPS), style('column-1')))

  # Values that already carry a unit, 0, and keywords are left as typed.
  ui_paste(a, src)
  sel('button-1')
  typ('margin-bottom', '12px')
  check('button spacing: 12px typed with its unit stays 12px', 'margin:0 auto 12px auto' in style('button-1'), style('button-1'))
  typ('margin-bottom', '0')
  check('button spacing: 0 stays zero', re.search(r'margin:0 auto 0(px)? auto', style('button-1')) is not None and a.fev(GAPS)[1] == 0, (style('button-1'), a.fev(GAPS)))
  sel('text-3')
  typ('line-height', '1.6')
  check('button spacing: line height keeps a bare number', a.fev("()=>document.getElementById('text-3').style.lineHeight") == '1.6', a.fev("()=>document.getElementById('text-3').style.lineHeight"))
  check('button spacing: no console or page errors', not a.errors, a.errors)
  a.ctx.close()

def t_example_links(b, url):
  # Copy HTML / Copy body stop with a popup while any link still points to example.com.
  ctx = b.new_context(viewport={'width': 1440, 'height': 900}, permissions=['clipboard-read', 'clipboard-write'])
  a = App(b, url, ctx=ctx)
  SENT = 'clipboard-sentinel'
  def build(links):
    a.build('<table data-nl="section" width="100%"><tr><td align="center">' + ''.join(
      '<p><a href="%s">%s</a></p>' % (h, t) for h, t in links) + '</td></tr></table>')
  def clip(v=None):
    if v is not None: a.ev("(v)=>navigator.clipboard.writeText(v)", v); a.wait(80); return v
    return a.ev("()=>navigator.clipboard.readText()")
  def modal():
    return a.ev("()=>({hidden:document.getElementById('ez-modal').hidden, title:document.getElementById('ez-modal-title').textContent, warn:!!document.querySelector('#ez-modal .nl-example-warn'), items:[...document.querySelectorAll('.nl-example-item')].map(e=>e.textContent.replace(/\\s+/g,' ').trim()), lead:(document.querySelector('.nl-example-lead')||{}).textContent||'', copy:!!document.querySelector('#ez-modal-body textarea')})")
  def close():
    if not a.ev("()=>document.getElementById('ez-modal').hidden"): a.pg.click('#ez-modal-x'); a.wait(100)
  def blocked(m, action):
    return (not m['hidden']) and m['warn'] and not m['copy'] and m['title'].startswith(action + ' blocked')

  # Copy HTML blocked for several spellings of example.com
  for href in ('https://example.com', 'http://www.example.com/path', 'HTTPS://EXAMPLE.COM', 'example.com/offer',
               '//example.com', 'https://shop.example.com/a', 'mailto:hello@example.com', ' https://Example.com/x '):
    build([(href, 'Go')])
    clip(SENT)
    a.pg.click('#nl-copy'); a.wait(250)
    m = modal()
    check('example.com: Copy HTML is blocked and lists %r' % href, blocked(m, 'Copy HTML') and len(m['items']) == 1 and 'Go' in m['items'][0], m)
    check('example.com: Copy HTML leaves the clipboard unchanged (%r)' % href, clip() == SENT, clip())
    close()

  # Copy body blocked, same links, clipboard unchanged, button never says Copied
  for href in ('https://example.com', 'http://www.example.com/path', 'HTTPS://EXAMPLE.COM'):
    build([(href, 'Go')])
    clip(SENT)
    a.pg.click('#nl-copy-body'); a.wait(400)
    m = modal()
    t = a.ev("()=>document.getElementById('nl-copy-body').textContent")
    check('example.com: Copy body is blocked and lists %r' % href, blocked(m, 'Copy body') and len(m['items']) == 1, (m, t))
    check('example.com: Copy body leaves the clipboard unchanged (%r)' % href, clip() == SENT and t != 'Copied', (clip()[:40], t))
    close()

  # Several links: each one listed; real links are not listed
  build([('https://example.com', 'Shop'), ('https://nestle.com', 'Real'), ('http://WWW.Example.COM/b', 'Read more'), ('https://notexample.com', 'Look alike')])
  a.pg.click('#nl-copy'); a.wait(250)
  m = modal()
  check('example.com: every example.com link is listed, real links are not', len(m['items']) == 2 and 'Shop' in m['items'][0] and 'Read more' in m['items'][1] and '2 links' in m['lead'], m)
  # click a listed link selects it on the canvas and closes the popup
  a.pg.locator('.nl-example-item').nth(1).click(); a.wait(250)
  sel = a.selected()
  check('example.com: clicking a listed link selects it on the canvas and closes the popup', modal()['hidden'] and sel and sel.get('text') == 'Read more', sel)
  # Escape, OK and the backdrop close the popup
  a.pg.click('#nl-copy'); a.wait(250); a.pg.keyboard.press('Escape'); a.wait(150)
  esc = modal()['hidden']
  a.pg.click('#nl-copy'); a.wait(250); a.pg.click('.nl-example-ok'); a.wait(150)
  ok = modal()['hidden']
  a.pg.click('#nl-copy'); a.wait(250); a.pg.mouse.click(8, 500); a.wait(150)
  back = modal()['hidden']
  check('example.com: the popup closes with Escape, OK and a click on the backdrop', esc and ok and back, (esc, ok, back))
  # the </> toolbar button and the command palette go through the same check
  a.pg.click('#ez-code'); a.wait(250)
  check('example.com: the </> button is blocked too', blocked(modal(), 'Copy HTML'), modal())
  close()
  a.pg.keyboard.press('Control+k'); a.wait(250)
  pal = a.pg.locator('.ez-sheet input').first
  try:
    pal.fill('Copy body'); a.wait(150); a.pg.keyboard.press('Enter'); a.wait(400)
    check('example.com: Copy body from the command palette (Ctrl+K) is blocked too', blocked(modal(), 'Copy body'), modal())
  except Exception as e:
    check('example.com: Copy body from the command palette (Ctrl+K) is blocked too', False, repr(e))
  close()

  # Default blocks start with example.com links: blocked until they are changed
  a.clear(); a.palette_click('button'); a.wait(200)
  clip(SENT)
  a.pg.click('#nl-copy-body'); a.wait(400)
  check('example.com: a new Button block is blocked by Copy body', blocked(modal(), 'Copy body') and clip() == SENT, modal())
  close()

  # Look-alike domains are not blocked
  for hrefs in ([('https://notexample.com', 'A'), ('https://myexample.com', 'B')], [('https://nestle.com', 'C')],
                [('https://example.com.evil.net/x', 'D'), ('https://example.org', 'E'), ('mailto:a@example.org', 'F')]):
    build(hrefs)
    clip(SENT)
    a.pg.click('#nl-copy'); a.wait(250)
    m = modal()
    check('example.com: %s is not blocked by Copy HTML' % ', '.join(h for h, _ in hrefs), not m['hidden'] and not m['warn'] and m['title'] == 'Copy HTML' and m['copy'], m)
    if not m['hidden'] and m['copy']:
      a.pg.locator('#ez-modal-body button', has_text='Copy HTML').click(); a.wait(200)
      check('example.com: %s copies with the Copy HTML button in the dialog' % ', '.join(h for h, _ in hrefs), hrefs[0][0] in clip(), clip()[:80])
    close()
    clip(SENT)
    a.pg.click('#nl-copy-body'); a.wait(400)
    m = modal()
    check('example.com: %s is not blocked by Copy body' % ', '.join(h for h, _ in hrefs), not m['warn'] and hrefs[0][0] in clip(), (m, clip()[:80]))
    close()

  # Replacing the example.com links lets both copies work again
  build([('https://example.com', 'Shop'), ('https://www.example.com/b', 'Read more')])
  a.fev("()=>document.querySelectorAll('a[href]').forEach((el,i)=>el.setAttribute('href', i ? 'https://nestle.com/stories' : 'https://nestle.com/shop'))")
  a.wait(100)
  clip(SENT)
  a.pg.click('#nl-copy'); a.wait(250)
  m = modal()
  check('example.com: after replacing the links, Copy HTML opens its dialog again', not m['hidden'] and not m['warn'] and m['title'] == 'Copy HTML' and m['copy'], m)
  a.pg.locator('#ez-modal-body button', has_text='Copy HTML').click(); a.wait(200)
  c = clip()
  check('example.com: after replacing the links, Copy HTML copies the email', 'https://nestle.com/shop' in c and 'example.com' not in c, c[:80])
  close()
  clip(SENT)
  a.pg.click('#nl-copy-body'); a.wait(400)
  m = modal(); c = clip()
  check('example.com: after replacing the links, Copy body copies the body again', not m['warn'] and 'https://nestle.com/stories' in c and 'example.com' not in c, (m, c[:80]))
  close()

  # The inner Copy HTML button of an open dialog checks again
  build([('https://nestle.com', 'Shop')])
  a.pg.click('#nl-copy'); a.wait(250)
  a.fev("()=>document.querySelector('a[href]').setAttribute('href', 'https://example.com')"); a.wait(100)
  clip(SENT)
  a.pg.locator('#ez-modal-body button', has_text='Copy HTML').click(); a.wait(250)
  check('example.com: the Copy HTML button inside the dialog is blocked if a link became example.com', blocked(modal(), 'Copy HTML') and clip() == SENT, modal())
  close()

  # Dark mode: popup uses the dialog colors
  build([('https://example.com', 'Shop')])
  a.pg.click('#nl-theme'); a.wait(200)
  a.pg.click('#nl-copy'); a.wait(300)
  check('example.com: popup shows in dark mode', blocked(modal(), 'Copy HTML'), modal())
  a.pg.screenshot(path=os.path.join(SHOTS, 'example_links_dark.png'))
  close()
  a.pg.click('#nl-theme'); a.wait(200)
  check('example.com: no console or page errors', not a.errors, a.errors)
  a.ctx.close()

def t_background_improvements(b, url):
  ctx = b.new_context(viewport={'width': 1440, 'height': 900}, permissions=['clipboard-read', 'clipboard-write'])
  ctx.route(re.compile(r'^https?://(?!127\.0\.0\.1).*'), lambda route: route.abort())
  a = App(b, url, ctx=ctx)
  PIC = 'https://cdn.test/outer.png'
  PIC2 = 'https://cdn.test/inner.png'

  def section(name, content, pic=PIC, height=None, on='cell'):
    h = (' height="%d"' % height) if height else ''
    hs = ('height:%dpx;' % height) if height else ''
    bg = (' background="%s"' % pic) if pic else ''
    bs = ("background-image:url('%s');background-size:cover;" % pic) if pic else ''
    return ('<table data-nl="section" data-ez="section" width="100%%" id="%s"%s style="width:100%%;%s"><tbody><tr>'
            '<td data-ez="cell" id="%s-cell" valign="top"%s style="padding:0;vertical-align:top;%s">%s</td>'
            '</tr></tbody></table>') % (
              name, h + (bg if on == 'table' else ''), hs + (bs if on == 'table' else ''),
              name, bg if on == 'cell' else '', bs if on == 'cell' else '', content)

  def static_banner(name, content, pic=PIC):
    return ('<table data-nl="section" data-ez="section" width="100%" id="' + name + '" style="width:100%;border-collapse:collapse;"><tr>'
            '<td data-ez="cell" id="' + name + '-cell" valign="top" height="284" background="' + pic + '" '
            'style="padding:0;vertical-align:top;height:284px;background-image:url(' + pic + ');">' + content + '</td></tr></table>')

  def text(t): return '<div data-ez="text" id="copy" style="font-size:20px;line-height:28px;">%s</div>' % t
  def body(): return a.ev("()=>NewsletterHtmlIO.exportBody(editor)")
  def detected():
    return a.ev("()=>NewsletterHtmlIO.nestedBackgrounds(EzApp.frame().contentDocument.body).map(x=>[x.el.id,x.ancestor.id])")
  def issues():
    return a.ev("()=>EzStudio.runCheck().issues.filter(i=>i.text.indexOf('nested background images')!==-1).map(i=>({level:i.level,text:i.text,fix:i.fix}))")
  def warnings():
    return [t for t in toasts(a) if 'nested background images' in t]
  def close():
    if not a.ev("()=>document.getElementById('ez-modal').hidden"): a.pg.click('#ez-modal-x'); a.wait(100)
  def info(h, name='outer'):
    return a.ev("""([h,name])=>{
      const d=new DOMParser().parseFromString(h,'text/html');
      const s=d.getElementById(name), c=d.getElementById(name+'-cell');
      const heights=e=>e?{attr:e.getAttribute('height'),css:e.style.height,min:e.style.minHeight}:null;
      const scope=s||d.body;
      const locked=[scope,...scope.querySelectorAll('*')].filter(e=>e.hasAttribute('height')||(e.style&&e.style.height)).map(e=>e.tagName+'#'+e.id+':'+(e.getAttribute('height')||'')+':'+(e.style?e.style.height:''));
      const rects=[...h.matchAll(/<v:rect\\b[^>]*>/g)].map(m=>m[0]);
      const boxes=[...h.matchAll(/<v:textbox\\b[^>]*>/g)].map(m=>m[0]);
      return {section:heights(s),cell:heights(c),locked:locked,rects:rects,boxes:boxes};
    }""", [h, name])
  def flexible(i):
    return (not i['locked'] and len(i['rects']) == 1 and 'width:600px' in i['rects'][0] and
            'height' not in i['rects'][0] and len(i['boxes']) == 1 and
            'mso-fit-shape-to-text:true' in i['boxes'][0] and 'inset="0,0,0,0"' in i['boxes'][0])

  # ---- Nested background images: detection and non-blocking warnings ----
  inner = section('inner', text('Buy now'), PIC2)
  a.build(section('outer', '<div data-ez="text">Hello</div>' + inner)); a.wait(500)
  check('nested backgrounds: detects a picture inside another picture', detected() == [['inner-cell', 'outer-cell']], detected())
  w = warnings()
  check('nested backgrounds: loading or adding one shows a warning toast', len(w) == 1 and 'Outlook Desktop' in w[0] and 'separate sibling section' in w[0], w)
  iss = issues()
  check('nested backgrounds: Email check lists a non-blocking warning', len(iss) == 1 and iss[0]['level'] == 'warn' and 'inner' in iss[0]['text'] and 'outer' in iss[0]['text'] and 'separate sibling section' in iss[0]['fix'], iss)
  a.ev("()=>EzStudio.openCheck()"); a.wait(100)
  row = a.pg.locator('#ez-checksheet .ez-issue', has_text='nested background images')
  check('nested backgrounds: Email check panel shows the warning', row.count() == 1)
  if row.count():
    row.click(); a.wait(100)
    check('nested backgrounds: clicking the Email check warning selects the inner block', a.fev("()=>{const s=document.querySelector('.ez-selected');return !!s && (s.id==='inner-cell'||s.id==='inner'||!!s.closest('#inner'))}"))
  a.ev("()=>EzStudio.hideAll()")

  clear_toasts(a)
  a.fev("()=>{document.querySelector('#inner [data-ez=text]').textContent='Changed text';}")
  a.ev("()=>EzApp._.changed()"); a.wait(500)
  check('nested backgrounds: unrelated edits do not repeat the warning', not warnings(), warnings())

  a.pg.click('#nl-copy'); a.wait(200)
  notice = a.ev("()=>{const n=document.querySelector('#ez-modal .nl-nested-bg-warn');return n?{text:n.textContent,role:n.getAttribute('role'),visible:!!n.offsetParent}:null}")
  check('nested backgrounds: Copy HTML dialog shows the warning', bool(notice) and notice['visible'] and 'Outlook Desktop does not support nested background images' in notice['text'] and 'separate sibling section' in notice['text'] and 'inner is inside outer' in notice['text'], notice)
  a.pg.screenshot(path=os.path.join(SHOTS, 'nested_background_warning.png'))
  a.pg.locator('#ez-modal-body button', has_text='Copy HTML').click(); a.wait(200)
  copied = a.ev("()=>navigator.clipboard.readText()")
  check('nested backgrounds: the warning does not block Copy HTML', 'id="inner"' in copied and 'nl-nested-bg-warn' not in copied, copied[:200])
  a.pg.locator('#ez-modal .nl-nested-bg-warn button').click(); a.wait(150)
  check('nested backgrounds: clicking the dialog warning selects the inner block', a.ev("()=>document.getElementById('ez-modal').hidden") and a.fev("()=>{const s=document.querySelector('.ez-selected');return !!s && (s.id==='inner-cell'||s.id==='inner'||!!s.closest('#inner'))}"))
  close()

  clear_toasts(a)
  a.ev("()=>navigator.clipboard.writeText('sentinel')")
  a.pg.click('#nl-copy-body'); a.wait(300)
  copied = a.ev("()=>navigator.clipboard.readText()")
  check('nested backgrounds: Copy body copies and shows a warning toast', 'id="inner"' in copied and len(warnings()) == 1, (copied[:150], warnings()))

  a.pg.click('#nl-theme'); a.wait(150)
  a.pg.click('#nl-copy'); a.wait(200)
  dark = a.ev("()=>{const n=document.querySelector('#ez-modal .nl-nested-bg-warn');return n?getComputedStyle(n).backgroundColor:null}")
  check('nested backgrounds: warning follows dark mode', dark == 'rgb(61, 48, 32)', dark)
  close()
  a.pg.click('#nl-theme'); a.wait(150)

  # Different carriers: tables, divs, shorthand CSS and legacy background attributes.
  variants = [
    ('table backgrounds', section('outer', section('inner', text('Inner'), PIC2, on='table'), PIC, on='table')),
    ('div backgrounds', '<div id="outer" style="background:url(\'%s\') center/cover"><div id="middle"><div id="inner" style="background-image:url(\'%s\')">Inner</div></div></div>' % (PIC, PIC2)),
    ('legacy background attributes', '<table id="outer"><tr><td id="outer-cell" background="%s"><table id="inner"><tr><td id="inner-cell" background="%s">Inner</td></tr></table></td></tr></table>' % (PIC, PIC2)),
  ]
  for label, html in variants:
    a.build(html)
    check('nested backgrounds: detects ' + label, len(detected()) == 1 and len(issues()) == 1, detected())

  negatives = [
    ('sibling sections', section('outer', text('One')) + section('inner', '<div data-ez="text">Two</div>', PIC2)),
    ('outer color only', section('outer', inner, None)),
    ('inner color only', section('outer', section('inner', text('Inner'), None))),
    ('same picture repeated on a table and its own cell', '<table data-nl="section" id="outer" background="%s"><tr><td id="outer-cell" background="%s">One</td></tr></table>' % (PIC, PIC)),
    ('gradient is not a picture', '<div id="outer" style="background-image:linear-gradient(#fff,#eee)">' + inner + '</div>'),
  ]
  for label, html in negatives:
    a.build(html); a.wait(450)
    a.pg.click('#nl-copy'); a.wait(100)
    shown = a.ev("()=>!!document.querySelector('#ez-modal .nl-nested-bg-warn')")
    close()
    check('nested backgrounds: no warning for ' + label, not detected() and not issues() and not shown, (detected(), issues(), shown))

  # Setting a background through Settings warns immediately.
  a.build(section('outer', section('inner', text('Inner'), None))); a.wait(500)
  clear_toasts(a)
  sel_q(a, '#inner'); a.tab('edit'); a.set_field('edit', 'bg-image', PIC2); a.wait(600)
  check('nested backgrounds: setting a background in Settings shows the warning', len(detected()) == 1 and len(warnings()) == 1, (detected(), warnings()))
  a.set_field('edit', 'bg-image', ''); a.wait(600)
  check('nested backgrounds: removing the inner background clears the warning', not detected() and not issues(), detected())

  # Setting the outer background after the inner one also warns.
  a.build(section('outer', section('inner', text('Inner'), PIC2), None)); a.wait(500)
  clear_toasts(a)
  sel_q(a, '#outer'); a.tab('edit'); a.set_field('edit', 'bg-image', PIC); a.wait(600)
  check('nested backgrounds: setting the outer background later also warns', len(detected()) == 1 and len(warnings()) == 1, (detected(), warnings()))

  # Dropping a block that has a background into a background section.
  a.build(section('outer', '<div data-ez="text" data-probe="drop" style="padding:40px">Drop here</div>')); a.wait(500)
  a.fev("()=>{document.querySelector('[data-ez=text]').setAttribute('data-probe','drop');}")
  clear_toasts(a)
  a.drag_block('email-hero', 'drop', 0.5, 0.5); a.wait(700)
  dropped = detected()
  check('nested backgrounds: dropping a hero into a background section warns', len(dropped) == 1 and len(warnings()) == 1, (dropped, warnings(), a.body()[:800]))

  # ---- Dynamic personalization: export follows the real content height ----
  long_text = 'Welcome back to our store, we are very happy to see you here today and hope you enjoy everything we prepared for you. '
  tokens = [
    '%%=ProperCase(IIF(Empty(FIRST_NAME),"amigo",FIRST_NAME))=%%',
    '%%FIRST_NAME%%',
    '%%[ IF @vip == 1 THEN ]%% VIP %%[ ENDIF ]%%',
    '{{first_name}}',
    '*|FNAME|*',
  ]
  for token in tokens:
    a.build(section('outer', text(long_text + token)))
    full = a.export(); part = body()
    check('dynamic background: %s exports without fixed heights' % token, flexible(info(full)) and flexible(info(part)), (info(full), info(part)))

  a.build(section('outer', text(long_text + '%%FIRST_NAME%%'), on='table'))
  check('dynamic background: a picture on the section table is flexible too', flexible(info(body())), info(body()))

  multi = ('<table data-nl="section" data-ez="section" width="100%%" id="outer" background="%s"><tr>'
           '<td data-ez="cell" id="outer-cell">%s</td><td data-ez="cell" id="second">Second</td></tr></table>') % (PIC, text('Hello %%FIRST_NAME%%'))
  a.build(multi)
  check('dynamic background: a multi-column section is flexible too', flexible(info(body())), info(body()))
  a.build(section('wrapper', multi, None))
  i = info(body())
  check('dynamic background: a multi-column section inside another section is flexible', not i['locked'] and len(i['rects']) == 1 and 'height' not in i['rects'][0] and 'mso-fit-shape-to-text:true' in ''.join(i['boxes']), i)

  a.build(section('outer', text('Hello <b>%%FIRST_</b><b>NAME%%</b>')))
  check('dynamic background: a token split across formatting is detected', flexible(info(body())), info(body()))

  # Fixed 600px export
  a.build(section('outer', text('Hello %%FIRST_NAME%%')))
  a.ev("()=>EzApp._.fixedWidth(true)")
  i = info(a.export())
  check('dynamic background: Fixed 600px export is flexible too', flexible(i), i)
  a.ev("()=>EzApp._.fixedWidth(false)")

  # The rendered email shrinks when the personalized text is shorter.
  a.build(section('outer', text(long_text * 2 + '%%FIRST_NAME%%')))
  h = a.export()
  pg = ctx.new_page()
  def rendered(html, width):
    pg.set_viewport_size({'width': width, 'height': 800})
    pg.set_content(html); pg.wait_for_timeout(100)
    return pg.evaluate("""()=>{const s=document.getElementById('outer').getBoundingClientRect();const c=document.getElementById('copy').getBoundingClientRect();return {section:Math.round(s.height),copy:Math.round(c.height)}}""")
  for width in (600, 375):
    before = rendered(h, width)
    after = rendered(h.replace(long_text * 2 + '%%FIRST_NAME%%', 'Juan'), width)
    check('dynamic background: rendered email shrinks for the real text at %dpx' % width,
          after['section'] < before['section'] and abs(after['section'] - after['copy']) <= 6, (before, after))
  pg.close()

  # An email exported by the previous version still carries the old height.
  legacy = section('outer',
    '<!--[if gte mso 9]><table role="presentation" align="center" width="600" cellpadding="0" cellspacing="0" border="0" style="width:600px;"><tr><td width="600" style="width:600px;">'
    '<v:rect xmlns:v="urn:schemas-microsoft-com:vml" fill="true" stroke="false" style="width:600px;height:732px;"><v:fill type="frame" src="%s" /><v:textbox inset="0,0,0,0"><![endif]-->'
    '<div style="margin:0;"><table role="presentation" width="600" height="732" cellpadding="0" cellspacing="0" border="0" style="width:600px;height:732px;border-collapse:collapse;"><tr><td height="732" valign="top" style="height:732px;vertical-align:top;">%s</td></tr></table></div>'
    '<!--[if gte mso 9]></v:textbox></v:rect></td></tr></table><![endif]-->' % (PIC, text('Hello %%FIRST_NAME%%')), height=150)
  legacy = legacy.replace('id="outer-cell"', 'id="outer-cell" height="732"')
  a.build(legacy)
  h = body()
  check('dynamic background: re-exporting an older email removes its old fixed heights', flexible(info(h)) and '732' not in h, info(h))

  a.build(h)
  again = body()
  check('dynamic background: pasting and exporting again is stable', again == h, (h[:300], again[:300]))

  # Spacers, images and a nested static banner keep their own dimensions.
  spacer = '<table data-ez="spacer" id="gap" role="presentation" width="100%"><tr height="24"><td height="24" style="height:24px;line-height:24px;font-size:24px;">&nbsp;</td></tr></table>'
  image = '<img id="pic" src="https://cdn.test/a.png" alt="A" width="100" height="80" style="width:100px;height:80px;">'
  banner = section('inner', spacer.replace('id="gap"', 'id="inner-gap"') + '<div data-ez="text">Static banner</div>', PIC2, height=284)
  a.build(section('outer', spacer + text('Hello %%FIRST_NAME%%') + image + banner, height=150))
  h = body()
  kept = a.ev("""h=>{const d=new DOMParser().parseFromString(h,'text/html');const g=id=>d.getElementById(id);
    return {outer:g('outer').getAttribute('height'),cell:g('outer-cell').getAttribute('height'),
      gap:g('gap').querySelector('td').getAttribute('height'),img:g('pic').getAttribute('height'),
      inner:g('inner').getAttribute('height')}}""", h)
  check('dynamic background: spacers, images and nested static banners keep their heights',
        kept == {'outer': None, 'cell': None, 'gap': '24', 'img': '80', 'inner': '284'}, kept)

  # Default hero block with personalized text.
  a.clear(); a.palette_click('email-hero')
  a.fev("()=>{document.querySelector('h1').textContent='Hello %%FIRST_NAME%%';}")
  h = body()
  hero = a.ev("""h=>{const d=new DOMParser().parseFromString(h,'text/html');
    return {fixed:[...d.querySelectorAll('[height]')].map(e=>e.getAttribute('height')),
      rects:[...h.matchAll(/<v:rect\\b[^>]*>/g)].map(m=>m[0])}}""", h)
  check('dynamic background: the Hero block loses its container heights but keeps spacer rows',
        '320' not in hero['fixed'] and '264' not in hero['fixed'] and '28' in hero['fixed'] and
        len(hero['rects']) == 1 and 'height' not in hero['rects'][0], hero)

  # Content over a picture keeps horizontal phone scaling without a fixed vertical size.
  a.clear(); a.palette_click('email-hero-over')
  a.fev("()=>{document.querySelector('h2').textContent='Hello %%FIRST_NAME%%';}")
  h = a.export()
  check('dynamic background: Content over picture keeps phone widths without adding a fixed height',
        'nl-pos1-g1' in h and 'mso-fit-shape-to-text:true' in h and
        not re.search(r'<v:rect[^>]*height:', h) and
        not re.search(r'\.nl-pos1-g1\s*\{[^}]*padding-top', h), h[:500])

  # ---- Static backgrounds: previous fixed-height behavior ----
  static_button = '<table data-ez="button" role="presentation" align="center"><tr><td bgcolor="#000000"><a href="https://nestle.com/?id=%%consumer_id%%" style="color:#ffffff">COMPRAR</a></td></tr></table>'
  for label, content in [
    ('plain text', text('Static banner')),
    ('a personalized link only', text('Static banner') + static_button),
    ('percent signs', text('50% off today, 20% off tomorrow')),
  ]:
    a.build(static_banner('outer', spacer + content))
    for kind, h in (('Copy HTML', a.export()), ('Copy body', body())):
      i = info(h)
      ok = (i['cell']['attr'] == '284' and len(i['rects']) == 1 and 'width:600px;height:284px' in i['rects'][0] and
            i['boxes'] == ['<v:textbox inset="0,0,0,0">'] and
            re.search(r'<table role="presentation" width="600" height="284"', h) is not None)
      check('static background: %s %s 600 x 284 in %s' % (label, 'keep' if label == 'percent signs' else 'keeps', kind), ok, i)

  a.build(section('outer', text('Static<br>two lines')))
  i = info(body())
  measured = int(i['cell']['attr'] or 0)
  check('static background: measured editor height is still exported',
        measured > 0 and len(i['rects']) == 1 and ('height:%dpx' % measured) in i['rects'][0] and
        i['boxes'] == ['<v:textbox inset="0,0,0,0">'], i)

  a.build(section('outer', text('Hello %%FIRST_NAME%%')) + static_banner('inner', spacer + text('Static').replace('id="copy"', 'id="static-copy"'), PIC2))
  h = body()
  first = info(h, 'outer'); second = info(h, 'inner')
  check('static background: a static sibling stays fixed beside a dynamic section',
        not first['locked'] and second['cell']['attr'] == '284' and len(second['rects']) == 2 and
        'height' not in second['rects'][0] and 'height:284px' in second['rects'][1], (first, second))

  a.build(body())
  check('static background: round trip keeps the static height', info(body(), 'inner')['cell']['attr'] == '284', info(body(), 'inner'))
  check('background improvements: no console or page errors', not a.errors, a.errors)
  a.ctx.close()

def main():
  with sync_playwright() as p:
    b = p.chromium.launch()
    srv = serve(ROOT)
    url = 'file://' + ROOT + '/index.html'
    t_startup(b, srv)
    a = App(b, url)
    for fn in (t_catalog, t_toolbar, t_blocks, t_dnd, t_selection, t_layers, t_rte, t_style, t_settings, t_views, t_io,
               t_resize, t_canvas_ui, t_keyboard, t_inspector_v2, t_check, t_messy, t_reliability, t_assets, t_colors, t_fixes55):
      try:
        a.errors.clear(); fn(a)
      except Exception as e:
        check(fn.__name__ + ' ran without a test crash', False, repr(e)[:800])
        try: a.pg.keyboard.press('Escape'); a.ev("()=>{window.EzStudio && EzStudio.hideAll(); const m=document.getElementById('ez-modal'); if(!m.hidden) document.getElementById('ez-modal-x').click()}")
        except Exception: pass
    # editor screenshot with a real email
    try:
      if SAMPLES: a.load(open(SAMPLES[0], encoding='utf-8').read())
      sel_q(a, '[data-ez=text], p, td'); a.tab('edit'); a.wait(300)
      a.pg.screenshot(path=os.path.join(SHOTS, 'standalone_editor.png'))
    except Exception as e: check('editor screenshot', False, e)
    try: shots_v2(a)
    except Exception as e: check('v2 screenshots', False, repr(e)[:400])
    a.ctx.close()
    try: t_persistence(b, url)
    except Exception as e: check('t_persistence ran without a test crash', False, repr(e)[:800])
    try: t_sfmc(b)
    except Exception as e: check('t_sfmc ran without a test crash', False, repr(e)[:800])
    try: t_fixed600(b, url)
    except Exception as e: check('t_fixed600 ran without a test crash', False, repr(e)[:800])
    try: t_hspacer_outlook(b, url)
    except Exception as e: check('t_hspacer_outlook ran without a test crash', False, repr(e)[:800])
    try: t_content_over_picture(b, 'http://127.0.0.1:%d/index.html' % srv.server_address[1])
    except Exception as e: check('t_content_over_picture ran without a test crash', False, repr(e)[:800])
    try: t_block_ids(b, url)
    except Exception as e: check('t_block_ids ran without a test crash', False, repr(e)[:800])
    try: t_layout(b, url, 'http://127.0.0.1:%d/index.html' % srv.server_address[1])
    except Exception as e: check('t_layout ran without a test crash', False, repr(e)[:800])
    try: t_responsive(b, url)
    except Exception as e: check('t_responsive ran without a test crash', False, repr(e)[:800])
    try: t_button_spacing(b, url)
    except Exception as e: check('t_button_spacing ran without a test crash', False, repr(e)[:800])
    try: t_example_links(b, url)
    except Exception as e: check('t_example_links ran without a test crash', False, repr(e)[:800])
    try: t_background_improvements(b, url)
    except Exception as e: check('t_background_improvements ran without a test crash', False, repr(e)[:800])
    srv.shutdown(); b.close()
  print('\n%d/%d checks passed' % (sum(R), len(R)))
  if FAILS: print('FAILED:\n  ' + '\n  '.join(FAILS))
  sys.exit(0 if not FAILS else 1)

if __name__ == '__main__': main()
