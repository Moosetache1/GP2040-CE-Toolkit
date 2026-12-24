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
        s.dispSaved=None
        # LED animation options: 4 profiles, each with a 30-entry (per GPIO pin) static color
        # array for not-pressed and pressed, as /api/getAnimationProtoOptions would report.
        # dataPin<0 means no addressable LED strip is configured at all.
        s.ledDataPin=o.get('ledPin',-1)
        s.anim={'brightness':5,'baseProfileIndex':0,'idletimeout':5,'customColors':[0,16711680],
                'profiles':[{'bEnabled':1 if i==0 else 0,'notPressedStaticColors':[0]*30,'pressedStaticColors':[255]*30,
                             'nonButtonStaticColors':[0]*6,'extNotPressedStaticColors':[0]*4,'extPressedStaticColors':[0]*4,
                             'baseNonPressedEffect':0,'basePressedEffect':0,'baseCaseEffect':0,
                             'buttonPressFadeOutTimeInMs':0,'buttonPressHoldTimeInMs':0,
                             'nonPressedSpecialColor':0,'pressedSpecialColor':0,'caseSpecialColor':0,
                             'bUseCaseLightsInPressedAnimations':0,'bNonPressedSpecialColorIsRainbow':0,
                             'bPressedSpecialColorIsRainbow':0,'bCaseSpecialColorIsRainbow':0,
                             'nonPressedContextParam':0,'pressedContextParam':0,'caseContextParam':0,
                             'baseCycleTime':5,'basePressedCycleTime':5,'baseCaseCycleTime':5} for i in range(4)]}
        s.new=o.get('fw',uf2(seed=3)); s.oldfw=uf2(seed=5); me=s
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(*a):pass
            def out(h,b,c=200):
                h.send_response(c);h.send_header('Content-Length',str(len(b)));h.end_headers();h.wfile.write(b)
            def do_POST(h):
                b=json.loads(h.rfile.read(int(h.headers['Content-Length'])))
                if h.path=='/api/setPinMappings': me.pins.update(b); return h.out(b'{"ok":"saved"}')
                if h.path=='/api/setDisplayOptions': me.dispSaved=b; return h.out(b'{"success":true}')
                if h.path=='/api/setAnimationProtoOptions': me.anim=b['AnimationOptions']; return h.out(b'{"success":true}')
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
                    return h.out(b'<!doctype html><style>body{margin:0;font-family:sans-serif}nav{height:58px;display:flex;align-items:center;gap:20px;padding:0 12px;box-shadow:0 1px 2px #0002}a{color:#333;text-decoration:none}</style><nav class="navbar"><b>STAND-IN CONFIGURATOR</b><div class="nav-menu"><a class="nav-link" href="/settings">Settings</a> </div></nav><h1 id="ver" style="padding:20px">...</h1><a id="get" target="_blank" href="https://github.com/OpenStickCommunity/GP2040-CE/releases/download/v0.8.0/x.uf2">Get Update</a><button id="save" onclick="fetch(`/api/setPinMappings`,{method:`POST`,body:JSON.stringify({pin02:{action:9}})}).then(r=>r.json()).then(j=>{save.textContent=j.ok})">Save</button><script src="/assets/index-abc.js"></script>')
                dispOpts={'splashDuration':3000,'displaySaverTimeout':120000}
                if me.ver>='v0.8.0': dispOpts['customLayoutA']='';dispOpts['customLayoutB']=''
                r={'/api/getFirmwareVersion':{'version':me.ver,'boardConfig':me.board,'boardConfigLabel':'Test '+me.board},'/api/getGamepadOptions':{'dpadMode':0,'inputMode':1},'/api/getPinMappings':me.pins,'/api/getProfileOptions':{'alternativePinMappings':[{'pin02':1}]},'/api/getDisplayOptions':dispOpts,'/api/getButtonLayouts':{'displayLayouts':{'buttonLayoutId':0,'buttonLayout':me.dispA,'buttonLayoutRightId':0,'buttonLayoutRight':me.dispB}},'/api/getKeyMappings':{'Up':82},'/api/getLedOptions':{'pledColor':255,'dataPin':me.ledDataPin},'/api/getCustomTheme':{'enabled':True,'Up':{'u':255,'d':65280}},'/api/getAddonsOptions':{'turboLedColor':1,'keyboardHostMap':{'Up':5}},'/api/getConfig':{'boardVersion':me.ver}}.get(p)
                # getAnimationProtoOptions ("modern" LED config) only exists on v0.8.0+, same
                # firmware-version gating as the OLED custom layout keys above.
                if r is None and p=='/api/getAnimationProtoOptions' and me.ver>='v0.8.0': r={'AnimationOptions':me.anim}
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
    # 6 LED color editor: no data pin configured means nothing to color; with one, colors
    # can be set per button and saved, and switching profiles shows that profile's own colors
    s,pg=start(); s.mode='web'; H2(pg,'An update'); pg.locator('#tl').click(); pg.locator('#main',has_text="doesn't have addressable RGB").wait_for(timeout=10000); pg.screenshot(path=shots+'/led1.png'); s.end(); print('led unsupported ok')
    s,pg=start(ver='v0.8.0',ledPin=10); s.mode='web'; H2(pg,'up to date'); pg.locator('#tl').click(); pg.locator('#ledStage .ledrow').first.wait_for(timeout=10000)
    rows=pg.locator('#ledStage .ledrow'); assert rows.count()==29, rows.count()
    first=rows.first; np=first.locator('input[data-k=np]'); pr=first.locator('input[data-k=p]')
    np.evaluate("el=>{el.value='#ff00aa';el.dispatchEvent(new Event('change',{bubbles:true}))}")
    pr.evaluate("el=>{el.value='#00ff00';el.dispatchEvent(new Event('change',{bubbles:true}))}")
    click(pg,'Save to controller'); pg.locator('.note.good').wait_for(timeout=10000)
    assert s.anim['profiles'][0]['notPressedStaticColors'][1]==0xff00aa, s.anim['profiles'][0]['notPressedStaticColors'][1]
    assert s.anim['profiles'][0]['pressedStaticColors'][1]==0x00ff00
    # profile 1 was untouched and keeps its own (different) colors
    assert s.anim['profiles'][1]['notPressedStaticColors'][1]==0
    pg.select_option('#ledProfile','1'); pg.locator('#ledStage .ledrow').first.wait_for(timeout=10000)
    assert '#000000' in rows.first.locator('input[data-k=np]').input_value()
    pg.screenshot(path=shots+'/led2.png'); assert not s.js,s.js; s.end(); print('led editor ok')
    s,pg=start();
    import urllib.request,urllib.error
    try: urllib.request.urlopen(s.url.split('_app')[0]+'api/getConfig'); print('OPEN!')
    except urllib.error.HTTPError as e: print('no key ->',e.code)
    s.end(); br.close()
