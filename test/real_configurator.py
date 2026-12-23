"""Restore and layouts against the real v0.7.12 configurator. Needs pages taken from a firmware file, and a backup made by the app.
Usage: python3 real_configurator.py PAGES_DIR settings.gp2040"""
import http.server,threading,json,os,sys,tempfile,subprocess,time,copy,mimetypes,shutil,base64
from playwright.sync_api import sync_playwright
PAGES,FILE=sys.argv[1:3]; want=json.load(open(FILE)); I=lambda h:int(h[1:],16)
def raw_of(p):
    p=copy.deepcopy(p); d=p['display']; d['splashDuration']*=1000; d['displaySaverTimeout']*=60000
    km=lambda m:{k:v['key'] for k,v in m.items()}
    p['led']['pledColor']=I(p['led']['pledColor']); p['addons']['turboLedColor']=I(p['addons']['turboLedColor']); p['addons']['keyboardHostMap']=km(p['addons']['keyboardHostMap'])
    t={'enabled':p['ledTheme']['hasCustomTheme'],**{k:{'u':I(v['normal']),'d':I(v['pressed'])} for k,v in p['ledTheme']['customTheme'].items()}}
    return {'GamepadOptions':p['gamepad'],'PinMappings':p['pins'],'ProfileOptions':{'alternativePinMappings':p['profiles']},'DisplayOptions':d,'SplashImage':p['splash'],'KeyMappings':km(p['keyboard']),'LedOptions':p['led'],'CustomTheme':t,'MacroAddonOptions':p['macros'],'AddonsOptions':p['addons']}
class Pad:
    def __init__(s):
        s.good=raw_of(want); s.st=copy.deepcopy(s.good); s.on=False; s.posts=[]; s.big=[]; s.drop=None; me=s
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(*a):pass
            def out(h,b,c=200,t='application/json'):
                b=b if isinstance(b,bytes) else json.dumps(b).encode(); h.send_response(c); h.send_header('Content-Type',t); h.send_header('Content-Length',str(len(b))); h.end_headers(); h.wfile.write(b)
            def do_POST(h):
                n=int(h.headers['Content-Length']); b=h.rfile.read(n); k=h.path[8:]; me.posts.append(k)
                if n>16384: me.big.append(k); return h.out(b'',500)
                if k==me.drop: return h.out(b'',500)
                b=json.loads(b); cur=me.st.setdefault(k,{})
                for x,y in b.items():
                    if k=='ProfileOptions': cur[x]=y
                    elif k=='SplashImage': cur[x]=list(base64.b64decode(y))
                    elif isinstance(y,dict) and isinstance(cur.get(x),dict): cur[x]={**cur[x],**y}
                    else: cur[x]=y
                h.out(b)
            def do_GET(h):
                p=h.path.split('?')[0]
                if p.startswith('/rel'): return h.out([])
                if not me.on: return h.out(b'',503)
                if p=='/api/getFirmwareVersion': return h.out({'version':'v0.7.12','boardConfig':'RP2040AdvancedBreakoutBoard','boardConfigLabel':'RP2040 Advanced Breakout Board','boardConfigFileName':'x'})
                if p=='/api/getUsedPins': return h.out({'usedPins':[]})
                if p=='/api/getMemoryReport': return h.out(dict(totalFlash=2e6,usedFlash=1e6,physicalFlash=2e6,staticAllocs=1e5,totalHeap=1e5,usedHeap=5e4))
                if p.startswith('/api/get'):
                    v=me.st.get(p[8:]); return h.out(v) if v is not None else h.out(b'<html>',404,'text/html')
                f=PAGES+p
                if not os.path.isfile(f): f=PAGES+'/index.html'
                h.out(open(f,'rb').read(),200,mimetypes.guess_type(f)[0] or 'text/html')
        s.srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),H); u=f'http://127.0.0.1:{s.srv.server_port}'; threading.Thread(target=s.srv.serve_forever,daemon=True).start()
        s.home=tempfile.mkdtemp(); s.root=s.home+'/Documents/GP2040-CE Backups'; b=s.root+'/2026-12-23_14-12-12_RP2040AdvancedBreakoutBoard_v0.7.12'; os.makedirs(b); shutil.copy(FILE,b+'/settings.gp2040')
        o=s.root+'/2026-12-20_10-00-00_Haute42COSMOX_v0.7.10'; os.makedirs(o); shutil.copy(FILE,o+'/settings.gp2040')
        s.p=subprocess.Popen(['/tmp/upd'],env={**os.environ,'HOME':s.home,'TEST_BOARD':u,'TEST_RELEASES':u+'/rel','TEST_DRIVES':s.home+'/none'},stderr=subprocess.PIPE,text=True); s.url=s.p.stderr.readline().split()[1]
        s.err=[]; threading.Thread(target=lambda:s.err.extend(s.p.stderr),daemon=True).start()
def diff(a,b,p=''):
    if isinstance(a,dict) and isinstance(b,dict): return [x for k in a for x in (diff(a[k],b[k],p+'/'+k) if k in b else [p+'/'+k+' missing'])]
    if isinstance(a,list) and isinstance(b,list) and len(a)==len(b): return [x for i in range(len(a)) for x in diff(a[i],b[i],f'{p}/{i}')]
    return [] if a==b else [f'{p}: {str(a)[:60]} != {str(b)[:60]}']
with sync_playwright() as pw:
    br=pw.chromium.launch(); S='/tmp/gp2040-shots'; os.makedirs(S,exist_ok=True); d=Pad(); pg=br.new_page(viewport={'width':1100,'height':860}); js=[]; pg.on('pageerror',lambda e:js.append(str(e))); pg.goto(d.url); d.on=True
    f=pg.frame_locator('#cfg'); f.locator('#fw-saved').wait_for(timeout=30000); time.sleep(2); pg.screenshot(path=S+'/r1.png'); f.locator('#fw-saved').click()
    btn=lambda t,n=0:pg.locator('#main').get_by_role('button',name=t,exact=True).nth(n); good=lambda t,to=60000:pg.locator('.good',has_text=t).wait_for(timeout=to)
    # layouts
    pg.fill('#ln','Street Fighter'); btn('Save current buttons').click(); good('Saved your buttons as Street Fighter')
    movable=[k for k,v in d.good['PinMappings'].items() if isinstance(v,dict) and v['action']>0]; x,y=movable[:2]
    d.st['PinMappings'][x]['action'],d.st['PinMappings'][y]['action']=d.st['PinMappings'][y]['action'],d.st['PinMappings'][x]['action']; swapped=copy.deepcopy(d.st['PinMappings'])
    pg.fill('#ln','Tekken'); btn('Save current buttons').click(); good('as Tekken'); pg.fill('#ln','tekken'); btn('Save current buttons').click(); pg.locator('#err',has_text='already have').wait_for()
    pg.screenshot(path=S+'/r2.png',full_page=True)
    pg.locator('li',has_text='Street Fighter').get_by_role('button',name='Use').click(); good('Switched to Street Fighter'); assert not diff(d.good['PinMappings'],d.st['PinMappings']); assert not diff(d.good['ProfileOptions'],d.st['ProfileOptions'])
    pg.locator('li',has_text='Before last switch').get_by_role('button',name='Use').click(); good('Switched to Before'); assert not diff(swapped,d.st['PinMappings'])
    pg.locator('li',has_text='Tekken').get_by_role('button',name='Delete').click(); btn('Yes, delete').click(); pg.locator('li',has_text='Tekken').wait_for(state='detached'); print('layouts ok')
    # restore over a scrambled controller
    st=d.st; st['KeyMappings']['Up']=99; st['LedOptions']['brightnessMaximum']=1; st['LedOptions']['pledColor']=5; st['CustomTheme']['Up']={'u':7,'d':8}; st['DisplayOptions']['splashDuration']=9000; st['AddonsOptions']['turboShotCount']=29; st['AddonsOptions']['keyboardHostMap']['Up']=3; st['GamepadOptions']['socdMode']=(d.good['GamepadOptions'].get('socdMode',0)+1)%4; st['SplashImage']['splashImage']=[0]*1024
    print('scrambled',len(diff(d.good,st)),'values'); d.posts.clear(); n=len(os.listdir(d.root))
    row=pg.locator('li',has_text='RP2040AdvancedBreakoutBoard').first; assert pg.locator('li',has_text='Haute42COSMOX').get_by_role('button',name='Restore').is_disabled()
    row.get_by_role('button',name='Restore').click(); pg.screenshot(path=S+'/r3.png'); assert not d.posts; btn('Yes, restore').click(); pg.locator('h2',has_text='Restoring').wait_for(timeout=60000); pg.screenshot(path=S+'/r4.png')
    good('Restored',120000); print(pg.inner_text('.good')); pg.screenshot(path=S+'/r5.png',full_page=True); print('sent',d.posts,'too big',d.big); r=diff(d.good,d.st); print('left different:',len(r),r[:12]); assert len(os.listdir(d.root))==n+1
    pg.locator('#tc').click(); f.locator('#fw-saved').wait_for(timeout=20000)
    # a refused write must be reported
    f.locator('#fw-saved').click(); d.drop='PinMappings'; k=movable[0]; d.st['PinMappings'][k]['action']=movable and 1+(d.st['PinMappings'][k]['action']%10); pg.locator('li',has_text='Dec 23, 2026 at 2:12').get_by_role('button',name='Restore').click(); btn('Yes, restore').click(); good('Restored',120000); t=pg.inner_text('.good'); assert 'button layout' in t and 'refused' in t,t; print('refused write reported:',t)
    pg.locator('li',has_text='Street Fighter').get_by_role('button',name='Use').click(); pg.locator('#err',has_text='refused').wait_for(timeout=20000); print('page errors',js[:3]); assert not any('RACE' in x or 'panic' in x for x in d.err),''.join(d.err)[:2000]; d.p.kill(); br.close(); print('ALL OK')
