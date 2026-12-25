#!/usr/bin/env bash
cd c:/Users/18957/orca/workspaces/Santa2026/solve-e
secs=$2
if [ "$1" = "0400" ]; then
  echo "START 0400 $(date +%T)" > build/tm_0400.log
  for spec in "in__0400.pfmt 984591677860997" "in__0400.pfmt 485072869864831" "in__0400.pfmt 939531855424975" "in__0400.pfmt 376236630074949" "in__0400.pfmt 304823231129523" "aug__0400.pfmt 984594719374122" "aug__0400.pfmt 1140226440978749" "aug__0400.pfmt 6945619811069"; do
    set -- $spec
    pf=$1; tv=$2
    echo "=== $pf $tv $(date +%T)" >> build/tm_0400.log
    timeout $((secs+30)) ./build/bin/mitm_cone7.exe --time $secs --seed 1 --only-target $tv < build/$pf > build/tm_0400_$tv.out 2>>build/tm_0400.log
    if [ -s build/tm_0400_$tv.out ]; then echo "WIN $pf $tv" >> build/tm_0400.log; cp build/tm_0400_$tv.out build/tm_0400_WIN.out; fi
    echo "end $? $(date +%T)" >> build/tm_0400.log
  done
  echo "DONE 0400 $(date +%T)" >> build/tm_0400.log
else
  echo "START 0964 $(date +%T)" > build/tm_0964.log
  for spec in "in__0964.pfmt 932686702730087" "in__0964.pfmt 897747886489979" "in__0964.pfmt 592185634620615" "in__0964.pfmt 325651394850148" "in__0964.pfmt 132398785931806" "aug__0964.pfmt 932686702730093"; do
    set -- $spec
    pf=$1; tv=$2
    echo "=== $pf $tv $(date +%T)" >> build/tm_0964.log
    timeout $((secs+30)) ./build/bin/mitm_cone7.exe --time $secs --seed 1 --only-target $tv < build/$pf > build/tm_0964_$tv.out 2>>build/tm_0964.log
    if [ -s build/tm_0964_$tv.out ]; then echo "WIN $pf $tv" >> build/tm_0964.log; cp build/tm_0964_$tv.out build/tm_0964_WIN.out; fi
    echo "end $? $(date +%T)" >> build/tm_0964.log
  done
  echo "DONE 0964 $(date +%T)" >> build/tm_0964.log
fi
