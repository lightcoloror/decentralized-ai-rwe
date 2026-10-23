const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {pathToFileURL}=require('node:url');
// Public packaging adaptation, 2026-10-23: resolve installed dependencies without private machine paths.
const esbuild=require('esbuild');
(async()=>{
 const m=await import(pathToFileURL(path.join(__dirname,'model.mjs')).href);
 const ids=new Set(m.NODES.map(n=>n.id)), edges=new Map(m.EDGES.map(e=>[e.id,e]));
 if(ids.size!==m.NODES.length||edges.size!==m.EDGES.length)throw Error('duplicate IDs');
 for(const e of m.EDGES)if(!ids.has(e.from)||!ids.has(e.to)||!e.label)throw Error('Invalid edge '+e.id);
 for(const v of m.VIEWS){
   for(const id of v.nodes)if(!ids.has(id)||!v.positions[id])throw Error('Unknown/unplaced node '+id);
   for(const eid of v.edges){const e=edges.get(eid);if(!e||!v.nodes.includes(e.from)||!v.nodes.includes(e.to))throw Error('Invalid view edge '+eid)}
   for(let i=0;i<v.nodes.length;i++)for(let j=i+1;j<v.nodes.length;j++){const a=v.positions[v.nodes[i]],b=v.positions[v.nodes[j]];if(Math.abs(a[0]-b[0])<m.WIDTH+14&&Math.abs(a[1]-b[1])<m.HEIGHT+14)throw Error('Default overlap '+v.id)}
 }
 const output=await esbuild.build({absWorkingDir:__dirname,entryPoints:['App.jsx'],bundle:true,write:false,outdir:'out',format:'iife',minify:true,platform:'browser',target:'es2020',nodePaths:(process.env.NODE_PATH||'').split(path.delimiter).filter(Boolean),define:{'process.env.NODE_ENV':'"production"'},legalComments:'eof',metafile:true});
 const packages=new Map();
 for(const input of Object.keys(output.metafile.inputs)){
   let dir=path.dirname(path.resolve(__dirname,input));
   while(dir!==path.dirname(dir)){
     const file=path.join(dir,'package.json');
     if(fs.existsSync(file)){
       const p=JSON.parse(fs.readFileSync(file,'utf8'));
       if(dir!==__dirname&&!packages.has(p.name)){
         const licenseFiles=fs.readdirSync(dir).filter(n=>/^(licen[sc]e|copying|notice)(\.|$)/i.test(n)&&fs.statSync(path.join(dir,n)).isFile());
         if(!licenseFiles.length)throw Error('Missing license text: '+p.name);
         packages.set(p.name,{name:p.name,version:p.version,license:p.license,notices:licenseFiles.map(n=>({file:n,text:fs.readFileSync(path.join(dir,n),'utf8')}))});
       }
       break;
     }
     dir=path.dirname(dir);
   }
 }
 const licenses=[...packages.values()].sort((a,b)=>a.name.localeCompare(b.name));
 fs.writeFileSync(path.join(__dirname,'THIRD_PARTY_LICENSES.json'),JSON.stringify(licenses,null,2)+'\n');
 const js=output.outputFiles.find(f=>f.path.endsWith('.js')).text,css=output.outputFiles.find(f=>f.path.endsWith('.css')).text;
 const html='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light dark"><title>从疑问到答案 · 研究网络互动图解</title><style>'+css+'</style></head><body><div id="root"></div><script type="application/json" id="third-party-licenses">'+JSON.stringify(licenses).replace(/</g,'\\u003c')+'</script><script>'+js.replace(/<\/script/gi,'<\\/script')+'</script></body></html>';
 fs.writeFileSync(path.join(__dirname,'index.html'),html);
 const hash=f=>crypto.createHash('sha256').update(fs.readFileSync(path.join(__dirname,f))).digest('hex');
 const receipt={generatedAt:new Date().toISOString(),tool:'Codex',model:'exact runtime variant not independently verified',source:'Frozen project explainer; public packaging adaptation',renderer:'@xyflow/react '+packages.get('@xyflow/react').version,bundler:'esbuild '+esbuild.version,bundledPackages:licenses.map(({name,version,license})=>({name,version,license})),views:m.VIEWS.length,nodes:m.NODES.length,relations:m.EDGES.length,modelSha256:hash('model.mjs'),artifactSha256:hash('index.html'),bytes:Buffer.byteLength(html),build:'PASS',browserVerification:'NOT_RUN',humanVisualReview:'pending'};
 fs.writeFileSync(path.join(__dirname,'build-receipt.json'),JSON.stringify(receipt,null,2));console.log(JSON.stringify(receipt,null,2));
})().catch(e=>{console.error(e);process.exitCode=1});
