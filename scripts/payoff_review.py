"""核对四阶段实际收益说明的归属；分数仍由原连续量表计算。"""
PHASES = ('opening', 'first_fight', 'mid_late', 'adaptation')


def validate_payoff_reviews(matchup):
    teams = {side: set(matchup.get(side, {}).get('roles', {}).values()) for side in ('blue', 'red')}
    for phase in PHASES:
        starts = {}
        for side, opposing in (('blue', 'red'), ('red', 'blue')):
            dim = matchup.get(side, {}).get('dimensions', {}).get(phase)
            if dim is None:
                continue
            label = f'{side}/{phase}'
            scene = dim.get('scenario') if isinstance(dim, dict) else None
            delivery = scene.get('delivery') if isinstance(scene, dict) else None
            if not isinstance(delivery, dict):
                raise ValueError(f'{label} 需写明本轮接续、实际收益和代价')
            actor, receiver, reply = (delivery.get(k) for k in ('initiator', 'follow_up', 'responder'))
            if not isinstance(actor, str) or actor not in teams[side]:
                raise ValueError(f'{label} 发起者必须在本方五人中')
            if (not isinstance(receiver, list) or
                    any(not isinstance(h, str) or h not in teams[side] for h in receiver) or
                    len(receiver) != len(set(receiver))):
                raise ValueError(f'{label} 后续者应为本方实际能接应的不重复英雄，可以无人接应')
            if not isinstance(reply, str) or reply not in teams[opposing]:
                raise ValueError(f'{label} 回应者必须在对方五人中')
            for field in ('net_gain', 'tradeoff'):
                text = delivery.get(field)
                if not isinstance(text, str) or not text.strip():
                    raise ValueError(f'{label}/{field} 需说明对方回应后的所得及己方付出的代价')
            start = scene.get('trigger')
            if not isinstance(start, str) or not start.strip():
                raise ValueError(f'{label} 缺共同起始局面')
            starts[side] = start.strip()
        if len(set(starts.values())) > 1:
            raise ValueError(f'{phase} 双方须从同一个已写明的局面推演')
