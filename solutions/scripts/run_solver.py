import sys, json, time, subprocess
from pathlib import Path
sys.path.insert(0, 'tools')
import replay
pid=sys.argv[1]; seconds=float(sys.argv[2]); seed=int(sys.argv[3]); effort=int(sys.argv[4]); plateau=int(sys.argv[5])
outfile=sys.argv[6] if len(sys.argv)>6 else None
cases=replay.puzzles(); progs=replay.verify('data/best_verified.csv', cases)
if outfile and Path(outfile).exists():
    progs[pid]=json.loads(Path(outfile).read_text())
p=cases[pid]; prog=progs[pid]
lines=['P {} {} {}'.format(pid,len(p['starting_values']),' '.join(map(str,p['starting_values']))),
       '{} {}'.format(len(p['targets']),' '.join(map(str,p['targets']))),
       '{} {} {}'.format(p['value_limit'],p['registers'],len(prog))]
lines+=['{} {} {} {}'.format(*s) for s in prog]
blk='\n'.join(lines)+'\n'
t0=time.time()
proc=subprocess.Popen(['build/rebuild.exe',str(seed)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
proc.stdin.write(f'{seconds} {effort} {plateau}\n'+blk); proc.stdin.flush()
head=proc.stdout.readline().split()
print('head',head,'wall',round(time.time()-t0,2),flush=True)
while True:
    line=proc.stdout.readline()
    if not line: print('EOF'); break
    if line.startswith('E'): break
    print(line.strip(),flush=True)
    if line.startswith('S'):
        pass
out=[[f[0],*map(int,f[1:])] for f in (proc.stdout.readline().split() for _ in range(int(head[3])))]
replay.replay(p,out)
print('verified len',len(out),'orig',len(prog),flush=True)
if outfile and len(out)<len(prog):
    Path(outfile).write_text(json.dumps(out))
    print('SAVED',outfile,flush=True)
proc.stdin.close(); proc.kill()
