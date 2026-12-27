# Compiles GP2040-CE's own drawing code and checks oled.js lights exactly the same pixels.
# usage: oled_match.py <path to a GP2040-CE source checkout>
import sys,os,re,random,json,subprocess,tempfile
fw,here=sys.argv[1],os.path.dirname(os.path.abspath(__file__)); d=tempfile.mkdtemp()
src=open(fw+'/src/interfaces/i2c/ssd1306/tiny_ssd1306.cpp').read()
fn=''.join(re.search(r'void GPGFX_TinySSD1306::'+n+r'\(.*?\n\}\n',src,re.S).group(0) for n in ['drawPixel','drawLine','drawArc','drawEllipse','drawRectangle','drawPolygon','drawPill'])
fn=fn.replace('GPGFX_TinySSD1306::','R::').replace('static_cast<long>','static_cast<int32_t>').replace('long ','int32_t ') # long is 32 bits on the controller
def body(n):
    t=open(fw+f'/src/display/ui/elements/{n}.cpp').read(); return t[t.index(f'void {n}::draw()'):]
btn=body('GPButton'); btn=btn[btn.index('    // base\n'):].rstrip()[:-1]; shp=body('GPShape'); shp=shp[shp.index('    // base\n'):].rstrip()[:-1]
scale='''uint16_t baseX=x,baseY=y;double scaleX=128/128.0,scaleY=(vb-vt)/64.0;if ((scaleX > 0.0f) & ((scaleY == 0.0f) || (scaleY == 1.0f))) scaleY=scaleX; else if (((scaleX == 0.0f) || (scaleX == 1.0f)) & (scaleY > 0.0f)) scaleX=scaleY;
uint16_t offsetX=((128-(uint16_t)((double)128*scaleX))/2);baseX=x*scaleX+offsetX;baseY=y*scaleY+vt;'''
lev=body('GPLever'); lv=lev[lev.index('    int baseRadius'):lev.index('    if (digitalOutput) {')]+'''
if (digitalOutput||dpadInput){ bool upState=dy<0,downState=dy>0,leftState=dx<0,rightState=dx>0;'''+re.search(r'(        if \(upState != downState\).*?)    \} else if \(dpadInput\)',lev,re.S).group(1)+'''} else {uint32_t analogX=leftAnalog?lx:rx,analogY=leftAnalog?ly:ry,joystickMid=0x8000,joystickMax=0x10000;
'''+lev[lev.index('        // Check for inversion'):lev.index('    // base\n')]+lev[lev.index('    // base\n'):lev.index('    if (this->_showCardinal)')]+'getRenderer()->drawEllipse(leverX, leverY, leverRadius, leverRadius, this->strokeColor, 1);'
modes='\n'.join(re.findall(r'GP_LEVER_MODE_\w+\s*=\s*\d+',open(fw+'/proto/enums.proto').read())); assert modes
open(d+'/m.cpp','w').write('''#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <algorithm>
#define MAX_SCREEN_WIDTH 128
#define MAX_SCREEN_HEIGHT 64
#define GP_BUTTON_TURBO_SCALE 0.7
enum ScreenAlternatives{SCREEN_128x64,SCREEN_132x64};
struct GPLever_Mode{enum{'''+','.join(modes.split('\n'))+'''};};
struct R{int screenType=0;uint8_t frameBuffer[1024];void drawPixel(uint8_t,uint8_t,uint32_t);void drawLine(uint16_t,uint16_t,uint16_t,uint16_t,uint32_t,uint8_t);void drawArc(uint16_t,uint16_t,uint32_t,uint32_t,uint32_t,uint8_t,double,double,uint8_t);void drawEllipse(uint16_t,uint16_t,uint32_t,uint32_t,uint32_t,uint8_t);void drawRectangle(uint16_t,uint16_t,uint16_t,uint16_t,uint32_t,uint8_t,double);void drawPolygon(uint16_t,uint16_t,uint16_t,uint16_t,uint32_t,uint8_t,double);void drawPill(uint16_t,uint16_t,uint16_t,uint16_t,uint32_t,uint8_t,double);}r;
'''+fn+'''
enum{GP_SHAPE_ELLIPSE,GP_SHAPE_SQUARE,GP_SHAPE_LINE,GP_SHAPE_POLYGON,GP_SHAPE_ARC,GP_SHAPE_PILL};
struct VP{int left,top;};int vt=0,vb=64;
struct E{uint16_t x,y,_sizeX,_sizeY,strokeColor,fillColor,_shape;double _angle,_angleEnd;bool _closed;uint16_t _radius,_inputType;R*getRenderer(){return &r;}VP getViewport(){return{0,vt};}
void button(bool state){bool turboState=false;'''+scale+btn+'''}
void shape(){'''+scale+shp+'''}
void lever(int dx,int dy,uint32_t lx,uint32_t ly,uint32_t rx,uint32_t ry){'''+scale.replace('uint16_t baseX=x,baseY=y','int baseX=x,baseY=y')+'int leverX=baseX,leverY=baseY;'+lv+'''}};
int main(){int h,t,x1,y1,x2,y2,s,f,v,sh,a0,a1,c,p,dx,dy;unsigned lx,ly,rx,ry;while(scanf("%d%d%d%d%d%d%d%d%d%d%d%d%d%d%d%d%u%u%u%u",&h,&t,&x1,&y1,&x2,&y2,&s,&f,&v,&sh,&a0,&a1,&c,&p,&dx,&dy,&lx,&ly,&rx,&ry)==20){vt=h?8:0;vb=h?56:64;memset(r.frameBuffer,0,1024);
E e{(uint16_t)x1,(uint16_t)y1,(uint16_t)x2,(uint16_t)y2,(uint16_t)s,(uint16_t)f,(uint16_t)sh,(double)a0,(double)a1,(bool)c,(uint16_t)x2,(uint16_t)v};
if(t==5)e.lever(dx,dy,lx,ly,rx,ry);else if(t==8)e.shape();else e.button(p);for(int i=0;i<1024;i++)printf("%02x",r.frameBuffer[i]);puts("");}}''')
subprocess.run(['g++','-O1','-w','-fpermissive','-o',d+'/m',d+'/m.cpp'],check=True)
random.seed(7); R=random.randint; cases=[]
for n in range(24000):
    t=R(0,2) and R(2,4) or random.choice([5,8]); sh=0 if t==5 else R(0,5); round_=sh in(0,3,4)
    if round_: r=R(1,20); x1,y1,x2,y2=R(r,127),R(r,63),r,(R(3,8) if sh==3 else r)
    else: x1,y1=R(24,90),R(20,40); x2,y2=min(127,x1+R(1,24)),min(63,y1+R(1,20))
    cases.append([R(0,4)==0,t,x1,y1,x2,y2,1,R(0,1),random.choice([0,1,2,4,32,10,18,28,40,56]) if t==5 else 1,sh,random.choice([0,0,45,90,R(0,359)]) if sh else 0,R(0,360),R(0,1),R(0,1),R(-1,1),R(-1,1),*[R(0,65535) for _ in range(4)]])
inp='\n'.join(' '.join(str(int(v)) for v in c) for c in cases)
real=subprocess.run([d+'/m'],input=inp,capture_output=True,text=True,check=True).stdout.split()
open(d+'/c.json','w').write(json.dumps([[int(v) for v in c] for c in cases]))
js='''const O=require(%r),c=JSON.parse(require('fs').readFileSync(%r));const out=[];for(const [h,type,x1,y1,x2,y2,stroke,fill,value,shape,angleStart,angleEnd,closed,p,dx,dy,lx,ly,rx,ry] of c){
const b=O.draw([{type,x1,y1,x2,y2,stroke,fill,value,shape,angleStart,angleEnd,closed}],{lit:()=>p,dpad:{x:dx,y:dy},L:{x:lx,y:ly},R:{x:rx,y:ry}},!!h);const f=Buffer.alloc(1024);for(let y=0;y<64;y++)for(let x=0;x<128;x++)if(b[y*128+x])f[(y>>3)*128+x]|=1<<(y&7);out.push(f.toString('hex'))}console.log(out.join('\\n'))'''%(here+'/../oled.js',d+'/c.json')
open(d+'/r.js','w').write(js); got=subprocess.run(['node',d+'/r.js'],capture_output=True,text=True,check=True).stdout.split()
bad=[i for i in range(len(cases)) if real[i]!=got[i]]
if bad:
    from collections import Counter
    print(Counter((cases[i][1],cases[i][9],cases[i][0]) for i in bad))
    for i in bad[:8]: a,b=(bytes.fromhex(z) for z in(real[i],got[i])); print(cases[i],sum(bin(p^q).count('1') for p,q in zip(a,b)),'pixels differ')
print(len(cases)-len(bad),'of',len(cases),'drawings match the firmware exactly'); sys.exit(bool(bad))
