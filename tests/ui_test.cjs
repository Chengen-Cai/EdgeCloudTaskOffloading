// Exercise the actual renderer in a small DOM test double without TCP or a browser.
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),assert=require('node:assert/strict')
const html=fs.readFileSync('server/dashboard.html','utf8')
const dataDir=process.argv[2]||path.join('verification/dry',fs.readdirSync('verification/dry').find(x=>x.startsWith('DR03-')),'nodes')
const controls={}
for(let [,name] of html.matchAll(/id="(\w+)"/g)){
 controls[name]={value:'',textContent:'',innerHTML:'',checked:true,replaceChildren(...options){this.options=options;this.value=options[0]?.value||''}}
}
const context={document:{getElementById:k=>{assert(controls[k],k);return controls[k]}},
    Option:class {constructor(text,value){this.text=text;this.value=value}},clearInterval,console}
vm.createContext(context)
vm.runInContext(html.split('<script>')[1].split('</script>')[0],context)
async function main(){
 const files=fs.readdirSync(dataDir).filter(x=>x.endsWith('.jsonl')).map(n=>({text:()=>fs.readFileSync(path.join(dataDir,n),'utf8')}))
 await controls.files.onchange({target:{files}})
 assert.equal(controls.error.textContent,'')
 controls.node.value='A';controls.node.onchange()
 assert.equal((controls.queues.innerHTML.match(/<tr>/g)||[]).length,4)
 assert(controls.plans.options.length>0)
 assert(controls.costs.innerHTML.includes('<th>J</th>'))
 assert(controls.inputs.textContent.includes('avg_bytes'))
 assert(controls.topo.innerHTML.includes('animateMotion')||controls.topo.innerHTML.includes('<path'))
 assert.equal((controls.topo.innerHTML.match(/<text/g)||[]).length,3)
 assert(controls.graph.innerHTML.includes('polyline'))
 assert(controls.trace.innerHTML.includes('TRANSFER'))
 controls.find.value='does-not-exist';controls.find.oninput()
 assert(!controls.trace.innerHTML.includes('TRANSFER'))
 assert(controls.apply.disabled&&controls.lock.disabled)
 console.log('PASS UI renderer (test DOM + real DR03 events): 3 stages, B2 costs, 3 nodes, event filter, history, read-only')
}
main().catch(e=>{console.error(e);process.exitCode=1})
