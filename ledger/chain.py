"""A small Ethereum JSON-RPC client: just what posting and pricing need."""

import itertools

from . import net

NETWORKS = {
    "base-sepolia": {"chain_id": 84532, "rpc": "https://sepolia.base.org", "explorer": "https://sepolia.basescan.org"},
    "base": {"chain_id": 8453, "rpc": "https://mainnet.base.org", "explorer": "https://basescan.org"},
}


class RpcError(Exception):
    pass


class Chain:
    def __init__(self, network: str, rpc: str | None = None, transport=net.post_json):
        info = NETWORKS[network]
        self.network = network
        self.chain_id = info["chain_id"]
        self.rpc = rpc or info["rpc"]
        self.explorer = info["explorer"]
        self.transport = transport
        self.ids = itertools.count(1)

    def call(self, method: str, *params):
        reply = self.transport(self.rpc, {"jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": list(params)})
        if not isinstance(reply, dict):
            raise RpcError(f"{method}: bad reply")
        if reply.get("error"):
            raise RpcError(f"{method}: {reply['error'].get('message', reply['error'])}")
        return reply.get("result")

    def int_call(self, method: str, *params) -> int:
        return int(self.call(method, *params), 16)

    def check_chain(self) -> None:
        got = self.int_call("eth_chainId")
        if got != self.chain_id:
            raise RpcError(f"{self.rpc} is chain {got}, not {self.network} ({self.chain_id})")

    def balance(self, address: str) -> int:
        return self.int_call("eth_getBalance", address, "latest")

    def nonce(self, address: str) -> int:
        return self.int_call("eth_getTransactionCount", address, "pending")

    def block(self, number: int | str = "latest") -> dict:
        tag = hex(number) if isinstance(number, int) else number
        return self.call("eth_getBlockByNumber", tag, False)

    def eth_call(self, to: str, data: bytes, block: str = "latest") -> bytes:
        return bytes.fromhex(self.call("eth_call", {"to": to, "data": "0x" + data.hex()}, block)[2:])

    def tx_url(self, tx_hash: str) -> str:
        return f"{self.explorer}/tx/{tx_hash}"
