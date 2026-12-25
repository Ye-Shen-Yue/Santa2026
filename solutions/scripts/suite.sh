#!/usr/bin/env bash
set +e
cd c:/Users/18957/orca/workspaces/Santa2026/solve-e
sfx=$1
pf=build/in__${sfx}.pfmt
ln=build/lnsin__${sfx}.txt
log=build/suite_${sfx}.log
: > $log
run() {
  name=$1; lim=$2; shift 2
  echo "=== START $name $(date +%T)" >> $log
  timeout $lim "$@"
  echo "=== END $name rc=$? $(date +%T)" >> $log
}
echo "START all $(date +%T)" >> $log
run mulshape 150 build/bin/mulshape_div_resynth.exe --time 120 --reloc 1 < $pf > build/suite_${sfx}_mulshape.out 2>>$log
run wexact 30 build/bin/window_exact.exe --time 20 --max-window 6 < $pf > build/suite_${sfx}_wexact.out 2>>$log
run divmacro 120 build/bin/div_macro_search.exe --in $pf --out build/suite_${sfx}_divmacro.out --min-mffc 4 --threads 1 --max-qs 500 >>$log 2>&1
run cascade 120 build/bin/cascade_horner3.exe --in $pf --out build/suite_${sfx}_cascade.out --min-mffc 4 --threads 1 >>$log 2>&1
run rbmul 220 build/bin/rb_wrs.exe --time 180 --seed 7 --maxk 10 --beam 32 --verbose < $pf > build/suite_${sfx}_rbwrs.out 2>>$log
run lns 150 build/bin/lns_v3.exe 120 3 < $ln > build/suite_${sfx}_lns.out 2>>$log
echo DONE $sfx $(date +%T) >> $log
