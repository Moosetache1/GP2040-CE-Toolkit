// A 128x64 one-bit copy of the controller's OLED. The drawing routines below are ported line
// for line from GP2040-CE v0.8.0 (tiny_ssd1306.cpp, GPButton/GPLever/GPShape.cpp), including
// its rounding, so a layout lights the same pixels here as on the real screen.
// GP2040-CE is MIT licensed (the same text as this repo's LICENSE), Copyright (c) 2024
// OpenStickCommunity (gp2040-ce.info), Copyright (c) 2021 Jason Skuby (mytechtoybox.com).
// test/oled_match.py compiles the real firmware code and compares the two.
const OLED=(()=>{
const W=128,H=64,PI=Math.PI,T=Math.trunc,B=new Uint8Array(W*H);
const FONT=[0,0,0,0,0,0,6,95,6,0,7,3,0,7,3,36,126,36,126,36,36,43,106,18,0,99,19,8,100,99,54,73,86,32,80,0,7,3,0,0,0,62,65,0,0,0,65,62,0,0,8,62,28,62,8,8,8,62,8,8,0,224,96,0,0,8,8,8,8,8,0,96,96,0,0,32,16,8,4,2,62,81,73,69,62,0,66,127,64,0,98,81,73,73,70,34,73,73,73,54,24,20,18,127,16,47,73,73,73,49,60,74,73,73,48,1,113,9,5,3,54,73,73,73,54,6,73,73,41,30,0,108,108,0,0,0,236,108,0,0,8,20,34,65,0,36,36,36,36,36,0,65,34,20,8,2,1,89,9,6,62,65,93,85,30,126,17,17,17,126,127,73,73,73,54,62,65,65,65,34,127,65,65,65,62,127,73,73,73,65,127,9,9,9,1,62,65,73,73,122,127,8,8,8,127,0,65,127,65,0,48,64,64,64,63,127,8,20,34,65,127,64,64,64,64,127,2,4,2,127,127,2,4,8,127,62,65,65,65,62,127,9,9,9,6,62,65,81,33,94,127,9,9,25,102,38,73,73,73,50,1,1,127,1,1,63,64,64,64,63,31,32,64,32,31,63,64,60,64,63,99,20,8,20,99,7,8,112,8,7,113,73,69,67,0,0,127,65,65,0,2,4,8,16,32,0,65,65,127,0,4,2,1,2,4,128,128,128,128,128,0,3,7,0,0,32,84,84,84,120,127,68,68,68,56,56,68,68,68,40,56,68,68,68,127,56,84,84,84,8,8,126,9,9,0,24,164,164,164,124,127,4,4,120,0,0,0,125,64,0,64,128,132,125,0,127,16,40,68,0,0,0,127,64,0,124,4,24,4,120,124,4,4,120,0,56,68,68,68,56,252,68,68,68,56,56,68,68,68,252,68,120,68,4,8,8,84,84,84,32,4,62,68,36,0,60,64,32,124,0,28,32,64,32,28,60,96,48,96,60,108,16,16,108,0,156,160,96,60,0,100,84,84,76,0,8,62,65,65,0,0,0,127,0,0,0,65,65,62,8,2,1,2,1,0];
const rnd=v=>v<0?-Math.round(-v):Math.round(v),u16=v=>Math.max(0,rnd(v)); // C rounds halves away from zero
const px=(x,y,c)=>{x&=255;y&=255;if(x<W&&y<H)B[y*W+x]=c?1:0};
function line(x1,y1,x2,y2,c){
 const dx=Math.abs(x2-x1),dy=Math.abs(y2-y1),sx=x1<x2?1:-1,sy=y1<y2?1:-1;let err=dx-dy;
 for(;;){px(x1,y1,c);if(x1==x2&&y1==y2)break;const e2=2*err;if(e2>-dy){err-=dy;x1+=sx}if(e2<dx){err+=dx;y1+=sy}}}
function ellipse(x,y,rx,ry,c,fill){
 let x1=-rx,y1=0,e2=ry,dx=(1+2*x1)*e2*e2,dy=x1*x1,err=dx+dy;
 while(x1<=0){
  px(x-x1,y+y1,c);px(x+x1,y+y1,c);px(x+x1,y-y1,c);px(x-x1,y-y1,c);
  if(fill)for(let i=0;i<T(((x-x1)-(x+x1))/2);i++){px(x-i,y+y1,c);px(x+i,y+y1,c);px(x+i,y-y1,c);px(x-i,y-y1,c)}
  e2=2*err;
  if(e2>=dx){x1++;dx+=2*ry*ry;err+=dx}
  if(e2<=dy){y1++;dy+=2*rx*rx;err+=dy}}
 while(y1++<ry){px(x,y+y1,c);px(x,y-y1,c)}}
function rect(x,y,w,h,c,fill,rot){
 const cx=(x+w)/2,cy=(y+h)/2,hw=(w-x)/2,hh=(h-y)/2,a=rot*PI/180,C=Math.cos(a),S=Math.sin(a);
 const x0=cx+C*-hw-S*-hh,y0=cy+S*-hw+C*-hh,x1=cx+C*hw-S*-hh,y1=cy+S*hw+C*-hh,x2=cx+C*hw-S*hh,y2=cy+S*hw+C*hh,x3=cx+C*-hw-S*hh,y3=cy+S*-hw+C*hh;
 const r=u16;line(r(x0),r(y0),r(x1),r(y1),c);line(r(x1),r(y1),r(x2),r(y2),c);line(r(x2),r(y2),r(x3),r(y3),c);line(r(x3),r(y3),r(x0),r(y0),c);
 if(fill){const n=u16(Math.sqrt(hw*hw+hh*hh)*2);
  if(n)for(let i=0;i<=n;i++){const t=i/n;line(r((1-t)*x0+t*x3),r((1-t)*y0+t*y3),r((1-t)*x1+t*x2),r((1-t)*y1+t*y2),c)}}}
function polygon(x,y,rad,n,c,fill,rot){
 if(n<1)return;const inc=2*PI/n,X=[],Y=[];
 for(let i=0;i<n;i++){const a=i*inc+rot;X[i]=Math.max(0,T(x+rnd(rad*Math.cos(a))));Y[i]=Math.max(0,T(y+rnd(rad*Math.sin(a))))}
 for(let i=0;i<n-1;i++)line(X[i],Y[i],X[i+1],Y[i+1],c);line(X[n-1],Y[n-1],X[0],Y[0],c);
 if(fill)for(let s=Math.min(...Y)+1;s<Math.max(...Y);s++){const p=[];
  for(let i=0;i<n;i++){const j=(i+1)%n;if((Y[i]<s&&Y[j]>=s)||(Y[j]<s&&Y[i]>=s))p.push(X[i]+T((s-Y[i])*(X[j]-X[i])/(Y[j]-Y[i])))}
  p.sort((a,b)=>a-b);for(let i=0;i+1<p.length;i+=2)line(p[i],s,p[i+1],s,c)}}
function arc(x,y,rx,ry,c,fill,a0,a1,closed){
 a0=a0*PI/180;a1=a1*PI/180;const at=a=>[x+T(rx*Math.cos(a)),y+T(ry*Math.sin(a))].map(v=>v&65535);
 for(let a=a0;a<a1;a+=.01)px(...at(a),c);px(...at(a1),c);
 if(closed){line(x,y,...at(a0),c);line(x,y,...at(a1),c)}
 if(fill)for(let a=a0;a<=a1;a+=.01)line(x,y,...at(a),c)}
function pill(x,y,w,h,c,fill,rot){
 const hz=(w-x)>=(h-y),cx=(x+w)/2,cy=(y+h)/2,hw=(w-x)/2,hh=(h-y)/2,rad=hz?hh:hw,L=(hz?hw:hh)-rad,Sh=hz?hh:hw,cap=Math.abs(rad);
 const a=rot*PI/180,C=Math.cos(a),S=Math.sin(a),lx=hz?1:0,ly=hz?0:1,sx=-ly,sy=lx;
 const q=[[-1,-1],[1,-1],[1,1],[-1,1]].map(([m,n])=>{const u=m*L*lx+n*Sh*sx,v=m*L*ly+n*Sh*sy;return[u16(cx+C*u-S*v),u16(cy+S*u+C*v)]});
 line(...q[0],...q[1],c);line(...q[2],...q[3],c);
 if(fill){const ax=(C*lx-S*ly)*L,ay=(S*lx+C*ly)*L,f=cap+.5;
  const top=Math.max(0,Math.floor(cy-Math.abs(ay)-f)),bot=Math.min(H-1,Math.ceil(cy+Math.abs(ay)+f));
  for(let row=top;row<=bot;row++){let l=Infinity,r=-Infinity;
   for(const s of[-1,1]){const dy=row-(cy+s*ay);if(Math.abs(dy)<=f){const dx=Math.sqrt(f*f-dy*dy);l=Math.min(l,cx+s*ax-dx);r=Math.max(r,cx+s*ax+dx)}}
   if(L>0){const ux=ax/L,uy=ay/L,co=[ux,-uy],of=[(row-cy)*uy,(row-cy)*ux],li=[L,f];let lo=-Infinity,hi=Infinity;
    for(let i=0;i<2;i++){const m=-li[i]-of[i],n=li[i]-of[i];if(Math.abs(co[i])<1e-9){if(m>0||n<0)hi=-Infinity;continue}
     const p=m/co[i],q2=n/co[i];lo=Math.max(lo,cx+Math.min(p,q2));hi=Math.min(hi,cx+Math.max(p,q2))}
    if(lo<=hi){l=Math.min(l,lo);r=Math.max(r,hi)}}
   if(l>r)continue;for(let k=Math.max(0,Math.ceil(l)),e=Math.min(W-1,Math.floor(r));k<=e;k++)px(k,row,c)}}
 for(const s of[-1,1]){const ox=s*L*lx,oy=s*L*ly;let pX=0,pY=0;
  for(let i=0;i<=32;i++){const th=(s==-1?PI/2:-PI/2)+i/32*PI,u=ox+cap*Math.cos(th)*lx+cap*Math.sin(th)*sx,v=oy+cap*Math.cos(th)*ly+cap*Math.sin(th)*sy;
   const X=cx+C*u-S*v,Y=cy+S*u+C*v;if(i)line(u16(X),u16(Y),u16(pX),u16(pY),c);pX=X;pY=Y}}}
function text(x,y,s){[...s].slice(0,21).forEach((ch,k)=>{const g=(ch.charCodeAt(0)-32)*5;for(let j=0;j<8;j++)for(let i=0;i<5;i++)px(x+i+k*6,y+j,(FONT[g+i]>>j)&1)})}
// st: {lit(el)->bool, dpad:{x,y} -1..1 whole steps, L:{x,y}, R:{x,y} as 0..65535}; hist: input
// history is on, which makes the firmware squeeze the picture to 3/4 size; header: status line
function draw(els,st={},hist=false,header=''){
 B.fill(0);const k=hist?.75:1,vt=hist?8:0,ox=T((W-T(W*k))/2),sX=v=>T(v*k+ox),sY=v=>T(v*k+vt),mid=0x8000;
 for(const el of els){const x=sX(el.x1),y=sY(el.y1),c=el.stroke;
  if(el.type==5){
   const r=T(el.x2*k),lr=T(el.x2*.75*k),m=el.value||32,ix=m&8?-1:1,iy=m&16?-1:1;let X=x,Y=y;
   if(m&33){const d=st.dpad||{x:0,y:0};X+=d.x*lr*ix;Y+=d.y*lr*iy}
   else if(m&6){const s=(m&2?st.L:st.R)||{x:mid,y:mid},f=(v,i)=>i<0?Math.min(65536-v,65535):v;X=T((x-r)+r*(f(s.x,ix)/mid));Y=T((y-r)+r*(f(s.y,iy)/mid))}
   ellipse(x,y,r,r,c,0);ellipse(X,Y,lr,lr,c,1);continue}
  if(![2,3,4,8,9].includes(el.type))continue;
  if(el.angleStart>720||el.angleEnd>720||(el.shape==3||el.shape==4)&&(el.x1<el.x2||el.y1<el.x2))continue; // the firmware leaves these out of a custom layout
  const f=el.type==8?el.fill:(st.lit&&st.lit(el)?1:0),r=T(el.x2*k),x2=T(el.x2*k)+ox,y2=sY(el.y2);
  if(el.shape==0)ellipse(x,y,r,r,c,f);
  else if(el.shape==1)rect(x,y,x2,y2,c,f,el.angleStart);
  else if(el.shape==2)line(x,y,el.x2,el.y2,c);
  else if(el.shape==3)polygon(x,y,r,el.y2,c,f,el.angleStart);
  else if(el.shape==4)arc(x,y,r,r,c,f,el.angleStart,el.angleEnd,el.closed);
  else if(el.shape==5)pill(x,y,x2,y2,c,f,el.angleStart)}
 if(header)text(0,0,header);
 return B}
return{draw}})();
if(typeof module!='undefined')module.exports=OLED;
