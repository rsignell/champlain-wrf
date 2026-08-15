#!/bin/bash
# Phase 3 (NASADEM terrain -> full WRF): re-run metgrid with the NEW geo_em so the
# NASADEM terrain propagates into met_em, then real.exe -> wrf.exe (12 h, 2 domains),
# verify d02 HGT in wrfout, log everything. Detached (nohup).
set -uo pipefail
LOG=~/highres_run.log
step(){ echo "--- [$(date -u +%H:%M:%S)] P3 $* ---" | tee -a $LOG; }
fail(){ echo "!!! P3 FAILED: $* (exit $?)" | tee -a $LOG; echo "PIPELINE_STATUS=FAILED" | tee -a $LOG; exit 1; }

WPS=~/wrfbuild/WPS
RUN=~/wrfrun

cd $WPS
step "re-run metgrid.exe so NEW NASADEM geo_em feeds met_em"
# metgrid reads geo_em.d0*.nc + FILE: intermediate files already present from last time
ls FILE:2026-07-15* >/dev/null 2>&1 || echo "WARN: no ungrib FILE: intermediates; metgrid may need them" | tee -a $LOG
rm -f met_em.d0*.nc
./metgrid.exe >>$LOG 2>&1 || { tail -30 metgrid.log* >>$LOG 2>&1; fail metgrid; }
N=$(ls met_em.d0*.nc 2>/dev/null | wc -l); echo "met_em files: $N" | tee -a $LOG
[ "$N" -ge 26 ] || fail "metgrid produced only $N met_em"

step "confirm NEW terrain is in met_em.d02 t0 (HGT max should ~match geo_em 1347)"
source ~/champlain-wrf-env/bin/activate 2>/dev/null
python3 - <<'PY' | tee -a $LOG
from netCDF4 import Dataset
nc=Dataset("met_em.d02.2026-07-15_00:00:00.nc")
for v in ["HGT_M","SOILHGT"]:
    if v in nc.variables:
        h=nc.variables[v][0]; print(f"met_em d02 {v}: min {h.min():.0f} max {h.max():.0f}")
nc.close()
PY

step "stage met_em into run dir + real.exe"
cd $RUN
ln -sf $WPS/met_em.d0*.nc .
rm -f rsl.* wrfinput_d0* wrfbdy_d01 wrfout_d0*
./real.exe >>$LOG 2>&1
tail -2 rsl.error.0000 >>$LOG 2>&1
ls wrfinput_d01 wrfinput_d02 wrfbdy_d01 >/dev/null 2>&1 || { tail -20 rsl.error.0000 >>$LOG 2>&1; fail real; }
echo "real OK: $(ls wrfinput_d0* wrfbdy_d01)" | tee -a $LOG

step "verify wrfinput_d02 HGT (should reflect NASADEM ~1347 m)"
python3 - <<'PY' | tee -a $LOG
from netCDF4 import Dataset
nc=Dataset("wrfinput_d02"); h=nc.variables["HGT"][0]
print(f"wrfinput_d02 HGT: min {h.min():.0f} max {h.max():.0f} mean {h.mean():.1f} std {h.std():.1f}")
nc.close()
PY

step "run wrf.exe (12 h, 2 domains) -- this is the long step"
NP=$(nproc)
( command -v mpirun >/dev/null && mpirun -np $NP ./wrf.exe ) >>$LOG 2>&1 || ./wrf.exe >>$LOG 2>&1
grep -q "SUCCESS COMPLETE WRF" rsl.error.0000 && echo "WRF_SUCCESS" | tee -a $LOG || { tail -25 rsl.error.0000 >>$LOG 2>&1; fail wrf; }
ls -la wrfout_d0* | tee -a $LOG
echo "PIPELINE_WRF_OK (NASADEM terrain 12h run complete)" | tee -a $LOG
