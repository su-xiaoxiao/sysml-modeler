"""Offline check of the saved REST export against the current projection."""
import argparse,gzip,json,hashlib
from pathlib import Path
from readback import normalize,differences,classify
from model import compile_graph
from sources import require,read,lock

def replay(d):
    g,inv,plan=[read(d/(x+".json")) for x in ("evidence","inventory","questions")]
    require(read(d/"sources.lock.json")==lock(g,inv,plan),"baseline changed")
    text,expected,report=compile_graph(g,inv,plan)
    data=(d/"model.sysml").read_bytes()
    record=read(d/"syson.json")
    require(text==data.decode().replace("\r\n","\n") and hashlib.sha256(data).hexdigest()==record["sha256"],"stale upload")
    require(classify(record["upload"])=="clean" and record["readback"]=="matched","check upload")
    raw=gzip.decompress((d/"elements.json.gz").read_bytes())
    require(record["elementsSha256"]==hashlib.sha256(raw).hexdigest(),"REST data changed")
    rows=json.loads(raw)
    actual=normalize(rows,g["name"])
    require(actual==read(d/"readback.json") and expected==read(d/"expected.json"),"stale output")
    require(not differences(expected,actual),"semantic mismatch")
    print(g["name"],len(rows),"REST objects,",len(actual),"semantic nodes matched")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("directory",type=Path)
    replay(parser.parse_args().directory)
