"""Project-scoped Office template originals and companion writing briefs.

No Office XML rewrites: preserves original themes, masters and OMML objects.
"""
import base64
import hashlib
import io
import json
import uuid
import zipfile
from pathlib import Path
from .library import identifier,now


class Templates:
    def __init__(self,root):self.root=Path(root)/'templates';self.root.mkdir(exist_ok=True)
    def folder(self,project):
        identifier(project);p=self.root/project;p.mkdir(exist_ok=True);return p
    def list(self,project):
        return [json.loads(p.read_text(encoding='utf-8')) for p in self.folder(project).glob('*.json')]
    def upload(self,project,name,data,scene):
        name=Path(name).name;suffix=Path(name).suffix.lower()
        if suffix not in ['.docx','.pptx'] or len(data)>10*1024*1024:raise ValueError('支持10MB以内DOCX/PPTX模板')
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(x.file_size for x in z.infolist())>40_000_000:raise ValueError('模板展开内容过大')
            expected='word/document.xml' if suffix=='.docx' else 'ppt/presentation.xml'
            if expected not in z.namelist() or '[Content_Types].xml' not in z.namelist():raise ValueError('不是有效Office模板文件')
            if any('vbaproject' in x.lower() for x in z.namelist()):raise ValueError('不接受含宏模板')
        key='t'+uuid.uuid4().hex;folder=self.folder(project);(folder/(key+suffix)).write_bytes(data)
        row={'id':key,'name':name,'suffix':suffix,'scene':str(scene)[:100],'sha256':hashlib.sha256(data).hexdigest(),'created':now(),'scope':'原样保留模板，配套内容清单需人工排入Office；不自动填充版式'}
        (folder/(key+'.json')).write_text(json.dumps(row,ensure_ascii=False),encoding='utf-8');return row
    def get(self,project,key):
        identifier(key);folder=self.folder(project);row=json.loads((folder/(key+'.json')).read_text(encoding='utf-8'))
        return {**row,'content':base64.b64encode((folder/(key+row['suffix'])).read_bytes()).decode()}
