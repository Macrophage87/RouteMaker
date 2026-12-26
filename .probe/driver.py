s=open('/tmp/new-cdp.mjs').read(); p='scripts/a11y/cdp.mjs'; o=open(p).read()
cut=lambda t:(t.index('export const sleep'), t.index('export async function media') if '/** `motion`' not in t else t.index('/** `motion`'))
a,b=cut(s); c,d=cut(o); open(p,'w').write(o[:c]+s[a:b]+o[d:])
