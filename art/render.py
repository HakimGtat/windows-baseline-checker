"""Renders the report's pictures: the bare board, then each check passed, failed and unknown.

Run it in Blender's Python (pip install bpy pillow): python art/render.py <output folder> [board] [key] [check ids] [Unknown]
"Unknown" alone redraws only the empty sockets.
Then run art/places.py.
"""
import sys,os,json,tempfile
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from board import *
from PIL import Image
import numpy as np
out=sys.argv[1]; only=sys.argv[2:]; quick='Unknown' in only; os.makedirs(out,exist_ok=True); tmp=tempfile.mkdtemp()
PX=2100; frame(PX); H=sc.render.resolution_y; U=PX/(x1-x0); r=sc.render
def px(p): a,b=flat(p); return (a-x0)*U,(y1-b)*U
B=base(); P={}
for i in PLACES:
    for s in('Pass','Fail'): P[i,s]=part(i,s)
    P[i,'Unknown']=empty(i)
g=bpy.data.meshes.new('g'); g.from_pydata([(-40,-40,-.51),(40,-40,-.51),(40,40,-.51),(-40,40,-.51)],[],[(0,1,2,3)]); GR=bpy.data.objects.new('g',g); sc.collection.objects.link(GR); g.materials.append(mat('ground','#ffffff',.9,0,0))
K={s:part('',s) for s in('Pass','Fail')}; q=Kit((0,0,.012)); socket(q,S/2,-S/2); K['Unknown']=q.objs
ALL=B+[o for v in K.values() for o in v]+[o for v in P.values() for o in v]+[GR]
def setup(show,light=(),catch=()):
    """show: drawn. light: only affects the light. catch: only shows the shadows that fall on it."""
    S_,L,C=map(set,(show,light,catch))
    for o in ALL:
        o.hide_render=o not in S_ and o not in L and o not in C
        o.visible_camera=o not in L; o.is_shadow_catcher=o in C
def crop(box):
    r.use_border=r.use_crop_to_border=True; a,b,c_,d=box
    r.border_min_x,r.border_max_x,r.border_min_y,r.border_max_y=a/PX,c_/PX,1-d/H,1-b/H
def grab(n,samples):
    f=os.path.join(tmp,n+'.png'); shot(f,samples); return np.asarray(Image.open(f).convert('RGBA')).astype(float)/255
def over(obj,sh):
    # Browsers mix colours in sRGB, so the shadow's strength is converted from linear light first.
    # Very faint shadow is dropped, so a picture has no visible edge.
    a=obj[...,3:]; t=np.clip((sh[...,3:]-.07)/.93,0,1); s=1-(1-t)**(1/2.2); A=a+s*(1-a)
    dark=np.array([.05,.06,.2]); rgb=(obj[...,:3]*a+dark*s*(1-a))/np.maximum(A,1e-6)
    return np.concatenate([rgb,A],-1)
def save(n,im,x,y,q=88):
    im8=(np.clip(im,0,1)*255+.5).astype('uint8'); im8[im8[...,3]<3]=0; I=Image.fromarray(im8,'RGBA'); b=I.getchannel('A').getbbox(); I=I.crop(b)
    I.save(os.path.join(out,n+'.webp'),quality=q,method=6,alpha_quality=90)
    json.dump(dict(x=x+b[0],y=y+b[1],w=I.width,h=I.height),open(os.path.join(out,n+'.json'),'w'))
if not only or 'board' in only:
    crop((0,0,PX,H)); setup(B); o=grab('b',96); setup((),B,[GR]); s=grab('bs',64); save('board',over(o,s),0,0,86)
for i,(row,slot,_,_2) in PLACES.items():
    if only and i not in only and not quick: continue
    cx,cy=centre(row,slot); X,Y=px((cx,cy,0)); box=(max(0,int(X-2.15*U)),max(0,int(Y-3.1*U)),min(PX,int(X+2.0*U)),min(H,int(Y+1.45*U)))
    crop(box)
    behind=B+[o for j,v in PLACES.items() if v[0]+v[1]<row+slot for o in P[j,'Pass']]
    for s in() if quick else('Pass','Fail'):
        setup(P[i,s],B); o=grab('o',72); setup((),P[i,s],behind); h=grab('h',40); save(f'{i}-{s}',over(o,h),box[0],box[1])
    setup(P[i,'Unknown'],B); o=grab('o',64); save(f'{i}-Unknown',o,box[0],box[1])
if not only or 'key' in only:                              # small pictures for the counts
    X,Y=px((S/2,-S/2,.4)); crop((int(X-1.7*U),int(Y-1.6*U),int(X+1.7*U),int(Y+1.6*U)))
    for s,v in K.items():
        setup(v); im=grab('k',64); I=Image.fromarray((im*255+.5).astype('uint8'),'RGBA'); I.crop(I.getchannel('A').getbbox()).resize((lambda b:(192,round(192*(b[3]-b[1])/(b[2]-b[0]))))(I.getchannel('A').getbbox()),Image.LANCZOS).save(os.path.join(out,f'key-{s}.webp'),quality=88,method=6)
json.dump(dict(unit=U,origin=px((0,0,0)),pitch=PITCH,places={i:v[:2] for i,v in PLACES.items()}),open(os.path.join(out,'view.json'),'w'))
