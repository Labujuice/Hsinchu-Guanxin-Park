import json, math, os, sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon
from matplotlib import font_manager
for f in ['/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc']:
    try: font_manager.fontManager.addfont(f)
    except Exception: pass
plt.rcParams['font.family']='Noto Serif CJK JP'
LAT0,LON0=24.7831766,121.0178128
def enu(lat,lon):
    return ((lon-LON0)*111320*math.cos(math.radians(LAT0)),(lat-LAT0)*111320)
SRC=os.path.join(ROOT,'data','osm_raw.json')
if not os.path.exists(SRC):
    sys.exit('data/osm_raw.json not found (not committed); needed only to redraw the Stage 1 map.')
j=json.load(open(SRC))
fig,ax=plt.subplots(figsize=(13,13),dpi=180)
ax.set_facecolor('#eef2e8'); fig.patch.set_facecolor('white')
# boundary
boundary=[(-250,111),(-111,383),(-59,473),(32,635),(82,744),(41,855),(149,778),(207,719),(258,658),(277,533),(388,550),(503,592),(560,610),(503,592),(388,550),(280,523),(387,283),(454,113),(498,-10),(478,-182),(250,-124),(0,0)]
ax.add_patch(MplPolygon(boundary,closed=True,facecolor='#fff8dc',edgecolor='#d97706',lw=2.5,ls='--',zorder=1,alpha=.65))
widths={'光復路一段':20,'關新路':9,'關東路':13,'新莊街':12,'關新東路':10,'關新北路':10,'關新一街':8,'關新二街':10,'埔頂路':16,'介壽路':16}
# buildings & parks first
for e in j['elements']:
    t=e.get('tags',{}); g=e.get('geometry')
    if not g: continue
    pts=[enu(p['lat'],p['lon']) for p in g]
    if t.get('leisure')=='park' or t.get('landuse') in ('grass','recreation_ground'):
        ax.add_patch(MplPolygon(pts,closed=True,facecolor='#9fce8f',edgecolor='#5b9a4e',lw=.6,zorder=2))
    elif 'building' in t:
        ax.add_patch(MplPolygon(pts,closed=True,facecolor='#c9ced6',edgecolor='#7b8494',lw=.35,zorder=3))
# roads
for e in j['elements']:
    t=e.get('tags',{}); g=e.get('geometry')
    if not g or 'highway' not in t: continue
    if t.get('highway') in ('proposed','construction','footway','path','steps','cycleway'): continue
    pts=[enu(p['lat'],p['lon']) for p in g]
    name=t.get('name','')
    w=widths.get(name, 6 if t.get('highway') in ('residential','service','unclassified') else 8)
    # scale: axes ~1150m across 13in => linewidth pts approx w * (13*72/1150)=0.81w
    ax.plot([p[0] for p in pts],[p[1] for p in pts],color='#4b5563',lw=w*0.82,solid_capstyle='round',zorder=4)
    ax.plot([p[0] for p in pts],[p[1] for p in pts],color='#f8fafc',lw=.7,ls=(0,(6,5)),zorder=5)
# railway
for e in j['elements']:
    t=e.get('tags',{}); g=e.get('geometry')
    if g and 'railway' in t and t.get('railway') in ('rail','light_rail'):
        pts=[enu(p['lat'],p['lon']) for p in g]
        ax.plot([p[0] for p in pts],[p[1] for p in pts],color='#111827',lw=2.2,zorder=6)
        ax.plot([p[0] for p in pts],[p[1] for p in pts],color='white',lw=1,ls=(0,(2,3)),zorder=7)
labels=[('光復路一段',170,-175,-18),('關新路',105,300,62),('新莊街',-105,430,68),('關東路',430,120,112),('關新東路',205,330,72),('關新北路',120,405,25),('新莊車站',430,575,0),('關新公園\n(日光公園)',165,309,0),('新莊公園',-20,479,0)]
for txt,x,y,r in labels:
    ax.text(x,y,txt,fontsize=13,rotation=r,ha='center',va='center',zorder=10,
            bbox=dict(boxstyle='round,pad=0.25',fc='white',ec='none',alpha=.78))
# origin and station markers
ax.plot([0],[0],'o',color='#dc2626',ms=8,zorder=11)
ax.annotate('新原點\n光復×關新\n24.783177, 121.017813',(0,0),xytext=(-285,-95),fontsize=11,
            arrowprops=dict(arrowstyle='->',color='#dc2626'),bbox=dict(boxstyle='round,pad=0.35',fc='#fff1f2',ec='#dc2626'))
sx,sy=enu(24.78811,121.02196); ax.plot([sx],[sy],'*',color='#7c3aed',ms=18,zorder=11)
# scale bar + north
ax.plot([-280,-180],[-255,-255],color='black',lw=5,solid_capstyle='butt')
ax.text(-230,-232,'100 m',ha='center',fontsize=12)
ax.annotate('',xy=(760,820),xytext=(760,735),arrowprops=dict(arrowstyle='-|>',lw=2.5))
ax.text(760,845,'N',ha='center',fontsize=18,weight='bold')
ax.set_xlim(-340,820); ax.set_ylim(-300,920); ax.set_aspect('equal')
ax.set_xlabel('East (m)'); ax.set_ylabel('North (m)')
ax.set_title('Stage 1 真實比例基準圖：關新路街區（OSM 路網＋建物 footprint）\n原點=光復路×關新路，1 unit = 1 m，橘色虛線=重建範圍',fontsize=17,weight='bold')
ax.grid(color='white',lw=.7,alpha=.8)
plt.tight_layout()
plt.savefig(os.path.join(ROOT,'stage1_true_scale_god_view.png'))
print('saved')
