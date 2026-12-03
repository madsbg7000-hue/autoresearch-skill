import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import run_eval


class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.evals = self.root / 'evals'
        self.evals.mkdir()
        self.outputs = self.root / 'outputs'
        self.outputs.mkdir()
        self.matrix = {'skill_name': 'fixture', 'categories': [
            {'name': 'length', 'weight': 6, 'evals': [
                {'id': 'length', 'grading': 'programmatic', 'grading_hint': 'word 2', 'question': 'Short?'}]},
            {'name': 'quality', 'weight': 4, 'evals': [
                {'id': 'quality', 'grading': 'programmatic', 'grading_hint': 'question last', 'question': 'Question?'}]}]}
        self.write_config()

    def write_config(self):
        (self.evals / 'eval_matrix.json').write_text(json.dumps(self.matrix))
        (self.evals / 'testcases.json').write_text(json.dumps({'testcases': [
            {'id': 'A', 'name': 'A'}, {'id': 'B', 'name': 'B'}]}))

    def output(self, name, text):
        (self.outputs / (name + '.txt')).write_text(text, encoding='utf-8')

    def run_eval(self):
        result = run_eval.evaluate_run(str(self.root), str(self.outputs), 'test')
        self.assertEqual(result, json.loads((self.evals / 'grading/run_test.json').read_text()))
        self.assertEqual(result['expected_checks'], 4)
        self.assertEqual(result['max_score'], 10)
        for category in result['category_scores'].values():
            self.assertEqual(category['total'], sum(category[k] for k in ('passed', 'failed', 'pending', 'missing_output', 'invalid_output', 'grading_error')))
        return result

    def test_complete_weighted_score(self):
        self.output('A', 'yes?')
        self.output('B', 'too many words?')
        r = self.run_eval()
        self.assertEqual(r['total_score'], 7)
        self.assertTrue(r['complete'])
        self.assertEqual(r['coverage'], 1)

    def test_missing_case_cannot_inflate(self):
        self.output('A', 'yes?')
        self.output('B', 'too many words')
        before = self.run_eval()
        (self.outputs / 'B.txt').unlink()
        after = self.run_eval()
        self.assertEqual(before['total_score'], after['total_score'])
        self.assertEqual(after['total_score'], 5)
        self.assertEqual(after['coverage'], .5)
        self.assertEqual(len(after['testcase_results']), 2)
        self.assertEqual(after['testcase_results'][1]['gradings'][0]['status'], 'missing_output')

    def test_all_missing(self):
        r = self.run_eval()
        self.assertEqual(r['total_score'], 0)
        self.assertEqual(r['coverage'], 0)
        self.assertFalse(r['complete'])

    def test_blank_output(self):
        self.output('A', ' \n ')
        self.output('B', '')
        r = self.run_eval()
        self.assertEqual(r['total_score'], 0)
        self.assertEqual(r['category_scores']['length']['invalid_output'], 2)

    def test_invalid_utf8(self):
        (self.outputs / 'A.txt').write_bytes(b'\xff')
        r = self.run_eval()
        self.assertEqual(r['category_scores']['length']['invalid_output'], 1)

    def test_llm_pending(self):
        self.matrix['categories'][1]['evals'][0]['grading'] = 'llm'
        self.write_config()
        self.output('A', 'yes?')
        self.output('B', 'yes?')
        r = self.run_eval()
        self.assertEqual(r['total_score'], 6)
        self.assertEqual(r['category_scores']['quality']['pending'], 2)
        self.assertFalse(r['complete'])

    def test_mixed_pending_and_passed_same_category(self):
        self.output('A', 'yes?')
        self.output('B', 'yes?')
        original = run_eval.grade_programmatic
        def grade(item, text, tc):
            if item['id'] == 'length' and tc['id'] == 'B':
                return {'eval_id': 'length', 'passed': None, 'evidence': 'pending'}
            return original(item, text, tc)
        with patch.object(run_eval, 'grade_programmatic', side_effect=grade):
            r = self.run_eval()
        self.assertEqual(r['total_score'], 7)
        self.assertEqual(r['category_scores']['length']['total'], 2)
        self.assertEqual(r['category_scores']['length']['pending'], 1)

    def test_grader_exception(self):
        self.output('A', 'yes?')
        with patch.object(run_eval, 'grade_programmatic', side_effect=RuntimeError('test')):
            r = self.run_eval()
        self.assertEqual(r['total_score'], 0)
        self.assertEqual(r['category_scores']['length']['grading_error'], 1)

    def test_missing_config(self):
        (self.evals / 'testcases.json').unlink()
        with self.assertRaises(FileNotFoundError):
            run_eval.evaluate_run(str(self.root), str(self.outputs), 'test')

    def test_empty_config(self):
        (self.evals / 'testcases.json').write_text('{"testcases": []}')
        with self.assertRaises(ValueError):
            run_eval.evaluate_run(str(self.root), str(self.outputs), 'test')

    def test_programmatic_fallback(self):
        self.matrix['categories'][1]['evals'][0]['grading_hint'] = 'semantic judgment'
        self.write_config()
        self.output('A', 'yes?')
        self.output('B', 'yes?')
        r = self.run_eval()
        self.assertEqual(r['total_score'], 6)
        self.assertEqual(r['category_scores']['quality']['pending'], 2)


if __name__ == '__main__':
    unittest.main()
