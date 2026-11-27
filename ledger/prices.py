"""What a test-network posting would have cost on Base's real network.

Gas use is the same on both networks, so the estimate takes the measured gas
and the same signed bytes, and prices them with Base's current gas price,
its L1 data fee (from the network's own fee oracle) and the ETH/USD rate
from Chainlink's feed on Base. Everything is read with eth_call; nothing is
ever sent to the real network.

Dollar amounts are kept as integers: the rate in 1e-8 dollars (as the feed
gives it) and fees in micro-dollars.
"""

import threading
import time

from eth_utils import keccak

from .chain import Chain

GAS_PRICE_ORACLE = "0x420000000000000000000000000000000000000F"  # OP Stack predeploy
ETH_USD_FEED = "0x71041dddad3595F9CEd3DcCFBe3D1F4b0a16Bb70"  # Chainlink ETH / USD on Base
GET_L1_FEE = keccak(text="getL1Fee(bytes)")[:4]
LATEST_ROUND_DATA = keccak(text="latestRoundData()")[:4]
DECIMALS = keccak(text="decimals()")[:4]


def _abi_bytes(data: bytes) -> bytes:
    padded = data + b"\x00" * (-len(data) % 32)
    return (32).to_bytes(32, "big") + len(data).to_bytes(32, "big") + padded


def usd_micro(fee_wei: int, eth_usd_e8: int) -> int:
    """A fee in wei, priced in micro-dollars (rounded down)."""
    return fee_wei * eth_usd_e8 // 10**20


class RealNetwork:
    def __init__(self, chain: Chain | None = None, ttl: float = 300, clock=time.time):
        self.chain = chain or Chain("base")
        self.ttl = ttl
        self.clock = clock
        self.lock = threading.Lock()
        self.cached: tuple[float, dict] | None = None

    def market(self) -> dict:
        """The real network's gas price and the ETH/USD rate, cached for ttl seconds."""
        with self.lock:
            if self.cached and self.clock() - self.cached[0] < self.ttl:
                return self.cached[1]
        decimals = int.from_bytes(self.chain.eth_call(ETH_USD_FEED, DECIMALS), "big")
        answer = int.from_bytes(self.chain.eth_call(ETH_USD_FEED, LATEST_ROUND_DATA)[32:64], "big", signed=True)
        out = {
            "gas_price_wei": self.chain.int_call("eth_gasPrice"),
            "eth_usd_e8": answer * 10**8 // 10**decimals,
        }
        with self.lock:
            self.cached = (self.clock(), out)
        return out

    def estimate(self, gas_used: int, raw_tx: bytes) -> dict:
        m = self.market()
        l1 = int.from_bytes(self.chain.eth_call(GAS_PRICE_ORACLE, GET_L1_FEE + _abi_bytes(raw_tx)), "big")
        fee = gas_used * m["gas_price_wei"] + l1
        return {
            "gas_price_wei": m["gas_price_wei"],
            "l2_fee_wei": gas_used * m["gas_price_wei"],
            "l1_fee_wei": l1,
            "fee_wei": fee,
            "eth_usd_e8": m["eth_usd_e8"],
            "fee_usd_micro": usd_micro(fee, m["eth_usd_e8"]),
        }
