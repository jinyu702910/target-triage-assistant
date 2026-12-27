import hashlib
import io
import json
import re
import sqlite3
import uuid
import zipfile
from datetime import datetime,timezone
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET
from rag.bm25 import BM25


def now():return datetime.now(timezone.utc).isoformat()
def identifier(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',value):raise ValueError('项目标识不合法')
    return value


class TextHTML(HTMLParser):
    def __init__(self):super().__init__();self.parts=[];self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'):self.skip+=1
        if tag in ('p','div','br','h1','h2','li'):self.parts.append('\n')
    def handle_endtag(self,tag):
        if tag in ('script','style'):self.skip=max(0,self.skip-1)
    def handle_data(self,data):
        if not self.skip:self.parts.append(data)


def extract_file(name,data):
    if not data or len(data)>10*1024*1024:raise ValueError('单个文件需为1字节至10MB')
    suffix=Path(name).suffix.lower()
    if suffix in ('.txt','.md','.html','.htm'):
        try:text=data.decode('utf-8-sig')
        except UnicodeDecodeError:text=data.decode('gb18030')
        if '\x00' in text:raise ValueError('不是受支持的文本文件')
        if suffix in ('.html','.htm'):
            parser=TextHTML();parser.feed(text);text=''.join(parser.parts)
        pages=[('文本',text)]
    elif suffix=='.docx':
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist())>40*1024*1024:raise ValueError('文档解压内容过大')
            xml=z.read('word/document.xml')
        tree=ET.fromstring(xml);ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        pages=[('段落 '+str(i+1),''.join(p.itertext()) if False else ''.join(n.text or '' for n in p.findall('.//w:t',ns))) for i,p in enumerate(tree.findall('.//w:p',ns))]
    elif suffix=='.pdf':
        try:from pypdf import PdfReader
        except ImportError:raise ValueError('PDF解析需先安装requirements-platform.txt')
        reader=PdfReader(io.BytesIO(data))
        if reader.is_encrypted:raise ValueError('请先解密PDF')
        if len(reader.pages)>300:raise ValueError('PDF最多300页，请分批上传')
        pages=[('第 '+str(i+1)+' 页',p.extract_text() or '') for i,p in enumerate(reader.pages)]
    else:raise ValueError('支持PDF、DOCX、TXT、MD、HTML；扫描件暂不支持OCR')
    pages=[(location,text.strip()) for location,text in pages if text.strip()]
    if not pages:raise ValueError('未提取到文字；扫描件请先OCR后上传')
    if sum(len(t) for _,t in pages)>2_000_000:raise ValueError('提取文本超过200万字符，请拆分文件')
    return pages


class Library:
    def __init__(self,root):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True);self.db=self.root/'library.sqlite3'
        with self.connect() as c:c.executescript('''
CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, project TEXT, name TEXT, sha256 TEXT, created TEXT, original TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS chunks(id TEXT PRIMARY KEY, document TEXT, project TEXT, location TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS answers(id TEXT PRIMARY KEY, project TEXT, created TEXT, question TEXT, payload TEXT);
CREATE INDEX IF NOT EXISTS chunks_project ON chunks(project);
''')
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.db,timeout=10);c.row_factory=sqlite3.Row
        try:
            yield c;c.commit()
        except Exception:
            c.rollback();raise
        finally:c.close()
    def ingest(self,project,name,data,source='user_upload'):
        identifier(project)
        if not isinstance(name,str) or '/' in name or '\\' in name or len(name)>200:raise ValueError('文件名不合法')
        pages=extract_file(name,data);digest=hashlib.sha256(data).hexdigest()
        with self.connect() as c:
            old=c.execute('SELECT id FROM documents WHERE project=? AND sha256=?',(project,digest)).fetchone()
            if old:return {'id':old['id'],'duplicate':True}
            doc='d'+uuid.uuid4().hex;folder=self.root/'files'/project;folder.mkdir(parents=True,exist_ok=True)
            path=folder/(doc+Path(name).suffix.lower());path.write_bytes(data)
            c.execute('INSERT INTO documents VALUES(?,?,?,?,?,?,?)',(doc,project,name,digest,now(),str(path.relative_to(self.root)),source))
            n=0
            for location,text in pages:
                for start in range(0,len(text),1000):
                    chunk=text[start:start+1200];n+=1
                    c.execute('INSERT INTO chunks VALUES(?,?,?,?,?)',(doc+'c'+str(n),doc,project,location+f' · 字符{start+1}–{start+len(chunk)}',chunk))
            (folder/(doc+'.extracted.json')).write_text(json.dumps(pages,ensure_ascii=False,indent=2),encoding='utf-8')
        return {'id':doc,'chunks':n,'sha256':digest,'duplicate':False}
    def documents(self,project):
        identifier(project)
        with self.connect() as c:return [dict(x) for x in c.execute('SELECT id,name,sha256,created,source,(SELECT count(*) FROM chunks WHERE document=documents.id) AS chunks FROM documents WHERE project=? ORDER BY created DESC',(project,))]
    def read(self,project,doc):
        identifier(project)
        with self.connect() as c:return [dict(x) for x in c.execute('SELECT id,location,text FROM chunks WHERE project=? AND document=? ORDER BY rowid',(project,doc))]
    def retrieve(self,project,query,limit=6):
        identifier(project)
        if not isinstance(query,str) or not query.strip() or len(query)>2000:raise ValueError('请输入1–2000字问题')
        with self.connect() as c:rows=[dict(x) for x in c.execute('SELECT chunks.id,location,text,name,sha256 FROM chunks JOIN documents ON document=documents.id WHERE chunks.project=?',(project,))]
        if not rows:return []
        index=BM25([r['name']+' '+r['text'] for r in rows]);scores=index.score(query)
        return [{**rows[i],'score':round(scores[i],4)} for i in sorted(range(len(rows)),key=lambda i:scores[i],reverse=True)[:limit] if scores[i]>0]
    def save_answer(self,project,question,payload):
        identifier(project);aid='a'+uuid.uuid4().hex
        with self.connect() as c:c.execute('INSERT INTO answers VALUES(?,?,?,?,?)',(aid,project,now(),question,json.dumps(payload,ensure_ascii=False)))
        return aid
    def history(self,project):
        identifier(project)
        with self.connect() as c:return [{**dict(r),'payload':json.loads(r['payload'])} for r in c.execute('SELECT * FROM answers WHERE project=? ORDER BY created DESC LIMIT 50',(project,))]
    def export(self,project):
        docs=self.documents(project);history=self.history(project)
        parts=['# 项目资料库报告','\n原始资料、检索片段和模型回答分别保存。机械引用检查不证明结论准确。']
        for d in docs:parts.extend(['\n## '+d['name'],'来源：'+d['source'],'SHA256：'+d['sha256']])
        for a in reversed(history):parts.extend(['\n## 问题：'+a['question'],a['payload'].get('answer',''),json.dumps(a['payload'].get('citations',[]),ensure_ascii=False,indent=2)])
        return '\n\n'.join(parts)
