"""Local test page for Chromium --headless, with actual JSONL replay."""
import json
from pathlib import Path
import sys

data=Path(sys.argv[1])
dest=Path(sys.argv[2])
script="""
(async()=>{
const files=DATA.map(s=>new File([s],"node.jsonl"))
await el("files").onchange({target:{files}})
el("node").value="A";render()
const checks=[el("queues").querySelectorAll("tbody tr").length===3,
    el("plans").options.length>0,el("trace").querySelectorAll("tbody tr").length>0,
    el("topo").querySelectorAll("text").length===3,el("apply").disabled,samplesHistory.length>=24,
    el("costs").querySelectorAll("tbody tr").length>0,el("error").textContent===""]
document.body.dataset.test=checks.every(Boolean)?"PASS":JSON.stringify(checks)
})()
""".replace("DATA",json.dumps([f.read_text("utf8") for f in sorted((data/"nodes").glob("*.jsonl"))]).replace("</","<\\/"))
html=Path("server/dashboard.html").read_text("utf8").replace("</script>", "\n;"+script+"\n</script>")
dest.write_text(html,"utf8")
