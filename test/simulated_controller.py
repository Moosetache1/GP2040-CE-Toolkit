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
        s.new=o.get('fw',uf2(seed=3)); s.oldfw=uf2(seed=5); me=s
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(*a):pass
            def out(h,b,c=200):
                h.send_response(c);h.send_header('Content-Length',str(len(b)));h.end_headers();h.wfile.write(b)
            def do_POST(h):
                b=json.loads(h.rfile.read(int(h.headers['Content-Length'])))
                if h.path=='/api/setPinMappings': me.pins.update(b); return h.out(b'{"ok":"saved"}')
                if h.path=='/api/setDisplayOptions':
                    me.dispSaved=b; me.dispCalls.append(b)
                    if 'buttonLayout' in b: me.dispLayout['buttonLayout']=b['buttonLayout']
                    if 'buttonLayoutRight' in b: me.dispLayout['buttonLayoutRight']=b['buttonLayoutRight']
                    return h.out(b'{"success":true}')
                if h.path=='/api/reboot' and me.mode=='web': h.out(b'{"success":true}'); assert b=={'bootMode':2}; me.noreboot or threading.Timer(.6,me.boot).start(); me.setmode('off')
            def do_GET(h):
                p=h.path
                if p.startswith('/rel'):
                    B=lambda t,bs,f:[{'name':f'GP2040-CE_{t}_{x}.uf2','browser_download_url':f'http://127.0.0.1:{me.port}/dl/{f}','size':len(getattr(me,f)),'digest':'sha256:'+(me.o.get('digest') or hashlib.sha256(getattr(me,f)).hexdigest())} for x in bs]
                    return h.out(json.dumps([
                     {'tag_name':'v0.9.0-Beta1','prerelease':True,'body':'beta','published_at':'2026-12-23T01:00:00Z','assets':B('0.9.0-Beta1',['Pico'],'new')},
                     {'tag_name':'v0.8.0','prerelease':False,'body':'Big release <b>notes</b>','published_at':'2026-12-23T04:20:00Z','assets':B('0.8.0',['Pico','Haute42COSMOXM16','Haute42COSMOXC16'],'new')},
                     {'tag_name':'v0.7.12','prerelease':False,'body':'old','published_at':'2025-11-10T00:00:00Z','assets':B('0.7.12',['Pico','Haute42COSMOX'],'oldfw')}]).encode())
                if p.startswith('/dl/'): return h.out(getattr(me,p[4:]))
                if me.mode!='web': return h.out(b'',503)
                if not p.startswith('/api/'):
                    me.hits=getattr(me,'hits',[])+[(p,h.headers.get('Cookie'),h.headers.get('Host'))]
                    if p.startswith('/assets/'): return h.out(b"document.documentElement.setAttribute('data-bs-theme',localStorage.savedColorScheme||'light');fetch('/api/getFirmwareVersion').then(r=>r.json()).then(j=>{ver.textContent=j.version+' '+location.pathname})")
                    # Mirrors the real configurator's shape, found by inspecting a live board: "Display
                    # Configuration" isn't a plain nav link - it's inside a "Configuration" dropdown that
                    # isn't even in the page until its toggle is clicked (a real bug this caught: a dead
                    # giveaway, "Backups & Layouts" - this app's own injected nav link - contains the word
                    # "Layout" too, and sits in the nav before the dropdown's real "Display Configuration"
                    # entry, so a naive text search clicks the wrong thing first).
                    return h.out(b'<!doctype html><style>body{margin:0;font-family:sans-serif}nav{height:58px;display:flex;align-items:center;gap:20px;padding:0 12px;box-shadow:0 1px 2px #0002}a{color:#333;text-decoration:none}</style><nav class="navbar"><b>STAND-IN CONFIGURATOR</b><div class="nav-menu"><a class="nav-link" href="/settings">Settings</a> <a class="nav-link" href="#" onclick="document.getElementById(\'cfgdd\').hidden=false;return false">Configuration</a></div></nav><div id="cfgdd" hidden><a href="/display-config" onclick="document.getElementById(\'dispcfg\').hidden=false;return false">Display Configuration</a></div><h1 id="ver" style="padding:20px">...</h1><a id="get" target="_blank" href="https://github.com/OpenStickCommunity/GP2040-CE/releases/download/v0.8.0/x.uf2">Get Update</a><button id="save" onclick="fetch(`/api/setPinMappings`,{method:`POST`,body:JSON.stringify({pin02:{action:9}})}).then(r=>r.json()).then(j=>{save.textContent=j.ok})">Save</button><div id="dispcfg" hidden><a role="tab" href="#" onclick="document.getElementById(\'layoutopts\').hidden=false;return false">Layout Options</a><div id="layoutopts" hidden><select name="buttonLayout"><option value="0">Stick</option><option value="3">Twinstick</option><option value="42">Custom</option></select><select name="buttonLayoutRight"><option value="0">Arcade</option><option value="4">Noir 8</option><option value="48">Custom</option></select></div></div><script src="/assets/index-abc.js"></script>')
                dispOpts={'splashDuration':3000,'displaySaverTimeout':120000,**me.dispLayout}
                if me.ver>='v0.8.0': dispOpts['customLayoutA']='';dispOpts['customLayoutB']=''
                r={'/api/getFirmwareVersion':{'version':me.ver,'boardConfig':me.board,'boardConfigLabel':'Test '+me.board},'/api/getGamepadOptions':{'dpadMode':0,'inputMode':1},'/api/getPinMappings':me.pins,'/api/getProfileOptions':{'alternativePinMappings':[{'pin02':1}]},'/api/getDisplayOptions':dispOpts,'/api/getButtonLayouts':{'displayLayouts':{'buttonLayoutId':0,'buttonLayout':me.dispA,'buttonLayoutRightId':0,'buttonLayoutRight':me.dispB}},'/api/getKeyMappings':{'Up':82},'/api/getLedOptions':{'pledColor':255},'/api/getCustomTheme':{'enabled':True,'Up':{'u':255,'d':65280}},'/api/getAddonsOptions':{'turboLedColor':1,'keyboardHostMap':{'Up':5}},'/api/getConfig':{'boardVersion':me.ver}}.get(p)
                if r is None or p in me.o.get('broken',[]): return h.out(b'<html>',404)
                h.out(json.dumps(r).encode())
        s.noreboot=o.get('noreboot',False)
        s.srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),H); s.port=s.srv.server_port; threading.Thread(target=s.srv.serve_forever,daemon=True).start()
        s.home=o.get('home') or tempfile.mkdtemp()
        if not os.path.isdir(s.home+'/Documents'): os.mkdir(s.home+'/Documents')
        s.p=subprocess.Popen(['/tmp/upd'],env={**os.environ,'HOME':s.home,'TEST_BOARD':f'http://127.0.0.1:{s.port}','TEST_RELEASES':f'http://127.0.0.1:{s.port}/rel','TEST_DRIVES':s.d},stderr=subprocess.PIPE,text=True)
        s.url=s.p.stderr.readline().split()[1]; s.err=[]; threading.Thread(target=lambda:s.err.extend(s.p.stderr),daemon=True).start()
    def setmode(s,m): s.mode=m
    def boot(s):
        r=s.d+'/F'; os.mkdir(r); s.mode='boot'
        open(r+'/INFO_UF2.TXT','w').write(f'UF2 Bootloader v3.0\nModel: Raspberry Pi RP2\nBoard-ID: {s.chip}\n')
        def w():
            f=r+'/firmware.uf2'; t=time.time()
            while time.time()-t<60:
                if os.path.exists(f) and os.path.getsize(f)==len(s.new): time.sleep(.5); s.written=open(f,'rb').read(); shutil.rmtree(r); s.mode='off'; s.ver='v0.8.0'; return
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
    def click(pg,t): pg.get_by_role('button',name=t,exact=True).click()
    # 0 combined configurator
    s,pg=start(); H2(pg,'Plug in'); s.mode='web'; f=pg.frame_locator('#cfg'); f.locator('#ver',has_text='v0.7.12').wait_for(timeout=20000); f.locator('#fw-updates',has_text='New').wait_for(); assert pg.locator('#bar').is_hidden(); pg.screenshot(path=shots+'/c1.png')
    f.locator('#save').click(); f.locator('#save',has_text='saved').wait_for(); assert s.pins['pin02']=={'action':9}; assert all(c is None and 'gp2040' not in (h or '') for _,c,h in s.hits),s.hits
    f.locator('.nav-link',has_text='Settings').click(); f.locator('#ver',has_text='/settings').wait_for(); f.locator('#fw-updates').wait_for()
    f.locator('#get').click(); H2(pg,'An update'); pg.screenshot(path=shots+'/c2.png'); click(pg,'Back up only'); pg.locator('.good',has_text='Backup saved').wait_for(); pg.screenshot(path=shots+'/c3.png'); assert s.written is None and s.mode=='web'
    pg.locator('#tc').click(); f.locator('#ver',has_text='/settings').wait_for(); s.mode='off'; H2(pg,'Plug in'); s.mode='web'; f.locator('#ver',has_text='v0.7.12').wait_for(timeout=20000)
    pg.evaluate("localStorage.savedColorScheme='dark'"); s.mode='off'; H2(pg,'Plug in'); time.sleep(1); pg.screenshot(path=shots+'/c4.png'); assert not s.js,s.js; s.end(); print('configurator ok')
    # 1 happy path
    s,pg=start(); H2(pg,'Plug in'); pg.screenshot(path=shots+'/1.png'); s.mode='web'; H2(pg,'An update is available'); pg.screenshot(path=shots+'/2.png'); click(pg,'Back up and update'); H2(pg,'ready to update'); pg.screenshot(path=shots+'/3.png'); assert s.written is None
    click(pg,'Update now'); H2(pg,'Firmware written'); assert s.written==s.new; pg.screenshot(path=shots+'/4.png'); s.mode='web'; H2(pg,'Update confirmed'); t=pg.inner_text('#main'); assert 'same as before' in t,t; pg.screenshot(path=shots+'/5.png')
    b=[os.path.join(r,f) for r,_,fs in os.walk(s.home) for f in fs]; print([x.split('Backups/')[1] for x in b]); g=json.load(open([x for x in b if x.endswith('.gp2040')][0])); assert g['led']['pledColor']=='#0000ff' and g['keyboard']=={'Up':{'key':82}} and g['display']['splashDuration']==3 and g['ledTheme']['customTheme']['Up']['pressed']=='#00ff00'; assert not s.js,s.js
    s.end(); print('happy ok')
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
    click(pg,'Add a button'); assert pg.locator('.dispshape').count()==3
    click(pg,'Save to controller'); pg.locator('.note.good').wait_for(timeout=10000)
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
    assert not s.js,s.js; s.end(); print('display preset ok')
    # 6 restore just the screen layout straight from a backup, bypassing the configurator's
    # own restore page (whose shape it can't rely on - see runRestore)
    s,pg=start(ver='v0.8.0'); s.mode='web'; H2(pg,'up to date')
    pg.locator('#ts').click(); click(pg,'Back up now'); pg.locator('.note.good',has_text='Backup saved').wait_for(timeout=10000)
    pg.locator('.list li').first.wait_for(timeout=10000)
    click(pg,'Screen layout only'); click(pg,'Yes, screen layout only')
    pg.locator('.note.good',has_text='Screen layout restored').wait_for(timeout=10000)
    assert s.dispSaved['splashDuration']==3000 and s.dispSaved['displaySaverTimeout']==120000, s.dispSaved
    pg.screenshot(path=shots+'/disp3.png'); assert not s.js,s.js; s.end(); print('restore screen layout only ok')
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
