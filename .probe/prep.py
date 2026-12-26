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
    echo "CHROME LOG"; docker logs "$name-chrome" 2>&1 | grep -v "INFO:CONSOLE" | tail -60
    echo "KERNEL"; sudo dmesg | tail -8
    exit 1
  fi
done
""" % n
s=s.replace('--headless=new','--headless=new --enable-logging=stderr --disable-breakpad '+__import__('os').environ.get('PROBE_FLAGS','')).replace('--shm-size 2g','--shm-size 2g --ulimit core=0'); open(p,'w').write(s)
