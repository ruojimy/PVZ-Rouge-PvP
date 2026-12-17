"""A/B the native client's room snapshots through an isolated copy of the real relay."""
import argparse
import asyncio
import base64
import contextlib
import ctypes as ct
from ctypes import wintypes as wt
import json
import logging
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
import zlib
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'developer-tools' / 'tools' / 'relay'))
from relay_server import RelayServer


class ProcessMemory(ct.Structure):
    _fields_ = [('size', wt.DWORD), ('faults', wt.DWORD)] + [(name, ct.c_size_t) for name in (
        'peak_working', 'working', 'peak_paged', 'paged', 'peak_nonpaged', 'nonpaged',
        'pagefile', 'peak_pagefile', 'private')]


def private_peak(handle):
    memory = ProcessMemory()
    memory.size = ct.sizeof(memory)
    ok = ct.windll.psapi.GetProcessMemoryInfo(wt.HANDLE(int(handle)), ct.byref(memory), memory.size)
    return memory.peak_pagefile if ok else 0


class RelayLog(logging.Handler):
    def __init__(self):
        super().__init__()
        self.rows = []

    def emit(self, record):
        _, marker, data = record.getMessage().partition('relay_traffic ')
        if marker:
            self.rows.append(json.loads(data))


def now_ms():
    return time.time_ns() // 1000000


class CaptureProxy:
    """Pipe native game frames with optional fixed delay and a relay test-room label."""
    def __init__(self, relay_host, relay_port, delay_ms, exercise_reconnect):
        self.relay_host = relay_host
        self.relay_port = relay_port
        self.delay = delay_ms / 1000
        self.exercise_reconnect = exercise_reconnect
        self.reconnect_fired = False
        self.player_rejoins = 0
        self.rejoin_full_maps = 0
        self.reconnect_events = []
        self.tasks = set()
        self.stats = defaultdict(Counter)
        self.deadline_samples = defaultdict(set)
        self.codec_samples = defaultdict(list)
        self.revision_runs = defaultdict(set)

    async def serve(self, source, target):
        task = asyncio.current_task()
        self.tasks.add(task)
        upstream = None
        try:
            remote, upstream = await asyncio.open_connection(self.relay_host, self.relay_port)
            role = dict(action='control', watching=False, resumed=False)
            pair = [asyncio.create_task(self.pipe(source, upstream, True, role)),
                    asyncio.create_task(self.pipe(remote, target, False, role))]
            try:
                finished, _ = await asyncio.wait(pair, return_when=asyncio.FIRST_COMPLETED)
                for item in finished:
                    item.result()
            finally:
                for item in pair:
                    item.cancel()
                await asyncio.gather(*pair, return_exceptions=True)
            if role.get('artificial_drop'):
                # Let the relay and room host observe the upstream break first.
                # Then break the guest route, as in a brief network outage.
                upstream.close()
                with contextlib.suppress(ConnectionError):
                    await upstream.wait_closed()
                await asyncio.sleep(.75)
        except ConnectionError:
            return
        finally:
            if upstream:
                upstream.close()
            target.close()
            self.tasks.discard(task)

    async def pipe(self, reader, writer, outgoing, role):
        queue = asyncio.Queue(maxsize=32)
        producer = asyncio.create_task(self.read_frames(reader, queue))
        try:
            await self.forward_frames(queue, writer, outgoing, role)
        finally:
            producer.cancel()
            await asyncio.gather(producer, return_exceptions=True)

    async def read_frames(self, reader, queue):
        try:
            while True:
                header = await reader.readexactly(4)
                frame = await reader.readexactly(struct.unpack('!I', header)[0])
                await queue.put((header, frame, time.monotonic() + self.delay))
        except (asyncio.IncompleteReadError, ConnectionError):
            await queue.put(None)

    async def forward_frames(self, queue, writer, outgoing, role):
        first = True
        while True:
            item = await queue.get()
            if item is None:
                return
            header, frame, deliver_at = item
            if first and outgoing:
                control = json.loads(frame)
                role['action'] = control.get('action', 'control')
                role['resumed'] = role['action'] == 'join' and bool(control.get('secret'))
                if role['resumed']:
                    self.player_rejoins += 1
                if self.exercise_reconnect and role['action'] in ('create', 'resume_host', 'join'):
                    self.reconnect_events.append([now_ms(), role['action'], 'request'])
                if role['action'] == 'create':
                    # Keep these private fixtures out of the player-traffic reports.
                    control['build'] = 'traffic-check'
                    frame = json.dumps(control, separators=(',', ':')).encode('utf8')
                    header = struct.pack('!I', len(frame))
                first = False
            remaining = deliver_at - time.monotonic()
            if remaining > 0:
                await asyncio.sleep(remaining)
            writer.write(header + frame)
            await writer.drain()
            if outgoing or role['action'] not in ('create', 'resume_host', 'join', 'spectate'):
                continue
            message = json.loads(frame)
            if self.exercise_reconnect:
                signal = message.get('status', message.get('type'))
                if signal in ('registered', 'joined', 'paired', 'error', 'reject', 'welcome') and len(self.reconnect_events) < 128:
                    self.reconnect_events.append([now_ms(), role['action'], signal, message.get('code')
                                                  if signal in ('error', 'reject') else None])
            if role['action'] not in ('join', 'spectate'):
                continue
            if message.get('type') == 'welcome':
                role['watching'] = bool(message.get('spectator'))
            if message.get('type') == 'role_changed':
                role['watching'] = bool(message.get('spectator'))
            payload = message.get('payload')
            if not isinstance(payload, dict) or payload.get('type') != 'room_snapshot':
                continue
            compressed = base64.b64decode(payload['data'])
            raw = zlib.decompress(compressed)
            view = json.loads(raw)
            peer = 'spectator' if role['action'] == 'spectate' and role['watching'] else 'player'
            phase = view['phase']
            if role['resumed'] and peer == 'player' and phase == 'battle' and 'map' in view:
                self.rejoin_full_maps += 1
            if (self.exercise_reconnect and not self.reconnect_fired and role['action'] == 'join' and
                    peer == 'player' and phase == 'battle'):
                battle_at = role.setdefault('battle_at', time.monotonic())
                if time.monotonic() - battle_at > 1.2:
                    self.reconnect_fired = True
                    role['artificial_drop'] = True
                    self.reconnect_events.append([now_ms(), role['action'], 'forced_drop'])
                    return
            stats = self.stats[(peer, phase)]
            stats.update(bytes=len(frame)+4, frames=1, full_maps=int('map' in view))
            stats['zlib_' + compressed[:2].hex()] += 1
            samples = self.codec_samples[(peer, phase)]
            if len(samples) < 5 and len(raw) <= 256 * 1024 and stats['frames'] % 5 == 1:
                samples.append(raw)
            if phase in ('banning', 'picking'):
                self.deadline_samples[(peer, phase)].add(int(view['deadline']))
            if phase in ('config', 'banning', 'picking'):
                revisions = self.revision_runs[(peer, phase)]
                if len(revisions) < 4096:
                    revisions.add(view['revision'])


def quantile(values, fraction):
    return round(sorted(values)[math.ceil(len(values)*fraction)-1], 3) if values else None


def logs(folder, role):
    source = (folder / (role + '.log')).read_text(encoding='utf8', errors='replace')
    phases = []
    transitions = {}
    timers = defaultdict(set)
    for stamp, phase, revision, second, members, spectators in re.findall(
            r'^TRAFFIC_VIEW (\d+) (\w+) (\d+) (\d+) (\d+) (\d+)', source, re.M):
        phases.append(phase)
        transitions.setdefault((phase, int(revision)), int(stamp))
        timers[phase].add(int(second))
    rtts = [float(x) for x in re.findall(r'^TRAFFIC_RTT \w* ([\d.]+)', source, re.M)]
    steady_rtts = [float(x) for x in re.findall(r'^TRAFFIC_RTT battle ([\d.]+)', source, re.M)][1:]
    frames = defaultdict(list)
    for phase, gap in re.findall(r'^TRAFFIC_FRAME (\w+) (\d+)', source, re.M):
        frames[phase].append(int(gap))
    return dict(phases=list(dict.fromkeys(phases)), timers={key: sorted(values) for key, values in timers.items()},
                rtt_samples=len(rtts), rtt_p95_ms=quantile(rtts, .95),
                battle_rtt_samples=len(steady_rtts), battle_rtt_p50_ms=quantile(steady_rtts, .5),
                battle_rtt_p95_ms=quantile(steady_rtts, .95),
                battle_frame_p95_ms=quantile(frames['battle'], .95),
                battle_frame_p99_ms=quantile(frames['battle'], .99),
                map_refresh_requested='TRAFFIC_FULL_REQUEST' in source,
                saw_result='TRAFFIC_RESULT' in source,
                chat='CHAT OK' in source, transitions=transitions)


async def trial(exe, folder, mode, sparse, level, delay_ms, remote, reconnect, battle_seconds):
    folder.mkdir(parents=True)
    recorder = RelayLog()
    logging.getLogger().addHandler(recorder)
    relay = None if remote else await RelayServer(port=0, max_per_ip=64, attempts_per_minute=1000).start()
    relay_host, relay_port = remote if remote else ('127.0.0.1', relay.port)
    proxy = CaptureProxy(relay_host, relay_port, delay_ms, reconnect)
    listener = await asyncio.start_server(proxy.serve, '127.0.0.1', 0)
    port = listener.sockets[0].getsockname()[1]
    env = dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy',
               PVP_RELAY_ENDPOINT='127.0.0.1:' + str(port))
    if battle_seconds:
        env['PVP_TRAFFIC_BATTLE_SECONDS'] = str(battle_seconds)
    roles = ['host', 'guest'] + (['guest2', 'guest3'] if mode == 'duo' else []) + ['spectate']
    players, peaks = {}, Counter()
    try:
        for role in roles:
            with (folder / (role + '.log')).open('wb') as log:
                options = dict(env, PVP_USERDATA=str(folder / (role + '-userdata')),
                               PVP_LOBBY_SNAPSHOT_DEDUP=str(sparse if role == 'host' else 0),
                               PVP_SNAPSHOT_ZLIB_LEVEL=str(level if role == 'host' else 4))
                players[role] = subprocess.Popen([
                    str(exe), 'netpeer', role, str(port), str(folder / 'code.txt'), 'traffic_' + mode
                ], cwd=ROOT, env=options,
                    stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
            await asyncio.sleep(.25)
        expires = time.monotonic() + 78
        while any(player.poll() is None for player in players.values()) and time.monotonic() < expires:
            for role, player in players.items():
                peaks[role] = max(peaks[role], private_peak(player._handle))
            await asyncio.sleep(.18)
    finally:
        for player in players.values():
            if player.poll() is None:
                player.terminate()
                player.wait(timeout=5)
        await asyncio.sleep(.1)
        listener.close()
        await listener.wait_closed()
        visited = list(proxy.tasks)
        for task in visited:
            task.cancel()
        await asyncio.gather(*visited, return_exceptions=True)
        if relay:
            await relay.close()
        logging.getLogger().removeHandler(recorder)

    flow = {role: logs(folder, role) for role in roles}
    host = flow['host'].pop('transitions')
    for role, info in flow.items():
        if role == 'host':
            continue
        changes = info.pop('transitions')
        for phase_group, phases in (('lobby', {'config', 'banning', 'picking'}), ('battle', {'battle'})):
            ages = [changes[key]-value for key, value in host.items()
                    if key[0] in phases and key in changes and 0 <= changes[key]-value < 3000]
            info[phase_group + '_sync_samples'] = len(ages)
            info[phase_group + '_sync_p95_ms'] = quantile(ages, .95)
    report = dict(mode=mode, sparse=sparse, level=level, delay_ms=delay_ms, wan=bool(remote),
                  battle_target_seconds=battle_seconds or 6.5,
                  exits={role: player.returncode for role, player in players.items()},
                  reconnect=dict(requested=reconnect, fired=proxy.reconnect_fired, rejoins=proxy.player_rejoins,
                                 restored_maps=proxy.rejoin_full_maps, events=proxy.reconnect_events),
                  flow=flow, peak_private_bytes=dict(peaks), relay=recorder.rows,
                  snapshots={':'.join(key): dict(counts, deadline_seconds=sorted(proxy.deadline_samples[key]),
                                                revisions=sorted(proxy.revision_runs[key]))
                             for key, counts in proxy.stats.items()})
    report['identical_snapshot_comparison'] = {}
    for key, samples in proxy.codec_samples.items():
        sizes = {}
        for compression in (4, 5):
            encoded = [zlib.compress(raw, compression) for raw in samples]
            assert all(zlib.decompress(data) == raw for data, raw in zip(encoded, samples))
            sizes[str(compression)] = sum(len(base64.b64encode(data)) for data in encoded)
        report['identical_snapshot_comparison'][':'.join(key)] = dict(samples=len(samples), base64_bytes=sizes)
    report['passed'] = (all(code == 0 for code in report['exits'].values()) and
                        all(info['saw_result'] for info in flow.values()) and
                        flow['guest']['map_refresh_requested'] and
                        proxy.stats[('player', 'config')]['full_maps'] >= (4 if mode == 'duo' else 2) and
                        proxy.stats[('spectator', 'config')]['full_maps'] >= 1 and
                        (mode != 'coop' or flow['host']['chat']) and
                        (not reconnect or (proxy.reconnect_fired and proxy.player_rejoins and proxy.rejoin_full_maps)) and
                        (bool(remote) or any(row['scope'] == 'match' and row['spectator_bytes'] > 0 for row in recorder.rows)))
    (folder / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
    print(mode, sparse, level, 'PASS' if report['passed'] else 'FAIL', report['exits'], flush=True)
    return report


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--delay-ms', type=int, default=0)
    parser.add_argument('--remote', metavar='HOST:PORT')
    parser.add_argument('--reconnect', action='store_true')
    parser.add_argument('--battle-seconds', type=int, choices=range(7, 25))
    parser.add_argument('--cases', nargs='+', choices=('duel', 'coop', 'duo'), default=('duel', 'coop', 'duo'))
    parser.add_argument('--variants', nargs='+', choices=('0-4', '1-4', '0-5', '1-5'),
                        default=('0-4', '1-4', '0-5', '1-5'))
    args = parser.parse_args()
    remote = None
    if args.remote:
        host, port = args.remote.rsplit(':', 1)
        remote = host, int(port)
    logging.getLogger().setLevel(logging.INFO)
    reports = []
    for mode in args.cases:
        attempts = Counter()
        for variant in args.variants:
            sparse, level = map(int, variant.split('-'))
            attempts[variant] += 1
            name = mode + '-' + variant
            if attempts[variant] > 1:
                name += '-repeat' + str(attempts[variant])
            reports.append(await trial(args.exe.resolve(), args.output.resolve() / name,
                                       mode, sparse, level, args.delay_ms, remote, args.reconnect, args.battle_seconds))
    (args.output / 'matrix.json').write_text(json.dumps(reports, indent=2), encoding='utf8')
    return 0 if all(item['passed'] for item in reports) else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
