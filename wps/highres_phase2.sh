#!/bin/bash
# Phase 2: wire SRTM into GEOGRID.TBL + namelist.wps, re-run geogrid/real/wrf, upload.
# Run AFTER phase1 succeeds (PIPELINE_PHASE1_OK in ~/highres_run.log).
set -uo pipefail
LOG=~/highres_run.log
step(){ echo "--- [$(date -u +%H:%M:%S)] P2 $* ---" | tee -a $LOG; }
fail(){ echo "!!! P2 FAILED: $* (exit $?)" | tee -a $LOG; echo "PIPELINE_STATUS=FAILED" | tee -a $LOG; exit 1; }

WPS=~/wrfbuild/WPS
GEOG=~/geog/WPS_GEOG
SRTM_DIR=$GEOG/topo_srtm_3s
TBL=$WPS/geogrid/GEOGRID.TBL
S3=s3://esip-openclaw/champlain-wrf/v2_srtm3s

cd $WPS

# ---- backup originals ----
step "backup GEOGRID.TBL + namelist.wps"
cp $TBL $TBL.bak_srtm 2>/dev/null
cp namelist.wps namelist.wps.bak_srtm 2>/dev/null

# ---- add srtm_3s as a topo option in the HGT_M block of GEOGRID.TBL ----
# Insert an interp_option + rel_path line for 'srtm_3s' right after the HGT_M gtopo_30s lines.
step "patch GEOGRID.TBL HGT_M block for srtm_3s"
python3 - "$TBL" <<'PY'
import sys,re
p=sys.argv[1]
s=open(p).read()
# find the HGT_M entry block
blocks=s.split("===============================")
for i,b in enumerate(blocks):
    if re.search(r'name\s*=\s*HGT_M', b):
        if 'srtm_3s' not in b:
            # add interp + rel_path lines after the first rel_path line
            b=b.replace("        rel_path =     gtopo_30s:topo_30s/",
                        "        interp_option =    srtm_3s:average_gcell(4.0)+four_pt+average_4pt\n"
                        "        rel_path =    srtm_3s:topo_srtm_3s/\n"
                        "        rel_path =     gtopo_30s:topo_30s/",1)
            # fallback: if that exact line not present, append before priority
            if 'srtm_3s' not in b:
                b=b.replace("        priority = 1",
                            "        interp_option =    srtm_3s:average_gcell(4.0)+four_pt+average_4pt\n"
                            "        rel_path =    srtm_3s:topo_srtm_3s/\n"
                            "        priority = 1",1)
        blocks[i]=b
open(p,"w").write("===============================".join(blocks))
print("patched HGT_M block; srtm_3s present:", 'srtm_3s' in open(p).read())
PY
grep -n "srtm_3s" $TBL | tee -a $LOG || fail tbl-patch-missing

# ---- set namelist.wps geog_data_res: d01 default, d02 srtm_3s+default ----
step "set namelist.wps geog_data_res -> 'default','srtm_3s+default'"
sed -i "s|geog_data_res *=.*|geog_data_res     = 'default','srtm_3s+default',|" namelist.wps
grep -n "geog_data_res" namelist.wps | tee -a $LOG

# ---- run geogrid ----
step "run geogrid.exe"
rm -f geo_em.d0*.nc
./geogrid.exe >>$LOG 2>&1 || { tail -30 geogrid.log >>$LOG; fail geogrid; }
ls -la geo_em.d0*.nc | tee -a $LOG

# ---- verify terrain sharpened ----
step "verify d02 terrain max (expect > 1344 m if SRTM took effect)"
python3 - <<'PY' | tee -a $LOG
import subprocess,sys
try:
    from netCDF4 import Dataset
except Exception:
    subprocess.run([sys.executable,"-m","pip","install","-q","netCDF4"])
    from netCDF4 import Dataset
for d in ["d01","d02"]:
    nc=Dataset(f"geo_em.{d}.nc")
    h=nc.variables["HGT_M"][0]
    print(f"{d}: HGT_M min {h.min():.0f} max {h.max():.0f} mean {h.mean():.0f}")
    nc.close()
PY

# ---- upload new geo_em immediately (data secured even if wrf fails) ----
step "upload new geo_em to S3 ($S3/geo_em/)"
aws s3 cp geo_em.d01.nc $S3/geo_em/geo_em.d01.nc >>$LOG 2>&1 || fail s3-geo01
aws s3 cp geo_em.d02.nc $S3/geo_em/geo_em.d02.nc >>$LOG 2>&1 || fail s3-geo02
echo "PIPELINE_GEOGRID_OK (new geo_em uploaded)" | tee -a $LOG

echo "=== $(date -u) phase2 geogrid done. real/wrf launched by phase3. ===" | tee -a $LOG
