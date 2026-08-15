#!/bin/bash
# Stream wrfout from the production box to S3 in small batches so the cramped
# local disk (only ~3 GB free) never holds more than a couple files at once.
set -uo pipefail
KEY=$(ls ~/.ssh/champlain-wrf.pem)
IP="54.184.1.169"
SSH="ssh -o StrictHostKeyChecking=no -o ConnectTimeout=20 -i $KEY ubuntu@$IP"
SCP="scp -o StrictHostKeyChecking=no -o ConnectTimeout=20 -i $KEY"
STAGE=~/wrfout_stage
BUCKET="s3://esip-openclaw/champlain-wrf/v2_nasadem"
mkdir -p $STAGE

# list remote files
D01=$($SSH 'ls ~/wrfrun/wrfout_d01_* 2>/dev/null')
D02=$($SSH 'ls ~/wrfrun/wrfout_d02_* 2>/dev/null')

stream () {
  local files="$1"; local dest="$2"
  for rf in $files; do
    local b=$(basename "$rf")
    echo ">>> $b -> $dest/"
    $SCP ubuntu@$IP:"$rf" "$STAGE/$b" || { echo "SCP FAIL $b"; return 1; }
    aws s3 cp "$STAGE/$b" "$dest/$b" --only-show-errors || { echo "S3 FAIL $b"; return 1; }
    rm -f "$STAGE/$b"
  done
}

echo "=== d01 (3km) -> $BUCKET/ ==="
stream "$D01" "$BUCKET" || exit 1
echo "=== d02 (1km) -> $BUCKET/1km/ ==="
stream "$D02" "$BUCKET/1km" || exit 1
echo "=== verify on S3 ==="
aws s3 ls "$BUCKET/" | tail -20
echo "--- 1km/ ---"
aws s3 ls "$BUCKET/1km/" | tail -20
rmdir $STAGE 2>/dev/null
echo "STREAM_UPLOAD_DONE"
