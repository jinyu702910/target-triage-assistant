import json
import os
import queue
import subprocess
import threading
from pathlib import Path
from urllib.request import Request
from platform_core.governance import network_open as urlopen
from .providers import endpoint


class MCPClient:
    def __init__(self,root):
        self.path=Path(root)/'mcp_connections.json';self.connections=json.loads(self.path.read_text()) if self.path.exists() else {}
    def save(self,name,config):
        if not isinstance(name,str) or not name.strip() or len(name)>60:raise ValueError('连接名称不合法')
        transport=config.get('transport')
        if transport=='stdio':
            if not isinstance(config.get('command'),str) or not config['command'] or not isinstance(config.get('args',[]),list) or not all(isinstance(a,str) for a in config.get('args',[])):raise ValueError('请填写命令与参数JSON数组')
            row={'transport':'stdio','command':config['command'],'args':config.get('args',[])}
        elif transport=='http':
            env=config.get('token_env','')
            if env and (not isinstance(env,str) or not env.replace('_','').isalnum()):raise ValueError('Token环境变量名不合法')
            row={'transport':'http','url':endpoint(config.get('url','')),'token_env':env}
        else:raise ValueError('仅支持stdio和Streamable HTTP')
        self.connections[name]=row;self.path.write_text(json.dumps(self.connections,ensure_ascii=False,indent=2),encoding='utf-8');return row
    def request(self,name,method,params=None):
        if name not in self.connections:raise ValueError('MCP连接不存在')
        if method not in ['tools/list','tools/call']:raise ValueError('不支持该MCP操作')
        config=self.connections[name]
        initialize={'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'EvidenceWorkspace','version':'3.0'}}
        if config['transport']=='stdio':
            kwargs={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
            process=subprocess.Popen([config['command'],*config['args']],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',bufsize=1,**kwargs)
            inbox=queue.Queue()
            def reader():
                for line in process.stdout:
                    try:inbox.put(json.loads(line))
                    except ValueError:continue
            read_thread=threading.Thread(target=reader,daemon=True);read_thread.start()
            def rpc(message,wait=True):
                process.stdin.write(json.dumps(message)+'\n');process.stdin.flush()
                if not wait:return None
                for _ in range(100):
                    try:response=inbox.get(timeout=15)
                    except queue.Empty:raise ValueError('MCP响应超时') from None
                    if response.get('id')==message['id']:
                        if 'error' in response:raise ValueError('MCP工具返回协议错误')
                        return response.get('result',{})
                raise ValueError('MCP消息数量异常')
            try:
                rpc({'jsonrpc':'2.0','id':1,'method':'initialize','params':initialize})
                rpc({'jsonrpc':'2.0','method':'notifications/initialized'},False)
                return rpc({'jsonrpc':'2.0','id':2,'method':method,'params':params or {}})
            finally:
                process.terminate()
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:process.kill();process.wait()
                read_thread.join(timeout=2)
                process.stdin.close();process.stdout.close()
        headers={'Content-Type':'application/json','Accept':'application/json, text/event-stream'}
        if config.get('token_env'):
            token=os.getenv(config['token_env'],'')
            if token:headers['Authorization']='Bearer '+token
        def rpc_http(message,notification=False):
            with urlopen(Request(config['url'],data=json.dumps(message).encode(),headers=headers),timeout=25) as r:
                if r.headers.get('Mcp-Session-Id'):headers['Mcp-Session-Id']=r.headers['Mcp-Session-Id']
                if notification:return None
                if 'text/event-stream' in r.headers.get('Content-Type',''):
                    response=None;total=0;event=[]
                    for line in r:
                        total+=len(line)
                        if total>2_000_000:raise ValueError('MCP响应超过限制')
                        text=line.decode('utf-8').rstrip('\r\n')
                        if text.startswith('data:'):event.append(text[5:].lstrip())
                        if not text and event:
                            obj=json.loads('\n'.join(event));event=[]
                            if obj.get('id')==message['id']:response=obj;break
                    if response is None:raise ValueError('MCP事件流缺少匹配响应')
                else:response=json.loads(r.read(2_000_000))
            if 'error' in response:raise ValueError('MCP服务返回协议错误')
            return response.get('result',{})
        init=rpc_http({'jsonrpc':'2.0','id':1,'method':'initialize','params':initialize})
        headers['MCP-Protocol-Version']=init.get('protocolVersion','2025-03-26')
        rpc_http({'jsonrpc':'2.0','method':'notifications/initialized'},True)
        return rpc_http({'jsonrpc':'2.0','id':2,'method':method,'params':params or {}})
