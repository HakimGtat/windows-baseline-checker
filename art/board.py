"""Builds the report's circuit board in Blender: one model for each check, passed (blue) or failed (red)."""
import bpy, math, random, sys, os
from mathutils import Vector, Matrix
R=math.radians
HERE=os.path.dirname(os.path.abspath(__file__))
S,PITCH,M,CARR=2.0,2.4,.8,.34      # tile side, tile spacing, board margin, tile thickness
LIFT=.62                           # how far a failed tile sticks out
W,D=3*PITCH+S,2*PITCH+S

bpy.ops.wm.read_factory_settings(use_empty=True)
sc=bpy.context.scene
FONT=bpy.data.fonts.load(os.path.join(HERE,'label.ttf'))

def lin(h):
    c=[int(h[i:i+2],16)/255 for i in (1,3,5)]
    return [x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in c]+[1]
def mat(name,col,rough=.42,metal=0,coat=.25,glass=False):
    m=bpy.data.materials.new(name); m.use_nodes=True
    b=m.node_tree.nodes['Principled BSDF']; I=b.inputs
    I['Base Color'].default_value=lin(col); I['Roughness'].default_value=rough; I['Metallic'].default_value=metal
    I['Coat Weight'].default_value=coat; I['Coat Roughness'].default_value=.25
    if glass: I['Transmission Weight'].default_value=.85; I['Roughness'].default_value=.05; I['IOR'].default_value=1.2
    return m
GOLD=mat('gold','#f2bd55',.35,.75,0)
SETS={
 'Pass':dict(tile=mat('p.tile','#4a74f2'),acc=mat('p.acc','#3560e6'),dark=mat('p.dark','#16296f',.5),main=mat('p.main','#eef1ff'),soft=mat('p.soft','#a9bfff'),glass=mat('p.glass','#cfe0ff',glass=True)),
 'Fail':dict(tile=mat('f.tile','#fb5333'),acc=mat('f.acc','#ee3f20'),dark=mat('f.dark','#7a1609',.5),bad=True,main=mat('f.main','#fff1ec'),soft=mat('f.soft','#ffb7a3'),glass=mat('f.glass','#ffdcd0',glass=True)),
}
BOARD=mat('board','#2446b4',.5); EDGE=mat('edge','#1c3796',.55); TRACE=mat('trace','#5078ea',.45); SOCK=mat('socket','#14246a',.6); PIT=mat('pit','#0a1340',.8)
SILK=mat('silk','#e9eeff',.6,0,0); CAP=mat('cap','#dfe6ff'); INK=mat('ink','#13215c',.5)

class Kit:
    """Adds shapes to one model. Positions are from the middle of the model's base."""
    def __init__(s,o,mats=None): s.o=Vector(o); s.objs=[]; s.m=mats
    def _fin(s,ob,m,at,rot,bev=0,seg=3,smooth=True):
        ob.matrix_world=Matrix.Translation(s.o+Vector(at))@Matrix.Rotation(R(rot[2]),4,'Z')@Matrix.Rotation(R(rot[1]),4,'Y')@Matrix.Rotation(R(rot[0]),4,'X')
        ob.data.materials.clear(); ob.data.materials.append(s.m[m] if isinstance(m,str) else m)
        if bev:
            b=ob.modifiers.new('b','BEVEL'); b.width=bev; b.segments=seg; b.limit_method='ANGLE'; b.angle_limit=R(40); b.harden_normals=False
        if smooth and ob.type=='MESH':
            for p in ob.data.polygons: p.use_smooth=True
            e=ob.modifiers.new('e','EDGE_SPLIT') if not bev else None
            if e: e.split_angle=R(35)
            if bev:
                w=ob.modifiers.new('w','WEIGHTED_NORMAL'); w.keep_sharp=False
        s.objs.append(ob); return ob
    def box(s,m,size,at,rot=(0,0,0),bev=.03,seg=3):
        x,y,z=[v/2 for v in size]
        v=[(a*x,b*y,c*z) for a in(-1,1) for b in(-1,1) for c in(-1,1)]
        f=[(0,1,3,2),(4,6,7,5),(0,4,5,1),(2,3,7,6),(0,2,6,4),(1,5,7,3)]
        me=bpy.data.meshes.new('box'); me.from_pydata(v,[],f); me.validate(); ob=bpy.data.objects.new('box',me); sc.collection.objects.link(ob)
        return s._fin(ob,m,at,rot,min(bev,min(size)*.45),seg)
    def _op(s,ob,m,at,rot,bev=0): return s._fin(ob,m,at,rot,bev)
    def cyl(s,m,r,h,at,rot=(0,0,0),bev=.02,r2=None,n=48):
        bpy.ops.mesh.primitive_cone_add(vertices=n,radius1=r,radius2=r if r2 is None else r2,depth=h); return s._op(bpy.context.object,m,at,rot,bev)
    def ball(s,m,r,at,scale=(1,1,1)):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=48,ring_count=24,radius=r); ob=bpy.context.object
        for v in ob.data.vertices: v.co=[a*b for a,b in zip(v.co,scale)]
        return s._op(ob,m,at,(0,0,0))
    def ring(s,m,r,t,at,rot=(0,0,0)):
        bpy.ops.mesh.primitive_torus_add(major_radius=r,minor_radius=t,major_segments=64,minor_segments=16); return s._op(bpy.context.object,m,at,rot)
    def tube(s,m,pts,t,at=(0,0,0),rot=(0,0,0),smooth=True,cyclic=False):
        c=bpy.data.curves.new('t','CURVE'); c.dimensions='3D'; c.bevel_depth=t; c.bevel_resolution=6; c.use_fill_caps=True; c.resolution_u=16
        if smooth:
            sp=c.splines.new('BEZIER'); sp.bezier_points.add(len(pts)-1)
            for b,p in zip(sp.bezier_points,pts): b.co=p; b.handle_left_type=b.handle_right_type='AUTO'
        else:
            sp=c.splines.new('POLY'); sp.points.add(len(pts)-1)
            for b,p in zip(sp.points,pts): b.co=(*p,1)
        sp.use_cyclic_u=cyclic
        ob=bpy.data.objects.new('t',c); sc.collection.objects.link(ob); return s._fin(ob,m,at,rot,0,smooth=False)
    def arc(s,m,r,a0,a1,t,at,rot=(90,0,0),n=40):
        return s.tube(m,[(r*math.cos(R(a0+(a1-a0)*i/n)),r*math.sin(R(a0+(a1-a0)*i/n)),0) for i in range(n+1)],t,at,rot,smooth=False)
    def slab(s,m,outline,h,at,rot=(0,0,0),bev=.03,holes=()):
        """A flat shape cut from an outline, h thick."""
        c=bpy.data.curves.new('s','CURVE'); c.dimensions='2D'; c.fill_mode='BOTH'; c.extrude=max(h/2-bev,.001); c.bevel_depth=bev; c.bevel_resolution=3
        for o in (outline,*holes):
            sp=c.splines.new('POLY'); sp.points.add(len(o)-1); sp.use_cyclic_u=True
            for b,p in zip(sp.points,o): b.co=(p[0],p[1],0,1)
        c.offset=-bev
        ob=bpy.data.objects.new('s',c); sc.collection.objects.link(ob); return s._fin(ob,m,at,rot,0,smooth=False)
    def text(s,m,t,size,at,rot=(0,0,0),align='CENTER',h=.006):
        c=bpy.data.curves.new('x','FONT'); c.body=t; c.font=FONT; c.size=size; c.align_x=align; c.align_y='CENTER'; c.extrude=h
        ob=bpy.data.objects.new('x',c); sc.collection.objects.link(ob); return s._fin(ob,m,at,rot,0,smooth=False)
def rr(w,h,r,n=8):
    p=[]
    for cx,cy,a in ((w/2-r,h/2-r,0),(-w/2+r,h/2-r,90),(-w/2+r,-h/2+r,180),(w/2-r,-h/2+r,270)):
        p+=[(cx+r*math.cos(R(a+90*i/n)),cy+r*math.sin(R(a+90*i/n))) for i in range(n+1)]
    return p
def circ(r,n=48,cx=0,cy=0): return [(cx+r*math.cos(2*math.pi*i/n),cy+r*math.sin(2*math.pi*i/n)) for i in range(n)]
UP=(90,0,0)   # stands a flat shape up, facing the front of the board

def laptop(k):
    k.box('main',(1.5,.95,.09),(0,-.1,.075),bev=.04)
    k.box('dark',(1.3,.5,.012),(0,.03,.123),bev=.004)
    for r in range(4):
        for c in range(11):
            if r==3 and 2<c<8: continue
            k.box('soft',(.095,.095,.03),(-.575+c*.115,.2-r*.115,.137),bev=.012,seg=2)
    k.box('soft',(.54,.095,.03),(0,-.145,.137),bev=.012)
    k.box('soft',(.42,.22,.01),(0,-.4,.122),bev=.004)
    a=(-14,0,0); L=Matrix.Rotation(R(a[0]),4,'X')
    def on(x,y,z): v=L@Vector((x,y,z)); return (v.x,v.y+.36,v.z+.12)
    k.box('main',(1.5,.07,1.04),on(0,0,.52),a,.035)
    k.box('dark',(1.36,.012,.88),on(0,-.037,.53),a,.004)
    for x in(-1,1):
        for z in(-1,1): k.box('acc' if (x*z)>0 else 'soft',(.31,.02,.31),on(x*.175,-.05,.53+z*.175),a,.008)
    k.cyl('dark',.045,1.1,(0,.36,.12),(0,90,0),.01)
    k.cyl('soft',.012,.01,on(0,-.04,1.0),(76,0,0),0)
def updates(k):
    k.cyl('acc',.42,.1,(0,.08,.05),bev=.03); k.cyl('soft',.3,.05,(0,.08,.12),bev=.015); k.cyl('dark',.045,.2,(0,.08,.2))
    c=(0,.08,.76)
    for a in(0,180):
        k.arc('main',.5,a+38,a+162,.085,c)
        t=R(a+38); p=(c[0]+.5*math.cos(t),c[1],c[2]+.5*math.sin(t))
        d=a+38-90
        tri=[(.27*math.cos(R(d)),.27*math.sin(R(d))),(.21*math.cos(R(d+105)),.21*math.sin(R(d+105))),(.21*math.cos(R(d-105)),.21*math.sin(R(d-105)))]
        k.slab('main',tri,.17,p,UP,.03)
    n=10;g=[]
    for i in range(n):
        for da,r in((-13,.21),(-8,.285),(8,.285),(13,.21)): g.append((r*math.cos(R(i*36+da)),r*math.sin(R(i*36+da))))
    k.slab('acc',g,.17,c,UP,.018,[circ(.09,32)]); k.ring('soft',.125,.018,(c[0],c[1]-.085,c[2]),UP)
def share(k):
    def leaf(m,w,h,t,y,tilt,tab=None,z=.05):
        o=[(-w/2,0),(w/2,0),(w/2,h)]
        o+=[(-w/2,h)] if tab is None else [(tab+.12,h),(tab+.04,h+.13),(-w/2,h+.13)]
        k.slab(m,o,t,(-.05,y,z),(90+tilt,0,0),.015)
    leaf('acc',1.3,.86,.06,.4,-10,-.2)
    for i,(h,x) in enumerate(((.93,0),(.88,.0),(.83,0))): leaf('main',1.14,h,.025,.3-i*.07,-9+i*4)
    for i in range(3): k.box('soft',(.7,.008,.03),(-.1,.18-.02*i,.86-i*.09),(-1,0,0),.002)
    leaf('soft',1.3,.72,.06,.02,14)
    k.box('main',(.46,.012,.2),(-.33,-.09,.42),(14,0,0),.004); 
    for z in(.45,.39): k.box('acc',(.32,.01,.025),(-.33,-.1+(.42-z)*.25,z),(14,0,0),.002)
    k.box('dark',(1.36,.62,.05),(-.05,.17,.025),bev=.02)
    k.tube('dark',[(.6,.35,.1),(.78,.1,.09),(.72,-.3,.07),(.42,-.42,.09)],.042)
    k.box('main',(.24,.2,.17),(.32,-.45,.095),(0,0,12),.025); k.box('soft',(.14,.15,.13),(.15,-.487,.095),(0,0,12),.012)
    for i in range(4): k.box(GOLD,(.1,.014,.01),(.13,-.44-.028*i,.163),(0,0,12),.002)
    k.box('soft',(.17,.07,.02),(.25,-.465,.195),(0,-10,12),.006)
def people(k):
    def one(x,y,f,main,body,tie):
        prof=[(0,0),(.40,0),(.42,.05),(.42,.26),(.36,.42),(.22,.53),(.12,.56),(.1,.66),(0,.66)]
        n=48;v=[];fa=[]
        for r,z in prof:
            for i in range(n): v.append((r*math.cos(2*math.pi*i/n)*f,r*.72*math.sin(2*math.pi*i/n)*f,z*f))
        for j in range(len(prof)-1):
            for i in range(n): a=j*n+i;b=j*n+(i+1)%n; fa.append((a,b,b+n,a+n))
        me=bpy.data.meshes.new('p'); me.from_pydata(v,[],fa); ob=bpy.data.objects.new('p',me); sc.collection.objects.link(ob)
        u=ob.modifiers.new('u','SUBSURF'); u.render_levels=u.levels=2
        k._fin(ob,body,(x,y,.04),(0,0,0))
        k.ball(main,.235*f,(x,y-.01,.04+.84*f),(1,1,1.1))
        k.ball(tie,.248*f,(x,y+.075*f,.04+.9*f),(1,1,1.0))   # hair
        k.slab(main,[(-.15*f,0),(.15*f,0),(0,-.24*f)],.05,(x,y-.225*f,.04+.55*f),(68,0,0),.01)
        k.slab(tie,[(-.035*f,0),(.035*f,0),(.05*f,-.22*f),(0,-.28*f),(-.05*f,-.22*f)],.05,(x,y-.262*f,.04+.5*f),(74,0,0),.008)
    one(.36,.3,.86,'soft','acc','dark'); one(-.24,.02,1.08,'main','soft','acc')
    k.box('main',(.42,.05,.28),(.42,-.42,.18),(-16,0,0),.02); k.box('acc',(.12,.02,.15),(.31,-.45,.18),(-16,0,0),.01)
    for i in range(3): k.box('soft',(.17,.02,.025),(.5,-.452+.013*(1-i),.235-i*.055),(-16,0,0),.003)
def scan(k):
    k.box('main',(1.05,1.2,.05),(-.22,.02,.03),(0,0,6),.015)
    for i in range(7):
        w=(.8,.62,.75,.5,.8,.7,.4)[i]
        k.box('soft',(w,.045,.012),(-.62+w/2+.02*(i-3)*-.0,.47-i*.14,.06),(0,0,6),.003)
    # a bug on the page, under the lens
    k.ball('dark',.13,(.0,-.12,.1),(.8,1.15,.6)); k.ball('acc',.07,(.0,-.29,.09),(1,.8,.7))
    for sx in(-1,1):
        for y in(-.2,-.12,-.03): k.tube('dark',[(sx*.08,y,.1),(sx*.17,y-.01,.13),(sx*.22,y-.04,.055)],.013)
    c=Vector((.12,-.02,.62)); rot=(62,0,18)
    k.ring('acc',.42,.062,c,rot); k.ring('main',.42,.03,c+Vector((.0,-.05,.03)),rot); k.cyl('glass',.4,.035,c,rot,.01)
    q=Matrix.Rotation(R(18),4,'Z')@Matrix.Rotation(R(62),4,'X'); d=q@Vector((math.cos(R(-48)),math.sin(R(-48)),0))
    p=[c+d*t for t in(.46,.6,.6,.98)]
    k.tube('main',[p[0],p[1]],.045,smooth=False); k.tube('dark',[p[2],p[3]],.085,smooth=False)
def cards(k):
    k.box('acc',(1.42,1.02,.08),(0,.05,.04),bev=.03)
    k.box('acc',(1.42,.07,.58),(0,-.42,.3),bev=.025); k.box('acc',(1.42,.07,.72),(0,.52,.38),bev=.025)
    for x in(-.675,.675): k.box('acc',(.07,1.0,.5),(x,.05,.28),bev=.025)
    random.seed(4)
    for i in range(11):
        y=.42-i*.073; h=.78+random.uniform(-.02,.03); t=(i%4)
        m='main' if i not in(3,7) else 'soft'
        k.box(m,(1.24,.024,h),(0,y,.08+h/2),(-7,0,0),.008)
        k.box('soft' if m=='main' else 'dark',(.27,.026,.13),(-.45+t*.3,y+.05,.08+h+.05),(-7,0,0),.01)
    k.box('main',(.62,.02,.24),(0,-.46,.34),bev=.008); k.box('soft',(.42,.02,.035),(0,-.473,.38),bev=.003); k.box('soft',(.3,.02,.035),(0,-.473,.3),bev=.003)
    k.arc(GOLD,.1,180,360,.018,(0,-.47,.17))
def shield(k):
    def sh(f):
        p=[]
        for i in range(17): t=i/16; p.append((-.56+1.12*t,.52+.13*math.sin(math.pi*t)**.8 if 0<t<1 else .52))
        r=[(.56,.52),(.57,.2),(.52,-.1),(.4,-.36),(.22,-.57),(0,-.7)]
        q=[]
        for a,b in zip(r,r[1:]):
            for j in range(4): q.append((a[0]+(b[0]-a[0])*j/4,a[1]+(b[1]-a[1])*j/4))
        q.append(r[-1]); p=p+q[1:]+[(-x,y) for x,y in q[1:-1]][::-1]
        return [(x*f,y*f) for x,y in p]
    k.box('acc',(1.0,.6,.1),(0,.1,.05),bev=.04); k.box('soft',(.72,.42,.08),(0,.1,.13),bev=.03)
    z=.83
    k.slab('main',sh(1),.2,(0,.1,z),UP,.05); k.slab('acc',sh(.83),.06,(0,.0,z),UP,.02); k.slab('tile',sh(.7),.05,(0,-.03,z),UP,.02)
    if 'bad' in k.m:                                       # a cross, not a tick, when the check failed
        for a in(-1,1): k.tube('main',[(-.19,-.19*a+.04,0),(.19,.19*a+.04,0)],.062,(0,-.075,z),UP,smooth=False)
    else: k.tube('main',[(-.22,.0,0),(-.06,-.17,0),(.26,.2,0)],.062,(0,-.075,z),UP,smooth=False)
    for x,y in((-.47,.45),(.47,.45),(-.47,0),(.47,0),(0,-.6)): k.ball(GOLD,.032,(x,-.01,z+y))
def wall(k):
    random.seed(2); k.box('dark',(1.5,.5,.07),(0,.12,.035),bev=.02); bad='bad' in k.m
    k.box('soft',(1.4,.27,.52 if bad else 1.04),(0,.12,.32 if bad else .58),bev=.01)
    if bad: k.box('soft',(.72,.27,.55),(.34,.12,.82),bev=.01)
    rows=6; h=.158
    for r in range(rows):
        z=.09+h/2+r*(h+.02); n=4; w=.355; off=0 if r%2 else -w/2
        x=-.72+off
        while x<.72:
            a=max(x,-.72); b=min(x+w-.02,.72); x+=w
            if b-a<.05 or ('bad' in k.m and r>2 and (a+b)/2<-.12-(5-r)*.12): continue   # a failed firewall has a gap
            j=random.uniform(-.012,.018)
            k.box(random.choice(['main','main','main','tile','acc']),(b-a,.36,h),((a+b)/2,.12+j,z),bev=.02,seg=2)
    k.box('acc',(.86 if bad else 1.56,.46,.09),(.35 if bad else 0,.12,1.17),bev=.025)
    if bad: k.box('main',(.33,.36,h),(-.3,-.34,.1),(0,0,24),.02); k.box('tile',(.33,.36,h),(-.62,-.2,.1),(0,0,-12),.02)
    def flame(m,f,x,y,z):
        o=[(.05,.8),(.12,.5),(.25,.28),(.27,.05),(.15,-.14),(-.13,-.14),(-.27,.04),(-.27,.3),(-.33,.48),(-.17,.36),(-.1,.26),(-.06,.5)]
        corner={0,8,10}
        c=bpy.data.curves.new('f','CURVE'); c.dimensions='2D'; c.fill_mode='BOTH'; c.extrude=.05*f; c.bevel_depth=.035*f; c.bevel_resolution=4
        s=c.splines.new('BEZIER'); s.bezier_points.add(len(o)-1); s.use_cyclic_u=True
        for n,(b,p) in enumerate(zip(s.bezier_points,o)): b.co=(p[0]*f,p[1]*f,0); b.handle_left_type=b.handle_right_type='VECTOR' if n in corner else 'AUTO'
        ob=bpy.data.objects.new('f',c); sc.collection.objects.link(ob); k._fin(ob,m,(x,y,z),UP,0,smooth=False)
    flame('acc',.82,.36,-.22,.16); flame('soft',.54,.35,-.3,.12); flame('main',.3,.34,-.36,.09)
def drive(k):
    k.box('main',(1.5,1.12,.2),(0,.04,.1),bev=.06); k.box('dark',(1.36,.98,.03),(0,.04,.2),bev=.01)
    k.cyl('soft',.45,.03,(-.2,.06,.235),bev=.008)
    k.ring('main',.33,.006,(-.2,.06,.251)); k.ring('main',.24,.006,(-.2,.06,.251)); k.cyl('main',.12,.05,(-.2,.06,.26),bev=.012); k.cyl('acc',.05,.06,(-.2,.06,.27),bev=.01)
    k.cyl('acc',.1,.08,(.5,-.27,.25)); k.slab('main',[(-.05,-.06),(.05,-.06),(.02,.5),(-.02,.5)],.035,(.5,-.27,.29),(0,0,58),.008)
    for x in(-.68,.68):
        for y in(-.45,.53): k.cyl(GOLD,.035,.02,(x,y,.205),bev=.005)
    # padlock
    x,y,z=(.2,-.02,.28)
    k.box('acc',(.74,.34,.56),(x,y,z+.28),bev=.08,seg=5); k.box('tile',(.58,.03,.4),(x,y-.17,z+.28),bev=.012)
    t=.062; o=.17 if 'bad' in k.m else 0                     # the lock is open when the check failed
    k.tube('main',[(x-.22,y,z+.5),(x-.22,y,z+.74+o),(x-.155,y,z+.9+o),(x,y,z+.965+o),(x+.155,y,z+.9+o),(x+.22,y,z+.74+o),(x+.22,y,z+.5+o*1.35)],t)
    for s in(-1,1): k.ring('dark',.075,.02,(x+s*.22,y,z+.56))
    k.cyl('main',.105,.03,(x,y-.19,z+.32),UP,.008); k.cyl('dark',.05,.03,(x,y-.2,z+.33),UP,.004); k.box('dark',(.045,.03,.13),(x,y-.2,z+.26),bev=.008)
def chip(k):
    k.box('dark',(1.12,1.0,.24),(0,.05,.2),bev=.035); k.box('acc',(.84,.72,.05),(0,.05,.33),bev=.02); k.box('main',(.6,.5,.05),(0,.05,.37),bev=.02)
    for s in(-1,1):
        for i in range(8):
            y=.42-i*.106
            k.box(GOLD,(.12,.055,.03),(s*.6,y,.2),bev=.008,seg=2); k.box(GOLD,(.03,.055,.18),(s*.655,y,.12),bev=.008,seg=2); k.box(GOLD,(.12,.055,.03),(s*.71,y,.03),bev=.008,seg=2)
    k.cyl('soft',.04,.01,(-.46,-.36,.325),bev=0)
    # a key on the lid
    k.ring('acc',.095,.032,(-.13,.05,.41)); k.box('acc',(.3,.055,.05),(.11,.05,.41),bev=.012)
    for x in(.16,.24): k.box('acc',(.045,.1,.05),(x,0,.41),bev=.01)
    for x in(-.42,-.14,.14,.42):
        k.box('main',(.09,.1,.07),(x,-.58,.04),bev=.012); k.box(GOLD,(.03,.105,.075),(x-.055,-.58,.04),bev=.006,seg=2); k.box(GOLD,(.03,.105,.075),(x+.055,-.58,.04),bev=.006,seg=2)
def power(k):
    k.box('main',(1.36,1.14,.16),(0,.05,.08),bev=.075,seg=5)
    for x in(-.56,.56):
        for y in(-.4,.5): k.cyl(GOLD,.045,.02,(x,y,.165),bev=.006); 
    k.cyl('dark',.5,.08,(0,.05,.18),bev=.02); k.ring('soft',.47,.045,(0,.05,.22))
    k.cyl('acc',.4,.24,(0,.05,.31),bev=.07); k.cyl('tile',.31,.02,(0,.05,.435),bev=.008)
    k.arc('main',.17,125,415,.03,(0,.05,.455),(0,0,0)); k.tube('main',[(0,.13,0),(0,.27,0)],.03,(0,.05,.455),smooth=False)
    for i in range(3): k.cyl('soft' if i else 'acc',.03,.03,(-.12+i*.12,-.44,.17),bev=.01)
def usb(k):
    # a stick going into its port
    k.box('dark',(.42,1.0,.62),(.52,.05,.31),bev=.05); k.box('soft',(.03,.74,.36),(.305,.05,.34),bev=.01); k.box('dark',(.03,.62,.24),(.292,.05,.34),bev=.006)
    k.box('main',(.42,.5,.17),(.2,.05,.34),bev=.02)
    for y in(-.08,.18): k.box('dark',(.08,.08,.012),(.17,y,.424),bev=.004)
    k.box('main',(.82,.7,.34),(-.38,.05,.34),bev=.08,seg=5); k.box('acc',(.5,.71,.35),(-.4,.05,.34),bev=.075,seg=5)
    k.box('main',(.3,.4,.02),(-.4,.05,.515),bev=.008)
    # play mark, because AutoPlay runs things from it
    k.slab('acc',[(-.075,-.11),(-.075,.11),(.11,0)],.02,(-.4,.05,.53),(0,0,0),.004)
    k.box('dark',(.4,.4,.16),(-.4,.05,.08),bev=.03)
    k.ring('soft',.12,.026,(-.86,.05,.34))
    k.cyl('soft',.03,.02,(-.12,-.2,.505),bev=.004)
    for y in(-.33,.43): k.cyl(GOLD,.035,.02,(.6,y,.62),bev=.005)

PLACES={ # id: row, slot, printed name, model
 'BL-06':(0,0,'Version',laptop),'BL-12':(0,1,'Updates',updates),'BL-07':(0,2,'SMB 1',share),'BL-08':(0,3,'Accounts',people),
 'BL-03':(1,0,'Scanning',scan),'BL-04':(1,1,'Definitions',cards),'BL-05':(1,2,'Tampering',shield),'BL-02':(1,3,'Firewall',wall),
 'BL-01':(2,0,'Encryption',drive),'BL-11':(2,1,'TPM',chip),'BL-10':(2,2,'Secure Boot',power),'BL-09':(2,3,'AutoPlay',usb)}
def centre(row,slot): return (slot*PITCH+S/2,-(row*PITCH+S/2))
def part(i,state):
    row,slot,name,fn=PLACES.get(i,(0,0,'',None)); x,y=centre(row,slot); m=SETS[state]; z=.12+(LIFT if state=='Fail' else 0)
    k=Kit((x,y,z),m)
    k.slab('tile',rr(S,S,.16),CARR,(0,0,CARR/2),bev=.045)
    k.slab('acc',rr(1.78,1.34,.1),.03,(0,.2,CARR+.006),bev=.01)
    for sx in(-.86,.86): k.cyl(GOLD,.045,.02,(sx,-.78,CARR+.005),bev=.006)
    if name: k.text(m['main'],name,.27,(0,-.76,CARR+.004))
    for sx in range(7) if state=='Fail' else ():           # legs, seen when a tile has popped out
        for sy in(-1,1): k.box(GOLD,(.07,.04,.42),((sx-3)*.25,sy*.8,-.2),bev=.012,seg=2)
        if 0<sx<6: 
            for sy in(-1,1): k.box(GOLD,(.04,.07,.42),(sy*.8,(sx-3)*.25,-.2),bev=.012,seg=2)
    k2=Kit((x,y+.18,z+CARR+.02),m)
    if fn: fn(k2)
    return k.objs+k2.objs
def socket(q,x,y):
    q.slab(SOCK,rr(1.94,1.94,.14),.1,(x,y,.04),bev=.02,holes=[rr(1.36,1.36,.08)]); q.slab(PIT,rr(1.4,1.4,.08),.012,(x,y,.0),bev=.002)
    for a in range(7):
        for sy in(-1,1): q.box(GOLD,(.11,.09,.02),(x+(a-3)*.25,y+sy*.8,.095),bev=.006,seg=2)
        if 0<a<6:
            for sx in(-1,1): q.box(GOLD,(.09,.11,.02),(x+sx*.8,y+(a-3)*.25,.095),bev=.006,seg=2)
    for a in range(4):
        for b in range(4): q.cyl(TRACE,.045,.012,(x-.42+a*.28,y-.42+b*.28,.012),bev=0,n=16)
def empty(i):
    row,slot,name,fn=PLACES[i]; x,y=centre(row,slot); k=Kit((x,y,.0),SETS['Pass'])
    return [k.slab(PIT,rr(1.36,1.36,.07),.03,(0,0,.03),bev=.004),k.text(k.m['soft'],'?',.95,(0,.17,.05)),k.text(k.m['main'],name,.235,(0,-.47,.05))]
def base():
    k=Kit((W/2,-D/2,0)); bw,bd=W+2*M,D+2*M
    k.slab(EDGE,rr(bw,bd,.35),.5,(0,0,-.26),bev=.04); k.slab(BOARD,rr(bw-.05,bd-.05,.33),.05,(0,0,-.015),bev=.012)
    q=Kit((0,0,.012))
    for r,s,n,f in PLACES.values(): socket(q,*centre(r,s))
    def tr(p,w=.022): q.tube(TRACE,[(a,b,.004) for a,b in p],w,smooth=False)
    def via(x,y): q.cyl(GOLD,.05,.014,(x,y,.012),bev=0,n=20)
    G=PITCH-S
    for r in range(2):                                     # traces in the gaps between rows
        y0=-(S+r*PITCH)
        for j in range(4):
            y=y0-.08-j*.08; a=-.5+j*.1; b=W+.35-j*.12; tr([(a,y),(b,y)]) 
            via(a,y); via(b,y)
    for s in range(3):
        x0=S+s*PITCH
        for j in range(3):
            x=x0+.1+j*.1; tr([(x,.3-j*.1),(x,-D-.25+j*.08)]); via(x,.3-j*.1)
    for j in range(5): tr([(-.28-j*.08,-.3-j*.12),(-.28-j*.08,-D+.6-j*.1),(-.1-j*.02,-D-.2-j*.06),(1.2+j*.5,-D-.2-j*.06)])
    for j in range(4): tr([(.6+j*.1,.24+j*.08),(W-1-j*.3,.24+j*.08)]); via(W-1-j*.3,.24+j*.08)
    # small parts round the edge
    def smd(x,y,rot=0,m=CAP):
        q.box(m,(.2,.13,.09),(x,y,.05),(0,0,rot),.015,2)
        c,s=math.cos(R(rot))*.11,math.sin(R(rot))*.11
        for d in(-1,1): q.box(GOLD,(.05,.14,.095),(x+d*c,y+d*s,.05),(0,0,rot),.01,2)
    for x in(1.0,1.4,1.8,5.1,5.5,8.4): smd(x,-D-.52)
    for y in(-1.7,-2.05,-4.5,-4.85,-6.1): smd(W+.42,y,90,INK if y in(-2.05,-4.85) else CAP)
    for x in(3.2,3.6,7.9): smd(x,.62,0,INK)
    for x in(6.35,6.85,7.35):                              # capacitors
        q.cyl(INK,.2,.05,(x,-D-.42,.03)); q.cyl(CAP,.17,.36,(x,-D-.42,.22),bev=.035); q.box(TRACE,(.12,.03,.012),(x,-D-.44,.405),bev=.002)
    q.box(INK,(1.3,.3,.13),(3.4,-D-.47,.07),bev=.03)
    for j in range(8):
        for d in(-1,1): q.box(GOLD,(.06,.12,.03),(2.87+j*.152,-D-.47+d*.19,.03),bev=.006,seg=2)
    q.box(CAP,(.5,.26,.12),(-.42,-1.6,.07),(0,0,90),.05); q.box(INK,(.8,.34,.12),(-.44,-3.4,.07),(0,0,90),.03)
    for j in range(5):
        for d in(-1,1): q.box(GOLD,(.12,.06,.03),(-.44+d*.21,-3.1-j*.15,.03),bev=.006,seg=2)
    for x in(-.42,W+.42):
        for y in(.42,-D-.42): q.ring(GOLD,.17,.035,(x,y,.012)); q.cyl(PIT,.15,.02,(x,y,.012),bev=0)
    # row names on the right edge
    for r,t in enumerate(('Windows','Defences','Hardware')):
        q.text(SILK,t,.36,(W+M+.002,-(r*PITCH+S/2),-.28),(90,0,90),h=.004)
    return k.objs+q.objs

# camera: true isometric from the front corner; light from the front so shadows fall on tiles that are drawn earlier
LO,HI=(-M,-D-M),(W+M,M)
sc.render.engine='CYCLES'; sc.cycles.use_denoising=True; sc.cycles.denoiser='OPENIMAGEDENOISE'; sc.cycles.max_bounces=6
sc.render.film_transparent=True; sc.view_settings.view_transform='Standard'
sc.render.image_settings.file_format='PNG'; sc.render.image_settings.color_mode='RGBA'
w=bpy.data.worlds.new('w'); sc.world=w; w.use_nodes=True; w.node_tree.nodes['Background'].inputs[0].default_value=(.86,.9,1,1); w.node_tree.nodes['Background'].inputs[1].default_value=.62
sl=bpy.data.lights.new('sun','SUN'); sl.energy=2.6; sl.angle=R(9); so=bpy.data.objects.new('sun',sl); sc.collection.objects.link(so)
so.rotation_euler=Vector((-.3,1,-1.75)).to_track_quat('-Z','Y').to_euler()
VIEW=Vector((1,-1,1)).normalized(); RIGHT=Vector((1,1,0)).normalized(); UPV=VIEW.cross(RIGHT)
def flat(p): v=Vector(p); return v.dot(RIGHT),v.dot(UPV)
c=[flat((x,y,z)) for x in(LO[0],HI[0]) for y in(LO[1],HI[1]) for z in(-.5,0)]
x0,x1=min(a for a,_ in c)-.35,max(a for a,_ in c)+.35; y0,y1=min(b for _,b in c)-.35,max(b for _,b in c)+1.9
cam=bpy.data.cameras.new('c'); cam.type='ORTHO'; cam.ortho_scale=x1-x0; co=bpy.data.objects.new('c',cam); sc.collection.objects.link(co); sc.camera=co
co.matrix_world=Matrix.Translation(RIGHT*(x0+x1)/2+UPV*(y0+y1)/2+VIEW*40)@Matrix((RIGHT,UPV,VIEW)).transposed().to_4x4()
cam.clip_end=200
def frame(px):
    sc.render.resolution_x=px; sc.render.resolution_y=round(px*(y1-y0)/(x1-x0)); sc.render.resolution_percentage=100
def shot(path,samples): sc.cycles.samples=samples; sc.render.filepath=path; bpy.ops.render.render(write_still=True)
