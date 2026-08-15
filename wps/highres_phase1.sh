#!/bin/bash
# High-res SRTM 3s (~90m) terrain re-run pipeline for Champlain WRF d02
# Runs detached on the production box. Logs to ~/highres_run.log
set -uo pipefail
export DEBIAN_FRONTEND=noninteractive
LOG=~/highres_run.log
echo "=== PIPELINE START $(date -u) ===" | tee -a $LOG
step(){ echo "--- [$(date -u +%H:%M:%S)] $* ---" | tee -a $LOG; }
fail(){ echo "!!! FAILED at: $* (exit $?)" | tee -a $LOG; echo "PIPELINE_STATUS=FAILED" | tee -a $LOG; exit 1; }

WPS=~/wrfbuild/WPS
GEOG=~/geog/WPS_GEOG
SRTM_DIR=$GEOG/topo_srtm_3s
WORK=~/srtm_work
mkdir -p $WORK

# ---- 1. tooling ----
step "install gdal + convert_geotiff"
if ! which gdalbuildvrt >/dev/null 2>&1; then
  sudo apt-get update -y >>$LOG 2>&1 || fail apt-update
  sudo apt-get install -y gdal-bin >>$LOG 2>&1 || fail gdal-bin
fi
gdalinfo --version | tee -a $LOG

# convert_geotiff: build from WPS util if not present
CG=$(which convert_geotiff 2>/dev/null || true)
if [ -z "$CG" ]; then
  step "fetch + build convert_geotiff"
  cd $WORK
  git clone https://github.com/dfmalloy/convert_geotiff.git cg 2>>$LOG || \
    git clone https://github.com/openwfm/convert_geotiff.git cg 2>>$LOG || fail clone-cg
  cd cg
  ( ./configure >>$LOG 2>&1 && make >>$LOG 2>&1 ) || \
  ( gcc -O2 -o convert_geotiff *.c $(gdal-config --cflags) $(gdal-config --libs) >>$LOG 2>&1 ) || fail build-cg
  CG=$(pwd)/convert_geotiff
  [ -x "$CG" ] || CG=$(find $WORK/cg -name convert_geotiff -type f 2>/dev/null | head -1)
fi
echo "convert_geotiff = $CG" | tee -a $LOG

# ---- 2. download SRTM tiles for bbox (lat 42-44, lon -74..-72) ----
step "download SRTM skadi hgt tiles"
cd $WORK
BASE="https://s3.amazonaws.com/elevation-tiles-prod/skadi"
> tiles.txt
for LAT in 42 43 44; do
  for LONW in 72 73 74; do
    T="N${LAT}W0${LONW}"
    if [ ! -f "$T.hgt" ]; then
      curl -sf --max-time 120 "$BASE/N${LAT}/${T}.hgt.gz" -o "$T.hgt.gz" && gunzip -f "$T.hgt.gz" \
        && echo "got $T" | tee -a $LOG || echo "MISS $T" | tee -a $LOG
    fi
    [ -f "$T.hgt" ] && echo "$WORK/$T.hgt" >> tiles.txt
  done
done
NT=$(wc -l < tiles.txt); echo "tiles downloaded: $NT" | tee -a $LOG
[ "$NT" -ge 1 ] || fail no-tiles

# ---- 3. mosaic -> geotiff -> geogrid binary ----
step "mosaic SRTM to geotiff"
gdalbuildvrt srtm.vrt $(cat tiles.txt) >>$LOG 2>&1 || fail vrt
gdal_translate -of GTiff -a_nodata -32768 srtm.vrt srtm_mosaic.tif >>$LOG 2>&1 || fail translate
gdalinfo srtm_mosaic.tif | grep -E "Size is|Pixel Size|Origin" | tee -a $LOG

step "convert_geotiff -> WPS geogrid binary tiles"
rm -rf $SRTM_DIR; mkdir -p $SRTM_DIR
cd $SRTM_DIR
# -w 3 word size, -m -32768 missing, categorical off (continuous elevation)
"$CG" -o $SRTM_DIR -w 3 -m -32768 -b 0 $WORK/srtm_mosaic.tif >>$LOG 2>&1 || fail convert_geotiff
echo "=== SRTM_DIR contents ===" | tee -a $LOG
ls -la $SRTM_DIR | tee -a $LOG
cat $SRTM_DIR/index 2>/dev/null | tee -a $LOG

echo "PIPELINE_PHASE1_OK (data prepared)" | tee -a $LOG
echo "=== $(date -u) phase1 done; geogrid/real/wrf handled in phase2 script ===" | tee -a $LOG
