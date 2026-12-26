import re
p='scripts/a11y/check.mjs';s=open(p).read()
i=s.index('stress page: the legend links'); n=len(re.findall(r'^if \(mine\(',s[:i],re.M)); print('section',n)
s,k=re.subn(r'const b = await connect\((?:[^;]|\n)*?\);','const b = await connect(CDP_PORT, { replyMs: 25000, onNoReply: (e) => { console.error("STUCK " + e.message);  } });',s,count=1); assert k==1
open(p,'w').write(s)
p='scripts/a11y/run.sh';s=open(p).read()
i=s.index('docker exec "$name-vite" node /w/scripts/a11y/check.mjs') if 'docker exec "$name-vite" node /w/scripts/a11y/check.mjs' in s else s.index('docker exec -e A11Y_PROBE_DEBUGGER "$name-vite" node /w/scripts')
s=s[:i]+"""docker exec -d "$name-chrome" sh -c 'm=0; while :; do u=$(df --output=used -k /dev/shm | tail -1); [ $u -gt $m ] && m=$u && echo $m > /tmp/peak; sleep 0.05; done'
for t in 1 2 3 4 5 6; do
  docker exec -e A11Y_PROBE_DEBUGGER -e A11Y_PROBE_GL "$name-vite" node /w/scripts/a11y/check.mjs --port 5173 --preview-port 4173 --cdp 9222 --shots /shots --shard %d/1000 > /tmp/try.log 2>&1 & c=$!
  while kill -0 $c 2>/dev/null; do
    if grep -q STUCK /tmp/try.log && [ ! -e /tmp/seen ]; then touch /tmp/seen; set +e +o pipefail
      P=$(ps -eo pid,pcpu,args --sort=-pcpu | grep "type=renderer" | grep -v grep | head -1 | awk '{print $1}')
      echo "RENDERER $P"; ps -eo pid,pcpu,rss,nlwp,args --sort=-pcpu | cut -c1-110 | head -8
      sudo grep -E "State|VmPeak|VmRSS|VmSize|VmData|ctxt" /proc/$P/status; sudo sh -c "wc -l < /proc/$P/maps"
      for k in 1 2 3 4 5 6; do sudo cat /proc/$P/syscall; sudo cat /proc/$P/stack | head -6; sleep 0.3; done
      echo STRACE; sudo timeout 4 strace -c -p $P 2>&1 | head -15; sudo timeout 1 strace -p $P 2>&1 | head -25
      echo PERF; PF=$(ls /usr/lib/linux-tools*/*/perf /usr/bin/perf 2>/dev/null | head -1); sudo $PF record -o /tmp/pd -g -p $P -- sleep 2 >/dev/null 2>&1; sudo $PF report -i /tmp/pd --no-children --stdio 2>/dev/null | grep -v "^#" | grep . | head -40
      echo GDB; sudo timeout 40 gdb -p $P -batch -ex "bt 25" 2>/dev/null | grep "^#" | head -25
    fi; sleep 0.5; done
  set -o pipefail; if wait $c; then echo "TRY $t ok, shm peak $(docker exec "$name-chrome" cat /tmp/peak) KB"; else
    echo "TRY $t FROZE, shm peak $(docker exec "$name-chrome" cat /tmp/peak) KB"; cat /tmp/try.log
    exit 1
  fi
done
""" % n
s=s.replace('--headless=new','--headless=new --enable-logging=stderr --disable-breakpad '+__import__('os').environ.get('PROBE_FLAGS','')).replace('--shm-size 2g','--shm-size '+__import__('os').environ['PROBE_SHM']+' --ulimit core=0'); open(p,'w').write(s)
