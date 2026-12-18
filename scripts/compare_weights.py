"""只换指标／主观权重，对比同一份原始评分的胜率。"""
import argparse
import json
from pathlib import Path
from gap_calibration import gap_probability

RATIOS = (60,70,80)

def compare_weights(prediction):
    if prediction.get('status')!='estimated':
        return {}
    rows={}
    for indicators in RATIOS:
        totals={}
        for side in ('blue','red'):
            scored=prediction[side]
            totals[side]=indicators*(scored['indicator_points']/70)+(100-indicators)*(scored['judgment_points']/30)
        rows[str(indicators)]={**totals,'p':gap_probability(totals['blue'],totals['red'],0)}
    return rows

def main():
    from score_bp import compare
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('input',type=Path)
    args=cli.parse_args()
    doc=json.loads(args.input.read_text(encoding='utf-8-sig'))
    print(json.dumps(compare_weights(compare(doc)['score_prediction']),ensure_ascii=False,indent=2))

if __name__=='__main__':main()
