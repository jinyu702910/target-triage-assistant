"""Local-only demo. All unrestricted questions use the same Python QA engine."""
import argparse
import json
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, urlparse
from platform_core.service import Platform

os.environ.setdefault("TARGET_RAG_EMBED", "off")
from rag.store import EvidenceStore, resolve_target, load_meta
from rag.qa import answer
from rag.public_search import search as public_search

ROOT = Path(__file__).resolve().parent
APP_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()


class Handler(BaseHTTPRequestHandler):
    def send_json(self, data, status=200):
        body=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status);self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
        self.end_headers();self.wfile.write(body)

    def do_GET(self):
        if urlparse('http://'+self.headers.get('Host','')).hostname not in ['127.0.0.1','localhost','::1']:return self.send_json({'error':'host_not_allowed'},403)
        parsed=urlparse(self.path)
        if parsed.path=="/api/feishu/oauth/callback":
            try:
                qs=parse_qs(parsed.query)
                status=self.server.platform.feishu.oauth_finish((qs.get('code') or [''])[0],(qs.get('state') or [''])[0])
                body=("<!doctype html><meta charset='utf-8'><title>飞书授权完成</title>"
                      "<body style='font:15px/1.8 system-ui,\"Microsoft YaHei\",sans-serif;padding:36px'>"
                      "<h1>飞书授权完成</h1><p>可以回到靶点梳理助手页面，继续生成多维表格。</p>"
                      f"<p>授权状态：{'已授权' if status.get('authorized') else '未确认'}</p>"
                      "<script>localStorage.setItem('feishu_oauth_done', String(Date.now()));</script></body>").encode()
                self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
                self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
                self.end_headers();self.wfile.write(body);return
            except Exception:
                body=("<!doctype html><meta charset='utf-8'><title>飞书授权失败</title>"
                      "<body style='font:15px/1.8 system-ui,\"Microsoft YaHei\",sans-serif;padding:36px'>"
                      "<h1>飞书授权未完成</h1><p>请回到靶点梳理助手页面，重新发起授权或粘贴完整跳转地址。</p></body>").encode()
                self.send_response(400);self.send_header("Content-Type","text/html; charset=utf-8")
                self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
                self.end_headers();self.wfile.write(body);return
        if self.path=="/api/health":return self.send_json({"ok":True,"mode":"local_python","target_qa_external_llm":False,"document_qa":"optional_openai_compatible","platform_version":APP_VERSION})
        if parsed.path not in ["/","/index.html"]:
            return self.send_json({"error":"not_found"},404)
        body=(ROOT/"靶点梳理助手_离线演示.html").read_bytes()
        self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
        self.end_headers();self.wfile.write(body)

    def do_POST(self):
        if urlparse('http://'+self.headers.get('Host','')).hostname not in ['127.0.0.1','localhost','::1']:return self.send_json({'error':'host_not_allowed'},403)
        origin=self.headers.get("Origin")
        if origin and origin!=f"http://{self.headers.get('Host')}":
            return self.send_json({"error":"origin_not_allowed"},403)
        is_platform=self.path.startswith('/api/platform/')
        if self.path not in ["/api/qa","/api/search"] and not is_platform:return self.send_json({"error":"not_found"},404)
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=(15*1024*1024 if is_platform else 16384):return self.send_json({"error":"invalid_size"},400)
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict):return self.send_json({"error":"invalid_request"},400)
            if is_platform:
                try:return self.send_json(self.server.platform.handle(self.path.removeprefix('/api/platform/'),data))
                except ValueError as e:return self.send_json({'error':self.server.platform.governance.scrub(str(e))},400)
                except Exception:return self.send_json({'error':'扩展操作未完成。请检查文件格式、连接配置、依赖和网络。原有资料保留；不输出密钥或外部错误正文。'},502)
            if self.path=="/api/search":
                if not isinstance(data.get("open_access",False),bool):return self.send_json({"error":"invalid_filter"},400)
                with self.server.platform.governance.context(data.get('project','example')):
                    return self.send_json(public_search(data.get("query",""),data.get("year",""),data.get("open_access",False)))
            q=data.get("question","");t=data.get("target","")
            if not isinstance(q,str) or not isinstance(t,str) or len(q)>2000:
                return self.send_json({"error":"invalid_input"},400)
            key=resolve_target(t)
            self.server.platform.governance.log(data.get('project','example'),'fixed_target_qa',llm=False,external=False)
            if not key:return self.send_json({"mode":"insufficient","a":"靶点或亚型未能唯一识别，请输入明确名称。","refs":[]})
            return self.send_json(answer(EvidenceStore(key,use_vector=False),q))
        except (ValueError,KeyError,TypeError):
            return self.send_json({"error":"invalid_request"},400)
        except (URLError,TimeoutError,OSError):
            return self.send_json({"error":"公开文献服务暂不可用，请稍后重试。已有项目资料仍可本地查看。"},502)

    def log_message(self, fmt, *args):
        # Do not log user questions or full request bodies.
        pass


if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--port",type=int,default=8765);ap.add_argument("--no-browser",action="store_true");ap.add_argument('--data-dir',default=os.environ.get('EVIDENCE_WORKSPACE_DATA',str(ROOT/'workspace_data')))
    args=ap.parse_args();server=ThreadingHTTPServer(("127.0.0.1",args.port),Handler)
    server.platform=Platform(ROOT,args.data_dir)
    url=f"http://127.0.0.1:{args.port}"
    print(f"靶点证据工作台 v{APP_VERSION}：{url}；关闭此窗口可停止服务。")
    if not args.no_browser:threading.Timer(.5,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
