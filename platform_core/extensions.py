import hashlib
import io
import json
import re
import shutil
import uuid
import zipfile
from pathlib import Path,PurePosixPath
from urllib.parse import urlparse,quote
from urllib.request import Request
from platform_core.governance import network_open as urlopen


def safe_id(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-z][a-z0-9_-]{1,60}',value):raise ValueError('扩展ID使用2–61位小写字母、数字、下划线或短横线')
    return value


def skill_metadata(text):
    if not isinstance(text,str) or len(text)>60000 or not text.startswith('---\n'):raise ValueError('SKILL.md需以YAML名称和描述开头，最大60000字符')
    parts=text.split('---',2)
    if len(parts)<3:raise ValueError('Skill头部缺少结束标记')
    values={}
    for line in parts[1].splitlines():
        match=re.match(r'^(name|description):\s*(.+)$',line)
        if match:values[match[1]]=match[2].strip().strip('"\'')
    if not values.get('name') or not values.get('description'):raise ValueError('Skill必须包含单行name和description')
    return values


class Extensions:
    def __init__(self,root,bundled):
        self.root=Path(root)/'extensions';self.root.mkdir(exist_ok=True);self.bundled=Path(bundled)
    def entries(self):
        rows=[]
        for directory in [self.bundled,self.root]:
            if not directory.exists():continue
            for path in sorted(directory.iterdir()):
                if not path.is_dir() or path.name.startswith('.'):continue
                try:
                    if (path/'plugin.json').exists():
                        m=json.loads((path/'plugin.json').read_text(encoding='utf-8'));row={'kind':'plugin',**m}
                    elif (path/'SKILL.md').exists():row={'kind':'skill',**skill_metadata((path/'SKILL.md').read_text(encoding='utf-8')),'id':path.name}
                    else:continue
                    row['enabled']=not(path/'DISABLED').exists();row['bundled']=directory==self.bundled;row['key']=('bundled:' if row['bundled'] else 'installed:')+path.name
                    row['provenance']=json.loads((path/'provenance.json').read_text()) if (path/'provenance.json').exists() else {'source':'bundled'}
                    row['scripts_execution']='disabled';rows.append(row)
                    row['history_count']=len(list(self.root.glob('.history-'+path.name+'-*'))) if not row['bundled'] else 0
                except (ValueError,OSError):continue
        return rows
    def directory(self,key):
        group,ident=key.split(':',1);safe_id(ident)
        if group not in ['bundled','installed']:raise ValueError('扩展位置不合法')
        path=(self.bundled if group=='bundled' else self.root)/ident
        if not path.is_dir():raise ValueError('扩展不存在')
        return path
    def instructions(self,key):
        if not key:return ''
        path=self.directory(key)
        if (path/'DISABLED').exists():raise ValueError('该扩展已停用')
        file=path/'SKILL.md'
        text=file.read_text(encoding='utf-8') if file.exists() else ''
        if (path/'plugin.json').exists():text+='\n场景配置：'+(path/'plugin.json').read_text(encoding='utf-8')
        return text
    def save_skill(self,ident,text):
        safe_id(ident);skill_metadata(text.replace('\r\n','\n'))
        return self.install_files(ident,{'SKILL.md':text.encode()},{'source':'local_editor'})
    def install_files(self,ident,files,provenance):
        safe_id(ident)
        if 'plugin.json' in files:
            m=json.loads(files['plugin.json']);safe_id(m.get('id'))
            if m.get('schema')!='research-workspace.plugin.v1' or not isinstance(m.get('fields'),list) or not all(isinstance(f,str) for f in m['fields']):raise ValueError('Plugin需采用research-workspace.plugin.v1并提供fields列表')
            if m['id']!=ident:raise ValueError('Plugin标识与安装ID不一致')
            if 'workflow' in m:
                steps=m['workflow']
                if not isinstance(steps,list) or not 1<=len(steps)<=4:raise ValueError('工作流需包含1–4步')
                for step in steps:
                    if not isinstance(step,dict) or step.get('tool') not in ['retrieve','bio_search','web','answer'] or not isinstance(step.get('arguments'),dict):raise ValueError('工作流只能调用注册的检索、搜索和引用回答工具')
                    if any(not isinstance(v,str) or len(v)>2000 for v in step['arguments'].values()):raise ValueError('工作流参数需为有限长度文本')
            if any(k in m for k in ['command','install','postinstall','mcpServers','scripts']):raise ValueError('当前插件仅支持声明式场景与Skill；工具需在MCP页单独连接')
        if 'SKILL.md' not in files:raise ValueError('扩展根目录缺少SKILL.md')
        skill_metadata(files['SKILL.md'].decode('utf-8-sig').replace('\r\n','\n'))
        staging=self.root/('.stage-'+uuid.uuid4().hex);staging.mkdir()
        for name,data in files.items():
            relative=PurePosixPath(name)
            if relative.is_absolute() or '..' in relative.parts or '\\' in name or ':' in name:raise ValueError('扩展包含非法路径')
            if len(data)>1_000_000:raise ValueError('扩展单文件超过1MB')
            path=staging/Path(*relative.parts);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        provenance['sha256']={n:hashlib.sha256(b).hexdigest() for n,b in files.items()}
        (staging/'provenance.json').write_text(json.dumps(provenance,ensure_ascii=False,indent=2),encoding='utf-8')
        dest=self.root/ident
        if dest.exists():dest.replace(self.root/('.history-'+ident+'-'+uuid.uuid4().hex))
        staging.replace(dest)
        return {'key':'installed:'+ident,'files':len(files),'provenance':provenance,'execution':'未执行仓库脚本、未安装依赖'}
    def install_zip(self,ident,data,subdir='',provenance=None):
        if len(data)>15_000_000:raise ValueError('扩展压缩包超过15MB')
        prefix=subdir.strip('/')+'/' if subdir.strip('/') else ''
        if '..' in PurePosixPath(prefix).parts or '\\' in prefix:raise ValueError('目录不合法')
        files={}
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist())>30_000_000:raise ValueError('解压内容超过30MB')
            for i in z.infolist():
                if not i.filename.startswith(prefix) or i.is_dir():continue
                name=i.filename[len(prefix):]
                if not name or Path(name).suffix.lower() not in ['.md','.txt','.json','.py','.yaml','.yml','.csv']:continue
                if (i.external_attr>>16)&0o170000==0o120000:raise ValueError('不接受符号链接')
                files[name]=z.read(i)
                if len(files)>150:raise ValueError('所选扩展超过150个文件，请缩小子目录')
        return self.install_files(ident,files,provenance or {'source':'local_zip'})
    def github(self,ident,repo_url,ref,subdir):
        p=urlparse(repo_url)
        match=re.fullmatch(r'/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/?',p.path)
        if p.scheme!='https' or p.netloc!='github.com' or not match or p.query or p.fragment:raise ValueError('请输入https://github.com/组织/仓库，版本与子目录单独填写')
        if not isinstance(ref,str) or not ref or len(ref)>150:raise ValueError('请填写分支、标签或提交SHA')
        owner,repo=match.groups();repo=repo.removesuffix('.git')
        # GitHub archive comments contain the exact commit resolved from the ref.
        # This uses the public download endpoint without depending on API quota.
        headers={'User-Agent':'EvidenceWorkspace/3.0'}
        with urlopen(Request(f'https://codeload.github.com/{owner}/{repo}/zip/{quote(ref,safe="")}',headers=headers),timeout=30) as r:data=r.read(15_000_001)
        if len(data)>15_000_000:raise ValueError('仓库压缩包超过15MB，请导出所需子目录后使用ZIP导入')
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            sha=z.comment.decode('ascii');prefix=z.namelist()[0].split('/')[0]
        if not re.fullmatch(r'[0-9a-f]{40}',sha):raise ValueError('归档缺少固定提交标识，未安装')
        if re.fullmatch(r'[0-9a-f]{40}',ref) and ref!=sha:raise ValueError('归档提交与指定SHA不一致')
        return self.install_zip(ident,data,prefix+'/'+subdir.strip('/'),{'source':repo_url,'requested_ref':ref,'commit':sha,'subdir':subdir,'resolution':'GitHub archive commit comment'})
    def toggle(self,key,enabled):
        path=self.directory(key)
        if key.startswith('bundled:'):raise ValueError('内置示例无需停用；选择其他Skill即可')
        flag=path/'DISABLED'
        if enabled:flag.unlink(missing_ok=True)
        else:flag.write_text('disabled',encoding='utf-8')
        return {'enabled':enabled}
    def rollback(self,key):
        path=self.directory(key)
        if not key.startswith('installed:'):raise ValueError('只支持回滚已安装扩展')
        versions=sorted(self.root.glob('.history-'+path.name+'-*'),key=lambda p:p.stat().st_mtime,reverse=True)
        if not versions:raise ValueError('没有可回滚版本')
        previous=versions[0];path.replace(self.root/('.history-'+path.name+'-'+uuid.uuid4().hex));previous.replace(path)
        return {'key':key,'rolled_back':True}
