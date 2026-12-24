"""Compare browser engine to the released Python library (run with source/src on PYTHONPATH)."""
import json, subprocess, random
from dataclasses import asdict
from pathlib import Path
from textclinic import scan,clean,CleanOptions
rng=random.Random(42)
alphabet=list("a Z₹漢نِْ👩💻\r\n\t\ufeff\u200b\u202f\u00a0\u2007\u200c\u200d\u2028\u2029\u2060\u00ad\u2066\u2069\x01\x7f\x85\ufffd\u0301")
options=[{}, dict(replace_nonbreaking_spaces=True,remove_zero_width_space=True),dict(remove_controls=True,remove_bidi_controls=True,trim_line_endings=True,normalize_nfc=True),dict(remove_leading_bom=False,normalize_newlines=False,trim_line_endings=True)]
samples=["","a\u200b","\ufeff\ufeffA\r\n\u200c👩\u200d💻\u2028Z\x00","a\u00a0b","x  \r\ny  ","x  \n","x  \u2028","\ud800","\u200b"*1200]
samples += ["".join(rng.choices(alphabet,k=rng.randrange(0,250))) for _ in range(120)]
cases=[dict(text=t,options=o) for t in samples for o in options]
js=Path(__file__).resolve().parents[1]/"docs"/"engine.js"
script=f'const e=require({json.dumps(str(js))});let data="";process.stdin.on("data",x=>data+=x);process.stdin.on("end",()=>console.log(JSON.stringify(JSON.parse(data).map(c=>({{scan:e.scan(c.text),clean:e.clean(c.text,c.options)}})))));'
actual=json.loads(subprocess.check_output(["node","-e",script],input=json.dumps(cases).encode()))
for case,result in zip(cases,actual,strict=True):
    s=scan(case["text"]); d=asdict(s); d.pop("unicode_version")
    d["findings"]=[{k:v for k,v in asdict(f).items() if k!="name"} for f in s.findings];d["truncated"]=s.truncated
    c=clean(case["text"],CleanOptions(**case["options"]));expected={"text":c.text,"changes":[asdict(ch) for ch in c.changes]}
    assert result["scan"]==d, (case,result["scan"],d)
    assert result["clean"]==expected,(case,result["clean"],expected)
print(f"PASS: {len(cases)} scan/cleanup parity cases")
