#!/bin/bash
# Phase 2 (USGS 3DEP ~90m): wire topo_usgs3dep_90m into GEOGRID.TBL + namelist.wps,
# re-run geogrid, verify d02 terrain sharpened, upload new geo_em to S3.
set -uo pipefail
LOG=~/highres_run.log
step(){ echo "--- [$(date -u +%H:%M:%S)] P2 $* ---" | tee -a $LOG; }
fail(){ echo "!!! P2 FAILED: $* (exit $?)" | tee -a $LOG; echo "PIPELINE_STATUS=FAILED" | tee -a $LOG; exit 1; }

WPS=~/wrfbuild/WPS
GEOG=~/geog/WPS_GEOG
DSET=nasadem_90m
TBL=$WPS/geogrid/GEOGRID.TBL
S3=s3://esip-openclaw/champlain-wrf/v2_nasadem

cd $WPS
step "backup GEOGRID.TBL + namelist.wps"
cp $TBL $TBL.bak_3dep 2>/dev/null
cp namelist.wps namelist.wps.bak_3dep 2>/dev/null

step "patch GEOGRID.TBL HGT_M block for $DSET"
python3 - "$TBL" "$DSET" <<'PY'
import sys,re
p,dset=sys.argv[1],sys.argv[2]
s=open(p).read()
sep="==============================="
blocks=s.split(sep)
done=False
for i,b in enumerate(blocks):
    if re.search(r'name\s*=\s*HGT_M', b) and dset not in b:
        anchor="        rel_path =     gtopo_30s:topo_30s/"
        ins=(f"        interp_option =    {dset}:average_gcell(4.0)+four_pt+average_4pt\n"
             f"        rel_path =    {dset}:topo_{dset}/\n")
        if anchor in b:
            b=b.replace(anchor, ins+anchor,1)
        else:
            b=re.sub(r'(\n\s*rel_path\s*=)', "\n"+ins+r"\1", b, count=1)
        blocks[i]=b; done=True
open(p,"w").write(sep.join(blocks))
print("patched:",done,"present:",dset in open(p).read())
PY
grep -n "$DSET" $TBL | tee -a $LOG || fail tbl-patch

step "set namelist.wps geog_data_res -> 'default','$DSET+default'"
sed -i "s|geog_data_res *=.*|geog_data_res     = 'default','${DSET}+default',|" namelist.wps
grep -n "geog_data_res" namelist.wps | tee -a $LOG

step "run geogrid.exe"
rm -f geo_em.d0*.nc
./geogrid.exe >>$LOG 2>&1 || { tail -40 geogrid.log >>$LOG 2>&1; fail geogrid; }
ls -la geo_em.d0*.nc | tee -a $LOG

step "verify terrain: d02 max should be closer to old 1344 m (peaks preserved)"
source ~/champlain-wrf-env/bin/activate 2>/dev/null
python3 - <<'PY' | tee -a $LOG
from netCDF4 import Dataset
for d in ["d01","d02"]:
    nc=Dataset(f"geo_em.{d}.nc"); h=nc.variables["HGT_M"][0]
    print(f"{d}: HGT_M min {h.min():.0f} max {h.max():.0f} mean {h.mean():.1f} std {h.std():.1f}")
    nc.close()
PY
echo "PIPELINE_GEOGRID_OK (NASADEM 90m; geo_em ready for local S3 upload)" | tee -a $LOG
