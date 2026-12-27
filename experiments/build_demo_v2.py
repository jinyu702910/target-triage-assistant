import json
import os
import sys
import base64
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
APP_VERSION=(ROOT/"VERSION").read_text(encoding="utf-8").strip()
FEISHU_LOGO=Path(r"D:\浏览器瞎子啊\飞书-512军中福利社(feishu-512px)-128px_爱给网_aigei_com.png")
TQ_LOGO=Path(r"<PROJECT_ROOT>\logo汇总\正大天晴.png")
FUDAN_LOGO=Path(r"<PROJECT_ROOT>\logo汇总\复旦校徽.png")
sys.path.insert(0,str(ROOT))
os.environ["TARGET_RAG_EMBED"]="off"
from rag.store import load_meta, EvidenceStore
from rag.pipeline import generate_card
from rag.qa import answer
from rag.verification import check_card

EXAMPLES={
    "cldn18_2":["SPOTLIGHT的样本量是多少","GLOW的PFS是多少","GLOW的总生存期是多少","SPOTLIGHT的PFS和半衰期是多少","佐妥昔单抗治疗肺癌的数据","一线用佐妥昔单抗的依据是什么"],
    "shp2":["TNO155的样本量是多少","TNO155单药的疾病稳定率是多少","JAB-3312的半衰期是多少"],
    "kras_g12c":["格索雷塞的ORR是多少","sotorasib的PFS是多少","KRAS G12D的疗效如何"],
}


def image_uri(path):
    if not path.exists():
        return ""
    return "data:image/png;base64,"+base64.b64encode(path.read_bytes()).decode("ascii")


def build():
    meta=load_meta(); data={"version":"2.0","targets":{},"trials":json.loads((ROOT/"corpus/primary/clinical_trials.json").read_text(encoding="utf-8"))}
    for key,m in meta.items():
        s=EvidenceStore(key,use_vector=False);card=generate_card(s)
        data["targets"][key]={"name":m["name"],"aliases":[key,*m["aliases"]],"auto":m.get("auto",False),"card":card,
                              "audit":check_card(card,s.entries),"examples":EXAMPLES.get(key,[]),
                              "cached_qa":{q:answer(s,q) for q in EXAMPLES.get(key,[])}}
    result=ROOT/"experiments/results_v2/summary.json"
    data["evaluation"]=json.loads(result.read_text(encoding="utf-8")) if result.exists() else None
    text=json.dumps(data,ensure_ascii=False).replace("<","\\u003c").replace("\u2028","\\u2028").replace("\u2029","\\u2029")
    (ROOT/"widget_data.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    (ROOT/"靶点梳理助手_离线演示.html").write_text((ROOT/"widget_template.html").read_text(encoding="utf-8").replace("__APP_VERSION__", APP_VERSION).replace("__DATA__",text).replace("__FEISHU_LOGO__",image_uri(FEISHU_LOGO)).replace("__TQ_LOGO__",image_uri(TQ_LOGO)).replace("__FUDAN_LOGO__",image_uri(FUDAN_LOGO)).replace("__WORKSPACE_CSS__",(ROOT/"workspace_ui.css").read_text(encoding="utf-8")).replace("__SEARCH_CSS__",(ROOT/"search_ui.css").read_text(encoding="utf-8")).replace("__WORKSPACE_JS__",(ROOT/"workspace_ui.js").read_text(encoding="utf-8")).replace("__SEARCH_JS__",(ROOT/"search_ui.js").read_text(encoding="utf-8")).replace("__PLATFORM_CSS__",(ROOT/"platform_ui.css").read_text(encoding="utf-8")).replace("__PLATFORM_JS__",((ROOT/'platform_ui.js').read_text(encoding='utf-8')+'\n'+(ROOT/'agent_ui.js').read_text(encoding='utf-8')+'\n'+(ROOT/'routing_ui.js').read_text(encoding='utf-8')+'\n'+(ROOT/'clarification_ui.js').read_text(encoding='utf-8')+'\n'+(ROOT/'messages_ui.js').read_text(encoding='utf-8'))),encoding="utf-8")
    print("Demo rebuilt:",len(meta),"targets; offline cached examples explicitly labelled")


if __name__=="__main__":build()
