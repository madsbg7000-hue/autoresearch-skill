#!/usr/bin/env python3
"""Evaluate output files against the fixed eval matrix. Incomplete grades earn zero."""
import json
import os
import re
import sys
import argparse
from datetime import datetime
from pathlib import Path


def load_json(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


AI_TELLS_EN = [
    r'\bserves as\b', r'\bstands as\b', r'\bmarks\b',
    r'\bpivotal\b', r'\bcrucial\b', r'\bvital\b',
    r'\bshowcasing\b', r'\bhighlighting\b', r'\bunderscoring\b',
    r'\btapestry\b', r'\blandscape\b', r'\btestament\b', r'\binterplay\b',
    r'\bAdditionally\b', r'\bFurthermore\b',
    r'\bfostering\b', r'\benhancing\b', r'\bensuring alignment\b',
    r'\bexciting times\b', r'\bbright future\b',
    r'\bthrilled\b', r'\bexcited to share\b',
    r'\bgame.changer\b', r'\bcutting.edge\b', r'\bleverage\b',
    r'\bpassionate\b', r'\bjourney\b', r'\brevolutionize\b',
]
AI_TELLS_DA = [
    r'\bi det store hele\b', r'\bdet er værd at bemærke\b',
    r'\bbanebrydende\b', r'\bspændende tider\b',
    r'\bi bund og grund\b', r'\bafgørende\b', r'\bholistisk\b',
    r'\bsømløs\b', r'\bmuliggør\b', r'\bfundamentalt\b',
]
ALL_AI_TELLS = AI_TELLS_EN + AI_TELLS_DA


def count_ai_tells(text):
    return [p for p in ALL_AI_TELLS if re.search(p, text, re.IGNORECASE)]


def count_words(text):
    return len(text.split())


def count_chars(text):
    return len(text)


def has_question_mark_at_end(text):
    return '?' in text[-200:]


def count_questions(text):
    return text.count('?')


def has_section(text, keywords):
    for kw in keywords:
        if re.search(rf'(?i)(#{1,3}\s*.*{kw}|{kw}\s*:|\*\*{kw}\*\*)', text):
            return True
    return False


def grade_programmatic(eval_item, output_text, testcase):
    eval_id = eval_item['id']
    hint = eval_item.get('grading_hint', '')
    if 'ai-tell' in hint.lower() or 'tell-kategori' in hint.lower() or 'scan' in hint.lower():
        found = count_ai_tells(output_text)
        if 'fri for' in eval_item['question'].lower() or 'free' in eval_item['question'].lower():
            passed = len(found) == 0
            evidence = f"Fundet {len(found)} AI-tells: {found[:5]}" if found else "Ingen AI-tells fundet"
        else:
            passed = len(found) >= 3
            evidence = f"Fundet {len(found)} AI-tells i analyse"
        return {"eval_id": eval_id, "passed": passed, "evidence": evidence}
    elif 'ordtælling' in hint.lower() or 'word' in hint.lower():
        wc = count_words(output_text)
        match = re.search(r'(\d+)', hint)
        limit = int(match.group(1)) if match else 800
        return {"eval_id": eval_id, "passed": wc <= limit, "evidence": f"Ordtælling: {wc} (maks {limit})"}
    elif 'tegn' in hint.lower() or 'char' in hint.lower():
        cc = count_chars(output_text)
        match = re.search(r'(\d+)', hint)
        limit = int(match.group(1)) if match else 1300
        return {"eval_id": eval_id, "passed": cc <= limit, "evidence": f"Tegnantal: {cc} (maks {limit})"}
    elif 'spørgsmål' in hint.lower() or 'question' in hint.lower():
        if 'slutte' in hint.lower() or 'last' in hint.lower():
            passed = has_question_mark_at_end(output_text)
            return {"eval_id": eval_id, "passed": passed, "evidence": "Spørgsmål i afslutning: " + str(passed)}
        qc = count_questions(output_text)
        return {"eval_id": eval_id, "passed": qc >= 2, "evidence": f"Antal spørgsmål: {qc}"}
    elif 'sektion' in hint.lower() or 'section' in hint.lower() or 'header' in hint.lower():
        passed = has_section(output_text, ['audit', 'gennemgang', 'draft', 'final'])
        return {"eval_id": eval_id, "passed": passed, "evidence": "Sektioner fundet: " + str(passed)}
    elif 'emoji' in hint.lower() or 'hashtag' in hint.lower():
        emoji_count = len(re.findall(r'[\U0001F600-\U0001F64F\U0001F300-\U0001F5FF\U0001F680-\U0001F6FF\U0001F1E0-\U0001F1FF]', output_text))
        hashtag_count = len(re.findall(r'#\w+', output_text))
        return {"eval_id": eval_id, "passed": emoji_count <= 3 and hashtag_count <= 3, "evidence": f"Emojis: {emoji_count}, Hashtags: {hashtag_count}"}
    elif 'risiko' in hint.lower() or 'risk' in hint.lower():
        risk_patterns = [r'(?i)risik', r'(?i)risk', r'(?i)mitig', r'(?i)udfordr']
        risk_count = sum(1 for p in risk_patterns if re.search(p, output_text))
        return {"eval_id": eval_id, "passed": risk_count >= 2, "evidence": f"Risiko-relaterede mønstre: {risk_count}"}
    elif 'sidelængde' in hint.lower() or 'page' in hint.lower():
        pages = count_words(output_text) / 350
        match = re.search(r'(\d+)', hint)
        limit = float(match.group(1)) if match else 1.0
        return {"eval_id": eval_id, "passed": pages <= limit, "evidence": f"Estimeret sider: {pages:.1f} (maks {limit})"}
    elif 'referencer' in hint.lower() or 'scan for' in hint.lower():
        keywords = re.findall(r'[\w-]+', hint.lower())
        found = [kw for kw in keywords if kw in output_text.lower()]
        return {"eval_id": eval_id, "passed": len(found) >= 2, "evidence": f"Fundne nøgleord: {found[:5]}"}
    return {"eval_id": eval_id, "passed": None, "evidence": "Kræver LLM-judge — kan ikke grades programmatisk"}


def evaluate_run(skill_dir, output_dir, run_id=None):
    """Score all planned checks, not just checks with available results."""
    evals_dir = os.path.join(skill_dir, 'evals')
    matrix = load_json(os.path.join(evals_dir, 'eval_matrix.json'))
    testcases = load_json(os.path.join(evals_dir, 'testcases.json'))['testcases']
    categories = matrix['categories']
    if not testcases or not categories or any(not c['evals'] for c in categories):
        raise ValueError('Evaluation requires nonempty testcases and categories with evals')
    if len({tc['id'] for tc in testcases}) != len(testcases):
        raise ValueError('Duplicate testcase IDs')
    if len({c['name'] for c in categories}) != len(categories):
        raise ValueError('Duplicate category names')
    if run_id is None:
        run_id = datetime.now().strftime('%Y%m%d_%H%M%S')
    results = {'run_id': run_id, 'skill_name': matrix['skill_name'],
               'timestamp': datetime.now().isoformat(), 'testcase_results': [],
               'category_scores': {}, 'total_score': 0.0, 'max_score': 0.0,
               'scoring_policy': 'all_planned_checks_v1'}
    counts = {c['name']: {'weight': c['weight'], 'passed': 0, 'failed': 0,
                         'pending': 0, 'missing_output': 0, 'invalid_output': 0,
                         'grading_error': 0, 'total': len(testcases) * len(c['evals'])}
              for c in categories}
    for tc in testcases:
        tc_id = tc['id']
        output_file = Path(output_dir) / f'{tc_id}.txt'
        output_status = 'available'
        reason = ''
        try:
            output_text = output_file.read_text(encoding='utf-8')
            if not output_text.strip():
                output_status, reason = 'invalid_output', 'Empty or whitespace-only output'
        except FileNotFoundError:
            output_status, reason = 'missing_output', 'Output file missing'
        except (OSError, UnicodeError) as exc:
            output_status, reason = 'invalid_output', f'{type(exc).__name__}: {exc}'
        tc_result = {'testcase_id': tc_id, 'testcase_name': tc['name'],
                     'output_status': output_status, 'gradings': []}
        if output_status != 'available':
            print(f'WARNING: {tc_id}: {reason}', file=sys.stderr)
        for category in categories:
            data = counts[category['name']]
            for item in category['evals']:
                if output_status != 'available':
                    grading = {'eval_id': item['id'], 'passed': None, 'evidence': reason}
                    status = output_status
                else:
                    try:
                        if item['grading'] == 'programmatic':
                            grading = grade_programmatic(item, output_text, tc)
                        else:
                            grading = {'eval_id': item['id'], 'passed': None,
                                       'evidence': 'NEEDS_LLM_JUDGE: ' + item['question']}
                        if grading['eval_id'] != item['id']:
                            raise ValueError('Unexpected eval ID')
                        value = grading['passed']
                        if value is True:
                            status = 'passed'
                        elif value is False:
                            status = 'failed'
                        elif value is None:
                            status = 'pending'
                        else:
                            raise ValueError('Invalid passed value')
                    except Exception as exc:
                        grading = {'eval_id': item['id'], 'passed': None,
                                   'evidence': f'{type(exc).__name__}: {exc}'}
                        status = 'grading_error'
                grading['status'] = status
                grading['category'] = category['name']
                data[status] += 1
                tc_result['gradings'].append(grading)
        results['testcase_results'].append(tc_result)
    for name, data in counts.items():
        graded = data['passed'] + data['failed']
        data['graded'] = graded
        data['incomplete'] = data['total'] - graded
        data['coverage'] = graded / data['total']
        data['score'] = data['weight'] * data['passed'] / data['total']
        results['category_scores'][name] = data
    results['total_score'] = round(sum(d['score'] for d in counts.values()), 3)
    results['max_score'] = round(sum(d['weight'] for d in counts.values()), 3)
    results['expected_checks'] = sum(d['total'] for d in counts.values())
    results['graded_checks'] = sum(d['graded'] for d in counts.values())
    results['incomplete_checks'] = results['expected_checks'] - results['graded_checks']
    results['coverage'] = results['graded_checks'] / results['expected_checks']
    results['complete'] = results['incomplete_checks'] == 0
    path = os.path.join(evals_dir, 'grading', f'run_{run_id}.json')
    save_json(path, results)
    print(f'Grading saved to {path}')
    print(f"Score: {results['total_score']}/{results['max_score']}")
    for name, data in counts.items():
        print(f"  {name}: {data['passed']}/{data['total']} (score: {data['score']:.2f}/{data['weight']:.1f})")
    print(f"Coverage: {results['graded_checks']}/{results['expected_checks']}; complete={results['complete']}")
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Run eval matrix against skill outputs')
    parser.add_argument('--skill-dir', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--run-id', default=None)
    args = parser.parse_args()
    evaluate_run(args.skill_dir, args.output_dir, args.run_id)
