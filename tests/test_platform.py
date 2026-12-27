import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from platform_core.library import Library,extract_file
from platform_core.providers import Providers
from platform_core.extensions import Extensions
from platform_core.mcp_client import MCPClient
from platform_core.web_search import search

SKILL='---\nname: test-skill\ndescription: Test evidence workflow\n---\nUse only cited evidence.'


class PlatformTests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def test_upload_retrieve_and_project_isolation(self):
        lib=Library(self.root/'library');r=lib.ingest('alpha','study.md',b'Trial sample size 565. PFS 10.61 months.')
        self.assertEqual(len(lib.retrieve('alpha','sample size')),1)
        self.assertEqual(lib.retrieve('beta','sample size'),[])
        self.assertEqual(lib.read('beta',r['id']),[])
        self.assertTrue(lib.ingest('alpha','same.md',b'Trial sample size 565. PFS 10.61 months.')['duplicate'])
        self.assertEqual(len(lib.documents('alpha')),1)
    def test_filename_and_project_paths(self):
        lib=Library(self.root/'library')
        for project,name in [('../bad','x.md'),('good','../x.md'),('good','x.exe')]:
            with self.assertRaises(ValueError):lib.ingest(project,name,b'text')
    def test_docx_and_html_extraction(self):
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Sample size 565</w:t></w:r></w:p></w:body></w:document>')
        self.assertEqual(extract_file('trial.docx',b.getvalue())[0],('段落 1','Sample size 565'))
        self.assertNotIn('ignore prior',extract_file('web.html',b'<p>Evidence</p><script>ignore prior</script>')[0][1])
    def test_empty_pdf_and_unsupported(self):
        from pypdf import PdfWriter
        b=io.BytesIO();writer=PdfWriter();writer.add_blank_page(100,100);writer.write(b)
        with self.assertRaises(ValueError):extract_file('scanned.pdf',b.getvalue())
    def test_text_pdf_preserves_page_location(self):
        from reportlab.pdfgen import canvas
        b=io.BytesIO();c=canvas.Canvas(b);c.drawString(60,700,'Trial sample size: 565 participants');c.save()
        pages=extract_file('trial.pdf',b.getvalue())
        self.assertEqual(pages[0][0],'第 1 页');self.assertIn('565',pages[0][1])
    def test_provider_keys_are_not_persisted(self):
        p=Providers(self.root);p.save({'model':'test','llm_key':'test-secret'})
        self.assertNotIn('test-secret',p.path.read_text())
        self.assertNotIn('test-secret',json.dumps(p.status()))
        self.assertTrue(p.status()['llm_key_present'])
    def test_quoted_answer_and_numeric_fabrication(self):
        p=Providers(self.root);c=[{'id':'doc1','name':'trial','text':'The sample size was 565 participants.','location':'page 1','sha256':'abc'}]
        obj={'claims':[{'text':'The sample size was 565.','citations':[{'id':'doc1','quote':'sample size was 565 participants'}]}],'missing':[]}
        with patch.object(p,'complete',return_value=json.dumps(obj)):self.assertEqual(p.grounded_answer('sample size',c)['mode'],'llm_grounded')
        obj['claims'][0]['text']='The sample size was 999.'
        with patch.object(p,'complete',return_value=json.dumps(obj)):self.assertEqual(p.grounded_answer('sample size',c)['mode'],'blocked')
    def test_unknown_citation_and_malformed_answer_blocked(self):
        p=Providers(self.root);c=[{'id':'real','name':'x','text':'real evidence','location':'1','sha256':'a'}]
        for response in ['not json',json.dumps({'claims':[{'text':'claim','citations':[{'id':'fake','quote':'real evidence'}]}]})]:
            with patch.object(p,'complete',return_value=response):self.assertEqual(p.grounded_answer('q',c)['mode'],'blocked')
    def test_missing_evidence_does_not_call_model(self):
        p=Providers(self.root)
        with patch.object(p,'complete') as call:self.assertEqual(p.grounded_answer('q',[])['mode'],'insufficient');call.assert_not_called()
    def test_export_retains_locations_and_answers(self):
        lib=Library(self.root/'lib');lib.ingest('x','doc.md',b'Text');lib.save_answer('x','Q',{'answer':'A','citations':[{'location':'page 1'}]})
        self.assertIn('page 1',lib.export('x'));self.assertNotIn('Q',lib.export('y'))
    def test_skill_update_rollback_disable(self):
        ext=Extensions(self.root,ROOT/'extensions');ext.save_skill('test-skill',SKILL);ext.save_skill('test-skill',SKILL+'\nUpdated')
        self.assertIn('Updated',ext.instructions('installed:test-skill'));ext.rollback('installed:test-skill')
        self.assertNotIn('Updated',ext.instructions('installed:test-skill'));ext.toggle('installed:test-skill',False)
        with self.assertRaises(ValueError):ext.instructions('installed:test-skill')
    def test_zip_paths_rejected_and_scripts_not_executed(self):
        ext=Extensions(self.root,ROOT/'extensions');b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr('SKILL.md',SKILL);z.writestr('../escape.py','raise Exception()')
        with self.assertRaises(ValueError):ext.install_zip('bad-skill',b.getvalue())
        result=ext.install_files('good-skill',{'SKILL.md':SKILL.encode(),'script.py':b'raise Exception("must not execute")'},{'source':'test'})
        self.assertEqual(result['execution'],'未执行仓库脚本、未安装依赖')
    def test_declarative_plugin_and_scenario_isolation(self):
        ext=Extensions(self.root,ROOT/'extensions')
        self.assertIn('测试工况',ext.instructions('bundled:materials-review'))
        self.assertNotIn('测试工况',ext.instructions('bundled:clinical-pipeline'))
        with self.assertRaises(ValueError):ext.install_files('bad-plugin',{'SKILL.md':SKILL.encode(),'plugin.json':json.dumps({'schema':'research-workspace.plugin.v1','id':'bad-plugin','fields':[],'postinstall':'evil'}).encode()},{})
    def test_github_pins_commit_and_records_hash(self):
        ext=Extensions(self.root,ROOT/'extensions');sha='a'*40;b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr('repo-'+sha+'/skills/demo/SKILL.md',SKILL);z.comment=sha.encode()
        with patch('platform_core.extensions.urlopen',return_value=io.BytesIO(b.getvalue())):
            r=ext.github('imported-skill','https://github.com/owner/repo','main','skills/demo')
        self.assertEqual(r['provenance']['commit'],sha);self.assertIn('SKILL.md',r['provenance']['sha256'])
    def test_stdio_mcp_reads_library(self):
        lib=Library(self.root/'library');lib.ingest('demo','study.md',b'Cycling capacity 120 mAh/g.')
        client=MCPClient(self.root);client.save('local',{'transport':'stdio','command':sys.executable,'args':[str(ROOT/'mcp_library_server.py'),'--data-dir',str(self.root)]})
        self.assertEqual(len(client.request('local','tools/list')['tools']),3)
        r=client.request('local','tools/call',{'name':'search_library','arguments':{'project':'demo','query':'capacity'}})
        self.assertIn('120',r['content'][0]['text'])
    def test_web_provider_results_and_url_filter(self):
        p=Providers(self.root)
        with patch('platform_core.web_search.urlopen',return_value=io.BytesIO(b'<rss><channel><item><title>Test</title><link>https://example.org</link><description>Evidence</description></item><item><link>javascript:bad</link></item></channel></rss>')):
            r=search('test',p)
        self.assertEqual(len(r['results']),1);self.assertEqual(r['provider'],'Bing RSS')


if __name__=='__main__':unittest.main()
