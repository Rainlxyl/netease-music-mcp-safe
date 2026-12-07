// Run with node, using the existing Python and Chromium executables.
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {createHash, randomBytes} from "node:crypto";
import {mkdtemp, readFile, rm} from "node:fs/promises";
import {createServer} from "node:http";
import {join, resolve, dirname} from "node:path";
import {fileURLToPath} from "node:url";
import {once} from "node:events";
const [python, chromium, temp] = process.argv.slice(2);
const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const profile = await mkdtemp(join(temp, "music-chromium-"));
const callback = createServer((_, res) => res.end("Local callback received"));
callback.listen(0, "127.0.0.1");
await once(callback, "listening");
const redirect = `http://127.0.0.1:${callback.address().port}/callback`;
const password = "synthetic-browser-password-2026";
const child = spawn(python, ["-B", "-c", `
import sys, json
sys.path.insert(0, sys.argv[1])
import server as app
s=app.ThreadingHTTPServer(("127.0.0.1", 0), app.MCPHandler)
app.PUBLIC_URL="http://127.0.0.1:"+str(s.server_port)
app.ACCESS_TOKEN="synthetic-browser-token-abcdef"
app.OAUTH_PASSWORD=sys.argv[2]
expired=app._sign_claims({"typ":"client","redirect_uris":[sys.argv[3]],"exp":0})
print(json.dumps([app.PUBLIC_URL,expired]),flush=True)
s.serve_forever()
`, root, password, redirect], {stdio:["ignore","pipe","ignore"]});
const browser = spawn(chromium, ["--headless=new", "--no-first-run",
  "--disable-background-networking", "--remote-debugging-port=0",
  `--user-data-dir=${profile}`, "about:blank"], {stdio:"ignore"});
const pause = ms => new Promise(r => setTimeout(r, ms));
async function eventually(fn) {
  for (let i=0; i<100; i++) {
    try { const value=await fn(); if(value) return value; } catch {}
    await pause(100);
  }
  throw Error("Browser observation timed out");
}
let ws;
try {
  const [origin, expired] = JSON.parse(String((await once(child.stdout,"data"))[0]));
  const port = await eventually(async () => (await readFile(join(profile, "DevToolsActivePort"),"utf8")).split("\n")[0]);
  const targets = await eventually(async () => (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()));
  ws = new WebSocket(targets.find(t=>t.type==="page").webSocketDebuggerUrl);
  await new Promise((ok,no)=>{ws.onopen=ok;ws.onerror=no;});
  let id=0;
  const active=new Map();
  const posts=[];
  ws.onmessage=({data})=>{
    const m=JSON.parse(data);
    if(m.id) { const done=active.get(m.id); active.delete(m.id); done?.(m); }
    if(m.method==="Network.requestWillBeSent" && m.params.redirectResponse?.url===origin+"/authorize")
      posts.push(m.params.redirectResponse.status);
  };
  const cmd=(method,params={})=>new Promise((ok,no)=>{
    const key=++id;
    const timer=setTimeout(()=>{active.delete(key);no(Error(method));},8000);
    active.set(key,m=>{clearTimeout(timer);if(m.error)no(Error(method));else ok(m.result);});
    ws.send(JSON.stringify({id:key,method,params}));
  });
  await cmd("Network.enable");
  const evaluate=async expression => (await cmd("Runtime.evaluate",{expression,returnByValue:true})).result.value;
  const register=await fetch(origin+"/register",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({redirect_uris:[redirect]})});
  assert.equal(register.status,201);
  const {client_id}=await register.json();
  function authorization() {
    const verifier=randomBytes(48).toString("base64url");
    const state=randomBytes(16).toString("base64url");
    const params=new URLSearchParams({client_id,redirect_uri:redirect,response_type:"code",
      code_challenge:createHash("sha256").update(verifier).digest("base64url"),
      code_challenge_method:"S256",state,resource:origin+"/mcp"});
    return {url:origin+"/authorize?"+params, params, verifier,state};
  }
  const navigate=async url=>{await cmd("Page.navigate",{url}); await eventually(async()=>await evaluate("location.href")===url);};
  const submit=p=>evaluate(`document.querySelector("[name=password]").value=${JSON.stringify(p)};
    document.querySelector("form").requestSubmit(); true`);
  const legacy=`<meta http-equiv="Content-Security-Policy" content="form-action 'self'">
    <form method="post" action="${origin}/authorize"><input name="password"></form>`;
  await cmd("Page.navigate",{url:"data:text/html;base64,"+Buffer.from(legacy).toString("base64")});
  await eventually(async()=>await evaluate("location.origin==='null' && !!document.querySelector('form')"));
  await evaluate("addEventListener('securitypolicyviolation', e => globalThis.blockedDirective=e.effectiveDirective); true");
  await submit(password);
  await eventually(async()=>await evaluate("globalThis.blockedDirective==='form-action'"));
  console.log("PASS_CHROMIUM_REPRODUCED_LEGACY_SELF_BLOCK");
  const proxy=await fetch(authorization().url,{headers:{"X-Forwarded-Host":"untrusted.invalid",
    "X-Forwarded-Proto":"http","Forwarded":"host=untrusted.invalid;proto=http"}});
  assert.match(await proxy.text(), new RegExp(`action="${origin}/authorize"`));
  assert.doesNotMatch(proxy.headers.get("content-security-policy"),/untrusted\.invalid/);
  for(const opaque of [false,true]){
    const auth=authorization();
    await navigate(auth.url);
    await eventually(()=>evaluate("!!document.querySelector('form')"));
    assert.equal(await evaluate("document.querySelector('form').action"),origin+"/authorize");
    if(opaque){
      const response=await fetch(auth.url);
      const csp=response.headers.get("content-security-policy");
      const page=(await response.text()).replace("<head>",`<head><meta http-equiv="Content-Security-Policy" content="${csp}">`);
      await cmd("Page.navigate",{url:"data:text/html;base64,"+Buffer.from(page).toString("base64")});
      await eventually(async()=>await evaluate("location.origin==='null' && !!document.querySelector('form')"));
    }else{
      await submit("incorrect");
      await eventually(()=>evaluate("document.body.innerText.includes('Incorrect password')"));
      assert.equal(await evaluate("location.pathname"),"/authorize");
    }
    await submit(password);
    const url=new URL(await eventually(async()=>{const href=await evaluate("location.href");return href?.startsWith(redirect+"?")&&href;}));
    assert.equal(url.searchParams.get("state"),auth.state);
    const exchange=async verifier=>fetch(origin+"/token",{method:"POST",body:new URLSearchParams({
      grant_type:"authorization_code",client_id,redirect_uri:redirect,code:url.searchParams.get("code"),
      code_verifier:verifier,resource:origin+"/mcp"})});
    assert.equal((await exchange("invalid")).status,400);
    assert.equal((await exchange(auth.verifier)).status,200);
  }
  assert.deepEqual(posts,[302,302]);
  for(const modification of [{redirect_uri:"https://unregistered.invalid/callback"},{client_id:expired}]){
    const {params}=authorization();
    for(const [k,v] of Object.entries(modification)) params.set(k,v);
    const bad=await fetch(origin+"/authorize?"+params);
    assert.equal(bad.status,400);
    assert.match(bad.headers.get("content-security-policy"), /form-action 'none'/);
    assert.doesNotMatch(await bad.text(),/<form/i);
    params.set("password",password);
    const post=await fetch(origin+"/authorize",{method:"POST",body:params,redirect:"manual"});
    assert.equal(post.status,400);
    assert.equal(post.headers.has("location"),false);
  }
  console.log("PASS_CHROMIUM_OAUTH_NORMAL_OPAQUE_302_PKCE_REJECTIONS");
}finally{
  ws?.close(); child.kill(); browser.kill(); callback.close();
  await pause(750);
  await rm(profile,{recursive:true,force:true,maxRetries:5,retryDelay:150});
}
