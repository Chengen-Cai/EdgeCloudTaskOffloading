"""Freeze actual source and receiver events into the offline dashboard for review."""
import json
from pathlib import Path
import sys


def render(directory,output):
    source=Path(__file__).resolve().parents[1]/"server"/"dashboard.html"
    events=[file.read_text("utf8") for file in sorted((directory/"nodes").glob("*.jsonl"))]
    if not events:raise FileNotFoundError("nodes/*.jsonl")
    injected="""
; (async()=>{
    const lines=EVENT_DATA
    await el("files").onchange({target:{files:lines.map(s=>({text:async()=>s}))}})
    if(nodes.some(n=>n.node==="A")){
        el("node").value="A"
        render()
    }
})()
""".replace("EVENT_DATA",json.dumps(events,ensure_ascii=False).replace("</","<\\/"))
    output.write_text(source.read_text("utf8").replace("</script>",injected+"</script>"),"utf8")


if __name__=="__main__":
    render(Path(sys.argv[1]),Path(sys.argv[2]))
