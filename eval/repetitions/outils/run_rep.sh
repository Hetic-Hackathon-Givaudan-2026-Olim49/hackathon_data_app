#!/bin/bash
# run_rep.sh N : une répétition = instance neuve (cache vide neuf, copie neuve de data/veille.db), 4 tests, arrêt.
set -u
R=[CHEMIN_TEST]
APP=[CHEMIN_PROJET]
N=$1; D=$R/r$N; rm -rf $D; mkdir -p $D/cache $D/out
cp $APP/data/veille.db $D/veille_test.db
cd $APP
Q=$(PYTHONPATH=. .venv/bin/python $R/quota.py); echo "$Q" > $D/quota_avant.json; echo "quota avant : $Q"
echo "$Q" | python3 -c "import json,sys; q=json.load(sys.stdin); r=q['requetes_restantes_jour']; sys.exit(0 if q['http']==200 and r and int(r)>=20 else 3)" || { echo "QUOTA GROQ INSUFFISANT : arrêt"; exit 3; }
( set -a; . $R/../proa/test.env; set +a; export VEILLE_DB=$D/veille_test.db CACHE_DIR=$D/cache PYTHONPATH=$APP PROMPT_LOG=$D/prompts.jsonl
  exec .venv/bin/python $R/launch.py > $D/api_8003.log 2>&1 ) &
PID=$!
for i in $(seq 1 60); do curl -s -o /dev/null 127.0.0.1:8003/health && break; sleep 1; done
ls $D/cache | wc -l | xargs echo "fichiers dans le cache neuf au démarrage :"
for T in I2 H2a P2b H1b; do
  S=$(date +%s)
  curl -s -m 900 -X POST http://127.0.0.1:8003/analyze -H "Content-Type: application/json" --data-binary @$R/$T.json -D $D/out/$T.http.txt -o $D/out/$T.reponse.json
  cp $R/$T.json $D/out/$T.requete.json
  echo "durée $(( $(date +%s) - S )) s" >> $D/out/$T.http.txt
  python3 -c "
import json; d=json.load(open('$D/out/$T.reponse.json')); g=d.get('diagnostic') or {}
print('$T', 'HTTP', open('$D/out/$T.http.txt').readline().split()[1], '| fiches', len(d.get('fiches') or []), '| fournisseurs', g.get('llm_fournisseurs'), '| bascules', len(g.get('bascules_llm') or []))"
done
kill $PID; wait $PID 2>/dev/null
PYTHONPATH=. .venv/bin/python -c "
from veille.pipeline import fetch_page
for n,u in [('n03_capmad','https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression'),('une_cosmetiquemag','https://www.cosmetiquemag.fr/')]:
    t,x=fetch_page(u); open('$D/out/page_%s.txt'%n,'w').write('TITRE RELU : %s\\n\\n%s\\n'%(t,x))"
PYTHONPATH=. .venv/bin/python $R/quota.py > $D/quota_apres.json; echo "quota après : $(cat $D/quota_apres.json)"
