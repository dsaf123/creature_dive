"""The test-network timestamp layer, against an in-memory chain and drand."""

import hashlib
import json
import threading
import time
from pathlib import Path

import pytest
from eth_account import Account
from eth_account.typed_transactions import TypedTransaction
from hexbytes import HexBytes

from cli.savefile import Session
from engine.errors import LogError
from engine.legal import legal_actions
from ledger import drand, merkle
from ledger.chain import Chain
from ledger.costs import CostRecord, play_seconds, report, usd
from ledger.poster import TAG, Poster
from ledger.relay import Relay, check_receipt
from ledger.stamps import PublicDice, check, commitment, dice_round, load, stamps_path
from web import tools

KEY = "0x" + "11" * 32
T0 = 1_800_000_000  # a fixed "now", long after drand's genesis


# --------------------------------------------------------------------------- fakes


class FakeChain:
    """Just enough of a JSON-RPC node: every sent transaction is mined at once
    into its own block, one second apart."""

    def __init__(self, chain_id=84532):
        self.chain_id = chain_id
        self.txs, self.receipts, self.blocks = {}, {}, {0: T0}
        self.nonces = {}

    def __call__(self, url, body):
        m, p = body["method"], body["params"]
        result = getattr(self, "rpc_" + m)(*p)
        return {"jsonrpc": "2.0", "id": body["id"], "result": result}

    def rpc_eth_chainId(self):
        return hex(self.chain_id)

    def rpc_eth_getTransactionCount(self, address, tag):
        return hex(self.nonces.get(address, 0))

    def rpc_eth_getBlockByNumber(self, tag, full):
        n = max(self.blocks) if tag == "latest" else int(tag, 16)
        return {"number": hex(n), "timestamp": hex(self.blocks[n]), "baseFeePerGas": hex(1_000_000)}

    def rpc_eth_maxPriorityFeePerGas(self):
        return hex(1000)

    def rpc_eth_estimateGas(self, call):
        return hex(21_000 + 16 * (len(call["data"]) - 2) // 2)

    def rpc_eth_gasPrice(self):
        return hex(6_000_000)

    def rpc_eth_sendRawTransaction(self, raw):
        raw_b = bytes.fromhex(raw[2:])
        sender = Account.recover_transaction(raw_b)
        tx = TypedTransaction.from_bytes(HexBytes(raw_b)).as_dict()
        assert tx["nonce"] == self.nonces.get(sender, 0)
        self.nonces[sender] = tx["nonce"] + 1
        n = max(self.blocks) + 1
        self.blocks[n] = self.blocks[n - 1] + 1
        h = "0x" + hashlib.sha256(raw_b).hexdigest()
        self.txs[h] = {"hash": h, "from": sender, "to": "0x" + bytes(tx["to"]).hex(), "input": "0x" + bytes(tx["data"]).hex(), "blockNumber": hex(n)}
        self.receipts[h] = {"status": "0x1", "blockNumber": hex(n), "gasUsed": hex(21_576),
                            "effectiveGasPrice": hex(1_001_000), "l1Fee": hex(500)}
        return h

    def rpc_eth_getTransactionReceipt(self, h):
        return self.receipts.get(h)

    def rpc_eth_getTransactionByHash(self, h):
        return self.txs.get(h)


def fake_beacon(r: int) -> dict:
    sig = hashlib.sha256(b"sig" + r.to_bytes(8, "big")).digest() + b"\x00" * 16
    return {"round": r, "signature": sig.hex(), "randomness": hashlib.sha256(sig).hexdigest()}


class FakeRelay:
    """Stamps every commitment at once at a fixed time, with a one-leaf proof."""

    network = "base-sepolia"

    def __init__(self, t=T0):
        self.t = t
        self.seen = []

    def timestamp(self, c: bytes) -> dict:
        self.seen.append(c)
        return {"mode": "block", "network": self.network, "commitment": c.hex(), "time": self.t,
                "tx": "0x" + "ab" * 32, "block": 1, "root": merkle.root([c]).hex(), "proof": []}


def public_dice(tmp_path, relay=None) -> PublicDice:
    d = drand.Drand(tmp_path / "drand.jsonl", fetcher=fake_beacon, clock=lambda: T0 + 10_000, sleep=lambda s: None)
    return PublicDice(relay or FakeRelay(), d, k=3)


# --------------------------------------------------------------------------- pieces


def test_merkle_proofs_verify_for_every_leaf_and_size():
    for n in range(1, 12):
        items = [hashlib.sha256(bytes([i])).digest() for i in range(n)]
        r = merkle.root(items)
        for i, item in enumerate(items):
            assert merkle.verify(item, merkle.proof(items, i), r)
            assert not merkle.verify(b"\x00" * 32, merkle.proof(items, i), r)
    assert merkle.root([b"\x01" * 32]) != b"\x01" * 32  # a leaf is hashed, never its own root


def test_drand_round_times_and_the_randomness_check(tmp_path):
    assert drand.round_time(1) == drand.GENESIS
    assert drand.first_round_at_or_after(drand.GENESIS) == 1
    assert drand.first_round_at_or_after(drand.GENESIS + 1) == 2
    assert drand.first_round_at_or_after(drand.GENESIS + 3) == 2
    assert drand.latest_round_at(drand.GENESIS + 5) == 2
    for t in range(T0, T0 + 7):
        r = drand.first_round_at_or_after(t)
        assert drand.round_time(r) >= t > drand.round_time(r) - drand.PERIOD
    b = fake_beacon(7)
    assert drand.check(7, b) == bytes.fromhex(b["randomness"])
    with pytest.raises(ValueError):
        drand.check(7, {**b, "randomness": "00" * 32})
    with pytest.raises(ValueError):
        drand.check(8, b)
    # Rounds are cached on disk, so a replay never fetches again.
    calls = []
    d = drand.Drand(tmp_path / "c.jsonl", fetcher=lambda r: calls.append(r) or fake_beacon(r),
                    clock=lambda: T0, sleep=lambda s: None)
    v = d.value(100)
    again = drand.Drand(tmp_path / "c.jsonl", fetcher=lambda r: pytest.fail("fetched again"), clock=lambda: T0)
    assert again.value(100) == v and calls == [100]


def test_a_posting_is_signed_by_the_relay_and_carries_the_root():
    fake = FakeChain()
    chain = Chain("base-sepolia", transport=fake)
    poster = Poster(chain, KEY, sleep=lambda s: None)
    root = hashlib.sha256(b"root").digest()
    p = poster.post(root)
    tx = fake.txs[p["tx"]]
    assert tx["from"] == poster.address and tx["to"] == poster.address.lower()
    assert tx["input"] == "0x" + (TAG + root).hex()
    assert p["fee_wei"] == p["gas_used"] * p["gas_price_wei"] + p["l1_fee_wei"] == 21_576 * 1_001_000 + 500
    assert poster.post(root)["block"] == p["block"] + 1  # the nonce moves on
    with pytest.raises(ValueError):
        poster.post(b"short")


def test_block_mode_batches_what_arrives_together_and_records_the_cost(tmp_path):
    fake = FakeChain()
    poster = Poster(Chain("base-sepolia", transport=fake), KEY, sleep=lambda s: None)
    gate = threading.Event()
    real_post = poster.post

    def slow_post(payload):  # hold the first posting so the next three queue up
        gate.wait(5)
        return real_post(payload)

    poster.post = slow_post
    record = CostRecord(tmp_path / "costs.jsonl")
    relay = Relay(poster, "block", record=record)
    commits = [hashlib.sha256(bytes([i])).digest() for i in range(4)]
    out = [None] * 4

    def stamp(i):
        out[i] = relay.timestamp(commits[i])

    first = threading.Thread(target=stamp, args=(0,))
    first.start()
    time.sleep(0.2)
    rest = [threading.Thread(target=stamp, args=(i,)) for i in (1, 2, 3)]
    for t in rest:
        t.start()
    time.sleep(0.2)
    gate.set()
    for t in [first, *rest]:
        t.join(10)
    assert len({s["tx"] for s in out}) == 2  # one posting for the first, one for the three after it
    for c, s in zip(commits, out):
        assert merkle.verify(c, s["proof"], bytes.fromhex(s["root"]))
        assert fake.txs[s["tx"]]["input"].endswith(s["root"])
    rows = record.rows()
    assert [r["commitments"] for r in rows] == [1, 3]
    assert all(r["gas_used"] == 21_576 for r in rows)


def test_receipts_mode_signs_at_once_and_posts_the_log_head_later(tmp_path):
    fake = FakeChain()
    poster = Poster(Chain("base-sepolia", transport=fake), KEY, sleep=lambda s: None)
    record = CostRecord(tmp_path / "costs.jsonl")
    relay = Relay(poster, "receipts", window=0.5, record=record, log_path=tmp_path / "relay.jsonl")
    a = relay.timestamp(b"\x01" * 32)
    b = relay.timestamp(b"\x02" * 32)
    assert not fake.txs  # nothing posted yet: receipts are instant
    assert check_receipt(a, poster.address) and check_receipt(b, poster.address)
    assert b["prev"] == a["entry"] and b["seq"] == 1
    assert not check_receipt({**a, "time": a["time"] - 3600}, poster.address)  # the signature covers the time
    deadline = time.time() + 5
    while not record.rows() and time.time() < deadline:
        time.sleep(0.05)
    (row,) = record.rows()
    assert row["commitments"] == 2 and row["mode"] == "receipts"
    assert fake.txs[row["tx"]]["input"].endswith(b["entry"])
    # A restarted relay carries on its own chain.
    again = Relay(poster, "receipts", window=60, log_path=tmp_path / "relay.jsonl")
    assert again.timestamp(b"\x03" * 32)["prev"] == b["entry"]


# --------------------------------------------------------------------------- saves


def _play(session, n):
    for _ in range(n):
        actions = legal_actions(session.config, session.state)
        session.play(actions[0])


def test_a_public_save_stamps_every_random_action_and_replays(config, tmp_path):
    relay = FakeRelay()
    public = public_dice(tmp_path, relay)
    path = tmp_path / "p-public.json"
    s = Session.new(config, path, "alice", public)
    _play(s, 40)
    data = load(path)
    random_entries = [e for e in s.log if e.dice_round is not None]
    assert random_entries and len(data["stamps"]) == len(random_entries)
    assert len(relay.seen) == len(random_entries) + 1  # and the genesis
    for e, st in zip(random_entries, data["stamps"]):
        assert st["commitment"] == commitment(e.index, e.prev_hash, e.action)
        assert e.dice_round == st["dice_round"] == dice_round(T0, 3)
    assert check(data, s.log, s.genesis, 3) == []
    again = Session.load(config, path, public)
    assert again.head == s.head
    assert tools.verify(config, again)["ok"]
    assert tools.verify(config, again)["stamps"] == len(random_entries) + 1
    # The page's history replays with the save's own dice.
    h = tools.History.from_log(config, s.seed, s.log, s.dice, s.rounds())
    assert h.best_chain == max(0, h.best_chain)


def test_tampered_or_missing_stamps_are_refused(config, tmp_path):
    public = public_dice(tmp_path)
    path = tmp_path / "p-public.json"
    s = Session.new(config, path, "alice", public)
    _play(s, 30)
    good = json.loads(stamps_path(path).read_text())
    i = len(good["stamps"]) // 2
    for change in (
        lambda d: d["stamps"][i].update(time=d["stamps"][i]["time"] - 30),  # backdated
        lambda d: d["stamps"][i].update(commitment="00" * 32),
        lambda d: d["stamps"][i].update(root="00" * 32),
        lambda d: d["stamps"].pop(i),
        lambda d: d.update(genesis={**d["genesis"], "commitment": "00" * 32}),
    ):
        d = json.loads(json.dumps(good))
        change(d)
        stamps_path(path).write_text(json.dumps(d))
        with pytest.raises(LogError):
            Session.load(config, path, public)
    # A mock-dice server refuses a public save, and the other way round.
    stamps_path(path).write_text(json.dumps(good))
    with pytest.raises(LogError):
        Session.load(config, path)
    mock = Session.new(config, tmp_path / "m.json", "bob")
    _play(mock, 5)
    with pytest.raises(LogError):
        Session.load(config, tmp_path / "m.json", public)


def test_an_illegal_action_is_never_sent_to_the_relay(config, tmp_path):
    from engine.actions import Search

    relay = FakeRelay()
    s = Session.new(config, tmp_path / "p.json", "alice", public_dice(tmp_path, relay))
    before = len(relay.seen)
    with pytest.raises(LogError):
        s.play(Search())  # no starter yet
    assert len(relay.seen) == before


# --------------------------------------------------------------------------- the cost record


def test_play_time_splits_sessions_at_long_gaps():
    assert play_seconds([]) == 0
    assert play_seconds([100]) == 60
    assert play_seconds([0, 100, 200]) == 260
    assert play_seconds([0, 100, 10_000, 10_030]) == 160 + 90


def test_the_report_projects_each_posting_period(tmp_path):
    rec = CostRecord(tmp_path / "c.jsonl")
    posting = {"block_time": T0, "tx": "0x01", "block": 1, "gas_used": 21_576, "gas_price_wei": 1,
               "l2_fee_wei": 21_576, "l1_fee_wei": 4, "fee_wei": 21_580}
    real = {"fee_usd_micro": 200, "eth_usd_e8": 3000_00000000, "gas_price_wei": 6_000_000}
    # An hour of play, a timestamp every 6 s, each posted alone (block mode, one player).
    for i in range(600):
        rec.add("base-sepolia", "block", {**posting, "block_time": T0 + 6 * i + 2}, [T0 + 6 * i], real)
    r = report(rec.rows(), 3_600_000, "https://x")
    assert r["postings"] == r["commitments"] == 600
    assert r["play_seconds"] == 6 * 599 + 60
    assert r["real"]["total_usd_micro"] == 600 * 200
    assert r["real"]["per_commitment_usd_micro"] == 200
    assert r["wait_s"] == {"median": 2, "max": 2}
    by = {p["period_s"]: p for p in r["projections"]}
    assert by[2]["postings"] == 600 and by[12]["postings"] == 300 and by[3600]["postings"] == 1
    # Every block, all month: 1,800 postings an hour at $0.0002.
    assert by[2]["always_on_month_usd_micro"] == 1800 * 200 * 730
    # With 1,000 players every slot is taken, so each pays 1/1000 of the ceiling.
    assert by[2]["shared"][-1]["per_player_hour_usd_micro"] == 1800 * 200 // 1000
    assert r["recent"][0]["url"] == "https://x/tx/0x01"
    # An hour's posting is one an hour at most, however short the play.
    for p in r["projections"]:
        assert p["per_hour_usd_micro"] <= 3600 // p["period_s"] * 200
    short = report(rec.rows()[:5])
    hourly = {p["period_s"]: p for p in short["projections"]}[3600]
    assert hourly["per_hour_usd_micro"] == 200 and hourly["shared"][-1]["per_player_hour_usd_micro"] == 0
    assert usd(0) == "$0" and usd(216) == "$0.000216" and usd(1_234_567) == "$1.23"


def test_the_cost_page_is_public_even_behind_a_password(config, tmp_path):
    import http.client

    from cli.render import Labels
    from web.server import App, serve

    labels = Labels.load(Path(__file__).resolve().parent.parent / "labels" / "prototype-labels.json")
    session = Session.new(config, tmp_path / "s.json", "a")
    app = App(session, labels, costs=lambda: {"postings": 0, "relay": {"mode": "block"}})
    server = serve(app, "127.0.0.1", 0, password="pw")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for path, want in (("/costs", b"Running costs"), ("/api/costs", b'"enabled": true')):
            c = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
            c.request("GET", path)
            r = c.getresponse()
            assert r.status == 200 and want in r.read()
        c = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
        c.request("GET", "/api/view")
        assert c.getresponse().status == 401
    finally:
        server.shutdown()
        server.server_close()


def test_the_account_shows_a_public_save_and_its_timestamps(config, tmp_path):
    from cli.render import Labels
    from web import account
    from web.server import App

    labels = Labels.load(Path(__file__).resolve().parent.parent / "labels" / "prototype-labels.json")
    path = tmp_path / "alice-public.json"
    s = Session.new(config, path, "alice", public_dice(tmp_path))
    _play(s, 20)
    a = App(s, labels).account()
    assert a["account"] == "alice" and a["dice"] == "public" and a["started"] == T0
    assert a["timestamps_total"] == s.random_actions and a["postings"] == 1  # the fake relay reuses one posting
    newest = a["timestamps"][0]
    assert newest["index"] == max(e.index for e in s.log if e.dice_round is not None)
    assert newest["did"] and newest["dice_url"].endswith(f"/public/{newest['dice_round']}")
    assert newest["tx_url"] == "https://sepolia.basescan.org/tx/0x" + "ab" * 32
    kinds = {f["name"]: f["kind"] for f in a["files"]}
    assert kinds == {"alice-public.json": "save", "alice-public.stamps.json": "timestamps", "state.json": "computed"}
    assert account.raw_file(s, "alice-public.stamps.json")[0] == stamps_path(path).read_bytes()


def test_k_follows_the_schedule_by_each_stamps_own_time(config, tmp_path):
    from ledger.stamps import k_at, schedule_of

    sched = schedule_of([{"from": 0, "k": 3}, {"from": T0 + 100, "k": 2}])
    assert k_at(sched, T0) == 3 and k_at(sched, T0 + 99) == 3 and k_at(sched, T0 + 100) == 2
    assert schedule_of(3) == ((0, 3),)
    for bad in ([], [{"from": 5, "k": 3}], [{"from": 0, "k": 3}, {"from": 0, "k": 2}], [{"from": 0, "k": 0}]):
        with pytest.raises(ValueError):
            schedule_of(bad)

    # A save stamped before the change, then after it: each stamp checks with its own time's k.
    path = tmp_path / "s-public.json"
    old = public_dice(tmp_path, FakeRelay(T0))
    old.schedule = sched
    s = Session.new(config, path, "alice", old)
    _play(s, 15)
    new = public_dice(tmp_path, FakeRelay(T0 + 200))
    new.schedule = sched
    s = Session.load(config, path, new)
    _play(s, 15)
    data = load(path)
    ks = {st["k"] for st in data["stamps"]}
    assert ks == {3, 2}
    for st in data["stamps"]:
        assert st["dice_round"] == dice_round(st["time"], 3 if st["time"] < T0 + 100 else 2)
    assert check(data, s.log, s.genesis, sched) == []
    assert Session.load(config, path, new).head == s.head
    # A stamp can't pick its own k: k = 2 before the change is refused, and so is k = 3 after it.
    flipped = json.loads(json.dumps(data))
    st = flipped["stamps"][0]
    st["k"], st["dice_round"] = 2, dice_round(st["time"], 2)
    assert any("not 3" in p for p in check(flipped, s.log, s.genesis, sched))
    # A single k for all time still refuses the later stamps.
    assert any("not 3" in p for p in check(data, s.log, s.genesis, 3))


def test_a_random_action_reports_where_its_wait_went(config, tmp_path):
    from cli.render import Labels
    from web.server import App

    labels = Labels.load(Path(__file__).resolve().parent.parent / "labels" / "prototype-labels.json")
    app = App(Session.new(config, tmp_path / "t-public.json", "alice", public_dice(tmp_path)), labels)
    seen_random = seen_plain = False
    for _ in range(30):
        v = app.view()
        a = v["actions"][0]
        status, out = app.handle("POST", "/api/act", {"log_len": v["log_len"], "i": 0})
        assert status == 200
        if a["random"]:
            t = out["timing"]
            assert t["k"] == 3 and t["mode"] == "block" and t["dice_round"] == dice_round(T0, 3)
            assert t["total_ms"] >= t["posting_ms"] >= 0 and t["dice_ms"] >= 0
            seen_random = True
        else:
            assert "timing" not in out
            seen_plain = True
    assert seen_random and seen_plain


def test_receipts_are_posted_at_start_up_and_shutdown_and_only_once(tmp_path):
    fake = FakeChain()
    poster = Poster(Chain("base-sepolia", transport=fake), KEY, sleep=lambda s: None)
    log = tmp_path / "relay.jsonl"
    relay = Relay(poster, "receipts", window=3600, log_path=log)
    relay.timestamp(b"\x01" * 32)
    last = relay.timestamp(b"\x02" * 32)
    assert not fake.txs
    relay.flush()  # what the server does when it stops
    relay.flush()  # nothing new: no second posting
    assert len(fake.txs) == 1 and next(iter(fake.txs.values()))["input"].endswith(last["entry"])
    # Left unposted when the server stopped: a restarted relay posts it at once.
    relay.timestamp(b"\x03" * 32)
    again = Relay(poster, "receipts", window=3600, log_path=log)
    deadline = time.time() + 5
    while len(fake.txs) < 2 and time.time() < deadline:
        time.sleep(0.05)
    assert len(fake.txs) == 2 and again.status()["waiting"] == 0


def test_receipts_must_come_from_this_games_relay_and_k_has_a_floor(config, tmp_path):
    fake = FakeChain()
    ours = Relay(Poster(Chain("base-sepolia", transport=fake), KEY, sleep=lambda s: None), "receipts", window=3600)
    other = Relay(Poster(Chain("base-sepolia", transport=fake), "0x" + "77" * 32, sleep=lambda s: None),
                  "receipts", window=3600)
    path = tmp_path / "r-public.json"
    s = Session.new(config, path, "alice", public_dice(tmp_path, ours))
    _play(s, 10)
    data = load(path)
    assert check(data, s.log, s.genesis, 3, relays={ours.address}) == []
    assert Session.load(config, path, public_dice(tmp_path, ours)).head == s.head
    # The same save checked as if another relay were the game's: every receipt is refused.
    assert any("not this game's relay" in p for p in check(data, s.log, s.genesis, 3, relays={other.address}))
    with pytest.raises(LogError):
        Session.load(config, path, public_dice(tmp_path, other))
    # Receipts allow k = 1; block timestamps don't.
    assert check(data, s.log, s.genesis, 3) == []
    blocky = public_dice(tmp_path)
    b = tmp_path / "b-public.json"
    bs = Session.new(config, b, "bob", blocky)
    _play(bs, 10)
    bad = json.loads(json.dumps(load(b)))
    for st in bad["stamps"]:
        st["k"], st["dice_round"] = 1, dice_round(st["time"], 1)
    assert any("too small for block" in p for p in check(bad, bs.log, bs.genesis, 1))
