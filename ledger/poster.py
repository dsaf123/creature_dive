"""Sign and send one posting, then wait until it's in a block.

A posting is a zero-value transaction from the relay's account to itself
whose data is TAG followed by 32 bytes (a Merkle root or a log head). It
needs no contract: the block it lands in is the timestamp, and anyone can
read the bytes back from the transaction.
"""

import threading
import time

from eth_account import Account

from .chain import Chain, RpcError

TAG = b"cdv1"
RECEIPT_TIMEOUT = 120


class Poster:
    def __init__(self, chain: Chain, key: str, clock=time.time, sleep=time.sleep):
        self.chain = chain
        self.account = Account.from_key(key)
        self.address = self.account.address
        self.clock = clock
        self.sleep = sleep
        self.lock = threading.Lock()
        self.next_nonce: int | None = None

    def _fees(self) -> tuple[int, int]:
        base = int(self.chain.block("latest")["baseFeePerGas"], 16)
        tip = self.chain.int_call("eth_maxPriorityFeePerGas")
        return 2 * base + tip, tip

    def post(self, payload: bytes) -> dict:
        """Post 32 bytes and return what it cost and when it landed."""
        if len(payload) != 32:
            raise ValueError("a posting carries exactly 32 bytes")
        data = TAG + payload
        with self.lock:
            if self.next_nonce is None:
                self.next_nonce = self.chain.nonce(self.address)
            max_fee, tip = self._fees()
            call = {"from": self.address, "to": self.address, "value": "0x0", "data": "0x" + data.hex()}
            gas = self.chain.int_call("eth_estimateGas", call)
            tx = {
                "type": 2,
                "chainId": self.chain.chain_id,
                "nonce": self.next_nonce,
                "to": self.address,
                "value": 0,
                "data": data,
                "gas": gas,
                "maxFeePerGas": max_fee,
                "maxPriorityFeePerGas": tip,
            }
            signed = self.account.sign_transaction(tx)
            sent_at = self.clock()
            try:
                tx_hash = self.chain.call("eth_sendRawTransaction", "0x" + signed.raw_transaction.hex())
            except RpcError as e:
                self.next_nonce = None  # re-read it next time
                if "insufficient funds" in str(e).lower():
                    raise RpcError(f"the relay account {self.address} needs test coins from a faucet") from e
                raise
            self.next_nonce += 1
        receipt = self._wait(tx_hash)
        if int(receipt["status"], 16) != 1:
            raise RpcError(f"posting {tx_hash} failed")
        block_no = int(receipt["blockNumber"], 16)
        block_time = int(self.chain.block(block_no)["timestamp"], 16)
        gas_used = int(receipt["gasUsed"], 16)
        gas_price = int(receipt["effectiveGasPrice"], 16)
        l1_fee = int(receipt.get("l1Fee") or "0x0", 16)
        return {
            "tx": tx_hash,
            "block": block_no,
            "block_time": block_time,
            "sent_at": int(sent_at),
            "gas_used": gas_used,
            "gas_price_wei": gas_price,
            "l2_fee_wei": gas_used * gas_price,
            "l1_fee_wei": l1_fee,
            "fee_wei": gas_used * gas_price + l1_fee,
            "raw": signed.raw_transaction.hex(),
        }

    def _wait(self, tx_hash: str) -> dict:
        start = self.clock()
        while self.clock() - start < RECEIPT_TIMEOUT:
            receipt = self.chain.call("eth_getTransactionReceipt", tx_hash)
            if receipt:
                return receipt
            self.sleep(0.4)
        raise RpcError(f"posting {tx_hash} wasn't included within {RECEIPT_TIMEOUT} s")
