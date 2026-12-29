import http.server,threading,json,struct,hashlib,os,shutil,time,subprocess,sys,tempfile,re
from playwright.sync_api import sync_playwright
def uf2(fam=0xe48bff56,n=1500,base=0x10000000,seed=1):
    return b''.join(struct.pack('<8I',0x0A324655,0x9E5D5157,0x2000,base+i*256,256,i,n,fam)+bytes([(i*seed)&255])*256+b'\0'*220+struct.pack('<I',0x0AB16F30) for i in range(n))
class Sim:
    def __init__(s,ver='v0.7.12',board='Pico',**o):
        s.ver,s.board,s.mode,s.o=ver,board,'off',o; s.d=tempfile.mkdtemp(); s.written=None; s.chip=o.get('chip','RPI-RP2')
        s.pins={f'pin{i:02}':{'action':i,'customButtonMask':0} for i in range(30)}
        # one seeded button per side of the OLED screen, as /api/getButtonLayouts would report
        # for whatever named or custom layout happens to be active right now.
        s.dispA={'0':{'elementType':2,'parameters':{'x1':20,'y1':32,'x2':5,'y2':5,'stroke':1,'fill':1,'value':1,'shape':0,'angleStart':0,'angleEnd':0,'closed':0}}}
        s.dispB={'0':{'elementType':2,'parameters':{'x1':108,'y1':32,'x2':5,'y2':5,'stroke':1,'fill':1,'value':2,'shape':0,'angleStart':0,'angleEnd':0,'closed':0}}}
        s.dispSaved=None; s.dispCalls=[]; s.dispLayout={'buttonLayout':7,'buttonLayoutRight':9} # arbitrary "already set" values, distinct from any preset a test picks
        s.new=o.get('fw',uf2(seed=3)); s.oldfw=uf2(seed=5); s.nuke=uf2(n=40,base=0x20000000,seed=9); s.nuked=0; s.resc=o.get('resc',uf2(n=20,base=0x20000000,seed=4)+uf2(fam=0xe48bff59,n=20,base=0x20000000,seed=4)); s.rescued=0; s.frozen=0; s.gpsets=0; s.gp={'dpadMode':0,'inputMode':1,'usbVendorID':'10C4','usbProductID':'82C0'}; me=s
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(*a):pass
            def out(h,b,c=200):
                h.send_response(c);h.send_header('Content-Length',str(len(b)));h.end_headers();h.wfile.write(b)
            def do_POST(h):
                b=json.loads(h.rfile.read(int(h.headers['Content-Length'])))
                if h.path=='/api/setPinMappings' and getattr(me,'locked',0): return h.out(b'{}')
                if h.path=='/api/setPinMappings': me.pins.update(b); return h.out(b'{"ok":"saved"}')
                if h.path=='/api/setGamepadOptions': # like the firmware: hex text where a number belongs reads as 0
                    for k in ('usbVendorID','usbProductID'):
                        if k in b: me.gp[k]='%04X'%(b[k] if isinstance(b[k],int) else 0)
                    me.gp.update({k:v for k,v in b.items() if k[:3]!='usb'}); me.gpsets+=1
                    return h.out(b'{}',me.o.get('gpcode',200))
                if h.path=='/api/setDisplayOptions':
                    me.dispSaved=b; me.dispCalls.append(b)
                    if 'inputHistoryEnabled' in b: me.o['history']=b['inputHistoryEnabled']
                    if 'buttonLayout' in b: me.dispLayout['buttonLayout']=b['buttonLayout']
                    if 'buttonLayoutRight' in b: me.dispLayout['buttonLayoutRight']=b['buttonLayoutRight']
                    return h.out(b'{"success":true}')
                if h.path=='/api/reboot' and me.mode=='web': h.out(b'{"success":true}'); assert b=={'bootMode':2}; me.noreboot or threading.Timer(.6,me.boot).start(); me.setmode('off')
            def do_GET(h):
                p=h.path
                if p.startswith('/rel'):
                    B=lambda t,bs,f:[{'name':f'GP2040-CE_{t}_{x}.uf2','browser_download_url':f'http://127.0.0.1:{me.port}/dl/{f}/{x}','size':len(getattr(me,f)),'digest':'sha256:'+(me.o.get('digest') or hashlib.sha256(me.named(f,x)).hexdigest())} for x in bs]
                    return h.out(json.dumps([
                     {'tag_name':'v0.9.0-Beta1','prerelease':True,'body':'beta','published_at':'2026-12-23T01:00:00Z','assets':B('0.9.0-Beta1',['Pico'],'new')},
                     {'tag_name':'v0.8.0','prerelease':False,'body':'Big release <b>notes</b>','published_at':'2026-12-23T04:20:00Z','assets':B('0.8.0',['Pico','Haute42COSMOXM16','Haute42COSMOXC16'],'new')+[{'name':'force_webconfig.uf2','browser_download_url':f'http://127.0.0.1:{me.port}/dl/resc','size':len(me.resc),'digest':'sha256:'+hashlib.sha256(me.resc).hexdigest()}]},
                     {'tag_name':'v0.7.12','prerelease':False,'body':'old','published_at':'2025-11-10T00:00:00Z','assets':B('0.7.12',['Pico','Haute42COSMOX'],'oldfw')}]).encode())
                if p.startswith('/dl/') and p.count('/')==3:
                    f,x=p[4:].split('/'); b=me.named(f,x)
                    if f=='new': me.new,me.got=b,x
                    return h.out(b)
                if p.startswith('/dl/'): return h.out(getattr(me,p[4:]))
                if p=='/api/getConfig': me.frozen=1 # the real firmware runs out of memory here and hangs until it is unplugged
                if me.mode!='web' or me.frozen: return h.out(b'',503)
                if not p.startswith('/api/'):
                    me.hits=getattr(me,'hits',[])+[(p,h.headers.get('Cookie'),h.headers.get('Host'))]
                    if p=='/backup' and me.o.get('backuppage'): return h.out(b'<!doctype html><input type=file accept=".gp2040" onchange="this.files[0].text().then(async t=>{for(const u of [`/api/setGamepadOptions`,`/api/setPinMappings`])await(await fetch(u,{method:`POST`,body:JSON.stringify(u.includes(`Pin`)?JSON.parse(t).pins:JSON.parse(t).gamepad)})).text()})"><script>fetch("/api/getAddonsOptions").then(r=>r.text())</script>')
                    if p.startswith('/assets/'): return h.out(b"document.documentElement.setAttribute('data-bs-theme',localStorage.savedColorScheme||'light');fetch('/api/getFirmwareVersion').then(r=>r.json()).then(j=>{ver.textContent=j.version+' '+location.pathname})")
                    # Mirrors the real configurator's shape, found by inspecting a live board: "Display
                    # Configuration" isn't a plain nav link - it's inside a "Configuration" dropdown that
                    # isn't even in the page until its toggle is clicked (a real bug this caught: a dead
                    # giveaway, "Backups & Layouts" - this app's own injected nav link - contains the word
                    # "Layout" too, and sits in the nav before the dropdown's real "Display Configuration"
                    # entry, so a naive text search clicks the wrong thing first).
                    return h.out(b'<!doctype html><style>body{margin:0;font-family:sans-serif}nav{height:58px;display:flex;align-items:center;gap:20px;padding:0 12px;box-shadow:0 1px 2px #0002}a{color:#333;text-decoration:none}</style><nav class="navbar"><b>STAND-IN CONFIGURATOR</b><div class="nav-menu"><a class="nav-link" href="/settings">Settings</a> <a class="nav-link" href="#" onclick="document.getElementById(\'cfgdd\').hidden=false;return false">Configuration</a></div></nav><div id="cfgdd" hidden><a href="/display-config" onclick="document.getElementById(\'dispcfg\').hidden=false;return false">Display Configuration</a></div><h1 id="ver" style="padding:20px">...</h1><a id="get" target="_blank" href="https://github.com/OpenStickCommunity/GP2040-CE/releases/download/v0.8.0/x.uf2">Get Update</a><button id="save" onclick="fetch(`/api/setPinMappings`,{method:`POST`,body:JSON.stringify({pin02:{action:9}})}).then(r=>r.json()).then(j=>{save.textContent=j.ok})">Save</button><div id="dispcfg" hidden><a role="tab" href="#" onclick="document.getElementById(\'layoutopts\').hidden=false;return false">Layout Options</a><div id="layoutopts" hidden><select name="buttonLayout"><option value="0">Stick</option><option value="3">Twinstick</option><option value="42">Custom</option></select><select name="buttonLayoutRight"><option value="0">Arcade</option><option value="4">Noir 8</option><option value="48">Custom</option></select></div></div><script src="/assets/index-abc.js"></script>')
                dispOpts={'inputHistoryEnabled':me.o.get('history',0),'inputHistoryLength':0,'splashDuration':3000,'displaySaverTimeout':120000,**me.dispLayout}
                if me.ver>='v0.8.0': dispOpts['customLayoutA']='';dispOpts['customLayoutB']=''
                r={'/api/getFirmwareVersion':{'version':me.ver,'boardConfig':me.board,'boardConfigLabel':'Test '+me.board},'/api/getGamepadOptions':me.gp,'/api/getPinMappings':me.pins,'/api/getProfileOptions':{'alternativePinMappings':[{'pin02':1}]},'/api/getDisplayOptions':dispOpts,'/api/getButtonLayouts':{'displayLayouts':{'buttonLayoutId':0,'buttonLayout':me.dispA,'buttonLayoutRightId':0,'buttonLayoutRight':me.dispB}},'/api/getKeyMappings':{'Up':82},'/api/getLedOptions':{'pledColor':255},'/api/getCustomTheme':{'enabled':True,'Up':{'u':255,'d':65280}},'/api/getAddonsOptions':{'turboLedColor':1,'keyboardHostMap':{'Up':5}},'/api/getConfig':{'boardVersion':me.ver}}.get(p)
                if r is None or p in me.o.get('broken',[]): return h.out(b'<html>',404)
                h.out(json.dumps(r).encode())
        s.noreboot=o.get('noreboot',False)
        s.srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),H); s.port=s.srv.server_port; threading.Thread(target=s.srv.serve_forever,daemon=True).start()
        s.home=o.get('home') or tempfile.mkdtemp()
        if not os.path.isdir(s.home+'/Documents'): os.mkdir(s.home+'/Documents')
        s.p=subprocess.Popen(['/tmp/upd'],env={**os.environ,'HOME':s.home,'TEST_BOARD':f'http://127.0.0.1:{s.port}','TEST_RELEASES':f'http://127.0.0.1:{s.port}/rel','TEST_DRIVES':s.d,'TEST_NUKE':'sha256:'+hashlib.sha256(s.nuke+(b'x' if o.get('nukebad') else b'')).hexdigest()},stderr=subprocess.PIPE,text=True)
        s.url=s.p.stderr.readline().split()[1]; s.err=[]; threading.Thread(target=lambda:s.err.extend(s.p.stderr),daemon=True).start()
    def named(s,f,x): # like the real files, the board's name is inside, ending in a zero byte
        b=getattr(s,f); n=b'\0'+s.o.get('fwname',x).encode()+b'\0'; return b if s.o.get('noname') or len(b)<1024 else b[:512+40]+n.ljust(80,b'\0')+b[512+120:]
    def setmode(s,m): s.mode=m
    def boot(s):
        r=s.d+'/F'; os.mkdir(r); s.mode='boot'
        open(r+'/INFO_UF2.TXT','w').write(f'UF2 Bootloader v3.0\nModel: Raspberry Pi RP2\nBoard-ID: {s.chip}\n')
        def w():
            f=r+'/firmware.uf2'; t=time.time()
            while time.time()-t<60:
                if s.o.get('nuke') and not s.nuked and os.path.exists(f) and os.path.getsize(f)==len(s.nuke):
                    time.sleep(.5); ok=open(f,'rb').read()==s.nuke; shutil.rmtree(r); s.mode='off'; time.sleep(2); assert ok; s.nuked=1; s.boot(); return
                if os.path.exists(f) and os.path.getsize(f)==len(s.resc): time.sleep(.5); assert open(f,'rb').read()==s.resc; shutil.rmtree(r); s.rescued=1; s.mode='web'; return
                if os.path.exists(f) and os.path.getsize(f)==len(s.new): time.sleep(.5); s.written=open(f,'rb').read(); shutil.rmtree(r); s.mode='off'; s.ver='v0.8.0'; s.board=s.o.get('stays') or s.got; return
                time.sleep(.05)
        threading.Thread(target=w,daemon=True).start()
    def end(s): s.p.kill(); s.srv.shutdown(); assert not any('DATA RACE' in x or 'panic' in x for x in s.err), ''.join(s.err)[:3000]
def H2(pg,t,to=30000):
    if t.startswith('An update') or t=='up to date':
        c=pg.frame_locator('#cfg').locator('#fw-updates')
        try:
            pg.locator('#main h2',has_text=t).wait_for(timeout=2500)
        except Exception: c.click(timeout=to)
    pg.locator('#main h2',has_text=t).wait_for(timeout=to)
with sync_playwright() as pw:
    br=pw.chromium.launch(); shots='/tmp/gp2040-shots'; os.makedirs(shots,exist_ok=True)
    def start(dark=False,**k):
        s=Sim(**k); pg=br.new_page(viewport={'width':880,'height':820},color_scheme='dark' if dark else 'light'); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.goto(s.url); s.auto=k.get('auto',True); return s,pg
    def add(pg,name): pg.locator('#dispAddBtn').click(); pg.locator('#dispAddMenu').get_by_role('button',name=name,exact=True).click(); assert pg.locator('#dispAddMenu').is_hidden()
    def click(pg,t): pg.get_by_role('button',name=t,exact=True).click()
    # 0 combined configurator
    s,pg=start(); H2(pg,'Plug in'); s.mode='web'; f=pg.frame_locator('#cfg'); f.locator('#ver',has_text='v0.7.12').wait_for(timeout=20000); f.locator('#fw-updates',has_text='New').wait_for(); assert pg.locator('#bar').is_hidden(); pg.screenshot(path=shots+'/c1.png')
    f.locator('#save').click(); f.locator('#save',has_text='saved').wait_for(); assert s.pins['pin02']=={'action':9}; assert all(c is None and 'gp2040' not in (h or '') for _,c,h in s.hits),s.hits
    f.locator('.nav-link',has_text='Settings').click(); f.locator('#ver',has_text='/settings').wait_for(); f.locator('#fw-updates').wait_for()
    f.locator('#get').click(); H2(pg,'An update'); pg.screenshot(path=shots+'/c2.png'); assert pg.locator('[data-do=backup]').count()==0; pg.locator('#ts').click(); click(pg,'Back up now'); pg.locator('.good',has_text='Backup saved').wait_for(); pg.screenshot(path=shots+'/c3.png'); assert s.written is None and s.mode=='web'
    pg.locator('#tc').click(); f.locator('#ver',has_text='/settings').wait_for(); s.mode='off'; H2(pg,'Plug in'); s.mode='web'; f.locator('#ver',has_text='v0.7.12').wait_for(timeout=20000)
    pg.evaluate("localStorage.savedColorScheme='dark'"); s.mode='off'; H2(pg,'Plug in'); time.sleep(1); pg.screenshot(path=shots+'/c4.png'); assert not s.js,s.js; s.end(); print('configurator ok')
    # 1 happy path
    s,pg=start(); H2(pg,'Plug in'); pg.screenshot(path=shots+'/1.png'); s.mode='web'; H2(pg,'An update is available'); pg.screenshot(path=shots+'/2.png'); click(pg,'Back up and update'); H2(pg,'ready to update'); pg.screenshot(path=shots+'/3.png'); assert s.written is None
    click(pg,'Update now'); H2(pg,'Firmware written'); assert s.written==s.new; pg.screenshot(path=shots+'/4.png'); s.mode='web'; H2(pg,'Update confirmed'); t=pg.inner_text('#main'); assert 'same as before' in t,t; pg.screenshot(path=shots+'/5.png')
    b=[os.path.join(r,f) for r,_,fs in os.walk(s.home) for f in fs]; print([x.split('Backups/')[1] for x in b]); g=json.load(open([x for x in b if x.endswith('.gp2040')][0])); assert g['led']['pledColor']=='#0000ff' and g['keyboard']=={'Up':{'key':82}} and g['display']['splashDuration']==3 and g['ledTheme']['customTheme']['Up']['pressed']=='#00ff00'; assert not s.js,s.js
    s.end(); print('happy ok')
    # 1b clean install: eraser first, the board comes back blank, then the firmware, byte for byte
    s,pg=start(nuke=1); s.mode='web'; H2(pg,'An update is available'); click(pg,'Back up and update'); H2(pg,'ready to update'); assert not pg.locator('#clean').is_checked(),'never on by itself'
    pg.locator('summary',has_text='Where the flash eraser').click(); x=pg.inner_text('#main'); assert 'github.com/raspberrypi/' in x and pg.locator('#main code').inner_text() and s.nuked==0,x; pg.locator('#clean').check(); pg.screenshot(path=shots+'/clean1.png',full_page=True); click(pg,'Erase and install'); H2(pg,'Clean install written',60000); assert s.nuked==1 and s.written==s.new
    bd=[r for r,_,fs in os.walk(s.home) for f in fs if f=='install-this-v0.8.0-Pico.uf2']; assert len(bd)==1 and open(bd[0]+'/install-this-v0.8.0-Pico.uf2','rb').read()==s.new
    s.pins['pin02']={'action':14}; s.mode='web'; H2(pg,'Clean install finished'); assert 'default settings' in pg.inner_text('#main') and 'look different' not in pg.inner_text('#main'); pg.screenshot(path=shots+'/clean2.png')
    click(pg,'Restore my backup'); pg.locator('h2',has_text='Restoring your settings').wait_for(timeout=5000); assert len([x for x in os.listdir(s.home+'/Documents/GP2040-CE Backups') if x[:2]=='20'])==1,'no backup of the blank settings'; assert not s.js,s.js; s.end(); print('clean install ok')
    # it does not stick: the next job is a normal one again
    s,pg=start(nuke=1); s.mode='web'; H2(pg,'An update'); click(pg,'Back up and update'); H2(pg,'ready'); pg.locator('#clean').check(); click(pg,'Not now'); H2(pg,'An update'); click(pg,'Back up and update'); H2(pg,'ready'); assert not pg.locator('#clean').is_checked(); assert pg.get_by_role('button',name='Update now',exact=True).count()==1; assert s.written is None; s.end(); print('clean install off again ok')
    # an eraser that is not the exact known file never gets near the controller
    s,pg=start(nuke=1,nukebad=1); s.mode='web'; H2(pg,'An update'); click(pg,'Back up and update'); H2(pg,'ready'); pg.locator('#clean').check(); click(pg,'Erase and install'); pg.locator('#err',has_text='Nothing was changed').wait_for(timeout=20000); assert s.mode=='web' and s.nuked==0 and s.written is None; s.end(); print('wrong eraser refused ok')
    # 2 renamed model, manual flash mode, dark
    s,pg=start(dark=True,board='Haute42COSMOX',noreboot=False); home=s.home; s.mode='web'; H2(pg,'An update'); assert pg.get_by_role('button',name='Back up and update').is_disabled(); pg.select_option('#model','Haute42COSMOXM16'); pg.screenshot(path=shots+'/6.png'); click(pg,'Back up and update'); H2(pg,'ready'); s.mode='off'; time.sleep(6); click(pg,'Update now'); H2(pg,'hold Select + Start + Up'); pg.screenshot(path=shots+'/7.png'); s.boot(); H2(pg,'Firmware written'); assert s.written==s.new; s.end(); print('renamed+manual ok')
    # 2b same renamed model, new app run: the earlier manual choice should be remembered, no picker needed
    s,pg=start(home=home,board='Haute42COSMOX'); s.mode='web'; H2(pg,'An update'); assert pg.locator('#model').count()==0; assert pg.get_by_role('button',name='Back up and update').is_enabled(); s.end(); print('remembered model ok')
    # 3 failures: nothing may ever be written
    for name,k,msg in [('checksum',dict(digest='00'),'checksum'),('corrupt',dict(fw=uf2()[:-512]),'missing pieces'),('settings unreadable',dict(broken=['/api/getPinMappings']),'nothing was changed')]:
        s,pg=start(**k); s.mode='web'; H2(pg,'An update'); click(pg,'Back up and update'); pg.locator('#err',has_text=msg).wait_for(timeout=20000); assert s.written is None and s.mode=='web'; s.end(); print(name,'ok')
    s,pg=start(chip='RP2350'); s.mode='web'; H2(pg,'An update'); click(pg,'Back up and update'); H2(pg,'ready'); click(pg,'Update now'); pg.locator('#err',has_text='RP2350').wait_for(timeout=20000); assert s.written is None; s.end(); print('wrong chip ok')
    s,pg=start(fw=uf2(base=0x101F0000,n=200)); s.mode='web'; H2(pg,'An update'); click(pg,'Back up and update'); H2(pg,'ready'); assert 'replaces the settings' in pg.inner_text('#main'); s.end(); print('settings overlap ok')
    # 4 flash mode first, stop, beta, up to date, swap
    s,pg=start(); s.boot(); H2(pg,"That's flash mode"); assert pg.locator('[data-do=prepare]').count()==0; s.end(); print('bootsel first ok')
    s,pg=start(ver='v0.8.0'); s.mode='web'; H2(pg,'up to date'); pg.check('#beta'); H2(pg,'An update'); assert 'v0.9.0-Beta1' in pg.inner_text('#main'); click(pg,'Back up and update'); H2(pg,'ready'); click(pg,'Not now'); H2(pg,'An update'); s.end(); print('beta+cancel ok')
    s,pg=start(); s.mode='web'; H2(pg,'An update'); click(pg,'Back up and update'); H2(pg,'ready'); s.board='OtherBoard'; pg.locator('#err',has_text='different controller').wait_for(timeout=20000); s.end(); print('swap ok')
    # 5 OLED screen layout editor: too-old firmware is gated, current firmware lets you add a button and save
    s,pg=start(ver='v0.7.12'); s.mode='web'; H2(pg,'An update'); pg.locator('#td').click(); pg.locator('#main',has_text='needs GP2040-CE firmware').wait_for(timeout=10000); pg.screenshot(path=shots+'/disp1.png'); s.end(); print('display unsupported ok')
    s,pg=start(ver='v0.8.0'); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000)
    assert pg.locator('.dispshape').count()==2
    add(pg,'Circle'); assert pg.locator('.dispshape').count()==3
    click(pg,'Save to controller'); pg.locator('#dispMsg').wait_for(timeout=10000)
    import base64
    assert s.dispSaved['buttonLayout']==42 and s.dispSaved['buttonLayoutRight']==48
    decA=base64.b64decode(s.dispSaved['customLayoutA']); decB=base64.b64decode(s.dispSaved['customLayoutB'])
    assert len(decA)%12==0 and len(decA)//12==2 and len(decB)//12==1, (len(decA),len(decB))
    pg.screenshot(path=shots+'/disp2.png'); assert not s.js,s.js; s.end(); print('display editor ok')
    # 5b auto-fit: one combined zoom across BOTH sides, around the combined box's own center,
    # growing until some edge of it would touch a screen edge - the same math Move/resize
    # together uses, so (for this seeded, screen-centered layout) it still grows each button
    # in place without crossing the midline, but it no longer refuses to grow just because
    # something has already been moved or resized past its old half's line (see the regression
    # test right after this one).
    s,pg=start(ver='v0.8.0'); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000)
    click(pg,'Auto-fit layout')
    boxes=pg.eval_on_selector_all('.dispshape',"els=>els.map(e=>e.getBoundingClientRect())")
    assert len(boxes)==2,boxes
    a,b=sorted(boxes,key=lambda r:r['x'])
    assert a['width']>30 and b['width']>30,('a tiny seeded button should have grown',a,b)
    svg=pg.locator('#dispSvg').bounding_box()
    for box in boxes:
        assert box['x']>=svg['x']-1 and box['x']+box['width']<=svg['x']+svg['width']+1, ('button grew past the screen edge',box,svg)
    pg.screenshot(path=shots+'/disp4.png'); assert not s.js,s.js; s.end(); print('auto-fit ok')
    # Regression: the user hit this exactly. Shrink the whole layout with Move/resize together
    # (which is allowed to push things past the midline), then Auto-fit must still grow it back
    # out - not silently do nothing just because one button now sits past where its own half
    # used to end.
    s,pg=start(ver='v0.8.0'); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000)
    click(pg,'Move/resize together')
    h=pg.locator('.dispgrouphandle').bounding_box(); hx,hy=h['x']+h['width']/2,h['y']+h['height']/2
    box=pg.locator('.dispgroupbox').bounding_box(); cx,cy=box['x']+box['width']/2,box['y']+box['height']/2
    pg.mouse.move(hx,hy); pg.mouse.down(); pg.mouse.move(cx+(hx-cx)*.3,cy+(hy-cy)*.3,steps=5); pg.mouse.up()
    click(pg,'Done moving/resizing')
    shrunk=pg.eval_on_selector_all('.dispshape',"els=>els.map(e=>e.getBoundingClientRect())")
    click(pg,'Auto-fit layout')
    grown=pg.eval_on_selector_all('.dispshape',"els=>els.map(e=>e.getBoundingClientRect())")
    for i in (0,1):
        assert grown[i]['width']>shrunk[i]['width']+2,('auto-fit should grow a shrunk layout back out, not do nothing',shrunk[i],grown[i])
    pg.screenshot(path=shots+'/disp4b.png'); assert not s.js,s.js; s.end(); print('auto-fit regrow ok')
    # 5c move/resize together: every button on BOTH sides becomes one draggable/resizable unit
    # at once - direct visual control over the whole picture, not one side at a time, and it
    # can cross the midline on purpose since that's the point of grouping both sides together.
    s,pg=start(ver='v0.8.0'); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000)
    before=pg.eval_on_selector_all('.dispshape',"els=>els.map(e=>{const r=e.getBoundingClientRect();return{cx:r.x+r.width/2,cy:r.y+r.height/2,w:r.width}})")
    assert len(before)==2,before
    click(pg,'Move/resize together')
    assert pg.locator('.dispgroupbox').count()==1,'expected one combined box for both sides'
    box=pg.locator('.dispgroupbox').bounding_box()
    cx,cy=box['x']+box['width']/2,box['y']+box['height']/2
    pg.mouse.move(cx,cy); pg.mouse.down(); pg.mouse.move(cx+10,cy+8,steps=5); pg.mouse.up()
    afterMove=pg.eval_on_selector_all('.dispshape',"els=>els.map(e=>{const r=e.getBoundingClientRect();return{cx:r.x+r.width/2,cy:r.y+r.height/2}})")
    for i in (0,1):
        assert abs(afterMove[i]['cx']-before[i]['cx'])>5 or abs(afterMove[i]['cy']-before[i]['cy'])>5,('dragging the combined box should move both sides',i,before,afterMove)
    h=pg.locator('.dispgrouphandle').bounding_box(); hx,hy=h['x']+h['width']/2,h['y']+h['height']/2
    pg.mouse.move(hx,hy); pg.mouse.down(); pg.mouse.move(hx+80,hy+80,steps=5); pg.mouse.up()
    grown=pg.eval_on_selector_all('.dispshape',"els=>els.map(e=>e.getBoundingClientRect())")
    for i in (0,1):
        assert grown[i]['width']>before[i]['w']+2,('dragging the handle should grow both sides',i,before[i],grown[i])
    click(pg,'Done moving/resizing')
    assert pg.locator('.dispgroupbox').count()==0 and pg.locator('.dispgrouphandle').count()==0
    pg.screenshot(path=shots+'/disp5.png'); assert not s.js,s.js; s.end(); print('group move/resize ok')
    # 5b "Start from a preset": picking one of GP2040-CE's own named layouts briefly
    # switches the controller to that layout's plain numeric IDs (not the custom-defined
    # sentinel) to read what the firmware draws for it, then switches the controller
    # straight back to whatever it had before - so previewing a preset never actually
    # changes the controller, only Save does.
    s,pg=start(ver='v0.8.0'); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000)
    # The picker is empty/disabled until the real names and IDs are read out of the embedded
    # configurator's own Display Configuration page, in the background; wait for that.
    pg.locator('#dispPresetA option',has_text='Twinstick').wait_for(timeout=15000,state='attached')
    assert not pg.locator('#dispPresetA').is_disabled() and not pg.locator('#dispUsePreset').is_disabled()
    before=dict(s.dispLayout); pg.select_option('#dispPresetA','3'); pg.select_option('#dispPresetB','4'); click(pg,'Use preset')
    pg.locator('.note.good',has_text='starting point').wait_for(timeout=10000)
    assert any(c.get('buttonLayout')==3 and c.get('buttonLayoutRight')==4 for c in s.dispCalls), s.dispCalls
    assert s.dispLayout==before, ('controller should be back the way it was', before, s.dispLayout)
    assert pg.locator('.dispshape').count()==2, 'preset elements should still load into the editor'
    assert pg.locator('.dispgroupbox').count()==0 and pg.get_by_role('button',name='Move/resize together',exact=True).count()==1,'a preset must not turn group mode on by itself'
    pg.locator('.dispshape').first.click(); assert pg.locator('.disphandle').count()==1,'one button can be picked straight away'
    assert not s.js,s.js; s.end(); print('display preset ok')
    # 5d the OLED view: joysticks are drawn, pixels light when a button is pressed, the stick moves
    s=Sim(ver='v0.8.0'); P=lambda ty,x1,y1,x2,y2,v,sh=0:{'elementType':ty,'parameters':{'x1':x1,'y1':y1,'x2':x2,'y2':y2,'stroke':1,'fill':0,'value':v,'shape':sh,'angleStart':0,'angleEnd':0,'closed':0}}
    s.dispA={'0':P(5,17,37,10,10,0),'1':P(3,44,50,5,5,1),'2':P(5,46,24,8,8,2)}; s.dispB={'0':P(2,75,30,6,6,1),'1':P(4,92,30,6,6,5),'2':P(2,104,24,118,36,2,5),'3':P(8,70,50,120,58,0,1)}
    pg=br.new_page(viewport={'width':1240,'height':900}); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.goto(s.url); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000)
    PX="()=>{const c=dispOled.getContext('2d').getImageData(0,0,128,64).data;return Array.from({length:8192},(_,i)=>c[i*4]?1:0)}"
    at=lambda b,x,y:b[y*128+x]
    b=pg.evaluate(PX); assert at(b,17,37) and at(b,7,37) and not at(b,75,30) and at(b,81,30),'stick filled, button hollow'
    pg.locator('#dispWrap').screenshot(path=shots+'/oled1.png'); pg.screenshot(path=shots+'/v2edit.png')
    def xy(x,y): r=pg.locator('#dispSvg').bounding_box(); return r['x']+(x+.5)*5,r['y']+(y+.5)*5
    # edit: drag the stick, then resize it by its handle
    pg.mouse.move(*xy(17,37)); pg.mouse.down(); pg.mouse.move(*xy(22,40),steps=4); pg.mouse.up(); assert pg.evaluate('[dispA[0].x1,dispA[0].y1]')==[22,40]
    pg.mouse.move(*xy(29,47)); pg.mouse.down(); pg.mouse.move(*xy(31,49),steps=4); pg.mouse.up(); assert pg.evaluate('dispA[0].x2')==13,pg.evaluate('dispA[0]')
    pg.locator('#dpLever').wait_for(); pg.select_option('#dpLever','2'); assert pg.evaluate('dispA[0].value')==2; pg.select_option('#dpLever','32'); pg.screenshot(path=shots+'/v2stick.png')
    click(pg,'Try it out'); assert pg.get_by_role('button',name='+ Add a shape',exact=True).is_disabled()
    pg.mouse.move(*xy(75,30)); pg.mouse.down(); b=pg.evaluate(PX); assert at(b,75,30) and at(b,92,30) and not at(b,111,30),'B1 and the pin wired to B1 light together'; assert pg.inner_text('#dispPressed')=='B1'
    pg.screenshot(path=shots+'/v2press.png'); pg.mouse.up(); assert not at(pg.evaluate(PX),75,30); assert pg.inner_text('#dispPressed')=='nothing'
    pg.mouse.move(*xy(22,40)); pg.mouse.down(); pg.mouse.move(*xy(22,20),steps=3); b=pg.evaluate(PX); assert at(b,22,26) and at(b,44,50) and not at(b,22,45),'stick up moves the ball and lights Up'; pg.screenshot(path=shots+'/v2lever.png'); pg.mouse.up(); assert at(pg.evaluate(PX),22,45)
    pg.mouse.move(*xy(46,24)); pg.mouse.down(); pg.mouse.move(*xy(49,24),steps=3); assert pg.inner_text('#dispPressed')=='Left stick'; assert pg.evaluate(PX)!=b; pg.mouse.up()
    assert pg.evaluate('[dispA[0].x1,dispB[0].x1]')==[22,75],'trying things must not edit the layout'
    click(pg,'Back to editing'); add(pg,'Joystick'); pg.locator('#dispPixels').uncheck(); pg.screenshot(path=shots+'/v2smooth.png'); click(pg,'Auto-fit layout'); assert s.dispSaved is None; click(pg,'Save to controller'); pg.locator('#dispMsg').wait_for(timeout=10000)
    d=base64.b64decode(s.dispSaved['customLayoutA'])+base64.b64decode(s.dispSaved['customLayoutB']); assert [d[i] for i in range(0,len(d),12)].count(5)==3 and len(d)==96,len(d)
    assert not s.js,s.js; s.end(); print('oled view + try it out ok')
    # 5e every button answers to a click anywhere inside its drawn circle, input history off or on.
    # Regression: with history on the picture is squeezed to 3/4 size but the click shapes were
    # not, so clicking the middle of L2 pressed R2.
    for hist in (0,1):
        s=Sim(ver='v0.8.0',history=hist); names={16:'L1',32:'R1',64:'L2',128:'R2',1:'B1',2:'B2',4:'B3',8:'B4'}
        s.dispA={'0':P(5,17,37,10,10,0)}; s.dispB={str(i):P(2,72+15*(i%4),24+18*(i//4),7,7,v) for i,v in enumerate([4,8,32,16,1,2,128,64])}
        pg=br.new_page(viewport={'width':1240,'height':900}); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.goto(s.url); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000)
        click(pg,'Try it out'); r=pg.locator('#dispOled').bounding_box(); k,ox,oy=(.75,16,8) if hist else (1,0,0)
        for i,v in enumerate([4,8,32,16,1,2,128,64]):
            X,Y,R=int((72+15*(i%4))*k+ox),int((24+18*(i//4))*k+oy),int(7*k)
            for dx,dy in [(0,0),(R-1,0),(1-R,0),(0,R-1),(0,1-R)]:
                pg.mouse.move(r['x']+(X+dx+.5)*5,r['y']+(Y+dy+.5)*5); pg.mouse.down(); got=pg.inner_text('#dispPressed'); lit=at(pg.evaluate(PX),X,Y); pg.mouse.up(); assert got==names[v] and lit,(hist,names[v],dx,dy,got,lit)
        pg.screenshot(path=shots+f'/v2hist{hist}.png'); assert not s.js,s.js; s.end()
    print('click areas match the picture ok')
    # 5f layout files: save, then open on a differently wired controller
    s=Sim(ver='v0.8.0'); s.dispA={'0':P(5,17,37,10,10,2|8),'1':P(3,44,50,5,5,1)}; s.dispB={'0':P(4,90,30,6,6,7),'1':P(4,110,30,6,6,25),'2':P(2,84,44,118,56,512,5),'3':P(8,70,12,120,20,0,1)}; s.dispB['3']['parameters'].update(angleStart=90,fill=1)
    pg=br.new_page(viewport={'width':1240,'height':1000}); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.add_init_script('delete window.showSaveFilePicker'); pg.goto(s.url); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000); want=pg.evaluate(PX)
    with pg.expect_download() as dl: click(pg,'Save as a file')
    f=tempfile.mkdtemp()+'/mine.json'; dl.value.save_as(f); j=json.load(open(f)); shutil.copy(f,'/tmp/layout-sample.json')
    assert j['right'][0]['type']=='GP_ELEMENT_BTN_BUTTON' and j['right'][0]['value']=='GAMEPAD_MASK_B3','a pin wired to B3 is saved as B3'
    assert j['right'][1]['type']=='GP_ELEMENT_PIN_BUTTON' and j['right'][1]['value']==25; assert 'GPIO 25' in pg.inner_text('#dispFileMsg')
    assert j['left'][0]['value']=='GP_LEVER_MODE_LEFT_ANALOG|GP_LEVER_MODE_INVERT_X' and j['left'][1]['value']=='GAMEPAD_MASK_UP'
    assert pg.evaluate('dispB[0].type')==4,'saving a file must not change the editor'
    assert s.dispSaved is None; s.end()
    s=Sim(ver='v0.8.0'); s.pins={k:{'action':(v['action']+3)%18,'customButtonMask':0} for k,v in s.pins.items()}; pg=br.new_page(viewport={'width':1240,'height':1000}); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.goto(s.url); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000)
    was=pg.evaluate(PX); pg.set_input_files('#dispFile',f); pg.locator('#dispFileBox').wait_for(timeout=5000)
    FP="()=>{const c=dispFilePrev.getContext('2d').getImageData(0,0,128,64).data;return Array.from({length:8192},(_,i)=>c[i*4]?1:0)}"
    assert pg.evaluate(FP)==want and pg.evaluate(PX)==was,'preview only'; pg.screenshot(path=shots+'/v2file.png'); click(pg,'Cancel'); assert pg.evaluate(PX)==was
    pg.set_input_files('#dispFile',f); pg.locator('#dispFileBox').wait_for(timeout=5000); click(pg,'Use this layout'); assert pg.evaluate(PX)==want and s.dispSaved is None; assert pg.evaluate("maskLabel(dispB[0].type,dispB[0].value)")=='B3'; pg.screenshot(path=shots+'/v2file2.png')
    for name,body,msg in [('a.json','nope','not a layout file'),('b.json','{"x":1}','not a layout file'),('c.json',json.dumps({'left':[dict(j['left'][0],x1=999)]}),'bad "x1"'),('d.json',json.dumps({'left':j['left']*13}),'takes 24'),('e.json',json.dumps([dict(j['left'][0],type='toString')]),'bad "type"'),('g.json','{"left":[],"right":[]}','empty')]:
        p=os.path.dirname(f)+'/'+name; open(p,'w').write(body); pg.set_input_files('#dispFile',p); pg.locator('#dispFileMsg',has_text=msg).wait_for(timeout=5000); assert pg.locator('#dispFileBox').is_hidden() and pg.evaluate(PX)==want,name
    DROP="""(names)=>{const d=new DataTransfer();for(const [n,b] of names)d.items.add(new File([b],n,{type:'application/json'}));const go=k=>{const ev=new DragEvent(k,{dataTransfer:d,bubbles:true,cancelable:true});document.querySelector('h1').dispatchEvent(ev);return ev.defaultPrevented};const o=go('dragover'),lit=document.getElementById('panel').classList.contains('drop');return[o,lit,go('drop')]}"""
    body=open(f).read(); assert pg.evaluate(DROP,[['mine.json',body]])==[True,True,True]; pg.locator('#dispFileBox').wait_for(timeout=5000); assert pg.evaluate(FP)==want; click(pg,'Cancel')
    pg.evaluate(DROP,[['a.json',body],['b.json',body]]); pg.locator('#dispFileMsg',has_text='one layout file').wait_for(timeout=5000)
    pg.evaluate(DROP,[['photo.png','xx']]); pg.locator('#dispFileMsg',has_text='not a layout file').wait_for(timeout=5000)
    pg.locator('#ts').click(); assert pg.evaluate(DROP,[['mine.json',body]])==[True,False,True],'other tabs catch the drop and ignore it'; pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000); pg.wait_for_function('dispA.length>0')
    p=os.path.dirname(f)+'/half.json'; open(p,'w').write(json.dumps(j['right'][:1])); pg.set_input_files('#dispFile',p); pg.locator('#dispFileInfo',has_text='right side').wait_for(timeout=5000); click(pg,'Use this layout'); assert pg.evaluate('[dispA.length,dispB.length,dispB[0].side]')==[len(s.dispA),1,'B']
    click(pg,'Save to controller'); pg.locator('.note.good',has_text='controller').first.wait_for(timeout=10000); time.sleep(1); assert len(base64.b64decode(s.dispSaved['customLayoutB']))==12
    assert not s.js,s.js; s.end(); print('layout files ok')
    # 5f2 every tab can be reached from inside the configurator, where the app's own tabs are hidden
    s=Sim(ver='v0.8.0'); s.dispA={'0':P(2,30,30,8,8,1)}; s.dispB={}; pg=br.new_page(viewport={'width':1240,'height':900}); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.goto(s.url); s.mode='web'; H2(pg,'up to date'); m=pg.frame_locator('#cfg').locator('.nav-menu')
    for link,title in (('Screen Layout','Screen Layout'),('Backups','Backups'),('Firmware Updates','Firmware Updates')):
        pg.locator('#tc').click(); m.locator('a',has_text='Screen Layout').wait_for(timeout=10000); assert pg.locator('#bar').is_hidden(); assert [x.strip() for x in m.locator('a[id^=fw-]').all_inner_texts()]==['Backups','Screen Layout','Firmware Updates']
        pg.screenshot(path=shots+'/menu.png'); m.locator('a[id^=fw-]',has_text=link).click(); pg.locator('#ttl',has_text=title).wait_for(timeout=5000); assert pg.locator('#bar').is_visible()
        if link=='Screen Layout': pg.locator('#dispStage').wait_for(timeout=10000)
    assert not s.js,s.js; s.end(); print('menu links ok')
    # 5g every shape: added, changed, turned, resized, saved, and still drawn by the firmware's rules
    ED="()=>dispA.concat(dispB).find(z=>z.id==dispSel)"
    for hist in (0,1):
        s=Sim(ver='v0.8.0',history=hist); s.dispA={}; s.dispB={}; s.dispA={'0':P(2,8,8,3,3,1)}
        pg=br.new_page(viewport={'width':1240,'height':900}); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.goto(s.url); assert pg.evaluate('document.documentElement.dataset.theme')=='dark'; s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000)
        def sc(x,y):
            r=pg.locator('#dispOled').bounding_box(); k,ox,oy=(.75,16,8) if hist else (1,0,0); return r['x']+(x*k+ox+.5)*5,r['y']+(y*k+oy+.5)*5
        n=1
        for name,ty,sh in [('Circle',2,0),('Square',2,1),('Pill',2,5),('Polygon',2,3),('Arc',2,4),('Line',8,2),('Joystick',5,0)]:
            was=sum(pg.evaluate(PX)); add(pg,name); n+=1; el=pg.evaluate(ED); assert (el['type'],el['shape'])==(ty,sh),(name,el); assert pg.locator('.dispshape').count()==n and sum(pg.evaluate(PX))>was,name
        add(pg,'WASD keys'); n+=4; assert sorted(z['value'] for z in pg.evaluate('dispA.concat(dispB)') if z['type']==3)==[1,2,4,8]
        pg.screenshot(path=shots+f'/shapes{hist}.png')
        assert pg.evaluate("()=>{const l=dispA.concat(dispB).map(z=>z.shape==2?{minX:z.x1,maxX:z.x2,minY:z.y1,maxY:z.y1}:dispBBox([z]));let n=0;l.forEach((a,i)=>l.slice(i+1).forEach(b=>{if(a.minX<b.maxX&&b.minX<a.maxX&&a.minY<b.maxY&&b.minY<a.maxY)n++}));return n}")==0 or hist,'new shapes land on clear spots'
        pg.evaluate("()=>{dispA=[];dispB=[];renderDisp()}"); add(pg,'Circle')
        pg.evaluate("()=>{const z=dispFind(dispSel);z.x1=60;z.y1=30;z.x2=10;renderDisp()}")
        slide=lambda i,v:pg.locator('#'+i).evaluate('(z,v)=>{z.value=v;z.dispatchEvent(new Event("input",{bubbles:true}))}',v)
        pg.select_option('#dpShape','1'); a=pg.evaluate(PX); slide('dpRot',45); assert pg.evaluate(ED)['angleStart']==45 and pg.evaluate(PX)!=a and pg.inner_text('#dpRotOut')=='45°'
        # the pink handle sits on the turned corner and still resizes
        h=pg.locator('.disphandle').bounding_box(); hx,hy=h['x']+h['width']/2,h['y']+h['height']/2; e0=pg.evaluate(ED); pg.mouse.move(hx,hy); pg.mouse.down(); pg.mouse.move(hx,hy+25,steps=4); pg.mouse.up(); e1=pg.evaluate(ED); assert e1['x2']-e1['x1']>e0['x2']-e0['x1'] and abs((e1['x1']+e1['x2'])-(e0['x1']+e0['x2']))<=1,(e0,e1)
        h=pg.locator('.disphandle').bounding_box(); assert abs(h['x']+h['width']/2-hx)<8 and abs(h['y']+h['height']/2-hy-25)<8,(h,hx,hy)
        pg.select_option('#dpShape','5'); assert pg.evaluate(ED)['angleStart']==0; pg.select_option('#dpShape','3'); pg.select_option('#dpSides','4')
        # a polygon's angle is whole radians on the controller: the slider has to land within a degree
        for deg in (0,17,45,80):
            slide('dpTurn',deg); z=pg.evaluate(ED); import math; got=math.degrees(z['angleStart'])%90; assert min(abs(got-deg),90-abs(got-deg))<1.01 and 0<=z['angleStart']<360,(deg,z)
        pg.select_option('#dpShape','4'); slide('dpLen',90); slide('dpRot',300); z=pg.evaluate(ED); assert z['angleStart']==300 and z['angleEnd']==390,z; pg.locator('#dpClosed').uncheck(); assert pg.evaluate(ED)['closed']==0
        # an arc or polygon past the left or top edge is skipped by the firmware, so it can't be put there
        z=pg.evaluate(ED); pg.mouse.move(*sc(z['x1'],z['y1'])); pg.mouse.down(); pg.mouse.move(*sc(1,1),steps=5); pg.mouse.up(); z=pg.evaluate(ED); assert z['x1']==z['x2'] and z['y1']==z['x2'],z; assert sum(pg.evaluate(PX))>5
        pg.select_option('#dpRole','art'); pg.locator('#dpFill').check(); z=pg.evaluate(ED); assert (z['type'],z['fill'])==(8,1); pg.select_option('#dpRole','btn'); assert pg.evaluate(ED)['type']==2
        # a line: its far end is where the handle is, input history on or off
        pg.evaluate("()=>{const z=dispFind(dispSel);z.x1=60;z.y1=30;renderDisp()}"); pg.select_option('#dpShape','2'); assert pg.evaluate(ED)['type']==8
        h=pg.locator('.disphandle').bounding_box(); pg.mouse.move(h['x']+h['width']/2,h['y']+h['height']/2); pg.mouse.down(); pg.mouse.move(*sc(100,50),steps=5); pg.mouse.up()
        r=pg.locator('#dispOled').bounding_box(); X,Y=[int((v-o)/5) for v,o in zip(sc(100,50),(r['x'],r['y']))]; b=pg.evaluate(PX); assert any(at(b,X+i,Y+j) for i in (-1,0,1) for j in (-1,0,1)),(X,Y,pg.evaluate(ED))
        # pushing a box against the edge must not squash it
        add(pg,'Square'); pg.evaluate("()=>{const z=dispFind(dispSel);Object.assign(z,{x1:40,y1:20,x2:56,y2:36});renderDisp()}"); pg.mouse.move(*sc(48,28)); pg.mouse.down(); pg.mouse.move(*sc(2,2),steps=6); pg.mouse.up(); z=pg.evaluate(ED); assert (z['x1'],z['y1'],z['x2'],z['y2'])==(0,0,16,16),z
        pg.locator('#dispPixels').uncheck(); pg.screenshot(path=shots+f'/shapesmooth{hist}.png'); pg.locator('#dispPixels').check()
        want=pg.evaluate(PX); els=pg.evaluate("dispA.concat(dispB)"); click(pg,'Save to controller'); pg.locator('#dispMsg').wait_for(timeout=10000); d=b''.join(x[i:i+12] for x in (base64.b64decode(s.dispSaved[k]) for k in ('customLayoutA','customLayoutB')) for i in range(0,len(x),12) if x[i+1]!=200); assert len(d)==12*len(els)
        back=[dict(type=d[i],x1=d[i+1],y1=d[i+2],x2=d[i+3],y2=d[i+4],stroke=d[i+5]&1,fill=d[i+5]>>1&3,shape=d[i+5]>>3&7,closed=d[i+5]>>6&1,value=d[i+6]|d[i+7]<<8,angleStart=d[i+8]|d[i+9]<<8,angleEnd=d[i+10]|d[i+11]<<8) for i in range(0,len(d),12)]
        assert pg.evaluate("([l,h])=>Array.from(OLED.draw(l,{},!!h,S.display.header||''))",[back,hist])==want,'what is saved draws the same picture'
        # full: 24 a side, never silently dropped
        pg.evaluate("()=>{const z={...dispA.concat(dispB)[0]};dispA=[];dispB=[];for(let i=0;i<24;i++){dispA.push({...z,id:'a'+i});dispB.push({...z,id:'b'+i})}renderDisp()}"); add(pg,'Pill'); pg.locator('#dispFileMsg',has_text='full').wait_for(); assert pg.locator('.dispshape').count()==48
        assert not s.js,s.js; s.end()
    print('all shapes ok')
    # 5g1 the Add menu and the demo of every shape
    s=Sim(ver='v0.8.0'); s.dispA={'0':P(2,30,30,8,8,1)}; s.dispB={}; pg=br.new_page(viewport={'width':1240,'height':900}); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.goto(s.url); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000); M=pg.locator('#dispAddMenu')
    pg.locator('#dispAddBtn').click(); assert [x.strip() for x in M.locator('button').all_inner_texts()]==['Circle','Square','Pill','Polygon','Arc','Line','Joystick','WASD keys']; pg.screenshot(path=shots+'/addmenu.png'); pg.keyboard.press('Escape'); assert M.is_hidden()
    pg.locator('#dispAddBtn').click(); pg.keyboard.press('ArrowDown'); pg.keyboard.press('Enter'); assert M.is_hidden() and pg.evaluate("dispFind(dispSel).shape")==1; pg.locator('#dispAddBtn').click(); pg.locator('#ttl').click(); assert M.is_hidden(); before=pg.evaluate(PX)
    click(pg,'All shapes demo'); d=pg.evaluate("dispA.concat(dispB).map(z=>[z.type,z.shape])"); assert {b for a,b in d if a!=5}=={0,1,2,3,4,5} and any(a==5 for a,b in d) and len(d)==10; pg.screenshot(path=shots+'/demo.png')
    lone=pg.evaluate("()=>dispA.concat(dispB).map(z=>{const b=OLED.draw([z],{},false,'');let n=0,t=99;for(let i=0;i<b.length;i++)if(b[i]){n++;t=Math.min(t,i>>7)}return[n,t]})"); assert all(n>10 and top>=9 for n,top in lone),lone; assert sum(n for n,_ in lone)==pg.evaluate("OLED.draw(dispA.concat(dispB),{},false,'').reduce((a,b)=>a+b,0)"),'nothing overlaps'
    click(pg,'Bring my layout back'); assert pg.evaluate(PX)==before and s.dispSaved is None; assert not s.js,s.js; s.end(); print('add menu and demo ok')
    # 5g2 moving everything together. Regression: with input history on, a layout as wide as the
    # user's own could only slide one pixel sideways, though the screen had room beside it.
    for hist,room in ((1,15),(0,0)):
        s=Sim(ver='v0.8.0',history=hist); s.dispA={'0':P(5,24,36,23,23,0)}; s.dispB={str(i):P(2,70+16*i,12,8,8,1<<i) for i in range(4)}; s.dispB['3']['parameters']['x1']=118; s.dispB['4']=P(3,60,54,68,62,1,1)
        pg=br.new_page(viewport={'width':1240,'height':900}); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.goto(s.url); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000); click(pg,'Move/resize together')
        G="()=>dispA.concat(dispB).map(z=>[z.x1,z.y1,z.x2,z.y2])"; g0=pg.evaluate(G)
        def pull(dx,dy=0):
            r=pg.locator('.dispgroupbox').bounding_box(); x,y=r['x']+r['width']/2,r['y']+r['height']/2; pg.mouse.move(x,y); pg.mouse.down(); pg.mouse.move(x+dx,y+dy,steps=8); pg.mouse.up()
        pull(300); g1=pg.evaluate(G); d=g1[0][0]-g0[0][0]; assert (d>=room if hist else d<=2),(hist,d); assert all(b[0]-a[0]==d for a,b in zip(g0,g1)),'moves as one'
        f=pg.evaluate("()=>{const b=OLED.draw(dispA.concat(dispB),{},!!S.display.history);let m=0;for(let y=0;y<64;y++)for(let x=0;x<128;x++)if(b[y*128+x])m=Math.max(m,x);return m}"); assert f<=127 and (not hist or f>=124),f
        n=pg.locator('#dispTight').inner_text(); assert ('up or down' in n and 'input history' in n) if hist else 'in any direction' in n,n
        pull(-600); g2=pg.evaluate(G); assert len({b[0]-a[0] for a,b in zip(g0,g2)})==1 and min(z[0] for z in g2)>=0,'keeps its shape at the left edge'
        h=pg.locator('.dispgrouphandle').bounding_box(); r=pg.locator('.dispgroupbox').bounding_box(); pg.mouse.move(h['x']+h['width']/2,h['y']+h['height']/2); pg.mouse.down(); pg.mouse.move(r['x']+r['width']*.75,r['y']+r['height']*.75,steps=6); pg.mouse.up(); assert pg.locator('#dispTight').count()==0; g3=pg.evaluate(G); pull(200); assert pg.evaluate(G)[0][0]-g3[0][0]>=8; g4=pg.evaluate(G); pull(0,-300); up=pg.evaluate(G); pull(0,600); dn=pg.evaluate(G); assert up[0][1]<=g4[0][1] and dn[0][1]-up[0][1]>=10,(up[0],dn[0]); assert len({b[1]-a[1] for a,b in zip(up,dn)})==1
        pg.screenshot(path=shots+f'/group{hist}.png'); assert not s.js,s.js; s.end()
    print('move together sideways ok')
    # 5g3 input history can be turned on and off here, and a save never changes it by accident
    s=Sim(ver='v0.8.0',history=1); s.dispA={'0':P(5,24,36,20,20,0)}; s.dispB={'0':P(2,100,30,8,8,1)}
    pg=br.new_page(viewport={'width':1240,'height':900}); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.goto(s.url); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000)
    HV="()=>[S.display.history,dispHist(),dispHistory.checked]"; big="()=>Array.from(OLED.draw(dispA.concat(dispB),{},%s,S.display.header||''))"
    assert pg.evaluate(HV)==[True]*3 and 'Input history is on' in pg.inner_text('#dispCount')
    click(pg,'Save to controller'); pg.locator('#dispMsg').wait_for(timeout=10000); time.sleep(.5); assert s.dispSaved['inputHistoryEnabled']==1 and pg.evaluate(HV)==[True]*3 and pg.evaluate(PX)==pg.evaluate(big%'true'),'saving must not lose it'
    click(pg,'Move/resize together'); r=pg.locator('.dispgroupbox').bounding_box(); pg.mouse.move(r['x']+r['width']/2,r['y']+r['height']/2); pg.mouse.down(); pg.mouse.move(r['x']+900,r['y']+r['height']/2,steps=6); pg.mouse.up(); assert pg.evaluate('dispBBox(dispA.concat(dispB)).maxX')>130
    pg.screenshot(path=shots+'/hist_on.png'); pg.locator('#dispHistory').uncheck(); assert pg.evaluate('dispBBox(dispA.concat(dispB)).maxX')<=128 and pg.evaluate(PX)==pg.evaluate(big%'false') and s.o['history']==1,'only the preview changes until Save'
    click(pg,'Done moving/resizing'); click(pg,'Save to controller'); pg.wait_for_function('S.display.history===false',timeout=10000); assert s.dispSaved['inputHistoryEnabled'] is False and pg.evaluate(HV)==[False]*3; pg.screenshot(path=shots+'/hist_off.png')
    pg.locator('#dispHistory').check(); click(pg,'Save to controller'); pg.wait_for_function('S.display.history===true',timeout=10000); assert s.dispSaved['inputHistoryLength']==21
    # changed in the configurator instead: this tab follows, and keeps unsaved work
    add(pg,'Pill'); n=pg.evaluate('dispA.length+dispB.length'); s.o['history']=False; pg.evaluate("fetch('/api/setGamepadOptions',{method:'POST',body:'{}'})"); pg.wait_for_function('S.display.history===false',timeout=10000); time.sleep(.3); assert pg.evaluate(HV)==[False]*3 and pg.evaluate('dispA.length+dispB.length')==n and pg.evaluate(PX)==pg.evaluate(big%'false')
    # no buttons at all: never an empty side, which the firmware would fill with its defaults again
    pg.evaluate('()=>{dispA=[];dispB=[];renderDisp()}'); click(pg,'Save to controller'); time.sleep(1.5); assert [base64.b64decode(s.dispSaved[k]) for k in('customLayoutA','customLayoutB')]==[bytes([8,200,100]+[0]*9)]*2 and sum(pg.evaluate("()=>Array.from(OLED.draw(dispA.concat(dispB),{},false,''))"))==0
    Z=lambda:{'0':{'elementType':8,'parameters':dict(x1=200,y1=100,x2=0,y2=0,stroke=0,fill=0,value=0,shape=0,angleStart=0,angleEnd=0,closed=0)}}; s.dispA,s.dispB=Z(),Z(); add(pg,'Circle'); click(pg,'Reload from controller'); pg.wait_for_function('dispA.length+dispB.length==0&&!dispStage.hidden',timeout=10000); add(pg,'Square'); assert pg.inner_text('#dispCount').startswith('1 of 48')
    assert not s.js,s.js; s.end(); print('input history switch ok')
    # 5h Try it out: the keyboard, then the real controller after it is replugged to play
    s=Sim(ver='v0.8.0'); s.dispA={'0':P(3,30,30,8,8,1),'1':P(5,60,30,10,10,2)}; s.dispB={'0':P(2,100,30,8,8,1)}
    pg=br.new_page(viewport={'width':1240,'height':900}); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.add_init_script("window.PAD=[];navigator.getGamepads=()=>PAD"); pg.goto(s.url); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000)
    pg.keyboard.press('w'); assert pg.evaluate('dispHeld.size')==0; click(pg,'Try it out'); pg.keyboard.down('w'); pg.keyboard.down('j'); b=pg.evaluate(PX); assert at(b,30,30) and at(b,100,30); assert pg.inner_text('#dispPressed')=='Up, B1'; pg.screenshot(path=shots+'/keys.png'); pg.keyboard.up('w'); pg.keyboard.up('j'); assert not at(pg.evaluate(PX),30,30)
    click(pg,'Back to editing'); add(pg,'Pill'); assert pg.locator('.dispshape').count()==4
    s.mode='off'; pg.locator('#dispAway').wait_for(timeout=30000); assert pg.locator('.dispshape').count()==4,'unsaved work survives a replug'; assert pg.locator('#dispSave').is_disabled(); click(pg,'Try it out')
    pg.evaluate("()=>{window.mk=(on,ax=[0,0,0,0],m='standard')=>[{connected:true,mapping:m,axes:ax,buttons:Array.from({length:18},(_,i)=>({pressed:on.includes(i),value:+on.includes(i)}))}];PAD=mk([])}"); pg.locator('#dispProps',has_text='Your controller is connected').wait_for(timeout=5000)
    pg.evaluate('PAD=mk([0,12],[1,0,0,0])'); pg.wait_for_timeout(300); b=pg.evaluate(PX); assert at(b,30,30) and at(b,100,30) and at(b,75,30); pg.screenshot(path=shots+'/pad.png'); pg.evaluate('PAD=mk([])'); pg.wait_for_timeout(300); assert not at(pg.evaluate(PX),100,30)
    pg.evaluate("PAD=mk([0],[0,0,0,0],'')"); pg.locator('#dispProps',has_text='Switch it to XInput').wait_for(timeout=5000); assert not at(pg.evaluate(PX),100,30)
    click(pg,'Back to editing'); s.mode='web'; pg.locator('#dispAway').wait_for(state='hidden',timeout=20000); assert pg.locator('.dispshape').count()==4; click(pg,'Save to controller'); pg.locator('#dispMsg').wait_for(timeout=10000); assert s.dispSaved; assert not s.js,s.js; s.end(); print('keyboard and real controller ok')
    # 5i help connecting: the rescue file, a refused one, a frozen controller against an unplugged one
    s,pg=start(ver='v0.8.0'); H2(pg,'Plug in'); pg.locator('#trbl summary').click(); assert pg.locator('[data-do=rescue]').count()==0; s.boot(); H2(pg,"That's flash mode"); assert s.rescued==0; b=pg.locator('[data-do=rescue]'); b.wait_for(timeout=5000); assert pg.locator('#trbl code').inner_text()==hashlib.sha256(s.resc).hexdigest(); pg.screenshot(path=shots+'/rescue.png'); b.click(); pg.wait_for_function("S.board",timeout=30000); assert s.rescued==1 and s.written is None and not s.js,s.js; s.end(); print('rescue ok')
    s,pg=start(); H2(pg,'Plug in'); pg.locator('#trbl').wait_for(); pg.wait_for_timeout(1500); assert pg.locator('#beta').is_hidden() and pg.locator('#nd').is_hidden(); s.mode='web'; H2(pg,'An update'); assert pg.locator('#beta').is_visible() and pg.locator('#nd').is_visible(); s.mode='off'; H2(pg,'Plug in'); assert pg.locator('#beta').is_hidden() and pg.locator('#nd').is_hidden(); s.end(); print('connect screen is bare ok')
    s,pg=start(resc=uf2(n=20,base=0x10000000)); s.boot(); H2(pg,"That's flash mode"); pg.locator('#trbl summary').click(); pg.locator('[data-do=rescue]').click(); pg.locator('#err',has_text='storage').wait_for(timeout=10000); assert not os.path.exists(s.d+'/F/firmware.uf2'); s.end(); print('bad rescue file refused ok')
    s,pg=start(ver='v0.8.0'); s.mode='web'; H2(pg,'up to date'); open(s.d+'/net','w').close(); s.mode='off'; pg.locator('.warn',has_text='stopped answering').wait_for(timeout=40000); pg.screenshot(path=shots+'/stalled.png'); s.mode='web'; H2(pg,'up to date'); assert pg.locator('.warn',has_text='stopped answering').count()==0
    os.remove(s.d+'/net'); s.mode='off'; H2(pg,'Plug in'); time.sleep(16); assert pg.locator('.warn',has_text='stopped answering').count()==0,'unplugging is not a freeze'; s.end(); print('frozen vs unplugged ok')
    s,pg=start(board='Generic'); s.mode='web'; H2(pg,'An update'); pg.select_option('#model','Haute42COSMOXM16'); click(pg,'Back up and update'); H2(pg,'ready'); pg.locator('.warn',has_text='your controller says it is Generic').wait_for(); assert not pg.locator('#clean').is_checked(),'the choice stays with the person'; s.end()
    s,pg=start(board='Haute42COSMOX'); s.mode='web'; H2(pg,'An update'); pg.select_option('#model','Haute42COSMOXM16'); click(pg,'Back up and update'); H2(pg,'ready'); assert 'your controller says' not in pg.inner_text('#main'); s.end(); print('wrong model warning ok')
    # 5j "not your controller?": the wrong model's firmware is on it, so it reports the wrong name
    s,pg=start(board='Pico',nuke=1); s.mode='web'; H2(pg,'An update'); pg.locator('#otherOpen').click(); H2(pg,'Choose your real controller'); assert pg.locator('#otherGo').is_disabled(); assert 'Pico' not in pg.locator('#otherModel option').all_inner_texts(); pg.select_option('#otherModel','Haute42COSMOXM16'); pg.screenshot(path=shots+'/other.png'); pg.locator('#otherGo').click(); H2(pg,'ready'); t=pg.inner_text('#main'); assert 'your controller says it is Pico' in t and not pg.locator('#clean').is_checked(),t
    assert not os.path.exists(s.home+'/Documents/GP2040-CE Backups/model-choice.json'),'a one-off choice is not remembered'
    pg.locator('#clean').check(); click(pg,'Erase and install'); H2(pg,'Clean install written',60000); assert s.got=='Haute42COSMOXM16' and s.written==s.new and b'Haute42COSMOXM16\0' in s.written; s.mode='web'; H2(pg,'Clean install finished'); t=pg.inner_text('#main'); assert 'Confirmed' in t and 'Set this one up fresh' in t and pg.locator('#cleanRestore').count()==0,t; assert not s.js,s.js; s.end(); print('wrong model fixed ok')
    s,pg=start(board='Pico'); s.mode='web'; H2(pg,'An update'); pg.locator('#otherOpen').click(); pg.locator('#otherNo').click(); H2(pg,'An update'); click(pg,'Back up and update'); H2(pg,'ready'); assert s.got=='Pico' and 'too old' not in pg.inner_text('#main'); s.end()
    # the file's own board name has to agree with its file name
    s,pg=start(board='Pico',fwname='Haute42COSMOXC16'); s.mode='web'; H2(pg,'An update'); click(pg,'Back up and update'); pg.locator('#err',has_text='inside it says it is for Haute42COSMOXC16').wait_for(timeout=20000); assert s.written is None and s.mode=='web'; s.end(); print('mislabeled firmware refused ok')
    s,pg=start(board='Pico',noname=1); s.mode='web'; H2(pg,'An update'); click(pg,'Back up and update'); H2(pg,'ready'); assert 'too old to carry a board name' in pg.inner_text('#main'); s.end()
    s,pg=start(board='Pico',stays='Haute42COSMOXC16'); s.mode='web'; H2(pg,'An update'); click(pg,'Back up and update'); H2(pg,'ready'); click(pg,'Update now'); H2(pg,'Firmware written'); s.mode='web'; H2(pg,'Check your controller'); assert 'says it is Haute42COSMOXC16' in pg.inner_text('#main'); s.end(); print('board name checked before and after ok')
    # 6 restore just the screen layout straight from a backup, bypassing the configurator's
    # own restore page (whose shape it can't rely on - see runRestore)
    s,pg=start(ver='v0.8.0'); s.mode='web'; H2(pg,'up to date')
    pg.locator('#ts').click(); click(pg,'Back up now'); pg.locator('.note.good',has_text='Backup saved').wait_for(timeout=10000)
    pg.locator('.list li').first.wait_for(timeout=10000)
    click(pg,'Screen layout only'); click(pg,'Yes, screen layout only')
    pg.locator('.note.good',has_text='Screen layout restored').wait_for(timeout=10000)
    assert s.dispSaved['splashDuration']==3000 and s.dispSaved['displaySaverTimeout']==120000, s.dispSaved
    pg.screenshot(path=shots+'/disp3.png'); assert not s.js,s.js; s.end(); print('restore screen layout only ok')
    # 6a only the plugged-in controller's backups, the rest behind a link
    home=tempfile.mkdtemp(); s,pg=start(ver='v0.8.0',home=home); s.mode='web'; H2(pg,'up to date'); pg.locator('#ts').click(); click(pg,'Back up now'); pg.locator('.note.good',has_text='Backup saved').wait_for(timeout=10000); pg.locator('.list li').first.wait_for(); assert pg.locator('.list li').count()==1 and pg.locator('#bkAll').count()==0; s.end()
    s,pg=start(ver='v0.8.0',board='Haute42COSMOXM16',home=home); pg.locator('#ts').click(); pg.locator('.list li').first.wait_for(timeout=10000); assert pg.locator('.list li').count()==1,'nothing seen yet: all of them'
    s.mode='web'; pg.locator('#main',has_text='No backups of this controller yet').wait_for(timeout=20000); assert pg.locator('.list li').count()==0
    click(pg,'Back up now'); pg.locator('.note.good',has_text='Backup saved').wait_for(timeout=10000); pg.locator('.list li').first.wait_for(); assert pg.locator('.list li').count()==1 and 'Haute42COSMOXM16' in pg.inner_text('.list')
    pg.locator('#bkAll',has_text='Show 1 from other').click(); assert pg.locator('.list li').count()==2; o=pg.locator('.list').nth(1); assert 'Pico' in o.inner_text() and o.get_by_role('button',name='Restore',exact=True).is_disabled(); pg.screenshot(path=shots+'/bkall.png')
    o.get_by_role('button',name='Delete',exact=True).click(); click(pg,'Yes, delete it'); pg.wait_for_function("document.querySelectorAll('.list li').length==1",timeout=10000); assert pg.locator('#bkAll').count()==0
    s.mode='off'; pg.locator('.warn',has_text='hold Start').wait_for(timeout=30000); assert pg.locator('.list li').count()==1; assert not s.js,s.js; s.end(); print('only my backups ok')
    # 6b the preview shown before restoring a backup's screen layout: a saved custom layout, a
    # built-in layout saved by this version, and an older backup that only has the layout's name
    s=Sim(ver='v0.8.0',history=1); s.dispA={'0':P(5,17,37,10,10,0)}; s.dispB={'0':P(2,90,30,9,9,1),'1':P(2,104,44,118,56,2,5)}
    pg=br.new_page(viewport={'width':1240,'height':900}); s.js=[]; pg.on('pageerror',lambda e:s.js.append(str(e))); pg.goto(s.url); s.mode='web'; H2(pg,'up to date'); pg.locator('#td').click(); pg.locator('#dispStage').wait_for(timeout=10000); want=pg.evaluate(PX)
    pg.locator('#ts').click(); click(pg,'Back up now'); pg.locator('.note.good',has_text='Backup saved').wait_for(timeout=10000)
    BP="()=>{const c=document.querySelector('.bkprev').getContext('2d').getImageData(0,0,128,64).data;return Array.from({length:8192},(_,i)=>c[i*4]?1:0)}"
    root=s.home+'/Documents/GP2040-CE Backups/'; b0=[x for x in os.listdir(root) if os.path.isdir(root+x)][0]; f0=root+b0+'/settings.gp2040'
    n=len(s.dispCalls); click(pg,'Screen layout only'); pg.locator('.bkprev').wait_for(timeout=5000); assert pg.evaluate(BP)==want and sum(want)>100,'built-in layout preview'; pg.screenshot(path=shots+'/v2backup.png'); click(pg,'No'); assert len(s.dispCalls)==n,'a preview must not touch the controller'
    pk=lambda es:base64.b64encode(b''.join(bytes([e['elementType'],p['x1'],p['y1'],p['x2'],p['y2'],p['stroke']|p['fill']<<1|p['shape']<<3,p['value'],0,0,0,0,0]) for e in es for p in [e['parameters']])).decode()
    j=json.load(open(f0)); os.remove(root+b0+'/screen-layout.json'); json.dump(j,open(f0,'w'))
    pg.goto(s.url); H2(pg,'up to date'); pg.locator('#ts').click(); click(pg,'Screen layout only'); pg.locator('.bkmsg',has_text='built-in layout').wait_for(timeout=5000); assert pg.locator('.bkprev').is_hidden(); assert pg.get_by_role('button',name='Yes, screen layout only',exact=True).is_enabled()
    j['display'].update(buttonLayout=42,buttonLayoutRight=48,customLayoutA=pk(s.dispA.values()),customLayoutB=pk(s.dispB.values())); json.dump(j,open(f0,'w'))
    pg.goto(s.url); H2(pg,'up to date'); pg.locator('#ts').click(); click(pg,'Screen layout only'); pg.locator('.bkprev').wait_for(timeout=5000); assert pg.evaluate(BP)==want,'custom layout preview'
    click(pg,'Yes, screen layout only'); pg.locator('.note.good',has_text='Screen layout restored').wait_for(timeout=10000); assert s.dispSaved['buttonLayout']==42
    assert not s.js,s.js; s.end(); print('backup layout preview ok')
    # 7 "skip the safety backup" checkbox on Restore: checking it means no extra backup
    # gets made before the (iframe-automation-driven, and in this harness unreachable)
    # restore attempt even starts
    s,pg=start(ver='v0.8.0'); s.mode='web'; H2(pg,'up to date')
    pg.locator('#ts').click(); click(pg,'Back up now'); pg.locator('.note.good',has_text='Backup saved').wait_for(timeout=10000)
    bdir=s.home+'/Documents/GP2040-CE Backups'; before=len([x for x in os.listdir(bdir) if os.path.isdir(os.path.join(bdir,x))])
    click(pg,'Restore'); pg.locator('#skipBackup').check(); click(pg,'Yes, restore')
    pg.locator('h2',has_text='Restoring your settings').wait_for(timeout=5000)
    time.sleep(1.5); after=len([x for x in os.listdir(bdir) if os.path.isdir(os.path.join(bdir,x))])
    assert after==before,(before,after); assert not s.js,s.js; s.end(); print('skip backup checkbox ok')
    # 7a the log file: a full restore, start to finish, and one that gets stuck, are both spelled out;
    # window errors and refused changes are in there; the user's own folder name is not
    s,pg=start(ver='v0.8.0',backuppage=1,gpcode=400); logf=s.home+'/Documents/GP2040-CE Backups/updater-log.txt'; s.mode='web'; H2(pg,'up to date'); pg.locator('#ts').click(); click(pg,'Back up now'); pg.locator('.note.good',has_text='Backup saved').wait_for(timeout=10000); s.pins['pin02']={'action':14}
    click(pg,'Restore'); pg.locator('#skipBackup').check(); click(pg,'Yes, restore'); pg.locator('.note.good',has_text='Restored').wait_for(timeout=40000); assert s.pins['pin02']['action']==2
    pg.evaluate("setTimeout(()=>{throw new Error('made up problem')},0)"); time.sleep(.5); lg=open(logf).read()
    for x in ['---- GP2040-CE Toolkit started','You chose: back up','You chose: restore a backup: 20','Sent /api/setPinMappings, the controller answered 200','Sent /api/setGamepadOptions, the controller answered 400','refused part of it','Window problem: Uncaught Error: made up problem']: assert x in lg,(x,lg)
    assert s.home not in lg and '~/Documents' in lg,lg
    pg.locator('summary',has_text='Activity log').click(); click(pg,'Show the log file'); pg.screenshot(path=shots+'/v2log.png'); time.sleep(.5); assert any('FOLDER' in x for x in s.err); home=s.home; s.js.clear(); s.end()
    open(logf,'w').write('old line\n'*200000); s,pg=start(home=home,ver='v0.8.0'); s.mode='web'; H2(pg,'up to date'); lg=open(logf).read(); assert len(lg)<600000 and lg.startswith('old line\n') and '---- GP2040' in lg,len(lg)
    pg.locator('#ts').click(); click(pg,'Restore'); pg.locator('#skipBackup').check(); click(pg,'Yes, restore'); pg.locator('#err',has_text='could not load the backup').wait_for(timeout=95000); assert 'got stuck: waiting for the file box' in open(logf).read(),open(logf).read()[-800:]; s.end(); print('log file ok')
    # 7a2 a restore ends as a full match: the USB ID the restore page zeroes is put back, and any
    # setting that really is different is named in the log
    s,pg=start(ver='v0.8.0',backuppage=1); logf=s.home+'/Documents/GP2040-CE Backups/updater-log.txt'; s.mode='web'; H2(pg,'up to date'); pg.locator('#ts').click(); click(pg,'Back up now'); pg.locator('.note.good',has_text='Backup saved').wait_for(timeout=10000); s.gp['dpadMode']=2
    click(pg,'Restore'); pg.locator('#skipBackup').check(); click(pg,'Yes, restore'); pg.locator('.note.good',has_text='Restored. I checked').wait_for(timeout=40000); assert s.gp=={'dpadMode':0,'inputMode':1,'usbVendorID':'10C4','usbProductID':'82C0'} and s.gpsets==2,(s.gp,s.gpsets); assert 'Put the USB ID back' in open(logf).read()
    s.pins['pin03']={'action':7,'customButtonMask':0}; s.locked=1; pg.locator('#ts').click(); click(pg,'Restore'); pg.locator('#skipBackup').check(); click(pg,'Yes, restore'); pg.locator('.note.good',has_text='check these: button layout').wait_for(timeout=40000); assert 'Different after the restore: button layout, pin03' in open(logf).read(); assert not s.js,s.js; s.end(); print('restore is a full match ok')
    # 7a3 the everyday restore, with the safety backup left on: the backup must not freeze the controller
    s,pg=start(ver='v0.8.0',backuppage=1); s.mode='web'; H2(pg,'up to date'); pg.locator('#ts').click(); click(pg,'Back up now'); pg.locator('.note.good',has_text='Backup saved').wait_for(timeout=10000); s.pins['pin02']={'action':14}; time.sleep(1.1)
    click(pg,'Restore'); assert not pg.locator('#skipBackup').is_checked(); click(pg,'Yes, restore'); pg.locator('.note.good',has_text='Restored. I checked').wait_for(timeout=40000); assert s.pins['pin02']['action']==2 and not s.frozen; assert len([x for x in os.listdir(s.home+'/Documents/GP2040-CE Backups') if x[:2]=='20'])==2; assert not s.js,s.js; s.end(); print('restore after a safety backup ok')
    # 7b deleting a backup: asks for confirmation, then actually removes it from disk, and
    # works even with no controller connected (it's disk housekeeping, not a board action)
    s,pg=start(ver='v0.8.0'); s.mode='web'; H2(pg,'up to date')
    pg.locator('#ts').click(); click(pg,'Back up now'); pg.locator('.note.good',has_text='Backup saved').wait_for(timeout=10000)
    bdir=s.home+'/Documents/GP2040-CE Backups'; before=[x for x in os.listdir(bdir) if os.path.isdir(os.path.join(bdir,x))]
    assert len(before)==1,before
    s.mode='off'; pg.locator('.note.warn',has_text='hold Start').wait_for(timeout=10000)
    click(pg,'Delete'); click(pg,'Yes, delete it')
    pg.locator('.list li').wait_for(state='detached',timeout=10000)
    after=[x for x in os.listdir(bdir) if os.path.isdir(os.path.join(bdir,x))]
    assert after==[],after; assert not s.js,s.js; s.end(); print('delete backup ok')
    s,pg=start();
    import urllib.request,urllib.error
    try: urllib.request.urlopen(s.url.split('_app')[0]+'api/getConfig'); print('OPEN!')
    except urllib.error.HTTPError as e: print('no key ->',e.code)
    s.end(); br.close()
