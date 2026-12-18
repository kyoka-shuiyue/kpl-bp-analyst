import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from payoff_review import validate_payoff_reviews


def example():
    game = {}
    for side, actor, friend, enemy in [('blue', '甲', '乙', '丙'), ('red', '丙', '丁', '甲')]:
        game[side] = {'roles': {'打野': actor, '中路': friend}, 'dimensions': {
            'first_fight': {'scenario': {'trigger': '中路线刚到，双方法师仍在河道外。',
                'delivery': {'initiator': actor, 'follow_up': [friend], 'responder': enemy,
                             'net_gain': '迫使对方绕行后才能接下一波线。', 'tradeoff': '我方边线少一人照看。'}}}}}
    return game


class PayoffTests(unittest.TestCase):
    def test_solo_and_no_followup_are_legitimate(self):
        for follow_up in (['甲'], []):
            game = example()
            game['blue']['dimensions']['first_fight']['scenario']['delivery']['follow_up'] = follow_up
            validate_payoff_reviews(game)

    def test_reject_conflicting_owner_start_or_missing_outcome(self):
        original = example()
        for field,value in [('initiator','丙'), ('responder','乙'), ('follow_up',['乙','乙']),
                            ('follow_up',['丙']), ('follow_up','乙'), ('net_gain',' '), ('tradeoff',None)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                game=copy.deepcopy(original)
                game['blue']['dimensions']['first_fight']['scenario']['delivery'][field]=value
                validate_payoff_reviews(game)
        original['red']['dimensions']['first_fight']['scenario']['trigger']='另一边已拿完资源'
        with self.assertRaises(ValueError):
            validate_payoff_reviews(original)

    def test_partial_keeps_missing_phase_pending(self):
        game=example()
        game['red']['dimensions']={}
        validate_payoff_reviews(game)
        del game['blue']['dimensions']['first_fight']['scenario']['delivery']
        with self.assertRaises(ValueError):
            validate_payoff_reviews(game)
