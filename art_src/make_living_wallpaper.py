import numpy as np, cv2
from PIL import Image
im=np.asarray(Image.open('/tmp/living_now.png').convert('RGB')).astype(np.float32)
H,W,_=im.shape
Y0,Y1=252,390
X0,X1=12,1436
band=im[Y0:Y1,X0:X1]
# plank colour reference from clean patches
ref=np.concatenate([im[262:385,250:290].reshape(-1,3), im[262:385,720:820].reshape(-1,3)])
mu=np.median(ref,0)
lum=lambda a: a@np.array([.299,.587,.114])
# wall-like pixels: same hue family as planks (brown/orange), allow brightness change from glow
r,g,b=band[...,0],band[...,1],band[...,2]
L=lum(band)
ratio_ok=(np.abs(g/(r+1)-mu[1]/mu[0])<0.12)&(np.abs(b/(r+1)-mu[2]/mu[0])<0.12)&(r>60)
mask=ratio_ok.copy()
# wooden objects to protect exactly (x1,y1,x2,y2) in full-image coords
protect=[(92,272,246,396),(1052,250,1212,396),(1286,298,1420,396),(1270,376,1436,396),(367,380,700,396),(832,380,1000,396),(624,312,688,396),(862,328,954,396),(310,248,345,300)]
prot=np.zeros_like(mask)
for x1,y1,x2,y2 in protect:
    prot[max(0,y1-Y0):y2-Y0, max(0,x1-X0):x2-X0]=True
hard=[(92,272,246,396),(1052,250,1212,396),(1300,302,1408,340),(1282,334,1418,380)]   # wooden frame + bookcase: fully kept
hardm=np.zeros_like(mask)
for x1,y1,x2,y2 in hard: hardm[max(0,y1-Y0):y2-Y0, max(0,x1-X0):x2-X0]=True
seed=mask&~prot
strict=np.zeros_like(mask); strict[248-Y0:310-Y0, 300-X0:360-X0]=True
tight=(np.abs(band-mu).max(-1)<26)
allowed=(mask&(lum(band)>78)&~hardm&(~strict|tight)).astype(np.uint8)
cur=seed.astype(np.uint8)
k=np.ones((3,3),np.uint8)
while True:
    nxt=cv2.dilate(cur,k)&allowed|cur
    if (nxt==cur).all(): break
    cur=nxt
mask=(cur>0)|seed
top=np.zeros_like(mask); top[:8]=True
brownish=(band[...,0]>band[...,1])&(band[...,1]>=band[...,2]*0.7)&(band[...,2]<75)
mask|=top&brownish
# clean up: remove tiny specks inside objects, keep grooves (they are thin dark lines -> include columns that are mostly wall)
m8=mask.astype(np.uint8)
m8=cv2.morphologyEx(m8,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
# grooves: dark lines fully surrounded by wall left/right
dark=(L<150)
nb=cv2.dilate(m8,np.ones((1,9),np.uint8))
groove=dark&(nb>0)&ratio_ok
m8=np.maximum(m8,groove.astype(np.uint8))
mask=m8>0
# lighting: smooth luminance of the wall relative to its median, ignoring grooves
Lw=np.where(mask&~dark,L,np.nan)
med=np.nanmedian(Lw)
fill=np.where(np.isnan(Lw),med,Lw).astype(np.float32)
light=cv2.GaussianBlur(fill,(0,0),18)/med
# wallpaper: cream with sage stripes and small leaf sprigs, pixel art at 2x scale
h,w=band.shape[:2]
P=2
ys,xs=np.mgrid[0:h,0:w]//P
cream=np.array([226,200,160.]); sage=np.array([160,166,118.]); sage_d=np.array([132,150,104.])
paper=np.tile(cream,(h,w,1))
stripe=(xs%24)<2
paper[stripe]=sage*0.55+cream*0.45
# leaf sprigs in a half-drop pattern
lx=(xs%24)-12; ly=(ys+((xs//24)%2)*14)%28-14
leaf=((np.abs(lx)<=1)&(np.abs(ly)<=4)) | ((np.abs(lx-2+ly//2)<=0)&(ly>-3)&(ly<1)) | ((np.abs(lx+2+ly//2)<=0)&(ly>-1)&(ly<3))
leaf=((np.abs(ly)<=4)&(lx==0)) | ((lx==1)&((ly==-2)|(ly==-3))) | ((lx==2)&(ly==-3)) | ((lx==-1)&((ly==1)|(ly==0))) | ((lx==-2)&(ly==0))
paper[leaf]=sage
paper[(lx==0)&(np.abs(ly)<=4)]=sage_d
# darker band at top (under the purple) and a wooden dado rail feel at bottom kept by ledge
paper[:4]=paper[:4]*0.78
col=np.where(mask[...,None]&~dark[...,None],band,np.nan)
cf=np.where(np.isnan(col),mu,col).astype(np.float32)
cs=cv2.GaussianBlur(cf,(0,0),22)/mu
tint=np.clip(cs,0.55,1.5)
tint=tint/np.maximum(1,tint.max(-1,keepdims=True))*np.clip(light,0.55,1.5)[...,None]
paper=paper*np.clip(tint**0.85,0.5,1.25)
# warm tint where the glow is (lantern etc.): keep original warm hue a bit
paper=np.clip(paper,0,255)
out=im.copy()
b2=out[Y0:Y1,X0:X1]
b2[mask]=paper[mask]
x1,y1,x2,y2=300,246,362,300   # lavender bow + stems: put the object's own pixels back
orig=im[y1:y2,x1:x2]; obj=np.abs(orig-mu).max(-1)>48
obj&=~((orig[...,0]<120)&(orig[...,2]>60))  # (keep purple band out)
out[y1:y2,x1:x2][obj]=orig[obj]
# soften the cut: 1px dark outline already exists on objects
res=Image.fromarray(out.astype(np.uint8))
res.save('/tmp/living_wall_v1.png')
res.crop((0,200,1448,460)).save('/tmp/living_wall_crop.png')
