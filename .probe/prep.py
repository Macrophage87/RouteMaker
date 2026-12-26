import re
p='scripts/a11y/check.mjs';s=open(p).read()
i=s.index('stress page: the legend links'); n=len(re.findall(r'^if \(mine\(',s[:i],re.M)); print('section',n)
s,k=re.subn(r'const b = await connect\((?:[^;]|\n)*?\);','const b = await connect(CDP_PORT, { replyMs: 25000, onNoReply: (e) => { console.error("STUCK " + e.message); process.exit(1); } });',s,count=1); assert k==1
open(p,'w').write(s)
p='scripts/a11y/run.sh';s=open(p).read()
i=s.index('docker exec "$name-vite" node /w/scripts/a11y/check.mjs') if 'docker exec "$name-vite" node /w/scripts/a11y/check.mjs' in s else s.index('docker exec -e A11Y_PROBE_DEBUGGER "$name-vite" node /w/scripts')
s=s[:i]+"""for t in 1 2 3 4 5 6; do
  if docker exec -e A11Y_PROBE_DEBUGGER -e A11Y_PROBE_GL "$name-vite" node /w/scripts/a11y/check.mjs --port 5173 --preview-port 4173 --cdp 9222 --shots /shots --shard %d/1000; then echo "TRY $t ok"; else
    echo "TRY $t FROZE"
    docker exec "$name-chrome" sh -c 'snap() { for d in /proc/[0-9]*/task/[0-9]*; do [ -r $d/stat ] && echo "$(echo $d | cut -d/ -f3,5) $(cat $d/comm | tr " " _) $(sed "s/.*) //" $d/stat | cut -d" " -f1,12,13) $(cat $d/wchan)"; done; }; snap > /tmp/a; sleep 3; snap > /tmp/b; echo "THREADS: busy ones, before then 3 s after (id name state user sys wchan)"; diff /tmp/a /tmp/b | grep "^[<>]" | head -40; echo "MAINS"; grep "CrRendererMain\\|CrGpuMain\\|VizCompositor\\|chrome " /tmp/b | head -30'
    docker logs "$name-chrome" 2>&1 | tail -15
    exit 1
  fi
done
""" % n
s=s.replace('--headless=new','--headless=new --enable-logging=stderr'); open(p,'w').write(s)
