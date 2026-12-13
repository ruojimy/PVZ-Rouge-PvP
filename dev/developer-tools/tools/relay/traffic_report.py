"""Summarize relay traffic from journalctl -o cat piped to stdin."""
import argparse
import collections
import json
import sys


METRICS = ('bytes_out', 'player_bytes', 'spectator_bytes', 'snapshot_bytes',
           'connected_s', 'player_lane_s', 'spectator_lane_s')


def summarize(lines, scope):
    groups = collections.defaultdict(collections.Counter)
    for line in lines:
        _, marker, data = line.partition('relay_traffic ')
        if not marker:
            continue
        try:
            row = json.loads(data)
        except ValueError:
            continue
        if row.get('schema') != 1 or row.get('scope') != scope:
            continue
        key = tuple(row[k] for k in ('build', 'mode', 'visibility', 'mode_source'))
        group = groups[key]
        group['records'] += 1
        for name in METRICS:
            group[name] += row[name]
        group['outside_match_bytes'] += row.get('outside_match_bytes', 0)
    for key, group in sorted(groups.items(), key=lambda item: (-item[1]['bytes_out'], item[0])):
        result = dict(zip(('build', 'mode', 'visibility', 'mode_source'), key))
        result.update({name: round(value, 3) for name, value in group.items()})
        yield result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scope', choices=('match', 'room'), default='room')
    args = parser.parse_args()
    for item in summarize(sys.stdin, args.scope):
        print(json.dumps(item, ensure_ascii=False))
