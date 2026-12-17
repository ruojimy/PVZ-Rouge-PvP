"""Exercise telemetry above real relay sockets using the deployed wire format."""
import asyncio
import base64
import json
import random
import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from relay_server import RelayServer, SAMPLE_JSON_MAX, frame, sample_snapshot
from traffic_report import summarize


def snapshot(number, phase, mode, padding='', stream=True):
    state = json.dumps(dict(match_number=number, phase=phase, mode=mode, padding=padding)).encode()
    # Native clients serialize the compressed data before the type.
    packet = dict(data=base64.b64encode(zlib.compress(state)).decode(),
                  encoding='zlib-json', type='room_snapshot')
    if phase == 'battle' and stream:
        packet['snapshot_stream'] = [['terrain', 0], 'battle', number, 1]
    return frame(dict(type='data', seq=1, payload=packet))


async def read_wire(reader):
    header = await asyncio.wait_for(reader.readexactly(4), 3)
    return header + await asyncio.wait_for(reader.readexactly(struct.unpack('!I', header)[0]), 3)


class TrafficTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.relay = await RelayServer(port=0, resume_timeout=.5, attempts_per_minute=500).start()
        self.writers = []

    async def asyncTearDown(self):
        for writer in self.writers:
            writer.close()
        await self.relay.close()
        await asyncio.gather(*(w.wait_closed() for w in self.writers), return_exceptions=True)

    async def request(self, action, **items):
        reader, writer = await asyncio.open_connection('127.0.0.1', self.relay.port)
        self.writers.append(writer)
        writer.write(frame(dict(items, action=action, relay_protocol=1)))
        return reader, writer, json.loads((await read_wire(reader))[4:])

    async def relay_pair(self, host, guest):
        for reader in (host, guest):
            while json.loads((await read_wire(reader))[4:])['status'] != 'paired':
                pass

    async def forward(self, writer, reader, wire):
        writer.write(wire)
        await writer.drain()
        self.assertEqual(await read_wire(reader), wire)
        await asyncio.sleep(.01)

    async def test_private_duo_rematches_and_role_changes(self):
        _, _, reg = await self.request('health')
        self.assertEqual(reg['status'], 'ok')
        host_r, host_w, reg = await self.request('create', name='[2v2] hidden-room-name',
                                                  build='1.6.0.82-typed.20261210-r4', allow_spectators=True)
        code, secret = reg['code'], reg['secret']
        _, _, configured = await self.request('configure_spectators', code=code, secret=secret, enabled=True,
                                                room_policy=dict(available_seats=2, spectator_count=0, allow_spectators=True))
        self.assertEqual(configured['status'], 'configured')
        guest_r, guest_w, _ = await self.request('join', code=code)
        await self.relay_pair(host_r, guest_r)
        watch_r, watch_w, _ = await self.request('watch_host', code=code, secret=secret, lane=0)
        seat_r, seat_w, data = await self.request('join', code=code, player_lanes=True)
        self.assertTrue(data['player_lane'])
        await self.relay_pair(watch_r, seat_r)
        await self.forward(seat_w, watch_r, frame(dict(type='hello', spectator=True, token='game-secret')))
        await self.forward(watch_w, seat_r, frame(dict(type='welcome', spectator=False)))
        obs_host_r, obs_host_w, _ = await self.request('watch_host', code=code, secret=secret, lane=1)
        obs_r, obs_w, _ = await self.request('spectate', code=code)
        await self.relay_pair(obs_host_r, obs_r)
        await self.forward(obs_w, obs_host_r, frame(dict(type='hello', spectator=True)))
        await self.forward(obs_host_w, obs_r, frame(dict(type='welcome', spectator=True)))
        padding = base64.b64encode(random.Random(1).getrandbits(30000*8).to_bytes(30000, 'big')).decode()
        with self.assertLogs(level='INFO') as log:
            await self.forward(host_w, guest_r, snapshot(1, 'battle', 'duo', padding))
            await self.forward(watch_w, seat_r, snapshot(1, 'battle', 'duo'))
            await self.forward(obs_host_w, obs_r, snapshot(1, 'battle', 'duo', stream=False))
            await self.forward(watch_w, seat_r, frame(dict(type='role_changed', spectator=True)))
            await self.forward(watch_w, seat_r, snapshot(1, 'battle', 'duo', stream=False))
            traffic = self.relay.rooms[code].traffic
            traffic.next_sample = 0
            await self.forward(host_w, guest_r, snapshot(1, 'result', 'duo'))
            traffic.last_match_start -= 2
            traffic.next_sample = 0
            await self.forward(host_w, guest_r, snapshot(2, 'battle', 'duo'))
            self.assertEqual(self.relay.active_samples, 0)
            await self.relay.close()
        rows = [json.loads(line.split('relay_traffic ', 1)[1]) for line in log.output]
        one, two, room = rows
        self.assertEqual([(r['scope'], r.get('match_number'),r['end']) for r in rows],
                         [('match',1,'result'),('match',2,'server_shutdown'),('room',None,'server_shutdown')])
        self.assertEqual(room['mode'], '2v2')
        self.assertEqual(room['mode_source'], 'snapshot')
        self.assertEqual(room['visibility'], 'private')
        self.assertGreater(one['spectator_bytes'], 0)
        self.assertGreater(one['player_lane_s'], one['spectator_lane_s'])
        self.assertEqual(room['bytes_out'], self.relay.stats['bytes_out'])
        self.assertEqual(room['bytes_out'], one['bytes_out']+two['bytes_out']+room['outside_match_bytes'])
        self.assertEqual(room['bytes_out'], room['player_bytes']+room['spectator_bytes'])
        self.assertEqual(room['bytes_out'], room['host_to_peer_bytes']+room['peer_to_host_bytes'])
        self.assertEqual({one['room_id'], two['room_id'], room['room_id']}, {room['room_id']})
        self.assertNotIn(code, '\n'.join(log.output))
        self.assertNotIn(secret, '\n'.join(log.output))
        self.assertNotIn('hidden-room-name', '\n'.join(log.output))
        self.assertNotIn('game-secret', '\n'.join(log.output))
        self.assertEqual(list(summarize(log.output, 'room'))[0]['records'], 1)

    async def test_old_client_resume_and_modes(self):
        for mode, expected in (('duel', '1v1'), ('coop', 'coop')):
            host_r, host_w, reg = await self.request('create', public=True, build='PvP53')
            guest_r, guest_w, joined = await self.request('join', code=reg['code'])
            await self.relay_pair(host_r, guest_r)
            traffic = self.relay.rooms[reg['code']].traffic
            traffic.next_sample = 0
            self.relay.samples_left = 4
            await self.forward(host_w, guest_r, snapshot(1, 'battle', mode, stream=False))
            self.assertEqual(traffic.mode, expected)
            host_w.close()
            await asyncio.wait_for(guest_r.read(), 3)
            guest_w.close()
            deadline = asyncio.get_running_loop().time()+1
            while self.relay.rooms[reg['code']].host:
                self.assertLess(asyncio.get_running_loop().time(), deadline)
                await asyncio.sleep(.01)
            _, _, renewed = await self.request('resume_host', code=reg['code'], secret=reg['secret'])
            self.assertEqual(renewed['code'], reg['code'])
            self.assertIs(self.relay.rooms[reg['code']].traffic, traffic)
            self.assertEqual(traffic.number, 1)

    def test_malformed_metadata_is_ignored(self):
        self.assertIsNone(sample_snapshot(b'{"payload":[] }'))
        self.assertIsNone(sample_snapshot(snapshot(1, 'battle', 'coop', 'x'*(SAMPLE_JSON_MAX+1))[4:]))
        self.assertEqual(sample_snapshot(snapshot(1, 'battle', 'duel')[4:]), (1,'battle','1v1'))
        legacy_state = zlib.compress(b'{"match_number":1,"phase":"battle"}')
        legacy_wire = frame(dict(type='data', payload=dict(type='room_snapshot', encoding='zlib-json',
                                                          data=base64.b64encode(legacy_state).decode())))
        self.assertEqual(sample_snapshot(legacy_wire[4:]), (1, 'battle', None))


if __name__ == '__main__':
    unittest.main()
