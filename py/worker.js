// 브라우저 안에서 파이썬(Pyodide)을 돌리는 작업자. 오래 걸리는 코드는 화면 쪽에서 이 작업자를 끝낸다
import {loadPyodide} from "./pyodide.mjs";
// 용량을 줄이려고 실행 파일은 압축해 두고 받을 때 푼다
const net=self.fetch.bind(self),V=self.location.search;
self.fetch=async(u,o)=>{
  const s=String(u?.url||u);
  if(!s.endsWith("pyodide.asm.wasm"))return net(u,o);
  const r=await net(s+".gz");
  if(!r.ok)throw Error("wasm "+r.status);
  const b=new Uint8Array(await r.arrayBuffer());
  // 서버가 이미 풀어서 준 경우(\0asm)에는 그대로 쓴다
  const body=b[0]===0x1f&&b[1]===0x8b?new Response(b).body.pipeThrough(new DecompressionStream("gzip")):b;
  return new Response(body,{headers:{"content-type":"application/wasm"}});
};
let py,F={},pandas,plot;
const call=(f,...a)=>JSON.parse(F[f](...a));
const todo={
  async init(){
    const base=new URL("./",import.meta.url).href;
    py=await loadPyodide({indexURL:base,packageBaseUrl:base,lockFileURL:base+"pyodide-lock.json"+V});
    const r=await net(new URL("run.py"+V,import.meta.url));if(!r.ok)throw Error("run.py "+r.status);
    py.runPython(await r.text());
    for(const k of["free","check","setup_pandas","setup_plot"])F[k]=py.globals.get(k);
  },
  async pandas(){pandas=pandas||py.loadPackage("pandas",{messageCallback(){}}).then(()=>{F.setup_pandas()});try{await pandas}catch(e){pandas=null;throw e}},
  async plot(){plot=plot||(async()=>{
    const [r]=await Promise.all([net(new URL("NanumGothic.ttf",import.meta.url)),py.loadPackage("matplotlib",{messageCallback(){}})]);
    if(!r.ok)throw Error("font "+r.status);
    py.FS.writeFile("/tmp/NanumGothic.ttf",new Uint8Array(await r.arrayBuffer()));F.setup_plot("/tmp/NanumGothic.ttf");
  })();try{await plot}catch(e){plot=null;throw e}},
  free:m=>call("free",m.code,m.pre,m.stdin||""),
  check:m=>{const t=py.toPy(m.tests);try{return call("check",m.code,m.ans,t,m.pre)}finally{t.destroy()}}
};
onmessage=async({data:m})=>{try{postMessage({id:m.id,r:await todo[m.do](m)||{}})}catch(e){postMessage({id:m.id,e:e.message||String(e)})}};
