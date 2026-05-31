#!/usr/bin/env bash
# Download the default dataset: SNAP "Social circles: Twitter" (directed follow graph,
# ~81K nodes / ~1.77M edges). See https://snap.stanford.edu/data/ego-Twitter.html
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data
URL="https://snap.stanford.edu/data/twitter_combined.txt.gz"
echo "Downloading $URL ..."
curl -fSL "$URL" -o data/twitter_combined.txt.gz
gunzip -f data/twitter_combined.txt.gz
echo "Done: data/twitter_combined.txt ($(wc -l < data/twitter_combined.txt | tr -d ' ') edges)"
echo "Load it with:  docker compose run --rm loader data/twitter_combined.txt"
