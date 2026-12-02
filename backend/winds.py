import datetime as dt, math, json, tempfile, urllib.request, urllib.parse
from pathlib import Path
from eccodes import codes_grib_new_from_file, codes_get, codes_get_array, codes_release
now=dt.datetime.now(dt.timezone.utc)
c=now-dt.timedelta(hours=6)
c=c.replace(hour=c.hour//6*6,minute=0,second=0,microsecond=0)
lead=math.ceil((now-c).total_seconds()/3600)
valid=c+dt.timedelta(hours=lead)
q=dict(file=f'gfs.t{c.hour:02}z.pgrb2.0p25.f{lead:03}',dir=f'/gfs.{c:%Y%m%d}/{c:%H}/atmos',lev_10_m_above_ground='on',lev_surface='on',var_UGRD='on',var_VGRD='on',var_GUST='on',subregion='',leftlon=-6,rightlon=37,toplat=48,bottomlat=30)
with urllib.request.urlopen('https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl?'+urllib.parse.urlencode(q),timeout=90) as r:
    raw=r.read(12000001)
if not raw.startswith(b'GRIB') or len(raw)>12000000: raise ValueError('Invalid response')
fields={}
with tempfile.TemporaryFile() as f:
    f.write(raw); f.seek(0)
    while (g:=codes_grib_new_from_file(f)) is not None:
        try:
            n=codes_get(g,'shortName')
            if n not in ('10u','10v','gust'): continue
            if int(codes_get(g,'validityDate'))!=int(valid.strftime('%Y%m%d')) or int(codes_get(g,'validityTime'))!=int(valid.strftime('%H%M')): raise ValueError('Validity mismatch')
            miss=codes_get(g,'missingValue')
            fields[n]={(round(float(y),5),round((float(x)+180)%360-180,5)):round(float(v),3) for y,x,v in zip(codes_get_array(g,'latitudes'),codes_get_array(g,'longitudes'),codes_get_array(g,'values')) if math.isfinite(v) and v!=miss}
        finally: codes_release(g)
if set(fields)!= {'10u','10v','gust'}: raise ValueError(str(fields.keys()))
keys=set.intersection(*(set(v) for v in fields.values()))
if len(keys)<1000: raise ValueError('Incomplete grid')
points=[[y,x,fields['10u'][y,x],fields['10v'][y,x],fields['gust'][y,x]] for y,x in sorted(keys)]
if any(abs(p[2])>150 or abs(p[3])>150 or not 0<=p[4]<=150 for p in points): raise ValueError('Invalid wind')
Path('data').mkdir(exist_ok=True)
p=Path('data/winds.tmp');p.write_text(json.dumps(dict(source='NOAA GFS',cycle=c.isoformat(),valid_at=valid.isoformat(),units='m/s',points=points),allow_nan=False));p.replace('data/winds.json')
print('Wind grid:',len(points),valid.isoformat())
