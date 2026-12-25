"""The shaders of the ASCII Christmas tree: 3D points, sub-samples, cells, letters, light.

The scene is drawn small, 4 x 6 sub-samples per cell. The CELLS shader then picks, for every cell,
the letter that looks most like what is behind it, among the letters of its material: six zones of
light against six zones of ink. No pixel of the scene reaches the screen. Only letters do.
"""

HEAD = """
#version 410 core
#define TAU 6.28318530718
uniform float t;
uint pcg(uint v){ uint s=v*747796405u+2891336453u; uint w=((s>>((s>>28u)+4u))^s)*277803737u;
  return (w>>22u)^w; }
float h1(uint a){ return float(pcg(a)>>8u)/16777216.; }
float h2(ivec2 p,int k){ return h1(uint(p.x+4096)+pcg(uint(p.y+4096)+pcg(uint(k+65536)))); }
float vn(vec2 p){ ivec2 i=ivec2(floor(p)); vec2 f=fract(p); f=f*f*(3.-2.*f);
  return mix(mix(h2(i,7),h2(i+ivec2(1,0),7),f.x),mix(h2(i+ivec2(0,1),7),h2(i+1,7),f.x),f.y); }
float fbm(vec2 p){ return .5*vn(p)+.25*vn(p*2.03+7.)+.125*vn(p*4.1+3.)+.0625*vn(p*8.2+1.); }
float luma(vec3 c){ return dot(c,vec3(.30,.55,.15)); }
"""

MOTION = """
in vec3 a_pos; in vec3 a_nrm; in vec3 a_col; in vec3 a_home;
in float a_mat; in float a_born; in float a_seed; in float a_shade; in float a_motion;
in vec4 a_li; in vec4 a_lw;
uniform float spin; uniform float breath;
float back(float k,float s){ k-=1.; return 1.+(s+1.)*k*k*k+s*k*k; }
vec3 turn(vec3 p,float a){ float c=cos(a),s=sin(a); return vec3(c*p.x+s*p.z,p.y,-s*p.x+c*p.z); }
bool move(out vec3 p,out vec3 n,out float age){
  int m=int(a_motion+.5); age=t-a_born; p=a_pos; n=a_nrm; float ang=spin;
  if(m==0){ if(age<0.) return false; float k=clamp(age/.46,0.,1.);
    p=mix(a_home,a_pos,back(k,1.5)); ang+=(1.-k)*(1.-k)*1.25;
    float r=length(a_pos.xz); p.y+=breath*.010*sin(t*1.7+a_pos.y*3.+atan(a_pos.z,a_pos.x)*2.)*r; }
  else if(m==1){ if(age<0.) return false; p=mix(a_home,a_pos,back(clamp(age/.34,0.,1.),2.6)); }
  else if(m==2){ const float D=.44; if(age<-D) return false; float y=0.,sq=0.;
    if(age<0.){ float k=(age+D)/D; y=3.3*(1.-k*k); ang+=-age*2.2; sq=.10*k; }
    else { float b=age; if(b<.26) y=.62*4.*(b/.26)*(1.-b/.26)*.22;
      else if(b<.40){ b=(b-.26)/.14; y=.032*4.*b*(1.-b); }
      sq=-.30*exp(-age*13.)*cos(age*30.); }
    p.y=p.y*(1.+sq)+y; p.xz=a_home.xz+(p.xz-a_home.xz)*(1.-.5*sq); }
  else { if(age<0.) return false; float k=clamp(age/.22,0.,1.);
    p=a_home+(a_pos-a_home)*(1.+3.*(1.-k)*(1.-k)); }
  if(int(a_mat+.5)==8) ang=.34*sin(t*1.15+.6);
  p=turn(p,ang); n=turn(n,ang); return true; }
"""

SHADOW_VS = (
    HEAD
    + MOTION
    + """
uniform mat4 moon;
void main(){ vec3 p,n; float age; int m=int(a_mat+.5);
  if(!move(p,n,age)||m==5){ gl_Position=vec4(9.,9.,9.,1.); gl_PointSize=1.; return; }
  gl_Position=moon*vec4(p,1.); gl_PointSize=3.; }
"""
)
SHADOW_FS = "#version 410 core\nvoid main(){}\n"

POINTS_VS = (
    HEAD
    + MOTION
    + """
uniform mat4 view; uniform mat4 moon; uniform vec3 cam; uniform float scale; uniform vec3 L;
uniform sampler2D shadow; uniform sampler2D lights; uniform float star; uniform float moon_k;
uniform float snow; uniform vec3 tip;
out vec3 v_col; flat out float v_mat; out float v_d;
void main(){
  vec3 p,n; float age; int m=int(a_mat+.5);
  if(!move(p,n,age)){ gl_Position=vec4(9.,9.,9.,1.); gl_PointSize=1.; return; }
  vec3 V=normalize(cam-p); float d=length(cam-p); n=normalize(n);
  float nv=clamp(dot(n,V),0.,1.);
  vec4 q=moon*vec4(p+n*.02,1.); q.xyz=q.xyz*.5+.5; float sh=0.;
  for(int i=0;i<4;i++){ vec2 o=vec2(i&1,i>>1)-.5;
    sh+=texture(shadow,q.xy+o*3./1024.).r<q.z-.012?0.:.25; }
  vec3 base=a_col; float mat=a_mat;
  if(m==1 && fract(a_seed*7.31)>snow){ base=vec3(.05,.40,.15); mat=0.; m=0; }
  float dif=max(dot(n,L),0.);
  vec3 key=vec3(1.02,1.10,1.20)*moon_k*dif*mix(.16,1.,sh);
  vec3 amb=mix(vec3(.05,.07,.15),vec3(.13,.20,.42),n.y*.5+.5)*.9*mix(.6,1.,moon_k);
  float rim=pow(1.-nv,2.5)*max(dot(n,normalize(vec3(.75,.25,-.6))),0.);
  vec3 c=base*(key*1.35+amb*.8)+vec3(.06,.14,.36)*rim*(.25+.75*dot(base,vec3(.4)));
  vec3 nearby=vec3(0.);
  for(int i=0;i<4;i++) nearby+=texelFetch(lights,ivec2(int(a_li[i]+.5),1),0).rgb*a_lw[i];
  vec3 ds=tip-p; float dd=dot(ds,ds);
  vec3 st=vec3(1.,.74,.36)*star*(.35+.65*max(dot(n,normalize(ds)),0.))/(1.+dd*2.6);
  c+=base*(nearby*1.0+st*.70); c*=a_shade;
  if(m==4){ c-=base*nearby*.6*a_shade; vec3 H=normalize(L+V); float sp=pow(max(dot(n,H),0.),46.);
    vec3 R=reflect(-V,n); float fr=.06+.94*pow(1.-nv,4.);
    float window=smoothstep(.55,.75,R.y)*.55+smoothstep(.1,-.5,R.y)*.16;
    c+=vec3(1.,.97,.92)*sp*1.5*mix(.3,1.,sh)+(base*.8+.05)*window*(.35+fr)
      +nearby*fr*1.1+st*fr*.9; }
  if(m==3){ float g=h1(uint(a_seed*9e5)+uint(floor(t*7.+a_seed*13.)));
    c*=.75+.5*g; c+=vec3(1.,.80,.42)*(g>.93?1.7:0.)*(.5+.5*sh); }
  if(m==7||m==6){ vec3 H=normalize(L+V); c+=base*pow(max(dot(n,H),0.),14.)*.6*sh; }
  if(m==5){ c=texelFetch(lights,ivec2(int(a_seed+.5),1),0).rgb*2.9; }
  if(m==8){ float f=.30+.95*max(dot(n,normalize(vec3(-.35,.55,.75))),0.);
    c=mix(vec3(1.,.60,.085),vec3(1.,.93,.80),.04+.75*exp(-age*2.4))*f*(1.15+2.2*exp(-age*1.8)); }
  float warm=m==5||m==8?0.:(m==6||m==7?exp(-max(age,0.)*7.)*step(0.,age)*.55
    :exp(-age*(m==3?5.5:4.2)));
  c=mix(c,vec3(1.35,1.45,1.6),clamp(warm,0.,1.));
  float behind=smoothstep(1.1,-1.1,p.z); c*=mix(vec3(1.),vec3(.42,.50,.66),behind);
  v_col=c; v_mat=mat+1.; v_d=d;
  gl_Position=view*vec4(p,1.);
  float r=m==0?.0085:m==1?.0095:m==5?.012:m==3?.0085:.0070;
  gl_PointSize=max(1.,2.*r*scale/d);
}
"""
)
POINTS_FS = """
#version 410 core
in vec3 v_col; flat in float v_mat; in float v_d;
layout(location=0) out vec4 o_col; layout(location=1) out float o_d;
void main(){ vec2 q=gl_PointCoord-.5; if(dot(q,q)>.30) discard;
  o_col=vec4(v_col,v_mat); o_d=v_d; }
"""

DUST_VS = """
#version 410 core
in vec3 p_pos; in vec3 p_col; in float p_r; in float p_mat;
uniform mat4 view; uniform vec3 cam; uniform float scale;
out vec3 v_col; flat out float v_mat; out float v_d;
void main(){ v_col=p_col; v_mat=p_mat+1.; v_d=length(cam-p_pos);
  if(luma_zero(p_col)){ gl_Position=vec4(9.,9.,9.,1.); gl_PointSize=1.; return; }
  gl_Position=view*vec4(p_pos,1.); gl_PointSize=max(1.,2.*p_r*scale/v_d); }
""".replace("luma_zero(p_col)", "max(p_col.r,max(p_col.g,p_col.b))<.004")

FULL_VS = """
#version 410 core
in vec2 in_v; out vec2 uv;
void main(){ uv=in_v*.5+.5; gl_Position=vec4(in_v,0.,1.); }
"""

# background materials: 10 snow on the ground, 11 distant firs, 12 stars, 13 dust and comet
GROUND_FS = (
    HEAD
    + """
in vec2 uv; layout(location=0) out vec4 o_col; layout(location=1) out float o_d;
uniform mat4 view; uniform mat4 moon; uniform vec3 cam; uniform mat3 axes; uniform vec2 field;
uniform sampler2D shadow; uniform sampler2D lights; uniform float star; uniform float moon_k;
uniform vec3 L; uniform vec4 waves[12]; uniform vec4 gifts[8]; uniform float spin;
uniform vec3 tip; uniform int n_lights; uniform float glow_k;
float firs(float a,float pitch,float tall,int k){
  float x=a*pitch; int i=int(floor(x)); float best=0.;
  for(int j=-1;j<=1;j++){ float c=float(i+j)+.5+.6*(h2(ivec2(i+j,k),1)-.5);
    float h=tall*(.35+.9*h2(ivec2(i+j,k),2)*h2(ivec2(i+j,k),3)+.25*vn(vec2(x*.13,float(k))));
    float w=(1.15-.35*h2(ivec2(i+j,k),4))*.62; float u=clamp(1.-abs(x-c)/w,0.,1.);
    best=max(best,h*u); }
  return best; }
void main(){
  vec3 rd=normalize(axes*vec3((uv*2.-1.)*field,-1.));
  float az=atan(rd.x,-rd.z), el=rd.y/length(rd.xz);
  if(rd.y<-.0005){
    float k=-cam.y/rd.y; vec3 P=cam+rd*k; float r=length(P.xz);
    if(k<26.){
      vec2 e=vec2(.05,0.);
      float a=fbm(P.xz*1.1),b=fbm(P.xz*1.1+e.xy),c=fbm(P.xz*1.1+e.yx);
      vec3 N=normalize(vec3(-(b-a)*5.,1.,-(c-a)*5.));
      vec4 q=moon*vec4(P,1.); q.xyz=q.xyz*.5+.5; float sh=0.;
      for(int i=0;i<4;i++){ vec2 o=vec2(i&1,i>>1)-.5;
        sh+=texture(shadow,q.xy+o*5./1024.).r<q.z-.01?0.:.25; }
      if(any(greaterThan(abs(q.xy-.5),vec2(.49)))) sh=1.;
      vec3 A=vec3(.72,.82,1.);
      vec3 col=A*(vec3(.30,.40,.66)*moon_k*pow(max(dot(N,L),0.),1.6)*mix(.12,1.,sh)*.17
        +vec3(.006,.012,.036));
      vec3 warmth=vec3(0.); float cg=cos(spin),sg=sin(spin);
      for(int i=0;i<n_lights;i++){ vec3 q0=texelFetch(lights,ivec2(i,0),0).xyz;
        if(q0.y>1.3) continue; vec3 lp=vec3(cg*q0.x+sg*q0.z,q0.y,-sg*q0.x+cg*q0.z);
        vec3 dl=lp-P; float d2=dot(dl,dl);
        warmth+=texelFetch(lights,ivec2(i,1),0).rgb*max(dl.y,0.)/(.05+d2*d2*4.5); }
      vec3 ds=tip-P; float dd=dot(ds,ds);
      col+=((luma(warmth)*vec3(1.35,.70,.20)*.75+warmth*.25)*.040+vec3(1.,.55,.16)*star*.030*max(dot(N,normalize(ds)),0.)/(1.+dd*.20));
      float ao=1.-.60*exp(-r*r/.42);
      for(int i=0;i<8;i++){ vec2 g=P.xz-gifts[i].xy; ao*=1.-.62*gifts[i].z*exp(-dot(g,g)/.045); }
      col*=ao;
      for(int i=0;i<12;i++){ float ag=t-waves[i].z; if(waves[i].w<=0.||ag<0.) continue;
        float rr=length(P.xz-waves[i].xy), f=rr-ag*(1.4+1.7*waves[i].w);
        float width=.05+.10*waves[i].w+ag*.10;
        col+=vec3(.62,.80,1.25)*waves[i].w*exp(-f*f/(width*width))*exp(-ag*1.55)/(1.+rr*.35)*1.6; }
      float br=h2(ivec2(floor(P.xz*38.)),int(floor(t*3.+h2(ivec2(floor(P.xz*38.)),5)*9.)));
      col+=vec3(.7,.85,1.2)*(br>.995?.45:0.)*exp(-k*.12);
      float haze=1.-exp(-max(k-5.,0.)*.13);
      col=mix(col,vec3(.012,.026,.080)*mix(.6,1.,moon_k),haze);
      o_col=vec4(col,11.); o_d=k;
      gl_FragDepth=clamp((view*vec4(P,1.)).z/(view*vec4(P,1.)).w*.5+.5,0.,.9999); return; }
  }
  gl_FragDepth=.99995; o_d=1e3;
  float h1_=firs(az+.3,21.,.070,1)+.010, h0=firs(az-.1,34.,.045,2)+.022+.030*fbm(vec2(az*3.,2.));
  if(el<h1_){ float s=smoothstep(h1_-.030,h1_,el);
    o_col=vec4(mix(vec3(.0020,.0050,.017),vec3(.018,.038,.098),s)*mix(.55,1.,moon_k)
      ,12.); return; }
  if(el<h0){ float s=smoothstep(h0-.02,h0,el);
    o_col=vec4(mix(vec3(.0040,.0095,.030),vec3(.014,.029,.080),s)*mix(.55,1.,moon_k),12.); return; }
  o_col=vec4(0.,0.,0.,0.);
}
"""
)

CELLS_FS = (
    HEAD
    + """
layout(location=0) out vec4 o_a; layout(location=1) out vec4 o_b;
uniform sampler2D S; uniform sampler2D GL; uniform sampler2D SETS; uniform ivec2 grid;
uniform vec2 cell; uniform vec3 star_px; uniform float flash; uniform float horizon;
uniform float moon_k; uniform float drift; uniform vec2 sky_off; uniform float band;
const float WEIGHT[14]=float[14](1.,1.25,1.1,1.5,1.7,6.,1.,1.35,3.,3.,.7,.6,9.,4.);
const float CHANCE[14]=float[14](.62,.40,.34,.40,.16,.30,.30,.26,.20,.10,.30,.40,.02,.40);
const float TEMPO[14]=float[14](3.6,2.6,1.5,6.,3.5,7.,2.6,3.4,7.,5.,.45,.22,1.,12.);
int pick(int m,float z[6],float D,ivec2 c,int slot){
  float best=1e9; int g=0;
  for(int i=0;i<16;i++){ int k=int(texelFetch(SETS,ivec2(i,m),0).r+.5); if(k==0) break;
    vec4 a=texelFetch(GL,ivec2(0,k),0), b=texelFetch(GL,ivec2(1,k),0); float s=0.;
    float q[6]=float[6](a.x,a.y,a.z,a.w,b.x,b.y);
    for(int j=0;j<6;j++){ float d=q[j]-z[j]*D; s+=d*d; }
    s=s/6.+CHANCE[m]*.30*h2(c*31+i*7,slot); if(s<best){best=s; g=k;} }
  return g; }
void main(){
  ivec2 c=ivec2(gl_FragCoord.xy); ivec2 cc=ivec2(c.x,grid.y-1-c.y); ivec2 b=c*ivec2(4,6);
  float n[14]; vec3 total[14]; for(int i=0;i<14;i++){n[i]=0.;total[i]=vec3(0.);}
  float z[6]=float[6](0.,0.,0.,0.,0.,0.);
  float solid=0.; vec3 everything=vec3(0.); vec3 peak=vec3(0.);
  for(int y=0;y<6;y++)for(int x=0;x<4;x++){ vec4 s=texelFetch(S,b+ivec2(x,y),0);
    int m=int(s.a+.5)-1; if(m<0) continue; n[m]+=1.; total[m]+=s.rgb; everything+=s.rgb;
    if(luma(s.rgb)>luma(peak)) peak=s.rgb;
    if(m<10||m==13) solid+=1.;
    z[(2-y/2)*2+x/2]+=1.-exp(-1.8*luma(s.rgb)); }
  int m=-1; float w=0.; for(int i=0;i<14;i++){ float q=n[i]*WEIGHT[i]; if(q>w){w=q;m=i;} }
  float cover=solid/24., v=(float(cc.y)+.5)/float(grid.y), u=(float(c.x)+.5)/float(grid.x);
  float up=clamp(v/horizon,0.,1.);
  vec3 sky=mix(vec3(.0014,.0036,.0215),vec3(.0055,.0175,.088),up*up)*mix(.55,1.,moon_k);
  vec2 q=(vec2(c)+.5)*cell; vec2 ds=q-star_px.xy; float rs=length(ds);
  sky+=vec3(1.,.62,.26)*star_px.z*(.030*exp(-rs/90.)+.0035*exp(-rs/300.));
  vec3 col=vec3(0.); int g=0; vec3 ground=sky;
  if(m>=0){
    col=total[m]/n[m]; if(m==12) col=peak;
    if(m==5) col=mix(col,peak,.5); if(m==4) col=mix(col,peak,.15);
    float most=1e-4; for(int i=0;i<6;i++) most=max(most,z[i]);
    for(int i=0;i<6;i++) z[i]=pow(z[i]/most,m==9||m==6||m==7||m==4?1.35:1.);
    float Lu=1.-exp(-2.3*luma(col));
    float D=m==9||m==8?1.05:m>=10?mix(.02,1.,pow(Lu,.8)):mix(.16,1.12,pow(Lu,.55));
    float phase=h2(c,3); int slot=int(floor(t*TEMPO[m]*(.6+.8*h2(c,4))+phase*17.));
    if(m==12){ float a=luma(col); int k=a>.9?3:a>.42?2:a>.2?1:0;
      g=int(texelFetch(SETS,ivec2(k,m),0).r+.5); }
    else g=pick(m,z,D,c,slot);
    float tin=h2(c,slot+11)-.5, tin2=h2(c,slot+29)-.5;
    if(m==0){ col*=vec3(1.+1.1*tin2,1.+.36*tin,1.+1.3*tin); col*=1.15+.55*tin2; }
    else if(m<10) col*=1.+.35*tin;
    if(m==0||m==1||m==3){ float gl=h2(c,slot*3+5);
      if(gl>.985) col=col*2.2+vec3(.30,.36,.38)*cover; }
    col*=mix(.80,1.35,1.-D*.6);
    float nf=n[10]+n[11]; if(nf>0.) ground=mix(sky,(total[10]*.12+total[11]*.42)/nf,min(nf/12.,1.));
    if(m<10) ground=mix(ground,everything/24.*.034,smoothstep(.35,.95,cover));
    if(m==11) col*=1.5;
    if(m==10&&h2(c,2)>.30+1.9*Lu) g=0;
  }
  if((m<0||m==11||(m==12))&&v<horizon+.06){
    vec2 sp=vec2(c)+sky_off;
    float milky=exp(-pow((sp.x*.62+sp.y*-.50-6.)/15.,2.));
    float nb=milky*fbm(sp*.085)*1.9; float hh=h2(ivec2(sp),1);
    if(m<0&&hh<nb*.52-.06){ g=int(texelFetch(SETS,ivec2(hh<nb*.16?1:0,13),0).r+.5);
      float tw=.7+.3*sin(t*(1.+3.*h2(c,8))+h2(c,9)*TAU);
      col=mix(vec3(.10,.15,.42),vec3(.27,.20,.48),h2(c,6))*(.35+1.1*nb)*tw; }
  }
  if(star_px.z>.001&&(m<0||m>=10)&&m!=10){
    float a=atan(ds.y,ds.x)+.05*sin(t*.7), k=round(a/(TAU/8.)), start=a-k*TAU/8.;
    float longer=mod(k,2.)==0.?1.:.62, perp=abs(sin(start))*rs;
    float reach=(150.+520.*flash+22.*sin(t*3.+k*1.7))*longer;
    float f=1.-rs/reach; if(perp<6.5&&f>0.&&rs>34.&&cos(start)>0.){
      int ki=int(mod(k+8.,4.)); g=int(texelFetch(SETS,ivec2(12+ki,13),0).r+.5);
      col=max(col,vec3(1.,.78,.42)*f*f*(.8+3.2*flash)*min(star_px.z,1.3)); } }
  if(cc.y>=grid.y-3){ float hn=(.25+3.1*fbm(vec2(float(c.x)*.075,3.)))*drift;
    float line=float(grid.y-1-cc.y); if(line<hn-.15){ float zz[6]=float[6](.9,.9,1.,1.,1.,1.);
      float full=clamp(hn-line,0.,1.); g=pick(1,zz,.40+.36*full,c,int(floor(t*.8+h2(c,2)*9.)));
      col=vec3(.34,.47,.82)*(.25+.75*full)*(.7+.5*h2(c,12)); ground=vec3(.010,.019,.050); } }
  if(band>0.&&cc.y>=grid.y-5&&cc.y<grid.y-2&&m>=10){ col*=1.-.9*band; }
  o_a=vec4(col,float(g)); o_b=vec4(ground,cover);
}
"""
)

LETTERS_FS = """
#version 410 core
layout(location=0) out vec4 o; uniform sampler2D A; uniform sampler2D B; uniform sampler2D ATL;
uniform vec2 cell; uniform ivec2 grid; uniform float tall;
void main(){ vec2 p=vec2(gl_FragCoord.x,tall-gl_FragCoord.y);
  if(p.y>=float(grid.y)*cell.y){ o=vec4(0.); return; }
  ivec2 c=ivec2(p/cell); vec2 f=p-vec2(c)*cell; ivec2 k=ivec2(c.x,grid.y-1-c.y);
  vec2 q=p/cell/vec2(grid); q.y=1.-q.y;
  vec4 a=texelFetch(A,k,0), b=texture(B,q); int g=int(a.a+.5);
  float ink=texelFetch(ATL,ivec2(int(f.x)+g*int(cell.x),int(f.y)),0).r;
  o=vec4(b.rgb+a.rgb*ink*1.75,1.); }
"""

FLAKES_VS = """
#version 410 core
in vec2 in_v; in vec4 f_pos; in vec4 f_col; in vec2 f_info;
uniform vec2 canvas; out vec2 uv; out vec4 v_c; out float v_d;
flat out float v_g; flat out float v_lod;
void main(){ uv=vec2(in_v.x*.5+.5,in_v.y*.5+.5); v_c=f_col; v_g=f_info.x; v_lod=f_info.y;
  v_d=f_pos.w; vec2 p=f_pos.xy+in_v*f_pos.z; p.y=canvas.y-p.y;
  p.y=p.y; gl_Position=vec4(p/canvas*2.-1.,0.,1.); }
"""
FLAKES_FS = """
#version 410 core
in vec2 uv; in vec4 v_c; flat in float v_g; flat in float v_lod; in float v_d; out vec4 o;
uniform sampler2DArray GLYPHS; uniform sampler2D DIST; uniform vec2 canvas; uniform float art;
void main(){ float a=textureLod(GLYPHS,vec3(uv,v_g),v_lod).r*v_c.a;
  vec2 p=vec2(gl_FragCoord.x,canvas.y-gl_FragCoord.y);
  if(p.y<art){ float d=texture(DIST,vec2(p.x/canvas.x,1.-p.y/art)).r; if(d<v_d) a*=.0; }
  o=vec4(v_c.rgb*a,a*.85); }
"""

BLUR_FS = """
#version 410 core
in vec2 uv; out vec4 o; uniform sampler2D T; uniform vec2 pitch; uniform float threshold;
vec4 L(vec2 p){ vec4 c=texture(T,p); if(threshold<=0.) return c; float m=max(c.r,max(c.g,c.b));
  return c*mix(.32,1.,smoothstep(.45,1.7,m)); }
void main(){ vec4 s=L(uv)*.227; s+=(L(uv+pitch*1.385)+L(uv-pitch*1.385))*.316;
  s+=(L(uv+pitch*3.231)+L(uv-pitch*3.231))*.0703; o=s; }
"""

FINAL_FS = (
    HEAD
    + """
in vec2 uv; out vec4 o;
uniform sampler2D C; uniform sampler2D B0; uniform sampler2D B1; uniform sampler2D B2;
uniform sampler2D B3; uniform sampler2D CODE; uniform sampler2D LABELS; uniform vec2 canvas;
uniform float art; uniform float header; uniform float scroll; uniform float live_y;
uniform float pitch; uniform float wave; uniform float flash; uniform vec2 code_size;
vec3 lin(vec3 c){ return pow(c,vec3(2.2)); }
vec3 tone(vec3 c){ c=c*1.12; float l=max(c.r,max(c.g,c.b)); vec3 k=1.-exp(-c*1.35);
  float m=1.-exp(-l*1.35); vec3 s=c/max(l,1e-5)*m; return mix(s,k,.22); }
void main(){
  vec2 p=vec2(gl_FragCoord.x,canvas.y-gl_FragCoord.y);
  vec3 light=texture(B0,uv).rgb*.10+texture(B1,uv).rgb*.13+texture(B2,uv).rgb*.15
    +texture(B3,uv).rgb*.09;
  vec3 c=texelFetch(C,ivec2(gl_FragCoord.xy),0).rgb+light*(1.+.5*flash);
  vec3 r;
  if(p.y<art){ vec2 q=(p/vec2(canvas.x,art)-.5); c*=1.-.55*pow(length(q*vec2(1.,.92))*1.25,3.2);
    r=pow(tone(c),vec3(1./2.2)); }
  else { float y=p.y-art; vec3 base=vec3(.016,.030,.066);
    if(y<header) base=vec3(.034,.054,.106);
    else { float yc=y-header+scroll; float ry=y-header-live_y;
      if(ry>=0.&&ry<pitch) base=vec3(.072,.108,.200);
      vec4 k=vec4(0.); if(yc>=0.&&yc<code_size.y) k=texelFetch(CODE,ivec2(int(p.x),int(yc)),0);
      float sf=smoothstep(0.,44.,y-header)*smoothstep(0.,60.,canvas.y-p.y);
      float w=exp(-pow((y-wave)/70.,2.));
      base=mix(base,k.rgb*(1.+1.1*w)+vec3(.35,.24,.08)*w,k.a*mix(.22,1.,sf));
      base+=vec3(.10,.07,.02)*w; }
    r=base+pow(tone(texelFetch(C,ivec2(gl_FragCoord.xy),0).rgb+light*.7),vec3(1./2.2))*.9; }
  if(p.y<art+header){ vec4 h=texelFetch(LABELS,ivec2(p),0); r=mix(r,h.rgb,h.a); }
  r+=(h2(ivec2(gl_FragCoord.xy),int(t*30.))-.5)/255.;
  o=vec4(r,1.); }
"""
)
