import json, math, os, sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC=os.path.join(ROOT,'data','osm_raw.json')
OUT=os.path.join(ROOT,'data','stage2_data.json')
if not os.path.exists(SRC):
    sys.exit('data/osm_raw.json not found. It is not committed; data/stage2_data.json already is, '
             'so this step is only needed to regenerate from a fresh OSM/Overpass download.')
LAT0,LON0=24.7831766,121.0178128
def enu(lat,lon):
    return [round((lon-LON0)*111320*math.cos(math.radians(LAT0)),2), round((lat-LAT0)*111320,2)]
WIDTH={'光復路一段':20,'關新路':9,'關東路':13,'新莊街':12,'關新東路':10,'關新北路':10,'關新西街':10,'關新西路':10,'關新一街':8,'關新二街':10,'埔頂路':16,'介壽路':16}
CLASSW={'secondary':18,'tertiary':12,'residential':8,'unclassified':8,'service':6,'living_street':6,'primary':20,'trunk':24}
SKIP={'footway','path','cycleway','steps','proposed','construction','pedestrian','track'}
j=json.load(open(SRC)); roads=[]; buildings=[]; parks=[]
for e in j['elements']:
    t=e.get('tags',{})
    if e['type']!='way' or not e.get('geometry'): continue
    pts=[enu(p['lat'],p['lon']) for p in e['geometry']]
    cx=sum(p[0] for p in pts)/len(pts); cy=sum(p[1] for p in pts)/len(pts)
    if not (-380<cx<720 and -320<cy<920): continue
    if 'highway' in t and t['highway'] not in SKIP:
        name=t.get('name','')
        w=WIDTH.get(name, CLASSW.get(t['highway'],7))
        roads.append({'name':name,'class':t['highway'],'width':w,'pts':pts,'oneway':t.get('oneway')=='yes'})
    elif 'building' in t and len(pts)>=4:
        buildings.append({'name':t.get('name',''),'levels':t.get('building:levels'),'pts':pts})
    elif t.get('leisure') in ('park','pitch','playground') and len(pts)>=4:
        parks.append({'name':t.get('name',''),'pts':pts})
json.dump({'origin':[LAT0,LON0],'roads':roads,'buildings':buildings,'parks':parks},open(OUT,'w'),ensure_ascii=False)
print('roads',len(roads),'buildings',len(buildings),'parks',len(parks))
from collections import Counter
print(Counter(r['name'] for r in roads).most_common(12))
