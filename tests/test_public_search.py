import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rag.public_search import search


class PublicSearchTests(unittest.TestCase):
    def test_invalid_input_never_reaches_network(self):
        with patch('rag.public_search.urlopen') as network:
            for q,y in [('', ''),('x'*501,''),('cancer','2024 OR *'),([], '')]:
                with self.assertRaises(ValueError):search(q,y)
            network.assert_not_called()

    def test_metadata_abstract_and_fixed_source(self):
        fixture={'hitCount':1,'resultList':{'result':[{'source':'MED','id':'123','title':'A <i>trial</i>',
            'abstractText':'<h4>Results</h4><p>HR 0.75 &lt; 1.</p>','pmcid':'PMC123','isOpenAccess':'Y','pubYear':'2023'}]}}
        with patch('rag.public_search.urlopen',return_value=io.BytesIO(json.dumps(fixture).encode())) as network:
            result=search('CLDN18.2','2020',True)
        request=network.call_args.args[0]
        self.assertTrue(request.full_url.startswith('https://www.ebi.ac.uk/europepmc/webservices/rest/search?'))
        self.assertIn('FIRST_PDATE:[2020-01-01',result['query'])
        self.assertIn('OPEN_ACCESS:Y',result['query'])
        self.assertEqual(result['results'][0]['abstract'],'Results HR 0.75 < 1.')
        self.assertEqual(result['results'][0]['title'],'A  trial')
        self.assertEqual(result['results'][0]['fulltext'],'https://europepmc.org/articles/PMC123')

    def test_empty_and_untrusted_identifiers(self):
        fixture={'hitCount':1,'resultList':{'result':[{'source':'MED','id':'../../bad'}]}}
        with patch('rag.public_search.urlopen',return_value=io.BytesIO(json.dumps(fixture).encode())):
            self.assertEqual(search('empty')['results'],[])


if __name__=='__main__':unittest.main()
