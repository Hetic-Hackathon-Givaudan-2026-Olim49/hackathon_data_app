#!/bin/bash
# call.sh NOM METHODE CHEMIN [CORPS_JSON] [JETON]
S=[CHEMIN_TEST]
N=$1; M=$2; P=$3; B=$4; T=$5; O=$S/out
H=(); [ -n "$T" ] && H=(-H "X-Admin-Token: $T")
printf '{"methode":"%s","chemin":"%s","entete_X-Admin-Token":%s,"corps":%s}\n' "$M" "$P" "$( [ -n "$T" ] && echo "\"$T\"" || echo null)" "${B:-null}" > $O/$N.requete.json
L0=$(wc -l < $S/reseau.jsonl 2>/dev/null || echo 0)
START=$(python3 -c "import time;print(time.time())")
if [ -n "$B" ]; then
  curl -s -m 600 -X $M "http://127.0.0.1:8003$P" "${H[@]}" -H "Content-Type: application/json" --data-binary "$B" -D $O/$N.http.txt -o $O/$N.reponse.json
else
  curl -s -m 600 -X $M "http://127.0.0.1:8003$P" "${H[@]}" -D $O/$N.http.txt -o $O/$N.reponse.json
fi
python3 -c "import time;print('durée %.1f s'%(time.time()-$START))" >> $O/$N.http.txt
sleep 1; tail -n +$((L0+1)) $S/reseau.jsonl > $O/$N.reseau.jsonl
head -1 $O/$N.http.txt
